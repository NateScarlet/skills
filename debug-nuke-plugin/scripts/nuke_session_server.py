# -*- coding: utf-8 -*-
"""Nuke 侧的 JSON-RPC 2.0 调试服务。

由 nuke_session.py 在会话目录生成的 menu.py 导入并调用 start()。

兼容性：
- Nuke 10.5：Python 2.7 + PySide/Qt4
- Nuke 13.2 / 14 / 15：Python 3.x + PySide2/Qt5

协议：localhost TCP 上的按行分隔 JSON-RPC 2.0。所有会接触 Nuke API 的
请求都通过 nuke.executeInMainThreadWithResult 转到 GUI 主线程执行。
"""
from __future__ import print_function

import json
import os
import socket
import sys
import threading
import time
import traceback

import nuke

try:
    from PySide2 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide import QtCore, QtGui
    QtWidgets = QtGui

if sys.version_info[0] < 3:
    from StringIO import StringIO as _StringIO
else:
    from io import StringIO as _StringIO

TOKEN = os.environ.get("NUKE_SESSION_TOKEN", "")
SESSION_DIR = os.environ.get("NUKE_SESSION_DIR", "")
SERVER_JSON = os.path.join(SESSION_DIR, "server.json")
LOG_FILE = os.path.join(SESSION_DIR, "server.log")

# 调试命名空间：eval/exec 共享，启动脚本也在这里执行，变量可在后续请求中检查
_NAMESPACE = {"__name__": "__nuke_session__", "nuke": nuke}
_MAIN_LOCK = threading.Lock()
_MAIN_TIMEOUT = 45.0
try:
    _MAIN_TIMEOUT = float(os.environ.get("NUKE_SESSION_MAIN_TIMEOUT", "45") or 0) or 45.0
except ValueError:
    pass
_WATCHDOG_LOCK = threading.Lock()
_WATCHDOG = None
_CONNECTED = False

_INFO = {
    "nuke": nuke.NUKE_VERSION_STRING,
    "python": sys.version.split()[0],
    "qt": QtCore.qVersion(),
    "pid": os.getpid(),
    "platform": sys.platform,
}


# #region 基础工具
def _text(value):
    """把 py2 的 str/bytes 统一成可 JSON 序列化的 unicode。"""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, type(u"")):
        return value
    return u"%s" % (value,)


def log(message):
    if not SESSION_DIR:
        return
    line = u"%s %s\n" % (time.strftime("%H:%M:%S"), _text(message))
    handle = open(LOG_FILE, "ab")
    try:
        handle.write(line.encode("utf-8"))
        handle.flush()
    finally:
        handle.close()


def _read_json(path):
    handle = open(path, "rb")
    try:
        return json.loads(handle.read().decode("utf-8"))
    finally:
        handle.close()


def _write_json(path, data):
    payload = json.dumps(data, ensure_ascii=True, sort_keys=True).encode("utf-8")
    tmp = path + ".tmp"
    handle = open(tmp, "wb")
    try:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    finally:
        handle.close()
    if os.path.exists(path):
        os.remove(path)
    os.rename(tmp, path)


class RpcError(Exception):
    def __init__(self, code, message, data=None):
        Exception.__init__(self, message)
        self.code = code
        self.message = message
        self.data = data


def _in_main(func, *args):
    """在 Nuke 主线程执行并等待结果；多个连接之间串行化。

    主线程可能被模态对话框占住，因此带超时：超时只让本次请求失败，
    不会让整个会话失去响应。
    """
    with _MAIN_LOCK:
        outcome = {}

        def worker():
            try:
                outcome["value"] = nuke.executeInMainThreadWithResult(func, args)
            except Exception:
                outcome["error"] = traceback.format_exc()

        thread = threading.Thread(target=worker)
        thread.daemon = True
        thread.start()
        thread.join(_MAIN_TIMEOUT)
        if thread.is_alive():
            raise RpcError(-32002, "Nuke main thread is busy (modal dialog?)")
        if "error" in outcome:
            raise RpcError(-32000, "Server error", outcome["error"])
        return outcome.get("value")
# #endregion


