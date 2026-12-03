---
name: edit-outside-workspace
description: 修改当前 workspace（工作区）之外的文件时使用：目标是全局配置、用户主目录、其他仓库等 workspace 外路径，或向这些路径写入被沙箱拒绝。本地路径先用 clone.ps1 在 .scratch 建立工作副本（自由文件复制、git 仓库复制 .git 并规范化），改完用 deploy.ps1 部署：文件备份到同级 .trash 后覆盖，git 仓库把副本里的提交合并进目标当前分支。SSH 目标（ssh://...）同样用 clone.ps1 只读复制到本地，改完用 deploy.ps1 生成补丁、把远端原文件备份到 .trash 后经 git apply --check 应用到远端。部署命令先交用户执行，用户要求代为部署时才申请沙箱外执行。
---

# 修改工作区外的文件

写 workspace 外的路径会被沙箱拒绝。本技能把改动做在 workspace 内 .scratch 的工作副本上，再用 [deploy.ps1](scripts/deploy.ps1) 应用到原位置。两个脚本按目标自动路由：[clone.ps1](scripts/clone.ps1) 接受本地路径或 `ssh://` 目标并建立工作副本，deploy.ps1 按 Target 走自由文件、git 仓库或 SSH 补丁三条路径；SSH 分支内部复用 [fetch-remote.ps1](scripts/fetch-remote.ps1)、[make-patch.ps1](scripts/make-patch.ps1) 与 [apply-remote.ps1](scripts/apply-remote.ps1)，正常流程不需要直接调用。命令示例用 pwsh。

## Step 1: 判定目标

1. 目标写成 `ssh://[user@]host[:port]/绝对路径` 时归入「SSH 目标」，走分支 C。用 `ssh://` 而不是 `user@host:path`，是为了避免与 Windows 盘符（`C:`）混淆；路径按字面使用，不做百分号解码。clone.ps1 与 deploy.ps1 都识别这个前缀并自动路由，无需手工拆参数。
2. 否则把目标解析成绝对路径，确认它在当前 workspace 之外；在 workspace 内就直接改，不用本技能。
3. 用目标所在目录（目标不存在时取最近的已存在祖先）判断是否受 git 管理：
   ```pwsh
   git -C "<dir>" rev-parse --show-toplevel
   ```
   输出仓库根 → 「git 仓库」，同时记下 `git -C "<仓库根>" branch --show-current` 与 `git status --short`；报 not a git repository → 「自由文件」。
4. 记下目标文件是否存在：不存在时后续按新建处理。
5. git 仓库当前分支为空（detached HEAD）时合并没有目标分支，先向用户报告现状并等待指示。

判定结果决定走分支 A、B 或 C，三者互斥，只走一条。仓库内的单个文件同样走分支 B：deploy.ps1 按目标路由，受 git 管理的目标必须经提交进入历史。✅ 与仓库内其他改动一样 clone → 提交 → 合并。❌ 用 deploy.ps1 的文件覆盖绕过提交。

完成标准：SSH 目标已记录 host、端口与远端绝对路径；本地目标已归入「自由文件」或「git 仓库」，git 仓库已记录仓库根、当前分支、工作树脏状态，并确认存在可合并的当前分支。

## Step 2: 建立工作副本

目标已存在时用 clone.ps1 建立工作副本；本地文件、git 仓库与 SSH 目标共用同一条命令，脚本按 Source 类型自己分流：

```pwsh
pwsh "<技能目录>/scripts/clone.ps1" -Source "<原路径或 ssh://user@host/绝对路径>" -Target "<workspace>/.scratch/<YYYY-MM-DD>-<slug>/<副本名>" [-Interactive]
```

