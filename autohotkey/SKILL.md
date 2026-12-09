---
name: autohotkey
description: Use when writing, reviewing, debugging, or running AutoHotkey (AHK) v2 scripts on Windows — especially unattended automation that must report failures through stderr, logs, and exit codes without modal dialogs; covers the no-dialog script header, AHK v2 syntax traps, UI automation reliability, and official documentation navigation.
---

# AutoHotkey v2

AHK 的默认失败方式是模态对话框：加载错误、未捕获异常和 `#Warn` 警告都会弹窗等人点击。无人值守时脚本永远不退出；有人值守时弹窗也会遮住现场、阻断后续步骤。本技能的目标是让每次失败都**无弹窗、可观测、带退出码**，然后给出 AHK v2 与 Windows UI 自动化的通用坑和官方文档入口。

## Step 1: 装上无弹窗错误出口

每个入口 `.ahk` 脚本从这段头部开始（已用 `/validate` 与运行期失败实测）：

```ahk
#Requires AutoHotkey v2.0
#ErrorStdOut
#Warn VarUnset, StdOut
#Warn Unreachable, StdOut

OnError(ReportUnhandledError)

ReportError(msg) {
    line := Format("[{1}] {2}: {3}",
        FormatTime(, "yyyy-MM-dd HH:mm:ss"), A_ScriptName, msg)
    try {
        FileAppend line "`n", "**"
        return
    }
    try FileAppend line "`n", A_ScriptDir "\" A_ScriptName ".log"
}

ReportUnhandledError(err, mode) {
    detail := "（异常内容不可读）"
    try detail := err.Message
    line := "?"
    try line := err.Line
    ReportError(Format("未捕获异常（{1}，行 {2}）: {3}", mode, line, detail))
    ExitApp 1
}
```

四个出口各自负责一件事，缺一个就会漏出弹窗：

| 出口 | 不处理时的默认行为 | 处理方式 |
| --- | --- | --- |
| 语法/加载错误 | 弹窗，脚本不启动 | `#ErrorStdOut` 把消息送到 stderr；`/ErrorStdOut` 开关覆盖没有该指令的脚本 |
| `#Warn` 警告 | 弹窗（默认 `MsgBox` 模式） | `#Warn VarUnset, StdOut`、`#Warn Unreachable, StdOut`；没有 stdout 句柄时警告被丢弃，同样不弹窗 |
| 未捕获运行时异常 | 弹窗，线程挂起 | `OnError` 记录后 `ExitApp 1` |
| 原生崩溃（如 DllCall 访问违例） | 进程直接消失，可能弹系统错误报告 | AHK 无法捕获；由启动器记录退出码/stderr 兜底 |

关键细节：

- `"**"` 是 AHK 的 stderr 文件描述符，`FileAppend(..., "**")` 不需要先打开文件。双击启动时 stderr 句柄可能无效，写入会抛「句柄无效」，所以 `ReportError` 把它包在 `try` 里并回退到日志文件。
- `#ErrorStdOut` 只覆盖**加载期**语法错误；运行期异常必须由 `OnError` 接管。反过来，`OnError` 也接不到加载期错误。
- `OnError` 回调返回 `0`、`""` 或不返回时，AHK 继续默认处理（弹窗）。要么 `return 1` 抑制弹窗，要么像上面直接 `ExitApp 1`。自动化脚本选后者，确保进程一定退出；常驻脚本若允许当前线程结束后继续运行，用 `return 1`，但日志必须先写出。
- `#Warn All, StdOut` 会把 `LocalSameAsGlobal` 一起打开：局部变量与全局同名是常见写法，警告会刷满输出。只路由默认开启的 `VarUnset` 和 `Unreachable`。
- `#Warn ... StdOut` 在没有 stdout 句柄（双击启动）时只是丢弃警告，不弹窗。实测同一脚本：重定向运行时 stdout 出现 `Warning: ... neverAssigned`，双击运行时无窗口、退出码 0。所以恒用 `StdOut` 是安全的；代价是双击运行时警告没人看得见，靠 Step 2 的校验或带重定向的启动方式补看。
- `#Warn VarUnset, Off` 只是关掉静态警告：读到未赋值的全局/局部变量会变成运行期错误，要靠 `OnError` 兜住才不弹窗，而且那时脚本已经执行了前半截。保留 `StdOut` 能在脚本启动前就点出行号。
- 回调自己抛异常时仍会弹窗。所以回调里只做不会失败的操作：属性访问放进 `try`，两个输出通道都包 `try`，最后无条件 `ExitApp 1`。`throw "文本"` 这类非 `Error` 值没有 `.Message` / `.Line`，兜底路径必须存在。
- `#SingleInstance` 不加参数时，重复启动会弹「是否替换」对话框。无人值守脚本用 `#SingleInstance Force`（确认不需要并存时）或 `Ignore`。

