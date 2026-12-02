#Requires -Version 7.0
<#
.SYNOPSIS
测试用的 scp 替身：把 host:/path 映射到 MOCK_REMOTE_ROOT 下的本地路径。

.DESCRIPTION
支持本技能使用的两种方向：远端到本地、本地到远端；-r 递归、-P 端口与 -o 选项会被忽略。
目标已存在且是目录时按 scp 语义把来源放进目录；否则直接以目标名创建。
#>
# 不使用 param 块：-o / -P 等会被 PowerShell 当作参数名解析，直接收集到 $args
$Remaining = @($args)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$remoteRoot = $env:MOCK_REMOTE_ROOT
if ([string]::IsNullOrEmpty($remoteRoot)) {
    throw 'MOCK_REMOTE_ROOT 未设置'
}

function Resolve-MockRemotePath {
    param([string]$PosixPath)

    $relative = $PosixPath.TrimStart('/').Replace('/', [System.IO.Path]::DirectorySeparatorChar)
    if ($relative -eq '') {
        return $remoteRoot
    }
    return [System.IO.Path]::Combine($remoteRoot, $relative)
}

function Test-MockRemoteSpec {
    # 排除 Windows 盘符（C:\ 与 C:/），其余含 "host:" 前缀的视为远端
    param([string]$Spec)

    return $Spec -match '^(?![A-Za-z]:[\\/])[^\\/:]+:'
}

function Get-MockPosixPath {
    param([string]$Spec)

    return $Spec.Substring($Spec.IndexOf(':') + 1)
}

$recursive = $false
$index = 0
while ($index -lt $Remaining.Count - 1) {
    $token = $Remaining[$index]
    if ($token -eq '-r') {
        $recursive = $true
        $index += 1
        continue
    }
    if ($token -in @('-P', '-o', '-i', '-F')) {
        $index += 2
        continue
    }
    if ($token -like '-*') {
        $index += 1
        continue
    }
    break
}
if ($index + 1 -ge $Remaining.Count) {
    throw 'mock scp 需要来源和目标'
}
$source = $Remaining[$index]
$destination = $Remaining[$index + 1]

$sourceIsRemote = Test-MockRemoteSpec $source
$destinationIsRemote = Test-MockRemoteSpec $destination
if ($sourceIsRemote -eq $destinationIsRemote) {
    throw "mock scp 需要一端是远端：$source -> $destination"
}

if ($sourceIsRemote) {
    $sourcePath = Resolve-MockRemotePath (Get-MockPosixPath $source)
    $destinationPath = $destination
    if (Test-Path -LiteralPath $destinationPath -PathType Container) {
        $destinationPath = Join-Path $destinationPath (Split-Path -Path $sourcePath -Leaf)
    }
}
else {
    $sourcePath = $source
    $destinationPath = Resolve-MockRemotePath (Get-MockPosixPath $destination)
    if (Test-Path -LiteralPath $destinationPath -PathType Container) {
        $destinationPath = Join-Path $destinationPath (Split-Path -Path $source -Leaf)
    }
}

$destinationParent = Split-Path -Parent $destinationPath
if (-not [string]::IsNullOrEmpty($destinationParent)) {
    New-Item -ItemType Directory -Force -Path $destinationParent | Out-Null
}

Copy-Item -LiteralPath $sourcePath -Destination $destinationPath -Recurse:$recursive -Force
exit 0
