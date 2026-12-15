## 症状速查

| 症状 | 根因 | 解法 |
|---|---|---|
| `spawn EPERM`（errno -4048），来自 esbuild / tsx / vite 配置加载 | 工具经 JS API 以 stdio 管道 spawn 子进程 | [node-toolchain.md](../node-toolchain.md) 兜底梯 |
| workspace 外路径报 `Access is denied`（go-build 缓存、全局 store、外置 gitdir） | 文件沙箱拦截 workspace 外写入 | 对应缓存/状态目录重定向到 `.scratch\`（见「沙箱环境初始化」）；git 写操作提权（只读不受影响） |
| `go build` / `go test` 报缓存写入失败 | GOCACHE 默认在用户 AppData | [set-sandbox-env.ps1](../set-sandbox-env.ps1) 已把 `GOCACHE`/`GOMODCACHE`/`GOTMP` 重定向到 `.scratch\` 子目录 |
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

