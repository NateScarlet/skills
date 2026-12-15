---
name: errors-to-issues
description: 检查应用的近期报错，把根因明确的问题和缺少可观测性的问题整理成带 agent brief 的 ready-for-agent issue。
disable-model-invocation: true
---

# errors-to-issues

把应用的近期报错变成两类 issue：**根因已定位的缺陷**，和**让报错无法定位的可观测性缺口**。

**核心原则：** 每条 issue 都带着证据和定位结果。

## Step 1: 确定报错来源与 issue tracker

先读项目自己的约定：`AGENTS.md`、`AGENTS.local.md`、`docs/` 下的说明（issue tracker 的约定通常在同级文档里，例如 `docs/agents/issue-tracker.md`），找到：

- 「近期报错」从哪里来（日志路径、拉取命令、错误监控服务、导出文件）和约定的时间窗口；
- issue 发到哪里、用什么操作创建和查询（GitHub 只是其中一种，也可能是 Linear、Jira 等）。

- 项目已定义：直接采用。
- 项目未定义：询问用户，然后把答案写进 `AGENTS.local.md`（报错来源、访问方式、时间窗口、tracker 与创建方式），下次运行直接读取。

**完成标准：** 报错来源、时间窗口、issue tracker 和创建方式都已明确；原本未定义时已记录到 `AGENTS.local.md`。

## Step 2: 拉取近期报错

按来源约定拉取。时间窗口用项目定义的，没有就用最近 7 天。保留原始字段：时间、错误类型、message、stack、请求/用户/trace 等上下文。

- 结果为空：明确说明「时间窗口内没有报错」，建议确认来源配置或扩大窗口，然后结束。
- 报错量很大：先聚类再截断，保证每个签名至少保留一条完整样本。

**完成标准：** 手上有一份带上下文的原始错误清单，或已确认来源为空并结束。

## Step 3: 聚类与查重

1. 按签名聚类：错误类型 + 最上层业务栈帧 + message 模式。每簇记录次数、首末出现时间和样本。
2. 对每簇用项目 tracker 的查询操作查重，open 和最近 closed 的 issue 都要看，按签名关键词搜索（GitHub 是 `gh issue list --state all --search "<签名关键词>"`）。

已有 open issue 的簇直接跳过；已有 closed issue 的簇仍然发新 issue，正文引用旧 issue，标明是复发。

**完成标准：** 每个簇要么因已有 open issue 被跳过，要么标记为待发。

## Step 4: 逐簇定位

对每个待发簇：

1. 在代码库中搜索错误 message 和栈帧对应的符号，读实际代码路径。
2. 归入三类之一：
   - **根因明确：** 能指出具体代码路径、触发条件和错误逻辑。
   - **可观测性不足：** 报错本身缺少定位所需的信息，例如错误被吞掉、没有 stack、缺少关键上下文、catch 后静默返回、聚合把不同根因混在一起。
   - **根因未明：** 信息不少但暂时无法定位。不发 issue 是因为没有定位的 issue 帮不到处理者，写进最终报告即可。

**完成标准：** 每个簇都归入三类之一，「根因明确」的簇有 `file:line` 级别的定位。

## Step 5: 起草并发布 issue

每簇一条 issue，标题用 `<错误类型>: <一句话现象>`。正文以 AI 声明开头：

> *AI 生成的内容 - 非账号所有者本人。*

每条 issue 都带 **Agent Brief**，并打上映射到 `ready-for-agent` 的 label，目标是一个 AFK agent 不用再问问题就能开工。根因明确的 issue 归为 `bug`，可观测性不足的 issue 归为 `enhancement`。

### 根因明确的 issue

````markdown
## 现象

- 错误样本（截断）、次数、时间范围、涉及入口

## 根因

- 代码路径 `path/to/file:line`
- 触发条件与错误逻辑

## 建议修复

- 最小修复方向

## 证据

- stack trace 关键片段
````

### 可观测性不足的 issue

````markdown
## 现状

- 哪个错误、在什么位置、缺少什么（无 stack / 被吞 / 缺字段 / 聚合混淆）

## 影响

- 因此无法回答的定位问题

## 建议补充

- 具体要加的日志字段、错误包装或上报点，给出 `file:line`

## 证据

- 现有报错样本
````

### Agent Brief

每条 issue 的正文末尾附上 Agent Brief：读 `~/.agents/skills/triage/AGENT-BRIEF.md`，按其中的原则和模板撰写。Brief 写在 issue 正文末尾，这样 issue 创建时就是一个完整的契约，不需要再追加评论。

发布按项目的 tracker 约定执行（GitHub 用 `gh issue create --title ... --body-file ... --label <ready-for-agent 的实际 label>`）：多行正文先写进文件再传，避免转义问题。label 用项目映射到 `ready-for-agent` 的实际字符串；项目没有这个 label 时先创建或询问用户，因为 `gh` 遇到不存在的 label 会直接失败。项目定义了 category label（`bug` / `enhancement`）时，按上面的归类一并打上。

**完成标准：** 每个待发簇都有对应的 issue 编号、Agent Brief 和 `ready-for-agent` label，或因查重被跳过。

## Step 6: 报告

汇总：已发的 issue（编号 + 标题）、因查重跳过的（编号）、根因未明的（簇 + 原因）、使用的来源与时间窗口。

## 常见误区

- **只凭 message 断定根因。** 相同的 message 可能来自不同路径，聚合后的错误尤其如此；要回到栈帧和代码确认。
- **没有定位就发 issue。** 那只把错误清单换了个地方存；先定位，定位不了就归入「可观测性不足」或「根因未明」。
- **把用户数据写进 issue。** token、邮箱、请求参数、本机路径都要脱敏或截断后再发布。
- **按次数取舍。** 低频错误可能更致命（数据损坏）；聚类后逐簇处理，不要只留 top N。