- **自由文件**：Target 是副本的文件路径，脚本复制原文件并校验哈希。
- **git 仓库**：Target 是副本目录，脚本把来源所在仓库（含 `.git` 与工作树）复制到该路径，再在副本里重置到 HEAD 并清理，使其只含已提交内容；打印 `Repo`、`Clone`、`Branch`、`Commit` 与 `Work path`，后续改动做在 Work path。来源是仓库内的单个文件时同样复制整个仓库，Work path 指向副本里的对应文件。用文件复制而非 `git clone`，是因为沙箱禁止命名管道，`git clone` 会 spawn `upload-pack` / `sh.exe`。
- **SSH 目标**：Source 写成 `ssh://` 时脚本只读复制远端，再以复制到的磁盘内容提交基线；与本地 git 仓库不同，它不 reset 到 HEAD——远端未提交的改动就是基线内容。打印 `Mode: ssh-file` / `ssh-dir`、`Copy`、`Git root`、`Work path` 与 `Apply root`。远端目录自带 `.git` 时沿用其仓库，被 `.gitignore` 排除的文件不进入基线，补丁也不会覆盖它们。默认 BatchMode 非交互；口令认证加 `-Interactive`。
- **目标不存在**（新建文件）：只有自由文件会这样，不调用 clone.ps1，直接在 Target 新建副本再编辑；deploy.ps1 对不存在的目标不产生备份。
- Target 必须不存在；来源是目录却不受 git 管理时脚本报错，SSH 目标则要求 Target 位于 .scratch 下。
- 克隆带自己的 `.git`，位于 .scratch 内，所以建分支与提交都不需要越界。
- 克隆只含已提交内容：目标仓库工作树里未提交的改动不会进入克隆，Step 1 记下的 `git status --short` 用来提前发现这类情况；要改的文件正被本地改动时，部署合并会报错。
- 副本保留完整历史，不需要 `git fetch --unshallow`；分离 gitdir（`.git` 是指针文件）的仓库无法安全复制，脚本会直接报错。

完成标准：脚本退出码为 0，输出的 `Mode` 与 Step 1 的判定一致；git 仓库已拿到 Work path 与基线 Commit，SSH 目标已拿到 Git root、Work path 与 Apply root。

## 分支 A: 自由文件

1. **只改副本**，原文件保持不动。
2. **预览改动**：`git diff --no-index -- "<原路径>" "<副本>"`。退出码 1 表示有差异；目标不存在时跳过。摘要写进报告。
3. **给出部署命令**（不执行）：
   ```pwsh
   pwsh "<技能目录>/scripts/deploy.ps1" -Source "<副本>" -Target "<原路径>"
   ```
   deploy.ps1 判定 Target 不受 git 管理后走文件模式：从 Source 所在的 .scratch 推导 workspace 根，把原文件备份到同级 .trash、覆盖、校验哈希；Source 不在 .scratch 下时直接报错。
4. 用户执行后复核原路径与副本的哈希。用户要求代为部署时，按「部署时的沙箱外执行」提权跑同一条命令，执行后同样复核。

完成标准：原路径与副本哈希相等；报告含原路径、备份路径与部署方式（用户执行 / agent 代执行）。

## 分支 B: git 仓库

1. **在克隆里建工作分支**：
   ```pwsh
   git -C "<克隆>" switch -c "agent/<yyyyMMdd-HHmmss>-<slug>"
   ```
   分支名带时间戳避免与克隆里已有分支冲突；分支只存在于克隆，部署只合并提交，不会出现在目标仓库。
2. **在 Work path 修改与自测**；克隆是工作副本，改动只落在克隆里，目标仓库的工作树保持不动。自测产物不要留在克隆里，Why：提交时 `add -A` 会一并带入，部署也会因未提交改动中止。✅ 放到 .scratch 的其他目录。❌ 在克隆里生成构建产物或临时文件。
3. **预览将要提交的改动**：`git -C "<克隆>" status --short` 与 `git -C "<克隆>" diff`；摘要写进报告。
4. **提交**（agent 自己执行，不经过脚本）：
   ```pwsh
   git -C "<克隆>" add -A
   git -C "<克隆>" commit --no-gpg-sign -m "<提交消息>"
   ```
   提交写在克隆的 `.git` 里，不需要越界。提交消息用英文。
5. **给出部署命令**（不执行）：
   ```pwsh
   pwsh "<技能目录>/scripts/deploy.ps1" -Source "<克隆>" -Target "<仓库根>"
   ```
   deploy.ps1 判定 Target 受 git 管理后走 git 模式：校验 Source 没有未提交改动、Target 不在 detached HEAD，把 Source 的 HEAD 提交取进目标仓库（`git fetch`），确认它领先目标当前分支且有共同历史后用 `--no-ff` 合并；不创建提交。合并失败时目标仓库可能停在冲突状态，脚本会给出 `merge --continue` / `merge --abort` 两条出路，由用户处理。
6. 用户执行后复核 `git -C "<仓库根>" log -3 --oneline` 与合并提交的两个父提交。用户要求代为部署时，按「部署时的沙箱外执行」提权跑同一条命令，执行后同样复核。

完成标准：合并提交出现在仓库当前分支；报告含分支名、来源提交、合并提交、部署方式；克隆保留在 .scratch 供核对。

## 分支 C: SSH 目标