### 预期内的失败用 Fail 函数

`OnError` 只管没想到的异常。业务上可预期的失败（窗口没出现、状态不对）用显式函数直接报错退出：`try/catch` 包一层再弹框会多一个模态阻塞出口。

```ahk
Fail(msg) {
    ReportError("失败: " msg)
    ExitApp 1
}
```

错误路径只用 stderr/日志加 `ExitApp 1`，不用 `MsgBox`：模态框会阻塞到有人点击，计划任务或 agent 拉起时脚本永不退出。确认框、选择框这类需要真人操作的界面不属于错误路径。

- ✅ `catch TargetError { Fail("窗口已消失") }`
- ❌ `catch { MsgBox err.Message }`

`ReportError` 先写 stderr；双击启动没有标准错误句柄，`FileAppend(..., "**")` 会报「句柄无效」，此时回退到脚本同目录的 `<脚本名>.log`。两处写入都包在 `try` 里，报告函数自身不会再抛出异常制造弹窗。日志目录不可写时消息会丢失，但退出码仍然是 1；启动器应以退出码为准。

完成标准：每个入口脚本都有上述头部或等价实现；`rg -n "MsgBox"` 找到的每一处都只用于真人操作，错误路径只写 stderr/日志并退出。

## Step 2: 先校验，再运行

`/validate` 只加载和解析脚本，不执行任何语句，适合在改动后先过一遍：

```pwsh
$exe = 'C:\Program Files\AutoHotkey\v2\AutoHotkey64.exe'
$script = (Resolve-Path '.\script.ahk').Path
$so = Join-Path $PWD 'validate.out'
$se = Join-Path $PWD 'validate.err'
$p = Start-Process $exe -ArgumentList "/ErrorStdOut /validate `"$script`"" `
    -Wait -PassThru -NoNewWindow -RedirectStandardOutput $so -RedirectStandardError $se
$p.ExitCode
Get-Content $se -Raw
```

- 退出码 0、stderr 为空才算通过；非 0 时 stderr 里有 `文件 (行号) : ==> 错误`。`#Warn` 警告走 stdout，出现 `Warning:` 就按缺陷处理。
- 只校验入口脚本。`#Include` 的模块依赖调用方的函数与全局变量，单独 `/validate` 会把它们报成「从未赋值」，产生假错误。
- `#ErrorStdOut` 负责指令级重定向；命令行再带 `/ErrorStdOut`，两者都写不算重复。

完成标准：入口脚本 `/validate` 退出码为 0，stderr 为空，stdout 没有 `Warning:`。

## Step 3: 运行并收走证据

AHK 是 GUI 子系统程序，直接 `& $exe script.ahk` 时 PowerShell 可能先返回，拿不到退出码。用 `Start-Process -Wait -PassThru` 并重定向 stdout/stderr，和 Step 2 相同，只是去掉 `/validate`。

- 自动化一律用带重定向的启动方式（`Start-Process ... -RedirectStandardOutput/-RedirectStandardError`）。双击启动没有 stderr 句柄，诊断信息只剩脚本同目录的 `<脚本名>.log`，`#Warn` 警告则直接丢失。
- 每次等待都要有上限：`WinWait(winTitle, , 5)`、循环里用 `A_TickCount` 算 deadline。没有上限的等待在失败时表现为「命令一直不返回」，和「正在慢慢跑」无法区分。
- 外层命令也要设超时。超时按失败处理并写出阶段；「无输出」是缺失证据，不是通过。
- 运行时只读屏幕/控件的轮询要记录当前阶段与已用时间，失败时把这些样本一起写出，才能区分「目标没变」和「目标还在绘制」。
- 进程挂住时先保留现场（日志、截图、前台窗口）再决定处理方式。外部进程是用户正在用的程序，结束前要得到用户确认；自己启动的测试进程可以直接关。

完成标准：进程自行退出；退出码与 stderr/日志能解释结果；超时路径也有明确失败信息。

## AHK v2 语法坑翻页

