#Requires -Version 7.0
<#
.SYNOPSIS
在 workspace 的 .scratch 下建立 workspace 外路径的工作副本：自由文件复制，git 仓库复制 .git 并规范化。

.DESCRIPTION
按 Source 的类型路由：
- ssh://[user@]host[:port]/绝对路径：只读复制远端到 Target 并提交基线（内部转 fetch-remote.ps1）。
- 自由文件：复制到 Target，并校验哈希。
- 受 git 管理的文件或目录：把 Source 所在仓库（含 .git 与工作树）复制到 Target（Target 是副本目录），丢弃未提交与未跟踪内容使其只含已提交内容，并打印要改的文件在副本里的 Work path。
Target 必须不存在；脚本不改动 Source。
#>
[CmdletBinding()]
param(
    # workspace 外的原文件、受 git 管理的文件/目录，或 ssh:// 目标
    [Parameter(Mandatory)]
    [string]$Source,

    # workspace 内 .scratch 下的副本路径：自由文件为文件路径，git 仓库与 SSH 目标为副本目录
    [Parameter(Mandatory)]
    [string]$Target,

    # SSH 目标专用：允许 ssh 交互提示（口令、主机指纹）；默认 BatchMode 以免非交互环境挂起
    [switch]$Interactive
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ($Source.StartsWith('ssh://', [System.StringComparison]::OrdinalIgnoreCase)) {
    . (Join-Path $PSScriptRoot 'remote-common.ps1')
    $remote = ConvertFrom-SshUri -Uri $Source
    & (Join-Path $PSScriptRoot 'fetch-remote.ps1') -RemoteHost $remote.Host -RemotePath $remote.RemotePath -Port $remote.Port -Target $Target -Interactive:$Interactive
    return
}

function Read-GitOutput {
    param([string[]]$Arguments)

    $output = & git @Arguments 2>$null
    if ($LASTEXITCODE -ne 0) {
        throw "git 命令失败（exit $LASTEXITCODE）：git $($Arguments -join ' ')"
    }
    return ($output -join "`n").Trim()
}

# 不受 git 管理时返回 $null；git 自身报错必须中断，否则 git 出错会被当成“不受管理”去走覆盖或复制
function Get-GitToplevel {
    param([string]$Path)

    $output = & git -C $Path rev-parse --show-toplevel 2>&1
    $text = ($output | ForEach-Object { $_.ToString() }) -join "`n"
    if ($LASTEXITCODE -eq 0) {
        return [System.IO.Path]::GetFullPath($text.Trim())
    }
    if ($text -match 'not a git repository') {
        return $null
    }
    throw "git rev-parse --show-toplevel 失败（exit $LASTEXITCODE）：$text"
}

$sourceItem = Get-Item -LiteralPath $Source
$sourcePath = $sourceItem.FullName
$targetPath = [System.IO.Path]::GetFullPath($Target)

# #region 前置校验
if (Test-Path -LiteralPath $targetPath) {
    throw "Target 已存在，本脚本只建立新副本：$targetPath"
}

$targetParent = Split-Path -Parent $targetPath
New-Item -ItemType Directory -Force -Path $targetParent | Out-Null
# #endregion

# 文件看所在目录是否受 git 管理，目录看自身；两者都只在最近一层判定
$probeDir = if ($sourceItem.PSIsContainer) { $sourcePath } else { Split-Path -Parent $sourcePath }
$repoRoot = Get-GitToplevel -Path $probeDir

if ($null -eq $repoRoot) {
    if ($sourceItem.PSIsContainer) {
        throw "Source 是目录但不受 git 管理，本技能只处理自由文件与 git 仓库：$sourcePath"
    }

    # #region 自由文件：复制并校验
    Copy-Item -LiteralPath $sourcePath -Destination $targetPath
    $sourceHash = (Get-FileHash -LiteralPath $sourcePath -Algorithm SHA256).Hash
    $copiedHash = (Get-FileHash -LiteralPath $targetPath -Algorithm SHA256).Hash
    if ($sourceHash -ne $copiedHash) {
        throw "复制后哈希不一致：$targetPath"
    }
    # #endregion

    Write-Output 'Mode: file'
    Write-Output "Source: $sourcePath"
    Write-Output "Copy: $targetPath"
    Write-Output "SHA256: $copiedHash"
    return
}

# #region git 仓库：复制 .git 并规范化
$branch = Read-GitOutput @('-C', $repoRoot, 'branch', '--show-current')
if ([string]::IsNullOrEmpty($branch)) {
    throw "Source 所在仓库处于 detached HEAD，副本检不出工作分支；请用户先在该仓库检出分支：$repoRoot"
}

# 分离的 gitdir（.git 是指针文件）复制后仍指向原对象库，会误改来源，直接拒绝
$gitMarker = Join-Path $repoRoot '.git'
if (-not (Test-Path -LiteralPath $gitMarker -PathType Container)) {
    throw "来源仓库使用分离的 gitdir，纯文件复制无法建立独立副本：$repoRoot"
}

# 沙箱禁止命名管道，git clone 会 spawn upload-pack / sh.exe；改为纯文件复制，避免嵌套子进程
Copy-Item -LiteralPath $repoRoot -Destination $targetPath -Recurse

# 复制会把来源工作树的未提交、未跟踪与被忽略内容一并带来；规范化到 HEAD，等价于只取已提交内容
& git -C $targetPath reset --hard HEAD 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "在副本里重置到 HEAD 失败（exit $LASTEXITCODE）：$targetPath"
}
& git -C $targetPath clean -fdx 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "在副本里清理未跟踪内容失败（exit $LASTEXITCODE）：$targetPath"
}

# 副本出来就脏说明过滤器或行尾配置与来源不一致，继续改会把无关内容带进提交
$cloneStatus = Read-GitOutput @('-C', $targetPath, 'status', '--porcelain')
if ($cloneStatus -ne '') {
    throw "副本工作树不干净，请先排除过滤器/行尾配置差异：`n$cloneStatus"
}

$cloneCommit = Read-GitOutput @('-C', $targetPath, 'rev-parse', '--short', 'HEAD')
# #endregion

$relative = [System.IO.Path]::GetRelativePath($repoRoot, $sourcePath)
$workPath = if ($relative -eq '.') { $targetPath } else { Join-Path $targetPath $relative }

Write-Output 'Mode: git'
Write-Output "Repo: $repoRoot"
Write-Output "Clone: $targetPath"
Write-Output "Branch: $branch"
Write-Output "Commit: $cloneCommit"
Write-Output "Work path: $workPath"
