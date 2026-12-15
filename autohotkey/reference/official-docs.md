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
