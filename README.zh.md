# Skills

[English](README.md) | 简体中文

一组 agent skills：可复用的指令集，教会编码 agent 处理特定任务。每个 skill 都是独立目录，包含一个 `SKILL.md`。

## 安装

使用 Skills CLI 从 GitHub 安装：

```bash
pnpx skills add NateScarlet/skills
```

## Skills

| Skill | 说明 |
| --- | --- |
| `address-pr-reviews` | 处理尚未解决的 PR 审查意见：列出未解决的讨论串、修改代码、回复并重新请求审查，在审查者确认前不把讨论串标记为已解决。 |
| `ask-better-question` | 手动触发：当模型提出无效提问时，把它改写为「选择题 + 推荐其一」后重新提问。 |
| `autohotkey` | 在 Windows 上编写、审查、调试和运行 AutoHotkey v2 脚本，重点是无值守自动化：通过 stderr、日志和退出码报告失败，而不是弹出模态对话框。 |
| `create-and-triage-issue` | 在自己拥有的仓库中创建 issue 并在同一轮完成分诊：所有未决问题直接交给用户，而不是把 issue 停在 `needs-info`。 |
| `debug-live-browser` | 在用户已经打开的浏览器标签页内调试且不刷新页面：用户在 DevTools 粘贴一行连接命令后，agent 通过本地回环中继在该标签页执行 JavaScript。 |
| `debug-obsidian-plugin` | 在隔离的 Obsidian 实例中调试插件（检查 UI、改动后重载、通过 CDP 单步跟踪逻辑），不影响主会话。 |
| `dispatch-issues` | 管理一批 `ready-for-agent` issue：为每个 issue 派发一个实现子代理，并运行 `code-review` 所需的审查子代理，通过自我指派认领 issue。 |
| `edit-outside-workspace` | 安全地修改当前 workspace 之外的文件：先复制到 `.scratch`，再用 deploy 脚本部署，原文件备份到 `.trash`。 |
| `errors-to-issues` | 检查应用近期报错，把根因明确或缺少可观测性的问题整理成带 agent brief 的 `ready-for-agent` issue。 |
| `git-rebase` | 把当前分支 rebase 到目标分支、解决冲突或完成进行中的 rebase，支持 autosquash 和自定义 todo 列表。 |
| `slim-docs` | 将臃肿的 README/AGENTS/文档精简为面向读者的入口：按渐进披露把边缘情况移到独立文件并留下导航指针，并更新 AGENTS 的文档放置约定以防再次膨胀。 |
| `spec-review` | 审查 spec 中是否有用户未要求的约束或容错、是否把推理写成了用户决定，并把需要用户决定的事项按【新增约束】【移除功能】【添加降级】【添加容错】单独总结。 |
| `sqlite-migration` | 新增、修改或版本化 SQLite 数据库结构，编写迁移脚本。 |

## DSH 技能

面向 DeepSeek Harness（DSH）的技能见 [dsh/README.md](dsh/README.md)。