1. **复制到本地并建立基线**（只读远端）：
   ```pwsh
   pwsh "<技能目录>/scripts/clone.ps1" -Source "ssh://<user@host>[:<端口>]/abs/path" -Target "<workspace>/.scratch/<YYYY-MM-DD>-<slug>/remote" [-Interactive]
   ```
   输出 `Mode: ssh-file` / `ssh-dir`、`Copy`、`Git root`、`Work path` 与 `Apply root`。远端是符号链接、不存在，或 Target 已存在时直接报错，不留下半成品。
2. **只改 Work path，不提交**。补丁来自工作树相对基线 HEAD 的差异，提交后部署会报「没有改动可生成补丁」。自测产物放到 .scratch 的其他目录：补丁会把副本里的未跟踪文件也当作新增文件。
3. **预览改动**：`git -C "<Git root>" status --short` 与 `git -C "<Git root>" diff`；摘要写进报告。
4. **给出部署命令**（不执行）：
   ```pwsh
   pwsh "<技能目录>/scripts/deploy.ps1" -Source "<Git root>" -Target "ssh://<user@host>[:<端口>]/abs/path" [-Interactive] [-WhatIf]
   ```
   deploy.ps1 识别 `ssh://` 目标后走远端分支：先在副本目录生成补丁（复用 make-patch.ps1），再按补丁文件清单把远端仍存在的文件备份到 workspace 的 `.trash/ssh-<时间戳>/`，然后把补丁上传到远端 `/tmp`，`git apply --check` 通过后才执行 `git apply`（复用 apply-remote.ps1）。备份在 apply 之前完成，备份、上传或 `--check` 失败时远端都不改动；`--check` 失败通常说明远端已变化，重新 clone 后重做。`-WhatIf` 只打印补丁与备份计划，不生成补丁、不改远端。
5. 用户执行后（或代为执行后）以输出复核：`Backup`、`Mode: ssh-apply`、`Remote root`、`Remote patch`。补丁与备份分别保留在 .scratch 与 .trash 供核对。

完成标准：行为与分支 B 同构——clone → 改 → deploy；补丁已在远端 `--check` 通过后应用，原文件已备份；报告含 Host、Remote root、补丁路径、远端临时补丁路径与备份目录。

## 部署时的沙箱外执行

三条分支的部署统一按这个顺序：

1. **先给命令。** 把完整部署命令（真实路径与参数）交给用户，在宿主终端执行；agent 不执行。
2. **代为部署。** 用户明确要求 agent 执行时，才对同一条命令申请一次性沙箱外执行（DSH：danger-full-access；justification 写明目标路径与动作）。
3. **没有 agent 越界执行能力的 harness** 只能由用户执行；agent 说明预期输出。

准备阶段不属于部署：克隆、建分支、编辑、提交、diff、哈希校验、SSH 复制都在 workspace 内或只读远端，不需要越界；只有 deploy.ps1 会写 workspace 外路径，SSH 分支还会修改远端。SSH 分支需要网络与 ssh 客户端，沙箱拒绝网络时由用户在宿主终端执行同一条命令。

## 红线

- **改动只在 .scratch 的工作副本上做。** Why：没有副本时改坏无法回滚，也拿不出 diff 供人事后核对。✅ 在副本或克隆里改完再部署。❌ 让编辑工具直接指向原路径。
- **部署只走 deploy.ps1。** Why：脚本统一做来源清洁、目标分支、远端漂移、备份与 `--check` 的校验，手写 Copy-Item、git merge 或 scp 会漏掉其中一步。✅ 用 deploy.ps1 完成文件覆盖、提交合并或远端补丁应用。❌ 临时拼 Copy-Item / git merge / scp 完成部署。
- **提交不是部署，部署脚本不创建提交。** Why：提交与合并是两个可以分开核对的动作，混在一起就没法只做其中一个；部署脚本顺手提交还会让回滚失去独立的落点。✅ agent 在克隆里提交，再用 deploy.ps1 合并。❌ 在部署脚本里 add/commit 后再 merge。
- **SSH 分支的改动不提交。** Why：补丁必须来自「基线 HEAD .. 工作树」的差异，提交会把改动挪进历史，deploy.ps1 只能看到空差异。✅ 只改 Work path，用 deploy.ps1 导出补丁。❌ 在副本里 commit 后再部署。
- **远端改动只走 deploy.ps1（内部经 apply-remote.ps1）。** Why：脚本先备份、再 `--check`、最后 `git apply`，在不匹配时于修改前拦下；直接覆盖会绕过校验，也拿不到补丁与备份留痕。✅ 用 deploy.ps1 应用远端补丁。❌ 直接 scp 本地文件覆盖远端。
- **.scratch 与 .trash 只增不删。** Why：副本与备份是回滚和核对的依据，清理由用户手动完成。✅ 报告路径后原样保留。❌ 用 Remove-Item 顺手清理。
