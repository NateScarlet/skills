## 关键细节

- `"**"` 是 AHK 的 stderr 文件描述符，`FileAppend(..., "**")` 不需要先打开文件。双击启动时 stderr 句柄可能无效，写入会抛「句柄无效」，所以 `ReportError` 把它包在 `try` 里并回退到日志文件。
- `#ErrorStdOut` 只覆盖**加载期**语法错误；运行期异常必须由 `OnError` 接管。反过来，`OnError` 也接不到加载期错误。
- `OnError` 回调返回 `0`、`""` 或不返回时，AHK 继续默认处理（弹窗）。要么 `return 1` 抑制弹窗，要么像上面直接 `ExitApp 1`。自动化脚本选后者，确保进程一定退出；常驻脚本若允许当前线程结束后继续运行，用 `return 1`，但日志必须先写出。
- `#Warn All, StdOut` 会把 `LocalSameAsGlobal` 一起打开：局部变量与全局同名是常见写法，警告会刷满输出。只路由默认开启的 `VarUnset` 和 `Unreachable`。
- `#Warn ... StdOut` 在没有 stdout 句柄（双击启动）时只是丢弃警告，不弹窗。实测同一脚本：重定向运行时 stdout 出现 `Warning: ... neverAssigned`，双击运行时无窗口、退出码 0。所以恒用 `StdOut` 是安全的；代价是双击运行时警告没人看得见，靠 Step 2 的校验或带重定向的启动方式补看。
- `#Warn VarUnset, Off` 只是关掉静态警告：读到未赋值的全局/局部变量会变成运行期错误，要靠 `OnError` 兜住才不弹窗，而且那时脚本已经执行了前半截。保留 `StdOut` 能在脚本启动前就点出行号。
- 回调自己抛异常时仍会弹窗。所以回调里只做不会失败的操作：属性访问放进 `try`，两个输出通道都包 `try`，最后无条件 `ExitApp 1`。`throw "文本"` 这类非 `Error` 值没有 `.Message` / `.Line`，兜底路径必须存在。
- `#SingleInstance` 不加参数时，重复启动会弹「是否替换」对话框。无人值守脚本用 `#SingleInstance Force`（确认不需要并存时）或 `Ignore`。