| 现象 | 原因 | 正确做法 |
| --- | --- | --- |
| 变量莫名其妙被覆盖 | 变量名不区分大小写，`fileName` 与 `filename` 是同一个变量 | 同一作用域只用一个拼写；生成代码时检查大小写冲突 |
| `log := ""` 报错 | `Log` 是内置函数，不能作为输出变量 | 用 `buf`、`text` 等非内置名；拿不准时查 `lib/index.htm` |
| `WinGetTitle(&t, ...)` 报错 | v2 里 `WinGetTitle` / `WinGetClass` 返回字符串；`WinGetPos` 仍是输出参数 | 按函数页顶部的 Syntax 写；返回值直接赋给变量 |
| 单行 `if` 后面的语句总执行 | 单行 `if` 只作用于紧随的一条语句 | 多条语句加花括号 |
| 句柄为 0 时判空失效 | `ControlGetFocus` 没拿到焦点时返回整数 `0`，`if (focus = "")` 为假 | 用 `if !focus`，同时覆盖 `0` 与 `""` |
| 点击整体偏移一个窗口原点 | `CoordMode` 默认是活动窗口客户区，且每个新线程重置默认值 | 库函数里显式 `CoordMode("Mouse", "Screen")` |
| 脚本执行完就退出 | v2 只有在存在热键、定时器、GUI 等持久对象时才常驻 | 需要常驻时调用 `Persistent()` 或设置 `SetTimer` |
| `Send` 在目标里没反应 | 默认 `SendMode "Input"`；某些程序丢弃合成输入 | 先确认目标接受输入；对真实 Edit 控件用 `ControlSetText` 并回读 |
| 字符串比较结果与预期相反 | `=` 不区分大小写，`==` 区分大小写 | 明确要哪种语义；路径、名称比较通常要不区分大小写 |

`#Requires AutoHotkey v2.0` 放在第一行：没有它，系统可能用 v1 解释器加载脚本，报错位置和语法提示都会对不上。

## UI 自动化可靠性

### 坐标、DPI 与点击

- 用逻辑坐标乘缩放倍数，缩放倍数从「客户区实际宽度 ÷ 设计宽度」算；换 DPI 或显示器后重新算。物理像素只在实测校准时参考。
- 点击前确认目标在前台（`WinActive`）。`Click` 发送的是屏幕坐标，前台不对就会落到别的窗口上。
- 点击后验证预期区域或状态确实变化；没变化就失败退出，再决定下一步。相邻控件可能一个是「删除」。
- `WinActivate` 可能被前台锁拒绝：依次尝试 `WinActivate` → `Send("{Alt}")` 后 `WinActivate` → `AttachThreadInput` 同时附加当前前台线程与目标线程后再 `SetForegroundWindow`。先查 `IsHungAppWindow`：目标不响应时置前一定失败，等它恢复后再判断，这类失败记为「目标不响应」而不是「抢不到前台」。
- 低完整性进程的合成输入会被 UIPI 拦下，表现成发送成功、目标毫无反应；Session 0 没有交互桌面。GUI 自动化在已登录用户的交互会话、且完整性不低于目标时运行。

### 屏幕采样与判据

- `PixelGetColor`、`ImageSearch`、截图读的都是屏幕像素；目标被遮挡时读到的是遮挡物。采样前确认前台；`PrintWindow` 让窗口自行渲染的结果只用于「现在是什么页面」，像素判据只来自屏幕采样。
- 状态判据用「与背景的亮度差」：同一控件在亮色与暗色主题下可能一深一浅，绝对颜色或绝对亮度会把其中一套主题判错。
- 状态判据用逻辑坐标加相对判据，或控件级 API。跨机器、跨 DPI、跨主题的模板匹配不可用：模板是某台机器某一缩放下的抗锯齿快照，换环境就失效。
- 等待时只做廉价只读采样，并把每次样本和已用时间写进日志。目标线程卡住时，同步的 `ControlGetText` 会一直等到超时，拖垮轮询节奏。

### 窗口与控件生命周期

- 用句柄前先 `WinExist`。检查和取矩形之间仍有 TOCTOU，取客户区/窗口矩形放进 `try`，只捕获 `TargetError` 并归为「窗口已消失」，几何代码自身的错误照常上抛。
- `ControlGetFocus` 返回获焦控件的 HWND，没有焦点时返回 `0`；定位窗口/控件失败抛 `TargetError`，读取焦点失败抛 `OSError`。三者含义不同，分别处理；ClassNN 用 `ControlGetClassNN(HWND)` 换算。
- 模态对话框会阻塞父窗口。交互前先收掉遗留对话框；对话框可能在等待期间自己消失，此时按失败退出并记录现场，由调用方决定是否重来。
- 文本输入优先 `ControlSetText` 加 `ControlGetText` 回读。`Send` 被目标吞掉时没有反馈，回读是唯一的成功判据；只对真实 Edit 控件这么做。

### 图形 API

- 同一进程里先 `ImageSearch` 再启动 GDI+，实测会以访问冲突（`0xC0000005`）退出。匹配与 GDI+ 存图拆成两个进程。
- `LoadPicture` 返回位图句柄，不是对象；尺寸用 `GetObject` 读 `BITMAP`，用完 `DeleteObject`。
- `GdiplusStartup` 的第二个参数要指向 `GdiplusStartupInput` 且 `GdiplusVersion=1`；传 NULL 时初始化不成功。

### 重置目标程序

用目标程序自己的界面或协议重置状态。`taskkill` 结束受保护进程可能被安全软件判为攻击并招致反制，`WM_CLOSE` 对受保护窗口也常常无效。需要「无窗口起点」时请用户手动关闭。

