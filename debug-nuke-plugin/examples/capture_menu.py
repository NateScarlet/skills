# -*- coding: UTF-8 -*-
# 取证模板：复制到取证目录的 menu.py，把 my_plugin.create_panel 换成被调试的插件入口。
# NUKE_SHOT_DIR 由启动命令指定，截图与日志写到该目录。
import io
import os
import sys
import traceback

import nuke

# Nuke 10.5 是 PySide/Qt4（没有 QtWidgets）；Nuke 13.2/14/15 是 PySide2/Qt5
try:
    from PySide2 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide import QtCore, QtGui
    QtWidgets = QtGui

# 取证期间禁用自动保存并忽略恢复提示，避免模态框打断（返回 None 即跳过）
nuke.addAutoSaveFilter(lambda filename: None)
nuke.addAutoSaveRestoreFilter(lambda filename: None)

OUT = os.path.join(os.environ["NUKE_SHOT_DIR"], "plugin.png")


def _quit(code):
    # scriptExit() 在脚本被修改时会弹「Save changes…」确认框并卡住，先清标记；
    # 它也不使用参数作为进程退出码（scriptExit(1) 的进程退出码仍是 0），失败分支用 os._exit
    if code == 0:
        nuke.root().setModified(False)
        nuke.scriptExit()
    else:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)


def _finish(message, code):
    if not isinstance(message, type(u"")):  # Python 2 的 str 需要先解码
        message = message.decode("utf-8", "replace")
    with io.open(OUT + ".log", "w", encoding="utf-8") as handle:
        handle.write(message)
    _quit(code)


def _grab_screen():
    app = QtWidgets.QApplication.instance()
    if hasattr(app, "primaryScreen"):  # Qt5
        # 截整屏，菜单、右键菜单和浮动窗口才在画面里
        pixmap = app.primaryScreen().grabWindow(0)
    else:  # Qt4：没有 QScreen，grabWindow 需要窗口句柄
        pixmap = QtGui.QPixmap.grabWindow(QtGui.QApplication.desktop().winId())
    if pixmap.isNull():
        raise RuntimeError("grabWindow returned a null pixmap")
    if not pixmap.save(OUT):
        raise RuntimeError("QPixmap.save failed: " + OUT)


def _save():
    try:
        _grab_screen()
        _finish("ok", 0)
    except Exception:
        _finish(traceback.format_exc(), 1)


def _grab():
    try:
        # 换成被调试的插件入口；非模态构造并 show()：exec_() 会阻塞，截图代码永远到不了
        from my_plugin import create_panel
        dialog = create_panel()
        dialog.show()
        QtCore.QTimer.singleShot(3000, _save)
    except Exception:
        _finish(traceback.format_exc(), 1)


QtCore.QTimer.singleShot(4000, _grab)
