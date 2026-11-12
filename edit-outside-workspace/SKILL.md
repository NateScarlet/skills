---
name: edit-outside-workspace
description: 修改当前 workspace（工作区）之外的文件时使用：目标是全局配置、用户主目录、其他仓库等 workspace 外路径，或向这些路径写入被沙箱拒绝。自由文件经 .scratch 副本修改后用 deploy-file.ps1 备份到同级 .trash 并覆盖；git 仓库经 .scratch worktree 修改、由 agent 自己 commit 到 worktree 的分支后，用 deploy-git.ps1 只做合并部署。部署命令先交用户执行，用户要求代为部署时才申请沙箱外执行。
---

# 修改工作区外的文件

写 workspace 外的路径会被沙箱拒绝。本技能把修改做在 workspace 内的副本上，再用部署脚本应用到原路径。两个脚本：[deploy-file.ps1](scripts/deploy-file.ps1)（自由文件）、[deploy-git.ps1](scripts/deploy-git.ps1)（git 仓库，只合并）。git 仓库的提交由 agent 自己用 git 完成，不经过部署脚本。命令示例用 pwsh。

## Step 1: 判定目标与模式

1. 把目标解析成绝对路径，确认它在当前 workspace 之外；在 workspace 内就直接改，不用本技能。
2. 用目标所在目录（目标不存在时取最近的已存在祖先）判断是否受 git 管理：
   ```pwsh
   git -C "<dir>" rev-parse --show-toplevel
   ```
   输出仓库根 → 「git 仓库」，同时记下 `git -C "<仓库根>" branch --show-current` 与 `git status --short`；报 not a git repository → 「自由文件」。
3. 记下目标文件是否存在：不存在时后续按新建处理。
4. git 仓库当前分支为空（detached HEAD）时合并没有目标分支，先向用户报告现状并等待指示。

判定结果决定走分支 A 或分支 B，两条互斥，只走一条。

完成标准：目标已归入「自由文件」或「git 仓库」；git 仓库已记录仓库根、当前分支、工作树脏状态，并确认存在可合并的当前分支。

## 分支 A: 自由文件

1. **复制到 .scratch**：
   ```pwsh
   $work = ".scratch/<YYYY-MM-DD>-<slug>/<原文件名>"
   New-Item -ItemType Directory -Force -Path (Split-Path $work) | Out-Null
   Copy-Item -LiteralPath "<原路径>" -Destination $work
   ```
   目标不存在时跳过复制，直接新建副本。备份由部署脚本负责，这里不做。
2. **只改副本**，原文件保持不动。
3. **预览改动**：`git diff --no-index -- "<原路径>" "<副本>"`。退出码 1 表示有差异；目标不存在时跳过。摘要写进报告。
4. **给出部署命令**（不执行）：
   ```pwsh
   pwsh "<技能目录>/scripts/deploy-file.ps1" -Source "<副本>" -Target "<原路径>"
   ```
   deploy-file.ps1 从 Source 所在的 .scratch 推导 workspace 根，把原文件备份到同级 .trash、覆盖、校验哈希；Source 不在 .scratch 下时直接报错。
5. 用户执行后复核原路径与副本的哈希。用户要求代为部署时，按「部署时的沙箱外执行」提权跑同一条命令，执行后同样复核。

完成标准：原路径与副本哈希相等；报告含原路径、备份路径与部署方式（用户执行 / agent 代执行）。

## 分支 B: git 仓库

1. **建 worktree 与新分支**：这一步写仓库的 gitdir（通常在 workspace 外），被拒时用一次性越界执行完成。
   ```pwsh
   git -C "<仓库根>" worktree add -b "agent/<yyyyMMdd-HHmmss>-<slug>" "<workspace>/.scratch/<YYYY-MM-DD>-<slug>/wt" HEAD
   ```
   分支名带时间戳避免与已有分支冲突；仓库还没有任何提交时这条命令会失败，先报告并停下。创建后用 `git -C "<仓库根>" worktree list` 确认登记成功。
2. **在 worktree 内修改与自测**；原工作树属于用户，改动只出现在 worktree 里。自测产物不要留在 worktree：提交时 `add -A` 会一并带入，部署也会因未提交改动中止；需要时放到 .scratch 的其他目录。
3. **预览将要提交的改动**：`git -C "<worktree>" status --short` 与 `git -C "<worktree>" diff`；摘要写进报告。
4. **提交**（agent 自己执行，不经过脚本）：
   ```pwsh
   git -C "<worktree>" add -A
   git -C "<worktree>" commit --no-gpg-sign -m "<提交消息>"
   ```
   提交写仓库 gitdir，被拒时用一次性越界执行完成。提交消息用英文。
5. **给出部署命令**（不执行）：
   ```pwsh
   pwsh "<技能目录>/scripts/deploy-git.ps1" -Source "<worktree>" -Target "<仓库根>"
   ```
   deploy-git.ps1 只做部署：校验 Source 没有未提交改动、Source 的 HEAD 领先目标当前分支后，以 `--no-ff` 合并 Source 的 HEAD 提交；不创建提交，也不要求 Source 检出分支。Source 与 Target 必须属于同一个仓库；Target 处于 detached HEAD 时中止，因为合并没有落到任何分支上。
6. 用户执行后复核 `git -C "<仓库根>" log -1 --oneline`。用户要求代为部署时，按「部署时的沙箱外执行」提权跑同一条命令，执行后同样复核。

完成标准：合并提交出现在仓库当前分支；报告含分支名、来源提交、合并提交、部署方式；worktree 与分支保留在 .scratch 供核对。

## 部署时的沙箱外执行

两条分支的部署统一按这个顺序：

1. **先给命令。** 把完整部署命令（真实路径与参数）交给用户，在宿主终端执行；agent 不执行。
2. **代为部署。** 用户明确要求 agent 执行时，才对同一条命令申请一次性沙箱外执行（DSH：danger-full-access；justification 写明目标路径与动作）。
3. **没有 agent 越界执行能力的 harness** 只能由用户执行；agent 说明预期输出。准备阶段的建 worktree 或提交被拒且无法提权时，同样把命令交给用户。

准备阶段不属于部署：建 worktree 与提交要写仓库的 gitdir，被拒时用一次性越界执行完成；复制到 .scratch、编辑、diff、哈希校验都在 workspace 内，不需要越界。

## 红线

- **改动只在副本或 worktree 上做。** Why：没有副本时改坏无法回滚，也拿不出 diff 供人事后核对。✅ 在 .scratch 副本或 worktree 上改完再部署。❌ 让编辑工具直接指向原路径。
- **部署只走脚本。** Why：脚本统一做来源脏改动、目标分支、领先提交的校验，手写 merge 会漏掉其中一步。✅ 用 deploy-file.ps1 或 deploy-git.ps1 完成部署。❌ 临时拼 Copy-Item 或 git merge 完成部署。
- **提交不是部署，部署脚本不创建提交。** Why：提交与合并是两个可以分开核对的动作，混在一起就没法只做其中一个；部署脚本顺手提交还会让回滚失去独立的落点。✅ agent 在 worktree 里提交，再用 deploy-git.ps1 合并。❌ 在部署脚本里 add/commit 后再 merge。
- **.scratch 与 .trash 只增不删。** Why：副本与备份是回滚和核对的依据，清理由用户手动完成。✅ 报告路径后原样保留。❌ 用 Remove-Item 顺手清理。
