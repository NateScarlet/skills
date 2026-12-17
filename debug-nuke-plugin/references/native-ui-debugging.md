# 原生层故障

以下问题都出在原生 Qt / 菜单层，单测和 pyright 覆盖不到，必须在真机验证。

## 无 GUI 门控

终端模式 `-t` 下没有 `QApplication`。注册 UI 功能前必须判断 `nuke.GUI`，否则创建 QTimer、图标或菜单会造成堆损坏。

## 菜单生命周期与 0xc0000374

`0xc0000374`（堆损坏）和「菜单消失」的常见根因不是线程问题，而是菜单被清空：

- 把入口下的子项全部删光后，Nuke 会自动摘除整个空子菜单；
- 随后对已经失效的菜单项 `removeItem` 会破坏原生堆。

修法：

- ✅ 固定命令常驻，只清理自己管理的动态子菜单。
- ✅ 只在内容签名变化时重建：每 tick 重建会反复触发菜单摘除/重建，增加堆损坏风险。
- ✅ 退出 cleanup 时跳过菜单项：Nuke 退出时菜单可能已经销毁，此时 `removeItem` 会崩溃。
- ❌ 把入口下的子项删光后又对已失效的菜单项 `removeItem`。

QTimer 在 GUI 线程创建，回调运行在主线程，回调里重建菜单本身是安全的；回调仍应只入队，把阻塞式 I/O 留在主线程之外。

## 右键菜单回调

回调里同步弹模态输入有风险；用 `QTimer.singleShot(0, ...)` 把打开表单延后到回调返回之后。

## 菜单图标

- 图标目录在插件路径里时，传给菜单 API 的是**文件名**而非绝对路径。
- 48×48 能被 Nuke 加载；16×16 的自绘 PNG 会静默显示成默认图标。
- 创建入口时就带 icon；只有状态切换图标（如红点）才调 `setIcon`，且只在路径真的变化时调用（事后 `setIcon` 会与其它菜单不一致）。

## 中文重影

Nuke 内置 Qt 下 `QPushButton` 显示中文会出现重影，换字体、`setFont`、stylesheet 都无效。改用 `QWebEngineView` + 本地 HTML + `QWebChannel` IPC 渲染该面板即可消失；这是本机 IPC，不是服务端。

WebEngine 在 `QT_QPA_PLATFORM=offscreen` 下会因 Windows 输入法（TSF）组件崩溃，只能在真实 GUI 里验证。调试 JS↔Python 双向通信时，可在截图前调用 `dialog._view.page().runJavaScript(...)`。

## pyright 的 TYPE_CHECKING 陷阱

pyright 把 `TYPE_CHECKING` 恒当作 `True`，运行时却是 `False`。只在该块导入、又在运行时使用的值（例如给 `cast()` 当参数的 `Any`）会触发 `NameError`，而 pyright 不报。这类值必须与其它运行时导入同处顶层。
