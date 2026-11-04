#Requires -Version 7.0
<#
.SYNOPSIS
把 workspace 内 .scratch 中的副本部署回 workspace 外的原文件：先备份原文件到 .trash，再覆盖并校验哈希。

.DESCRIPTION
只处理文件。Source 必须位于 workspace 的 .scratch 目录下，脚本据此把备份写到同级 .trash。
Target 不存在时直接创建，不产生备份。
覆盖后哈希不一致时用备份恢复，并报错退出。
#>
[CmdletBinding()]
param(
    # workspace 内 .scratch 下已修改好的副本
    [Parameter(Mandatory)]
    [string]$Source,

    # workspace 外的原文件
    [Parameter(Mandatory)]
    [string]$Target
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$sourcePath = (Resolve-Path -LiteralPath $Source).Path
$targetPath = [System.IO.Path]::GetFullPath($Target)

# #region 前置校验
$sourceItem = Get-Item -LiteralPath $sourcePath
if ($sourceItem.PSIsContainer) {
    throw "Source 必须是文件，不支持目录：$sourcePath"
}
# #endregion

# #region 从 .scratch 推导 workspace 与 .trash
# Source 必须位于 workspace 的 .scratch 下（如 .scratch/<日期>-<slug>/<文件>），.trash 与 .scratch 同级
$separator = [System.IO.Path]::DirectorySeparatorChar
$normalizedSource = $sourcePath
if ($separator -ne [System.IO.Path]::AltDirectorySeparatorChar) {
    $normalizedSource = $sourcePath.Replace([System.IO.Path]::AltDirectorySeparatorChar, $separator)
}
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
$trashPath = Join-Path $workspaceRoot '.trash'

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
# #endregion

# #region 备份
$backupPath = $null
if (Test-Path -LiteralPath $targetPath) {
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
# #endregion

# #region 覆盖与校验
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

Write-Output "Target: $targetPath"
if ($null -ne $backupPath) {
    Write-Output "Backup: $backupPath"
}
else {
    Write-Output "Backup: none（Target 原本不存在）"
}
Write-Output "SHA256: $deployedHash"
