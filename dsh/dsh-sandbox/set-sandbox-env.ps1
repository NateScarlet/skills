# DSH 沙箱环境重定向（通用版）
# 用法（在项目根目录 dot-source，路径指向本技能目录）：
#   . <dsh-sandbox 技能目录>\set-sandbox-env.ps1
#   . <dsh-sandbox 技能目录>\set-sandbox-env.ps1 -ScratchRoot D:\somewhere\.scratch
# 效果：Go 工具链与进程临时目录全部落在 workspace 内；
# 同时把本技能目录追加到 PYTHONPATH，其中的 sitecustomize.py 会在
# Python 启动时自动加载，将 tempfile.mkdtemp 放宽为默认权限
# （0o700 权限新建的目录在沙箱内不可访问）。

param(
    # 重定向根目录，默认当前目录下的 .scratch
    [string]$ScratchRoot = (Join-Path (Get-Location) ".scratch")
)

$ErrorActionPreference = "Stop"

New-Item -ItemType Directory -Path $ScratchRoot -Force | Out-Null

# #region Go 工具链目录重定向

# GOCACHE — 编译缓存（最大、最常触发 workspace 外写入拦截）
$env:GOCACHE = Join-Path $ScratchRoot "go-build"

# GOPATH / GOMODCACHE — 模块下载缓存
$env:GOPATH = Join-Path $ScratchRoot "gopath"
$env:GOMODCACHE = Join-Path $ScratchRoot "gopath" "pkg" "mod"

# GOTMP — go generate / 编译阶段的临时文件
$env:GOTMP = Join-Path $ScratchRoot "gotmp"

# 遥测关闭，避免沙箱内连接失败产生噪声
$env:GOTELEMETRY = "off"
$env:GOTELEMETRYDIR = Join-Path $ScratchRoot "telemetry"

# #endregion

# #region 进程临时目录重定向

# TMPDIR / TEMP / TMP — Python tempfile、Go t.TempDir()、os.CreateTemp 等均读取
$tmpDir = Join-Path $ScratchRoot "tmp"
New-Item -ItemType Directory -Path $tmpDir -Force | Out-Null
$env:TMPDIR = $tmpDir
$env:TEMP = $tmpDir
$env:TMP = $tmpDir

# #endregion

# #region Python mkdtemp 兼容层

# 本脚本位于 dsh-sandbox 技能目录内，sitecustomize.py 与本文件同目录；
# 追加（而非覆盖）到已有 PYTHONPATH 末尾，项目自带的 sitecustomize 优先于本层生效
if ($env:PYTHONPATH) {
    $env:PYTHONPATH = "$env:PYTHONPATH$([System.IO.Path]::PathSeparator)$PSScriptRoot"
} else {
    $env:PYTHONPATH = $PSScriptRoot
}

# #endregion