- ✅ 关闭遗留对话框、回到应用首页、请用户点 X。
- ❌ `taskkill /F /IM target.exe` 后重新启动，或在调试脚本里顺手结束进程。

## 官方文档导航

在线文档根为 `https://www.autohotkey.com/docs/v2/`。函数页顶部的 Syntax 就是准确签名，Remarks 写默认值与边界，Related 指向配套函数。Win32 常量与消息查 Microsoft Learn，不凭记忆编。

| 要查什么 | 官方页面 |
| --- | --- |
| 安装、运行方式、命令行开关（`/validate`、`/ErrorStdOut`） | [Program](https://www.autohotkey.com/docs/v2/Program.htm) / [Scripts § Command Line](https://www.autohotkey.com/docs/v2/Scripts.htm#cmd) |
| 脚本结构、自动执行线程、调试手段 | [Scripts](https://www.autohotkey.com/docs/v2/Scripts.htm) |
| 语法、表达式、控制流 | [Language](https://www.autohotkey.com/docs/v2/Language.htm) / [Variables and Expressions](https://www.autohotkey.com/docs/v2/Variables.htm) |
| 函数、可变参数、引用参数 | [Functions](https://www.autohotkey.com/docs/v2/Functions.htm) |
| 对象、数组、Map、原型 | [Objects](https://www.autohotkey.com/docs/v2/Objects.htm) |
| 错误处理 | [OnError](https://www.autohotkey.com/docs/v2/lib/OnError.htm) / [Try](https://www.autohotkey.com/docs/v2/lib/Try.htm) / [Throw](https://www.autohotkey.com/docs/v2/lib/Throw.htm) / [Error](https://www.autohotkey.com/docs/v2/lib/Error.htm) |
| 关掉加载错误与警告弹窗 | [#ErrorStdOut](https://www.autohotkey.com/docs/v2/lib/_ErrorStdOut.htm) / [#Warn](https://www.autohotkey.com/docs/v2/lib/_Warn.htm) |
| 窗口标题语法、`ahk_id` / `ahk_exe` | [WinTitle](https://www.autohotkey.com/docs/v2/misc/WinTitle.htm) |
| 窗口存在、激活、等待 | [WinExist](https://www.autohotkey.com/docs/v2/lib/WinExist.htm) / [WinActivate](https://www.autohotkey.com/docs/v2/lib/WinActivate.htm) / [WinWait](https://www.autohotkey.com/docs/v2/lib/WinWait.htm) |
| 鼠标键盘输入与坐标模式 | [Send](https://www.autohotkey.com/docs/v2/lib/Send.htm) / [SendMode](https://www.autohotkey.com/docs/v2/lib/SendMode.htm) / [Click](https://www.autohotkey.com/docs/v2/lib/Click.htm) / [CoordMode](https://www.autohotkey.com/docs/v2/lib/CoordMode.htm) |
| 控件读写与焦点 | [ControlGetFocus](https://www.autohotkey.com/docs/v2/lib/ControlGetFocus.htm) / [ControlSetText](https://www.autohotkey.com/docs/v2/lib/ControlSetText.htm) / [ControlGetText](https://www.autohotkey.com/docs/v2/lib/ControlGetText.htm) |
| 像素与图像匹配 | [PixelGetColor](https://www.autohotkey.com/docs/v2/lib/PixelGetColor.htm) / [ImageSearch](https://www.autohotkey.com/docs/v2/lib/ImageSearch.htm) |
| GUI | [Gui](https://www.autohotkey.com/docs/v2/lib/Gui.htm) |
| 所有内置函数总表 | [lib/index](https://www.autohotkey.com/docs/v2/lib/index.htm) |
| v1 代码迁移到 v2 | [Changes from v1.1 to v2.0](https://www.autohotkey.com/docs/v2/v1-changes.htm) |
| 版本变更与已知问题 | [ChangeLog](https://www.autohotkey.com/docs/v2/ChangeLog.htm) / [FAQ](https://www.autohotkey.com/docs/v2/FAQ.htm) |
| 编辑器、DBGp 调试器 | [Editors](https://www.autohotkey.com/docs/v2/misc/Editors.htm) |
| 下载与安装包 | [Download](https://www.autohotkey.com/download/) |

查文档的顺序：

1. 函数用法先查 `lib/index.htm` 里对应的函数页，按 Syntax 写：v2 大量函数从输出参数改成了返回值，凭 v1 记忆写会直接报错。
2. 行为、默认值、线程重置规则看同页 Remarks；配套函数看 Related。
3. v1 示例先看 `v1-changes.htm` 迁移再运行：语法与返回值语义都变了。
4. 版本相关问题看 `ChangeLog.htm`；本地安装目录下的 `AutoHotkey.chm` 与在线文档同源。
