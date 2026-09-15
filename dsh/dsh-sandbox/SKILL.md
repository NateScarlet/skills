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
2. **查陷阱速查表**：按症状匹配 ⇒ 直接套解法；涉 stdio 管道时打开 [node-toolchain.md](node-toolchain.md) 沿兜底梯降级。
3. **提权对照**：同一命令在 danger-full-access 下重跑一次。成功 ⇒ 根因是沙箱，受限环境下的报错文本按红线处理；仍失败 ⇒ 真实 bug，回正常调试。
4. **对照实验**：速查表未命中的新症状，每次只改一个变量、两个上下文各跑一遍最小复现。

完成标准：根因归入两类约束之一（或排除为真实 bug），且同一命令在选定上下文跑绿。

## 沙箱环境初始化

文件写入类问题的通用前置：在项目根目录 dot-source 本技能自带的 [set-sandbox-env.ps1](set-sandbox-env.ps1)，把 Go 工具链与 `TMPDIR`/`TEMP`/`TMP` 重定向到项目 `.scratch\`，并把同目录的 [sitecustomize.py](sitecustomize.py) 挂进 PYTHONPATH 放宽 Python `mkdtemp` 权限。测试/构建入口脚本头部应统一执行它，而非逐条命令重复设置。

## 陷阱速查

| 症状 | 根因 | 解法 |
|---|---|---|
| `spawn EPERM`（errno -4048），来自 esbuild / tsx / vite 配置加载 | 工具经 JS API 以 stdio 管道 spawn 子进程 | node-toolchain.md 兜底梯 |
| workspace 外路径报 `Access is denied`（go-build 缓存、全局 store、外置 gitdir） | 文件沙箱拦截 workspace 外写入 | 对应缓存/状态目录重定向到 `.scratch\`（见「沙箱环境初始化」）；git 写操作提权（只读不受影响） |
| `go build` / `go test` 报缓存写入失败 | GOCACHE 默认在用户 AppData | `set-sandbox-env.ps1` 已把 `GOCACHE`/`GOMODCACHE`/`GOTMP` 重定向到 `.scratch\` 子目录 |
| go 工具链报语义级假错误（如 gqlgen `modelgen: unable to find type`，而符号实际存在） | go-build 缓存读取被拒，go/packages 类型信息加载残缺，拒绝被上游工具转译成业务报错 | 先重定向缓存；确认假阳性后按红线处理 |
| Python `PermissionError: [WinError 5]` 于 mkdtemp 目录内；sqlite 报 `unable to open database file` | `tempfile.mkdtemp` 固定以 0o700 建目录，沙箱内该权限的新建子目录不可访问（0o777 正常） | `set-sandbox-env.ps1` 已把 `TMPDIR` 指向 `.scratch\tmp` 并经 PYTHONPATH 挂载 sitecustomize 放宽 mkdtemp 权限 |
| pip 版 pyright 成批 `reportMissingImports` / `reportUnknown*`，而常规终端全绿 | pyright 靠 spawn python 内省 site-packages，管道被禁后静默降级为无第三方类型；`--pythonpath`、`--pythonversion`、`VIRTUAL_ENV` 均无效 | 唯一免疫是 `venvPath`/`venv` 静态配置（纯文件读取，零 spawn）；无此配置则确认假阳性后提权重跑 |
| pnpm install 卡在 resolve/reconcile：进程活着、零输出、零 TCP、无重试日志 | 文件过滤层的无声死锁（11.1.1 与 11.22.0 均复现；沙箱外十几秒完成） | 立即提权重跑同一命令 |
| pnpm 相关 `[ERR_SQLITE_ERROR] unable to open database file`（`pnpm ls` 等） | store 元数据库在 workspace 外 | 版本核对改看 `node_modules/.pnpm` 目录名；确需 pnpm 则提权 |
| pnpm run 中途报 `[ERR_PNPM_ABORTED_REMOVE_MODULES_DIR_NO_TTY]` | 依赖树与 lockfile 不同步触发自动 install，purge 确认无 TTY | 提权执行一次 `CI=true pnpm install` 完成同步，再回沙箱 |
| pnpm install 回退写 `.pnpm-store/` 进 workspace | store 沙箱内不可用 | `.gitignore` 加入 `.pnpm-store/`，避免误提交 |
| registry 成批 `error (23)` 超时重试 | `HTTPS_PROXY` 指向半死代理，或镜像对新增包同步滞后 | 清 `HTTP_PROXY`/`HTTPS_PROXY` 直连对照；仍慢则按 scope 在 `.npmrc` 指向官方源 |
| `git add` / `commit` / `checkout` 报 `Unable to create '.../index.lock': Permission denied` | gitdir 位于 workspace 外（分离 gitdir / worktree 主仓库） | 提权重跑该 git 写操作；status/log/diff/show 不受影响 |
| oxfmt 对 `.md` / `.svelte` 报 `spawn EPERM`，`--threads=1` 无效 | 工具对这两类文件自身 spawn 子进程，与并行度无关 | 追加 `'!**/*.md' '!**/*.svelte'` 排除降级跑，或提权完整跑 |

## 诊断技术（速查表未命中时）

- **卡死类型判定**：`Get-NetTCPConnection -OwningProcess <pid>` — 有 ESTABLISHED 连接是网络等待，调 timeout/重试有效；零连接且进程存活是无声死锁，直接提权。
- **网络假设**：`node -e "fetch(url)"` 直连同一 URL 对照。pwsh 的 `Invoke-WebRequest` 受系统代理与 TLS 栈影响，其失败不能证明网络不可达；pnpm 读 `HTTPS_PROXY` 而 Node fetch 不读，两者速度差即是代理变量的证据。
- **权限位假设**：同一目录操作分别在 0o700 与 0o777 权限下执行，0o700 复现即坐实。
- **安装逐包定位**：`pnpm --reporter=ndjson` 输出逐包 fetch 事件，diff `started` 与 `completed` 得到精确卡点包列表。

## 提权

`danger-full-access` 只作为刚被沙箱拒绝操作的一次性重试，附一句话 justification 说明哪一步被哪类约束阻塞。探索性命令不提权。同一操作第二次失败于同类 EPERM ⇒ 直接提权重跑：缓存重定向等绕行只适用于文件约束；管道约束在沙箱内的出路只有换进程内工具或提权，寻找第三种绕行只消耗轮次。

## 红线

- **不把受限环境下的报错文本当真。** Why：写入/管道被拒后，上游工具常把拒绝转译成看似合理的语义错误（类型不存在、找不到符号、成批 MissingImports），顺着它"修复"业务是错误方向。✅ 提权对照确认假阳性后，做缓存/临时目录重定向或提权重跑。❌ 依据沙箱受限环境下的报错修改业务代码或配置。
- **不手动清理残留进程。** Why：DSH 宿主本身就是 node 进程，误杀等于中断自己的工具调用；受限模式下进程查询也会被拒，无法验明正身。✅ 交给 `job_kill` 由运行时收尾。
- **同一时刻只跑一个安装任务。** Why：并行安装曾耗尽系统内存，且日志互相污染无法定位。
