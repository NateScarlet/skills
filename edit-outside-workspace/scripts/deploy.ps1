#Requires -Version 7.0
<#
.SYNOPSIS
把 workspace 内 .scratch 的工作副本部署回 workspace 外的原路径。

.DESCRIPTION
按 Target 是否受 git 管理路由：
- 自由文件：把原文件备份到 workspace 同级 .trash，再覆盖并校验哈希；Target 不存在时直接创建。
- git 仓库：取来源 HEAD 提交，以 --no-ff 合并进目标仓库当前分支；不创建提交。
来源必须是 workspace 的 .scratch 下的副本或克隆。
#>
[CmdletBinding()]
param(
    # workspace 内 .scratch 下已改好的副本或克隆
    [Parameter(Mandatory)]
    [string]$Source,

    # workspace 外的原文件或仓库目录
    [Parameter(Mandatory)]
    [string]$Target
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Read-GitOutput {
    param([string[]]$Arguments)

    $output = & git @Arguments 2>$null
    if ($LASTEXITCODE -ne 0) {
        throw "git 命令失败（exit $LASTEXITCODE）：git $($Arguments -join ' ')"
    }
    return ($output -join "`n").Trim()
}

# 不受 git 管理时返回 $null；git 自身报错必须中断，否则 git 出错会把仓库内的目标当成自由文件直接覆盖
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

$sourcePath = (Resolve-Path -LiteralPath $Source).Path
$targetPath = [System.IO.Path]::GetFullPath($Target)

# #region 来源必须在工作区 .scratch 下
# .scratch 与 .trash 同级，据此既能定位备份目录，也能拒绝把任意路径当来源部署
$separator = [System.IO.Path]::DirectorySeparatorChar
$normalizedSource = $sourcePath.Replace([System.IO.Path]::AltDirectorySeparatorChar, $separator)
$scratchMarker = '{0}.scratch{0}' -f $separator
$scratchIndex = $normalizedSource.LastIndexOf($scratchMarker, [System.StringComparison]::OrdinalIgnoreCase)
if ($scratchIndex -lt 1) {
    throw "Source 必须位于 workspace 的 .scratch 目录下：$sourcePath"
}
$workspaceRoot = $normalizedSource.Substring(0, $scratchIndex)
# 盘符根（C:）补分隔符，否则 Join-Path 会把 .trash 拼到当前目录
if ($workspaceRoot -match '^[A-Za-z]:$') {
    $workspaceRoot += $separator
}
# #endregion

# Target 不存在时按父目录判定归属，目标可以是仓库里的单个文件；父目录不存在时交给文件模式报错
$probeDir = if (Test-Path -LiteralPath $targetPath -PathType Container) { $targetPath } else { Split-Path -Parent $targetPath }
$targetRoot = $null
if (-not [string]::IsNullOrEmpty($probeDir) -and (Test-Path -LiteralPath $probeDir -PathType Container)) {
    $targetRoot = Get-GitToplevel -Path $probeDir
}

if ($null -eq $targetRoot) {
    # #region 自由文件：备份后覆盖
    $sourceItem = Get-Item -LiteralPath $sourcePath
    if ($sourceItem.PSIsContainer) {
        throw "Target 不受 git 管理，Source 必须是文件：$sourcePath"
    }
    if ($sourcePath -ieq $targetPath) {
        throw "Source 与 Target 相同：$sourcePath"
    }

    $targetDir = Split-Path -Parent $targetPath
    if (-not (Test-Path -LiteralPath $targetDir)) {
        throw "Target 的父目录不存在：$targetDir"
    }
    if (Test-Path -LiteralPath $targetPath) {
        $targetItem = Get-Item -LiteralPath $targetPath
        if ($targetItem.PSIsContainer) {
            throw "Target 是目录，本脚本只处理文件：$targetPath"
        }
    }

    $backupPath = $null
    if (Test-Path -LiteralPath $targetPath) {
        $trashPath = Join-Path $workspaceRoot '.trash'
        if (-not (Test-Path -LiteralPath $trashPath)) {
            New-Item -ItemType Directory -Path $trashPath | Out-Null
        }

        # 时间戳到毫秒，避免同名文件连续部署时复用同一备份路径
        $backupName = '{0}-{1}' -f (Get-Date -Format 'yyyyMMdd-HHmmss-fff'), (Split-Path $targetPath -Leaf)
        $backupPath = Join-Path $trashPath $backupName
        Copy-Item -LiteralPath $targetPath -Destination $backupPath

        $targetHash = (Get-FileHash -LiteralPath $targetPath -Algorithm SHA256).Hash
        $backupHash = (Get-FileHash -LiteralPath $backupPath -Algorithm SHA256).Hash
        if ($targetHash -ne $backupHash) {
            throw "备份校验失败，未改动 Target。备份：$backupPath"
        }
    }

    try {
        Copy-Item -LiteralPath $sourcePath -Destination $targetPath -Force
    }
    catch {
        if ($null -ne $backupPath) {
            Copy-Item -LiteralPath $backupPath -Destination $targetPath -Force
            throw "覆盖失败，已从备份恢复：$backupPath；原因：$($_.Exception.Message)"
        }
        throw
    }

    $sourceHash = (Get-FileHash -LiteralPath $sourcePath -Algorithm SHA256).Hash
    $deployedHash = (Get-FileHash -LiteralPath $targetPath -Algorithm SHA256).Hash
    if ($sourceHash -ne $deployedHash) {
        if ($null -ne $backupPath) {
            Copy-Item -LiteralPath $backupPath -Destination $targetPath -Force
            throw "覆盖后哈希不一致，已从备份恢复：$backupPath"
        }
        throw "覆盖后哈希不一致：$targetPath"
    }
    # #endregion

    Write-Output 'Mode: file'
    Write-Output "Target: $targetPath"
    if ($null -ne $backupPath) {
        Write-Output "Backup: $backupPath"
    }
    else {
        Write-Output 'Backup: none（Target 原本不存在）'
    }
    Write-Output "SHA256: $deployedHash"
    return
}

# #region git 仓库：合并来源提交
$sourceRoot = Get-GitToplevel -Path $sourcePath
if ($null -eq $sourceRoot) {
    throw "Target 受 git 管理，Source 必须是克隆：$sourcePath"
}

# 只合并已提交内容：来源里未提交的改动不会随合并落地，静默忽略会让人误以为部署了核对过的内容
$sourceStatus = Read-GitOutput @('-C', $sourceRoot, 'status', '--porcelain')
if ($sourceStatus -ne '') {
    throw "Source 有未提交的改动，先提交再部署：`n$sourceStatus"
}

$targetBranch = Read-GitOutput @('-C', $targetRoot, 'branch', '--show-current')
if ([string]::IsNullOrEmpty($targetBranch)) {
    throw 'Target 处于 detached HEAD，合并没有落到任何分支上；先检出目标分支再部署'
}

$sourceHead = Read-GitOutput @('-C', $sourceRoot, 'rev-parse', 'HEAD')
$sourceBranch = Read-GitOutput @('-C', $sourceRoot, 'branch', '--show-current')

# 来源是独立克隆，先把提交取进目标仓库的对象库；浅克隆的历史边界不影响取顶部提交
& git -C $targetRoot fetch --quiet --no-tags $sourceRoot HEAD
if ($LASTEXITCODE -ne 0) {
    throw "从 Source 取提交失败（exit $LASTEXITCODE）：$sourceRoot -> $targetRoot"
}

# git 可能以“浅克隆边界不可更新”为由静默丢弃这次 fetch，所以以 FETCH_HEAD 是否等于来源 HEAD 为准
$fetchedHead = (& git -C $targetRoot rev-parse --verify --quiet FETCH_HEAD 2>$null | Out-String).Trim()
if ($fetchedHead -ne $sourceHead) {
    throw "取不到 Source 的提交：Source 与 Target 可能不属于同一个仓库。确认克隆来自目标仓库后重试：$sourceRoot / $targetRoot"
}

$ahead = Read-GitOutput @('-C', $targetRoot, 'rev-list', '--count', "$targetBranch..FETCH_HEAD")
if ($ahead -eq '0') {
    throw "没有可部署的内容：$sourceHead 相对目标分支 '$targetBranch' 没有新提交。常见原因是克隆里还没有提交，或改动已经部署过；先在克隆里提交再重试"
}

# 不相关的仓库同样能被 fetch，直接合并会造出没有共同历史的错误提交
& git -C $targetRoot merge-base $targetBranch FETCH_HEAD 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "Source 与 Target 没有共同历史，不能部署：$sourceRoot / $targetRoot"
}

$mergeMessage = if ([string]::IsNullOrEmpty($sourceBranch)) {
    "Merge deployed changes from $sourceHead"
}
else {
    "Merge deployed changes from '$sourceBranch' ($sourceHead)"
}
& git -C $targetRoot merge --no-ff -m $mergeMessage FETCH_HEAD
if ($LASTEXITCODE -ne 0) {
    throw "合并失败（exit $LASTEXITCODE）。目标仓库可能处于冲突状态：由用户解决后执行 git -C '$targetRoot' merge --continue，或 git -C '$targetRoot' merge --abort 回滚"
}

$mergeCommit = Read-GitOutput @('-C', $targetRoot, 'log', '-1', '--format=%H')
# #endregion

Write-Output 'Mode: git'
Write-Output "Repo: $targetRoot"
Write-Output "Source commit: $sourceHead"
Write-Output "Target branch: $targetBranch"
Write-Output "Merge commit: $mergeCommit"
Write-Output ''
Write-Output '克隆保留在 .scratch 供核对；确认无误后由用户手动清理。'
