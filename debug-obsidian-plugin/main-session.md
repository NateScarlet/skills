# 主 Session 调试

直接使用用户当前的 Obsidian 主 session，**不启动隔离实例**。适用于快速验证插件变更，无需等待隔离实例启动。

## 前置条件

- Obsidian 主 session 正在运行
- 插件已安装到用户 vault 的 `.obsidian/plugins/<id>/`

## 工作流

### 1. 构建

```bash
cd <plugin-project> && npm run build
```

### 2. 重载

```
obsidian plugin:reload id=<id>
```

### 3. 验证

```
obsidian dev:cdp method=Runtime.evaluate params={"expression":"app.plugins.plugins['<id>']"}
obsidian dev:console
obsidian dev:dom selector=.my-plugin-element
```

或通过 agent-browser 接入主 session 的 UI：

```bash
# 先确认主 session 的 CDP 端口（需带 --remote-debugging-port 启动）
agent-browser --cdp <port> snapshot -i
```

## 与隔离实例对比

| 维度 | 主 session | 隔离实例 |
|------|-----------|---------|
| 启动时间 | 无需等待 | 需 10-15s |
| 插件重载 | `obsidian plugin:reload` | `scripts/reload.ps1` |
| CDP 端口 | 需手动指定 | 固定 9222 |
| 用户工作流 | 可能被干扰 | 完全隔离 |