# #region 主线程执行体
def _payload(value=None, failure=None, stdout="", stderr=""):
    result = {
        "ok": failure is None,
        "value": _text(repr(value)) if failure is None and value is not None else None,
        "stdout": _text(stdout),
        "stderr": _text(stderr),
    }
    if failure is not None:
        result["traceback"] = _text(failure)
    return result


def _run_code(code, filename):
    output, error = _StringIO(), _StringIO()
    old_out, old_err = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = output, error
    value = None
    failure = None
    try:
        try:
            compiled = compile(code, filename, "eval")
        except SyntaxError:
            compiled = compile(code, filename, "exec")
            exec(compiled, _NAMESPACE)
        else:
            value = eval(compiled, _NAMESPACE)
    except Exception:
        failure = traceback.format_exc()
    finally:
        sys.stdout, sys.stderr = old_out, old_err
    return _payload(value, failure, output.getvalue(), error.getvalue())


def _run_file(path):
    handle = open(path, "rb")
    try:
        source = handle.read()
    finally:
        handle.close()
    old_file = _NAMESPACE.get("__file__")
    _NAMESPACE["__file__"] = path
    try:
        # 交给 _run_code 里的 compile 处理源文件编码声明
        return _run_code(source, path)
    finally:
        if old_file is None:
            _NAMESPACE.pop("__file__", None)
        else:
            _NAMESPACE["__file__"] = old_file


def _reload_module(name):
    import importlib

    module = sys.modules.get(name)
    if module is None:
        module = importlib.import_module(name)
    if sys.version_info[0] < 3:
        reload(module)  # Python 2 内建
    else:
        module = importlib.reload(module)
    return {"module": _text(getattr(module, "__name__", name)), "file": _text(getattr(module, "__file__", ""))}


def _screenshot(path):
    directory = os.path.dirname(os.path.abspath(path))
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    app = QtWidgets.QApplication.instance()
    if hasattr(app, "primaryScreen"):  # Qt5
        pixmap = app.primaryScreen().grabWindow(0)
    else:  # Qt4：grabWindow 需要窗口句柄
        pixmap = QtGui.QPixmap.grabWindow(QtGui.QApplication.desktop().winId())
    if pixmap.isNull():
        raise RuntimeError("grabWindow returned a null pixmap")
    if not pixmap.save(path):
        raise RuntimeError("QPixmap.save failed: %s" % path)
    return {"path": _text(path), "width": pixmap.width(), "height": pixmap.height()}


def _quit():
    log("quit requested")
    # 兜底：若 scriptExit 被插件接管或弹框，5 秒后强制退出
    QtCore.QTimer.singleShot(5000, lambda: os._exit(0))
    try:
        nuke.root().setModified(False)
        nuke.scriptExit()
    except Exception:
        log(traceback.format_exc())
        os._exit(0)
# #endregion


# #region 看门狗
def _cancel_watchdog():
    global _CONNECTED
    with _WATCHDOG_LOCK:
        _CONNECTED = True
        if _WATCHDOG is not None:
            _WATCHDOG.cancel()


def _startup_timeout():
    with _WATCHDOG_LOCK:
        if _CONNECTED:
            return
    log("startup timeout: no client connected, exiting")
    os._exit(1)


def _start_watchdog():
    global _WATCHDOG
    try:
        seconds = float(os.environ.get("NUKE_SESSION_STARTUP_TIMEOUT", "0") or 0)
    except ValueError:
        seconds = 0
    if seconds <= 0:
        return
    _WATCHDOG = threading.Timer(seconds, _startup_timeout)
    _WATCHDOG.daemon = True
    _WATCHDOG.start()
# #endregion


# #region JSON-RPC 分发
def _handle_ping(params):
    info = dict(_INFO)
    info["session"] = os.environ.get("NUKE_SESSION_NAME", "")
    return info


def _handle_eval(params):
    return _in_main(_run_code, params["code"], "<nuke-session-eval>")


def _handle_exec(params):
    return _in_main(_run_code, params["code"], "<nuke-session-exec>")


def _handle_run(params):
    return _in_main(_run_file, os.path.abspath(params["path"]))


def _handle_reload(params):
    return _in_main(_reload_module, params["module"])


def _handle_screenshot(params):
    return _in_main(_screenshot, os.path.abspath(params["path"]))


