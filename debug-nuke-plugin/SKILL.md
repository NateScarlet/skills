---
name: debug-nuke-plugin
description: 在 Nuke 里实测插件改动时使用。触发：插件加载失败或启动报错、菜单/图标/面板不显示或渲染异常、Nuke 崩溃（含 0xc0000374）、需要真机截图取证、pytest 跑不起来。包含 Nuke 安装路径的解析与记录。
---

# Nuke 插件实测

目标：把「改了什么」变成「在真实 Nuke 里看到了什么」。单测和 pyright 覆盖不到原生 Qt、菜单和插件加载，凡涉及 UI 的结论都必须有**真机**证据。

## 完成标准

- UI / 菜单 / 图标 / 面板：有一张真实 Nuke 截图，或一份明确的失败日志；启动日志里没有新的 `0xc0000374`。
- 纯逻辑：`pytest` 全绿；`pnpx pyright` 对新增文件 0 errors。
- 每次启动都自动退出：取证脚本的成功与异常分支都走第 4 节的 `_finish`（成功 `scriptExit()`，异常 `os._exit(code)`），不留下需要用户手动关闭的 Nuke 进程。

## 1. 确定 Nuke 路径

按顺序解析，命中即停：

1. **项目指定**：`AGENTS.local.md` 会自动进入上下文，直接从其中读取 `Nuke 路径:` 事实，不依赖小节标题；同时看 `AGENTS.md`、`README.md` 是否已写明。
2. **已安装版本**：

   ```powershell
   Get-ChildItem 'C:\Program Files\Nuke*' -Directory |
       Where-Object { Get-ChildItem (Join-Path $_.FullName 'Nuke*.exe') } |
       Sort-Object Name -Descending
   ```

   只列出真正含 Nuke 可执行文件的目录（避免选中只有插件残留的目录）。只有一个版本时直接使用；有多个版本时列给用户选，不按版本号猜。
3. **问用户**：以上都没有时停下来问用户要 Nuke 安装目录。

解析成功后写回 `AGENTS.local.md`：已有 `Nuke 路径:` 行就地更新，没有就放进合适的小节（没有合适小节时用 `## 环境`），不新建以 skill 命名的节。

```markdown
## 环境

- Nuke 路径: C:\Program Files\Nuke15.1v5
```

`AGENTS.local.md` 只陈述事实，不反向引用 skill：同一事实可能被多个 skill 使用，由每个 skill 自己按事实键提取，文件里只维护一份。

后续命令统一用 `$NukePath` 引用；每个 shell 调用都是新会话，命令块开头重新赋值：

```powershell
$NukePath = 'C:\Program Files\Nuke15.1v5'
$NukeExe = (Get-ChildItem "${NukePath}\Nuke*.exe" | Select-Object -First 1).FullName
$NukePython = Join-Path $NukePath 'python.exe'
```

## 2. 按要验证的东西选环境

| 要验证 | 做法 |
|---|---|
| 插件加载、启动报错 | 真机启动并捕获日志（第 3 节） |
| 菜单 / 图标 / 面板 / 渲染 | 真机 GUI + 自动截图（第 4 节） |
| 纯逻辑 / 状态模型 | `$NukePython` 跑 pytest（第 6 节） |
| 类型 | `pnpx pyright` |

两种快速模式都不能替代真机：

- `-t` 终端模式没有 `QApplication`，创建 QTimer、图标、菜单会原生崩溃。
- `QT_QPA_PLATFORM=offscreen` 只能验证 QWidget；WebEngine 会因 Windows 输入法（TSF）组件崩溃。

快速模式只用于迭代，最终结论回到真机。

## 交互式调试会话

`scripts/nuke_session.py` 启动一个常驻 Nuke，通过 JSON-RPC 2.0（仅 localhost）执行代码，适合反复迭代；最终证据仍用前面的脚本化取证。

```powershell
$Tool = 'scripts\nuke_session.py'   # 相对本 skill 目录
& $NukePython $Tool versions
& $NukePython $Tool start --nuke-path 'C:\Program Files\Nuke15.1v5' --startup-script 'C:\Workspaces\Nuke\.scratch\setup.py'
& $NukePython $Tool call <会话名> --eval 'nuke.NUKE_VERSION_STRING'
& $NukePython $Tool call <会话名> --exec 'x = 1'
& $NukePython $Tool call <会话名> --run 'C:\Workspaces\Nuke\.scratch\test.py'
& $NukePython $Tool call <会话名> --reload my_module
& $NukePython $Tool call <会话名> --shot 'C:\Workspaces\Nuke\.scratch\shot\panel.png'
& $NukePython $Tool repl <会话名>
& $NukePython $Tool stop <会话名>
```

