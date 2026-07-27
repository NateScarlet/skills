---
name: debug-obsidian-plugin
description: Use when the user wants to debug an Obsidian plugin — inspect UI, reload on changes, step through plugin logic via CDP. Starts an isolated Obsidian instance so the main session is untouched.
disable-model-invocation: false
---

# debug-obsidian-plugin

Starts an **isolated** Obsidian instance so the main session is untouched.

## Prerequisites

- Plugin project directory with built `main.js` and `manifest.json`
- `agent-browser` installed

## Usage

通过 [start.ps1](scripts/start.ps1)、[reload.ps1](scripts/reload.ps1)、[stop.ps1](scripts/stop.ps1) 管理测试实例：

```
scripts/start.ps1                # 从当前目录读取 manifest
scripts/start.ps1 -Force         # 强制重启
scripts/reload.ps1               # 构建后热重载
scripts/stop.ps1                 # 停止实例
```

启动后 `window.debug` 已被注入，通过 `agent-browser` eval 交互：

```
agent-browser --cdp 9222 eval "debug.listCommands()"
agent-browser --cdp 9222 eval "debug.listCommands('echo')"
agent-browser --cdp 9222 eval "debug.execCommand('test-plugin:hello')"
agent-browser --cdp 9222 snapshot -i
```

主 session 调试见 [main-session.md](main-session.md)。

## 常见问题

- **agent-browser 连接后 snapshot 为空** → 用 `agent-browser tab` 切换目标窗口
- **CDP 端口冲突** → 修改 `-Port` 参数