def _handle_quit(params):
    # 先让本次响应发出去，再退出 Nuke；定时器必须建在主线程上
    _in_main(lambda: QtCore.QTimer.singleShot(200, _quit))
    return {"quitting": True}


def _handle_force_quit(params):
    # 不经过主线程：主线程被模态框卡死时也能结束进程
    def hard_exit():
        time.sleep(0.2)
        os._exit(0)

    thread = threading.Thread(target=hard_exit)
    thread.daemon = True
    thread.start()
    return {"quitting": "forced"}


_METHODS = {
    "ping": _handle_ping,
    "eval": _handle_eval,
    "exec": _handle_exec,
    "run": _handle_run,
    "reload": _handle_reload,
    "screenshot": _handle_screenshot,
    "quit": _handle_quit,
    "force_quit": _handle_force_quit,
}


def _error_response(request_id, code, message, data=None):
    error = {"code": code, "message": message}
    if data is not None:
        error["data"] = _text(data)
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def _dispatch(request):
    request_id = request.get("id")
    if request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), type(u"")):
        return _error_response(request_id, -32600, "Invalid Request")
    method = request["method"]
    params = request.get("params") or {}
    if not isinstance(params, dict):
        return _error_response(request_id, -32602, "Invalid params: expected object")
    if params.get("token") != TOKEN:
        return _error_response(request_id, -32001, "Unauthorized")
    _cancel_watchdog()
    handler = _METHODS.get(method)
    if handler is None:
        return _error_response(request_id, -32601, "Method not found: %s" % method)
    try:
        result = handler(params)
    except RpcError as exc:
        return _error_response(request_id, exc.code, exc.message, exc.data)
    except KeyError as exc:
        return _error_response(request_id, -32602, "Missing param: %s" % (exc,))
    except Exception:
        return _error_response(request_id, -32000, "Server error", traceback.format_exc())
    if request_id is None:  # notification
        return None
    return {"jsonrpc": "2.0", "id": request_id, "result": result}
# #endregion


# #region socket 服务
def _send(conn, response):
    payload = json.dumps(response, ensure_ascii=True).encode("utf-8") + b"\n"
    conn.sendall(payload)


def _serve_connection(conn):
    buffer = b""
    try:
        while True:
            chunk = conn.recv(65536)
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    request = json.loads(line.decode("utf-8"))
                except Exception:
                    _send(conn, _error_response(None, -32700, "Parse error", traceback.format_exc()))
                    continue
                response = _dispatch(request)
                if response is not None:
                    _send(conn, response)
    except Exception:
        log("connection error\n" + traceback.format_exc())
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _accept_loop(server):
    while True:
        try:
            conn, _addr = server.accept()
        except Exception:
            log("accept loop stopped\n" + traceback.format_exc())
            return
        thread = threading.Thread(target=_serve_connection, args=(conn,))
        thread.daemon = True
        thread.start()
# #endregion


# #region 启动
def _run_startup(path):
    log("startup script begin: %s" % path)
    result = _run_file(path)
    log("startup script end: ok=%r value=%r stdout=%r stderr=%r" % (
        result.get("ok"), result.get("value"), result.get("stdout"), result.get("stderr")))
    if not result.get("ok"):
        log("startup script traceback:\n%s" % result.get("traceback"))


def start():
    """在 menu.py 中调用：启动 socket 服务并安排启动脚本。"""
    if not TOKEN or not SESSION_DIR:
        log("missing NUKE_SESSION_TOKEN / NUKE_SESSION_DIR, server not started")
        return
    _start_watchdog()

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))  # 端口由系统分配，多会话不会冲突
    server.listen(5)
    port = server.getsockname()[1]

    thread = threading.Thread(target=_accept_loop, args=(server,))
    thread.daemon = True
    thread.start()

    _write_json(SERVER_JSON, {
        "port": port,
        "pid": os.getpid(),
        "nuke": _INFO["nuke"],
        "python": _INFO["python"],
        "qt": _INFO["qt"],
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
    })
    log("server listening on 127.0.0.1:%s pid=%s" % (port, os.getpid()))

    startup = os.environ.get("NUKE_SESSION_STARTUP")
    if startup:
        QtCore.QTimer.singleShot(0, lambda: _run_startup(startup))
# #endregion
