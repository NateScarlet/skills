# 主 Session 调试

通过 `obsidian` CLI 直接操作当前主 session，**不启动隔离实例**。适用于在真实环境和数据中检查插件行为。

## 前置条件

- Obsidian 主 session 正在运行
- 插件已安装到用户 vault 的 `.obsidian/plugins/<id>/`

## 常用命令

```bash
obsidian plugin:reload id=<id>            # 重载插件
obsidian dev:cdp method=Runtime.evaluate params={"expression":"1+1"}   # 执行 JS
obsidian dev:console                       # 查看控制台
```

## 何时使用

- 需要在完整 vault 数据和其他插件的交互环境中观察插件行为
- 只需查看而非频繁修改代码
- 隔离实例无法复现的问题

## 何时不用

- 频繁构建和重载的迭代开发（用隔离实例，只加载单个插件更快）
- 需要反复重启调试（隔离实例不会干扰主 session）
- 需要固定 CDP 端口的工具链集成（隔离实例端口固定 9222）
