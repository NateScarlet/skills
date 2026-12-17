#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Nuke 交互式调试会话客户端。

启动指定版本的 Nuke，在 Nuke 里跑一个 JSON-RPC 2.0 服务端，并提供：
- start：后台启动一个会话（可用 --startup-script 同时运行一个脚本）
- call ：向会话发送单条请求（eval / exec / reload / run / screenshot）
- repl ：交互式 REPL
- stop ：请求 Nuke 退出
- list / info / versions：查看会话与已安装版本

每个会话有独立的目录、端口（系统分配）和 token，可同时运行多个互不冲突。
兼容 Python 2.7 / 3.x；Nuke 侧兼容 Nuke 10.5（PySide/Qt4）到 Nuke 15（PySide2/Qt5）。
"""
from __future__ import print_function

import argparse
import glob
import json
import os
import socket
import subprocess
import sys
import time
import uuid

HOST = "127.0.0.1"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_SCRIPT = os.path.join(SCRIPT_DIR, "nuke_session_server.py")
DEFAULT_ROOT = os.path.join(os.getcwd(), ".scratch", "nuke-session")
DEFAULT_TIMEOUT = 180.0
RPC_TIMEOUT = 60.0

MENU_TEMPLATE = u'''# -*- coding: utf-8 -*-
# 由 nuke_session.py 生成：加载会话服务端
import os
import sys

_server_dir = os.environ.get("NUKE_SESSION_SERVER_DIR")
if _server_dir:
    sys.path.insert(0, _server_dir)
    import nuke_session_server
    nuke_session_server.start()
'''


# #region 通用工具
if sys.version_info[0] < 3:
    _input = raw_input
else:
    _input = input


def _text(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, type(u"")):
        return value
    return u"%s" % (value,)


def _emit(message, stream=None):
    stream = stream or sys.stdout
    line = _text(message) + u"\n"
    if sys.version_info[0] < 3:
        stream.write(line.encode("utf-8", "replace"))
    else:
        stream.write(line)


def _mkdirs(path):
    if not os.path.isdir(path):
        os.makedirs(path)


def _read_json(path):
    handle = open(path, "rb")
    try:
        return json.loads(handle.read().decode("utf-8"))
    finally:
        handle.close()


def _write_json(path, data):
    handle = open(path, "wb")
    try:
        handle.write(json.dumps(data, ensure_ascii=True, sort_keys=True, indent=2).encode("utf-8"))
    finally:
        handle.close()


def _write_text(path, text):
    handle = open(path, "wb")
    try:
        handle.write(text.encode("utf-8"))
    finally:
        handle.close()


class SessionError(Exception):
    pass


class RpcError(SessionError):
    def __init__(self, error):
        SessionError.__init__(self, error.get("message", "RPC error"))
        self.code = error.get("code")
        self.data = error.get("data")


def _tail(path, lines=20):
    if not os.path.exists(path):
        return u""
    handle = open(path, "rb")
    try:
        content = handle.read().decode("utf-8", "replace").splitlines()
    finally:
        handle.close()
    return u"\n".join(content[-lines:])
# #endregion


# #region Nuke 安装发现
def find_installs():
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    installs = []
    for path in sorted(glob.glob(os.path.join(program_files, "Nuke*"))):
        if not os.path.isdir(path):
            continue
        if glob.glob(os.path.join(path, "Nuke*.exe")):
            installs.append(path)
    return installs


def resolve_nuke_exe(nuke_path):
    exes = sorted(glob.glob(os.path.join(nuke_path, "Nuke*.exe")))
    if not exes:
        raise SessionError(u"目录里没有 Nuke*.exe：%s" % nuke_path)
    return exes[0]


def choose_install(nuke_path):
    if nuke_path:
        return os.path.abspath(nuke_path)
    installs = find_installs()
    if len(installs) == 1:
        return installs[0]
    if not installs:
        raise SessionError(u"没有找到 Nuke 安装目录，用 --nuke-path 指定")
    raise SessionError(u"有多个 Nuke 版本，用 --nuke-path 指定：\n  " + u"\n  ".join(installs))
# #endregion


# #region JSON-RPC 客户端
def rpc(port, token, method, params=None, timeout=RPC_TIMEOUT):
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": method,
        "params": dict(params or {}, token=token),
    }
    sock = socket.create_connection((HOST, port), timeout)
    sock.settimeout(timeout)
    try:
        sock.sendall((json.dumps(request, ensure_ascii=True) + "\n").encode("utf-8"))
        buffer = b""
        while b"\n" not in buffer:
            chunk = sock.recv(65536)
            if not chunk:
                raise SessionError(u"连接被关闭")
            buffer += chunk
    finally:
        sock.close()
    line = buffer.split(b"\n", 1)[0]
    response = json.loads(line.decode("utf-8"))
    if response.get("id") != 1:
        raise SessionError(u"响应 id 不匹配：%r" % (response,))
    if "error" in response:
        raise RpcError(response["error"])
    return response.get("result")
# #endregion


# #region 会话
def session_paths(selector, root):
    root = os.path.abspath(root)
    if os.path.isdir(selector):
        session_dir = os.path.abspath(selector)
    else:
        session_dir = os.path.join(root, selector)
    meta_path = os.path.join(session_dir, "session.json")
    if not os.path.exists(meta_path):
        raise SessionError(u"不是有效会话目录（缺 session.json）：%s" % session_dir)
    meta = _read_json(meta_path)
    server_path = os.path.join(session_dir, "server.json")
    server = _read_json(server_path) if os.path.exists(server_path) else None
    return session_dir, meta, server


def require_server(server, session_dir):
    if not server or not server.get("port"):
        raise SessionError(u"会话还没就绪（缺 server.json）：%s" % session_dir)
    return server
# #endregion


# #region 命令
def cmd_versions(args):
    installs = find_installs()
    if not installs:
        _emit(u"没有找到 Nuke 安装目录")
        _emit(u"常见原因：Nuke 装在非默认位置。下一步：用 --nuke-path 指定安装目录。")
        return 1
    for path in installs:
        _emit(u"%s  (%s)" % (path, os.path.basename(resolve_nuke_exe(path))))
    return 0


def cmd_start(args):
    nuke_path = choose_install(args.nuke_path)
    nuke_exe = resolve_nuke_exe(nuke_path)
    version = os.path.splitext(os.path.basename(nuke_exe))[0]
    root = os.path.abspath(args.root)
    session_id = args.name or u"%s-%s-%s" % (version, time.strftime("%Y%m%d-%H%M%S"), os.getpid())
    session_dir = os.path.join(root, session_id)
    if os.path.exists(session_dir):
        raise SessionError(u"会话目录已存在：%s" % session_dir)
    _mkdirs(session_dir)

    token = uuid.uuid4().hex
    startup_script = os.path.abspath(args.startup_script) if args.startup_script else None
    if startup_script and not os.path.exists(startup_script):
        raise SessionError(u"启动脚本不存在：%s" % startup_script)

    _write_text(os.path.join(session_dir, "menu.py"), MENU_TEMPLATE)
    _write_json(os.path.join(session_dir, "session.json"), {
        "id": session_id,
        "session_dir": session_dir,
        "nuke_path": nuke_path,
        "nuke_exe": nuke_exe,
        "token": token,
        "startup_script": startup_script,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    })

    env = os.environ.copy()
    existing = env.get("NUKE_PATH", "")
    env["NUKE_PATH"] = session_dir + (os.pathsep + existing if existing else "")
    env["NUKE_SESSION_DIR"] = session_dir
    env["NUKE_SESSION_NAME"] = session_id
    env["NUKE_SESSION_TOKEN"] = token
    env["NUKE_SESSION_SERVER_DIR"] = SCRIPT_DIR
    env["NUKE_SESSION_STARTUP_TIMEOUT"] = str(int(args.timeout) + 60)
    if startup_script:
        env["NUKE_SESSION_STARTUP"] = startup_script
    if args.isolate_plugins:
        # 隔离用户级插件/配置：老版本 Nuke（如 10.5/py2）会被不兼容的全局插件卡住
        home = os.path.join(session_dir, "home")
        appdata = os.path.join(home, "AppData", "Roaming")
        localappdata = os.path.join(home, "AppData", "Local")
        for path in (home, appdata, localappdata):
            _mkdirs(path)
        drive, tail = os.path.splitdrive(home)
        env["HOME"] = home
        env["USERPROFILE"] = home
        env["HOMEDRIVE"] = drive
        env["HOMEPATH"] = tail
        env["APPDATA"] = appdata
        env["LOCALAPPDATA"] = localappdata

    nuke_log = os.path.join(session_dir, "nuke.log")
    stdout = open(nuke_log, "wb")
    # Python 2.7 的 Windows subprocess 在重定向时不允许 close_fds=True；
    # Python 3 默认关闭句柄继承，避免后台 Nuke 持有调用者的 stdout 管道。
    close_fds = not (os.name == "nt" and sys.version_info[0] < 3)
    try:
        # 不重定向 stdin：Nuke 10.5 在 stdin 不是控制台时会直接退出（实测退出码 1）
        proc = subprocess.Popen(
            [nuke_exe, "--nukex", "-q"],
            env=env,
            stdout=stdout,
            stderr=subprocess.STDOUT,
            close_fds=close_fds,
        )
    finally:
        stdout.close()

    _emit(u"启动 %s" % nuke_exe)
    deadline = time.time() + args.timeout
    last_error = None
    while time.time() < deadline:
        server_path = os.path.join(session_dir, "server.json")
        if os.path.exists(server_path):
            try:
                server = _read_json(server_path)
                pong = rpc(server["port"], token, "ping", timeout=5)
            except Exception as exc:  # 启动中，继续等
                last_error = exc
            else:
                _emit(u"会话就绪：%s" % session_dir)
                _emit(u"  nuke=%s python=%s qt=%s port=%s pid=%s" % (
                    pong.get("nuke"), pong.get("python"), pong.get("qt"),
                    server.get("port"), server.get("pid")))
                return 0
        if proc.poll() is not None:
            _emit(u"Nuke 在启动阶段退出（退出码 %r）" % (proc.returncode,))
            _emit(_tail(nuke_log))
            return 1
        time.sleep(0.5)

    _emit(u"等待超时（%s 秒）：%s" % (args.timeout, session_dir))
    if last_error is not None:
        _emit(u"最后一个错误：%r" % (last_error,))
    _emit(u"Nuke 的启动看门狗会在稍后自行退出；日志：%s" % nuke_log)
    return 1


def cmd_list(args):
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        _emit(u"没有会话：%s" % root)
        _emit(u"下一步：用 start 创建一个会话。")
        return 0
    rows = []
    for name in sorted(os.listdir(root)):
        session_dir = os.path.join(root, name)
        if not os.path.exists(os.path.join(session_dir, "session.json")):
            continue
        try:
            _path, meta, server = session_paths(session_dir, root)
        except SessionError:
            continue
        status = u"not-ready"
        if server and server.get("port"):
            try:
                rpc(server["port"], meta["token"], "ping", timeout=1)
                status = u"alive"
            except Exception:
                status = u"dead"
        rows.append((name, meta.get("nuke_exe", u""), server or {}, status))
    if not rows:
        _emit(u"没有会话：%s" % root)
        _emit(u"下一步：用 start 创建一个会话。")
        return 0
    for name, nuke_exe, server, status in rows:
        _emit(u"%-42s %-8s port=%-6s pid=%-8s %s" % (
            name, os.path.basename(nuke_exe), server.get("port", u"-"),
            server.get("pid", u"-"), status))
    return 0


def cmd_info(args):
    session_dir, meta, server = session_paths(args.session, args.root)
    _emit(u"session: %s" % session_dir)
    for key in ("id", "nuke_path", "nuke_exe", "startup_script", "created"):
        _emit(u"  %-14s %s" % (key, meta.get(key)))
    if server:
        _emit(u"  port           %s" % server.get("port"))
        _emit(u"  pid            %s" % server.get("pid"))
        _emit(u"  nuke/python/qt %s / %s / %s" % (server.get("nuke"), server.get("python"), server.get("qt")))
        try:
            pong = rpc(server["port"], meta["token"], "ping", timeout=3)
            _emit(u"  ping           ok %r" % (pong,))
        except Exception as exc:
            _emit(u"  ping           FAILED %r" % (exc,))
    else:
        _emit(u"  server.json    缺失（Nuke 还在启动或已退出）")
    return 0


def _print_payload(result):
    if not isinstance(result, dict) or "ok" not in result:
        _emit(json.dumps(result, ensure_ascii=False, indent=2))
        return True
    if result.get("value") is not None:
        _emit(result["value"])
    if result.get("stdout"):
        _emit(result["stdout"], sys.stdout)
    if result.get("stderr"):
        _emit(result["stderr"], sys.stderr)
    if result.get("traceback"):
        _emit(result["traceback"], sys.stderr)
    return bool(result.get("ok"))


def cmd_call(args):
    session_dir, meta, server = session_paths(args.session, args.root)
    server = require_server(server, session_dir)
    if args.eval is not None:
        method, params = "eval", {"code": args.eval}
    elif args.exec_code is not None:
        method, params = "exec", {"code": args.exec_code}
    elif args.run is not None:
        method, params = "run", {"path": os.path.abspath(args.run)}
    elif args.reload is not None:
        method, params = "reload", {"module": args.reload}
    elif args.shot is not None:
        method, params = "screenshot", {"path": os.path.abspath(args.shot)}
    elif args.method:
        method = args.method
        params = json.loads(args.params) if args.params else {}
    else:
        raise SessionError(u"需要 --eval / --exec / --run / --reload / --shot / --method 之一")
    try:
        result = rpc(server["port"], meta["token"], method, params, timeout=args.timeout)
    except Exception as exc:
        _emit(u"错误：%r" % (exc,), sys.stderr)
        if isinstance(exc, RpcError) and exc.data:
            _emit(exc.data, sys.stderr)
        return 1
    return 0 if _print_payload(result) else 1


def _call(session_dir, meta, server, method, params, timeout=RPC_TIMEOUT):
    try:
        result = rpc(server["port"], meta["token"], method, params, timeout=timeout)
    except Exception as exc:
        _emit(u"错误：%r" % (exc,), sys.stderr)
        if isinstance(exc, RpcError) and exc.data:
            _emit(exc.data, sys.stderr)
        return False
    return _print_payload(result)


def cmd_repl(args):
    session_dir, meta, server = session_paths(args.session, args.root)
    server = require_server(server, session_dir)
    pong = rpc(server["port"], meta["token"], "ping", timeout=5)
    _emit(u"已连接 %s  nuke=%s python=%s qt=%s" % (
        session_dir, pong.get("nuke"), pong.get("python"), pong.get("qt")))
    _emit(u"直接输入 Python；:reload MODULE / :run PATH / :shot PATH / :exec CODE / :paste … :end / :stop / :quit")
    pasting = []
    while True:
        prompt = u"nuke> " if not pasting else u"... "
        try:
            line = _input(prompt)
        except EOFError:
            break
        except KeyboardInterrupt:
            _emit(u"")
            break
        stripped = line.strip()
        if pasting:
            if stripped == ":end":
                code = u"\n".join(pasting)
                pasting = []
                _call(session_dir, meta, server, "exec", {"code": code})
            else:
                pasting.append(line)
            continue
        if stripped in (":quit", ":q"):
            break
        if stripped == ":stop":
            _stop_session(meta, server)
            break
        if stripped == ":paste":
            pasting = []
            continue
        if stripped.startswith(":reload "):
            _call(session_dir, meta, server, "reload", {"module": stripped[8:].strip()})
            continue
        if stripped.startswith(":run "):
            _call(session_dir, meta, server, "run", {"path": os.path.abspath(stripped[5:].strip())})
            continue
        if stripped.startswith(":shot "):
            _call(session_dir, meta, server, "screenshot", {"path": os.path.abspath(stripped[6:].strip())})
            continue
        if stripped.startswith(":exec "):
            _call(session_dir, meta, server, "exec", {"code": line[6:]})
            continue
        if stripped == ":info":
            _emit(json.dumps(rpc(server["port"], meta["token"], "ping", timeout=5), ensure_ascii=False, indent=2))
            continue
        if not stripped:
            continue
        _call(session_dir, meta, server, "exec", {"code": line})
    _emit(u"REPL 已退出；会话仍在运行（:stop 或 nuke_session.py stop 可退出 Nuke）")
    return 0


def _stop_session(meta, server, force=False):
    try:
        rpc(server["port"], meta["token"], "force_quit" if force else "quit", timeout=10)
    except Exception as exc:
        _emit(u"quit 请求失败：%r" % (exc,))
    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            rpc(server["port"], meta["token"], "ping", timeout=1)
        except Exception:
            _emit(u"会话已退出")
            return 0
        time.sleep(0.5)
    _emit(u"Nuke 仍在运行（pid %s），未强制结束" % server.get("pid"))
    return 1


def cmd_stop(args):
    session_dir, meta, server = session_paths(args.session, args.root)
    server = require_server(server, session_dir)
    return _stop_session(meta, server, force=args.force)
# #endregion


def build_parser():
    parser = argparse.ArgumentParser(description=u"Nuke 交互式调试会话")
    parser.add_argument("--root", default=DEFAULT_ROOT, help=u"会话根目录（默认 ./.scratch/nuke-session）")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("versions", help=u"列出已安装的 Nuke 版本")
    p.set_defaults(func=cmd_versions)

    p = sub.add_parser("start", help=u"后台启动一个 Nuke 会话")
    p.add_argument("--nuke-path", help=u"Nuke 安装目录；省略时自动发现（必须唯一）")
    p.add_argument("--name", help=u"会话名（默认自动生成）")
    p.add_argument("--startup-script", help=u"Nuke 启动后运行的 Python 脚本")
    p.add_argument("--isolate-plugins", action="store_true", help=u"隔离用户级插件与配置（干净的 HOME/AppData）")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help=u"等待就绪的秒数")
    p.set_defaults(func=cmd_start)

    p = sub.add_parser("list", help=u"列出会话")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("info", help=u"查看会话详情")
    p.add_argument("session")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("call", help=u"向会话发送一条请求")
    p.add_argument("session")
    p.add_argument("--eval", help=u"求值表达式")
    p.add_argument("--exec", dest="exec_code", help=u"执行代码")
    p.add_argument("--run", help=u"执行 Python 文件")
    p.add_argument("--reload", help=u"重载模块")
    p.add_argument("--shot", help=u"整屏截图保存到路径")
    p.add_argument("--method", help=u"原始 JSON-RPC 方法名")
    p.add_argument("--params", help=u"--method 的 JSON 参数")
    p.add_argument("--timeout", type=float, default=RPC_TIMEOUT)
    p.set_defaults(func=cmd_call)

    p = sub.add_parser("repl", help=u"交互式 REPL")
    p.add_argument("session")
    p.set_defaults(func=cmd_repl)

    p = sub.add_parser("stop", help=u"请求会话的 Nuke 退出")
    p.add_argument("session")
    p.add_argument("--force", action="store_true", help=u"主线程被模态框卡住时强制结束进程")
    p.set_defaults(func=cmd_stop)

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except SessionError as exc:
        _emit(u"错误：%s" % exc, sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
