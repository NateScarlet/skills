# 交互式调试会话

[nuke_session.py](../scripts/nuke_session.py) 启动一个常驻 Nuke，通过 JSON-RPC 2.0（仅 localhost）执行代码，适合反复迭代；最终证据仍用 SKILL.md 第 4 节的脚本化取证。

先按 SKILL.md 第 1 节赋值 `$NukePython`：

```powershell
$Tool = 'scripts\nuke_session.py'   # 相对本 skill 目录
$RepoRoot = (Get-Location).Path
$Session = 'debug-15'
& $NukePython $Tool versions
& $NukePython $Tool start --nuke-path 'C:\Program Files\Nuke15.1v5' --name $Session --startup-script (Join-Path $RepoRoot 'setup.py')
& $NukePython $Tool call $Session --eval 'nuke.NUKE_VERSION_STRING'
& $NukePython $Tool call $Session --exec 'x = 1'
& $NukePython $Tool call $Session --run (Join-Path $RepoRoot 'test.py')
& $NukePython $Tool call $Session --reload my_module
& $NukePython $Tool call $Session --shot (Join-Path $RepoRoot 'panel.png')
& $NukePython $Tool repl $Session
& $NukePython $Tool stop $Session
```

- 每个会话在 `./.scratch/nuke-session/<会话名>` 下有独立目录、端口（系统分配）和 token，可同时运行多个 Nuke 互不冲突。
- `start` 返回后 Nuke 常驻；`stop` 请求退出，`stop --force` 在主线程被模态框卡住时强制结束。
- `--isolate-plugins` 把 HOME/AppData 指到会话目录，不加载用户级插件和配置；默认保留用户环境，需要排除用户级插件干扰时再用。
- Nuke 10.5 是 Python 2.7，用户级插件里可能有 py2 不兼容的插件（启动报错或卡住主线程），这种情况可加 `--isolate-plugins`。
- 主线程被卡住时，请求默认 45 秒超时并返回错误，不会拖死整个会话。
