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

关键细节（stderr 句柄、OnError 返回值、#Warn 行为、回调自身的异常）见 [error-exit.md](reference/error-exit.md)。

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

## 参考

- AHK v2 语法坑：[syntax-pitfalls.md](reference/syntax-pitfalls.md)
- UI 自动化可靠性：[ui-automation.md](reference/ui-automation.md)
- 官方文档导航：[official-docs.md](reference/official-docs.md)