- 每个会话在 `./.scratch/nuke-session/<会话名>` 下有独立目录、端口（系统分配）和 token，可同时运行多个 Nuke 互不冲突。
- `start` 返回后 Nuke 常驻；`stop` 请求退出，`stop --force` 在主线程被模态框卡住时强制结束。
- `--isolate-plugins` 把 HOME/AppData 指到会话目录，不加载用户级插件和配置；默认保留用户环境，需要排除用户级插件干扰时再用。
- Nuke 10.5 是 Python 2.7，用户级插件里可能有 py2 不兼容的插件（启动报错或卡住主线程），这种情况可加 `--isolate-plugins`。
- 主线程被卡住时，请求默认 45 秒超时并返回错误，不会拖死整个会话。

## 3. 真机启动

`NUKE_PATH` 决定 Nuke 启动时执行哪些插件目录里的 `init.py` / `menu.py`。把插件仓库根和取证目录一起放进去（Windows 用 `;` 分隔）：

```powershell
$RepoRoot = (Get-Location).Path
$ShotDir = Join-Path $RepoRoot '.scratch\shot'
$env:NUKE_PATH = "${RepoRoot};${ShotDir}"
$env:NUKE_SHOT_DIR = $ShotDir
& $NukeExe --nukex -q
```

GUI 进程不会自己结束，启动时交给 harness 的 timeout 兜底；取证脚本（第 4 节）负责在正常和异常分支都退出。

插件加载异常经常被 Nuke 吞掉或弹成对话框。取证目录的 `menu.py` 里用 try/except 包住插件入口，把 traceback 写文件再按第 4 节的 `_finish` 退出，不让异常停在 GUI 里。

## 4. 自动截图取证

在取证目录放一个 `menu.py`，写入被调试的插件入口和截图逻辑：

```python
# -*- coding: UTF-8 -*-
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
        # 换成被调试的插件入口；非模态构造并 show()，不要走 exec_()
        from my_plugin import create_panel
        dialog = create_panel()
        dialog.show()
        QtCore.QTimer.singleShot(3000, _save)
    except Exception:
        _finish(traceback.format_exc(), 1)


QtCore.QTimer.singleShot(4000, _grab)
```

要点：

- `open_panel()` 一类走 `exec_()` 的入口会阻塞，截图代码永远到不了；改为直接构造控件再 `show()`。
- 自动保存的恢复提示会以模态框卡住取证：脚本开头的两个过滤器分别跳过自动保存写入和恢复。`-q` 启动也能抑制该提示，但过滤器不依赖启动参数。
- 控件自身的截图（Qt5 的 `QWidget.grab()`、Qt4 的 `QPixmap.grabWidget()`）拿不到菜单和浮动窗口，验证菜单时截整屏。
- 需要预填选中节点时，先在 `_grab()` 里 `nuke.createNode(...)` 并选中，再传 `source="selected"`。
- 截图前用 `QTimer.singleShot` 留出 UI 稳定时间。

## 5. 判定结果

- 生成了 `plugin.png`：目标 UI 确实显示了，对着截图下结论。
- 没有图片：失败，先读 `plugin.png.log` 里的 traceback，不从退出码猜原因。
- 崩溃：`0xc0000374` 是堆损坏，判断依据是截图是否生成加 Windows 事件查看器（应用程序日志，Nuke.exe），不能只看退出码。
- 旧证据没有价值：每次运行用新的输出文件名或先看时间戳，避免把上一次的截图当成这一次的结果。

## 6. 纯逻辑用 Nuke 自带 Python

Nuke 自带 Python 是能 `import nuke` 的解释器；Python 2.7 的 `.venv` 加载不了 `nuke.pyd`，从 Nuke Python 派生 venv 又会在加载 `_nuke` 时 access violation。pytest 用 `pip --target` 装到工作区再注入 `PYTHONPATH`。下面的命令先按第 1 节赋值 `$NukePath` 与 `$NukePython`：

```powershell
$RepoRoot = (Get-Location).Path
$SiteDir = Join-Path $RepoRoot '.scratch\nuke-py\site'

# 一次性准备
& $NukePython -m pip install --target $SiteDir pytest==8.3.5

# 每次运行
$env:PATH = "${NukePath};" + $env:PATH
$env:PYTHONPATH = "${SiteDir};${RepoRoot}\lib\site-packages;${RepoRoot}\lib;${RepoRoot}"
& $NukePython -m pytest -q
```

`Nuke 10.5` 自带的 Python 2.7 没有 pip，pytest 8 也不支持 2.7，因此这一节不适用于 10.5。

类型检查：`pnpx pyright`，新增文件必须 0 errors，仓库既有基线错误不算。

## 7. 原生层故障

菜单重建 / 空菜单 / `0xc0000374`、图标尺寸与路径、中文重影、pyright 的 `TYPE_CHECKING` 陷阱等原生 Qt 问题，按项目提供的 `nuke-debug` skill 处理；那里的结论已经过真机验证，不重新猜。
