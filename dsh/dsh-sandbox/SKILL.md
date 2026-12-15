---
name: dsh-sandbox
description: 诊断与绕过 DSH 沙箱限制。命令仅在 DSH 会话内失败（spawn EPERM / Access is denied / PermissionError / unable to open database file）、pnpm install 零输出死锁、常规终端全绿而沙箱内报错、需要判断某命令能否在沙箱内跑或是否申请 danger-full-access 时使用。
---

# DSH 沙箱

## 两类约束

DSH 沙箱只施加两类约束，一切异常症状都是它们在不同工具链上的投影：

1. **文件写入只放行 session workspace 与部分平台临时区** — 位于 workspace 外的缓存、全局 store、gitdir 一律被拒。
2. **禁止子进程 stdio 管道**（Windows 命名管道）— `spawn`/`exec` 默认即 pipe，受击；`inherit` / `ignore` 不受限。

## 诊断流程

1. **确认上下文**：同一命令常规终端绿、沙箱内红 ⇒ 沙箱嫌疑；两边都红 ⇒ 真实 bug，走正常调试路径。
2. **查症状速查表**：打开 [symptoms.md](reference/symptoms.md) 按症状匹配 ⇒ 直接套解法；涉 stdio 管道时再打开 [node-toolchain.md](node-toolchain.md) 沿兜底梯降级。
3. **提权对照**：同一命令在 danger-full-access 下重跑一次。成功 ⇒ 根因是沙箱，受限环境下的报错文本按红线处理；仍失败 ⇒ 真实 bug，回正常调试。
4. **对照实验**：速查表未命中的新症状，每次只改一个变量、两个上下文各跑一遍最小复现。

完成标准：根因归入两类约束之一（或排除为真实 bug），且同一命令在选定上下文跑绿。

## 沙箱环境初始化

文件写入类问题的通用前置：在项目根目录 dot-source 本技能自带的 [set-sandbox-env.ps1](set-sandbox-env.ps1)。执行后 Go 缓存与 `TMPDIR`/`TEMP`/`TMP` 都指向项目 `.scratch\`，Python 的 `mkdtemp` 目录也可正常访问。测试/构建入口脚本头部应统一执行它，而非逐条命令重复设置。

## 提权

`danger-full-access` 只作为刚被沙箱拒绝操作的一次性重试，附一句话 justification 说明哪一步被哪类约束阻塞。探索性命令不提权。同一操作第二次失败于同类 EPERM ⇒ 直接提权重跑：缓存重定向等绕行只适用于文件约束；管道约束在沙箱内的出路只有换进程内工具或提权，寻找第三种绕行只消耗轮次。

## 红线

- **不把受限环境下的报错文本当真。** Why：写入/管道被拒后，上游工具常把拒绝转译成看似合理的语义错误（类型不存在、找不到符号、成批 MissingImports），顺着它"修复"业务是错误方向。✅ 提权对照确认假阳性后，做缓存/临时目录重定向或提权重跑。❌ 依据沙箱受限环境下的报错修改业务代码或配置。
- **不手动清理残留进程。** Why：DSH 宿主本身就是 node 进程，误杀等于中断自己的工具调用；受限模式下进程查询也会被拒，无法验明正身。✅ 交给 `job_kill` 由运行时收尾。
- **同一时刻只跑一个安装任务。** Why：并行安装曾耗尽系统内存，且日志互相污染无法定位。
