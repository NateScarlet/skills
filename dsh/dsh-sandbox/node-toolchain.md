# stdio 管道兜底梯（Node 工具链）

适用：报错源是工具经 JS API 以默认 pipe spawn 子进程（esbuild 服务进程、tsx loader、vite 配置打包、工具内部子进程）。沿梯取第一个可行项；梯底即提权。

1. **运行时原生能力**：Node ≥23.6 默认剥离 TS 类型，`node script.ts` 直跑；vite/vitest 配置加载统一加 `--configLoader native`，由 Node 原生 ESM 加载，绕开 esbuild 打包配置文件的路径。native 加载下无 `__dirname`，用 `fileURLToPath(import.meta.url)` 推导目录。
2. **进程内 napi 绑定**：rolldown / oxc / lightningcss 等在进程内运行，天然免疫——选依赖优先此类；已迁到 vite 8 的项目不要降回 7 或重新引入 esbuild JS API 工具（esbuild 服务进程必需管道，会破坏沙箱免疫）。
3. **进程内并发**：vitest `pool: "threads"`（worker_threads 通信）替代默认 forks。
4. **`stdio: "inherit"` 包装**：子进程输出直接走父进程流——dev/build 入口脚本以 inherit 启动 vite、tailwind 等子进程，替代工具库内部的 JS API 调用。
5. **全部不可行 ⇒ 提权跑该命令**，管道是硬限制。

## vite 8 的 net use 陷阱

vite 8 在 Windows 首次路径解析时无条件 `exec("net use")` 收集映射盘信息，沙箱内必炸。兼容层拦截该调用返回空输出——空输出使 vite 回退 `fs.realpathSync.native`，无映射盘环境下行为等价。实现要点：在 vitest/vite 配置文件内经 `createRequire` 替换内置模块对象，并配 `--configLoader native` 使补丁先于触发点生效。
