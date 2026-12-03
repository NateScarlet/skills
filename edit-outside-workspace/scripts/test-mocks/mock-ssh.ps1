#Requires -Version 7.0
<#
.SYNOPSIS
测试用的 ssh 替身：把远端绝对路径映射到 MOCK_REMOTE_ROOT，执行探测与 git apply。

.DESCRIPTION
只识别本技能脚本生成的三种远端命令：
- 探测远端路径类型：if [ -L ... ]; then printf link; elif [ -d ... ]; ... fi
- 列出仍存在的待备份文件：cd -- '<root>' && for f in '<p>' ...; do if [ -e "$f" ]; ...
- 应用补丁：cd -- '<root>' && git apply [--check] --whitespace=nowarn '<patch>'
其余命令直接报错，避免测试静默通过未覆盖的行为。
#>
# 不使用 param 块：-o / -p 等会被 PowerShell 当作参数名解析，直接收集到 $args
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

# 解析 POSIX 单引号列表（支持 '\'' 形式的转义），返回各段原文
function Split-PosixQuoted {
    param([string]$Text)

    $items = [System.Collections.Generic.List[string]]::new()
    $current = $null
    $index = 0
    while ($index -lt $Text.Length) {
        $char = $Text[$index]
        if ($null -eq $current) {
            if ($char -eq "'") { $current = '' }
            $index += 1
            continue
        }
        if ($char -eq "'" -and $index + 3 -lt $Text.Length -and $Text.Substring($index, 4) -eq "'\''") {
            $current += "'"
            $index += 4
            continue
        }
        if ($char -eq "'") {
            $items.Add($current)
            $current = $null
            $index += 1
            continue
        }
        $current += $char
        $index += 1
    }
    return ,$items.ToArray()
}

# 跳过 ssh 的选项，定位 host 与远端命令
$index = 0
while ($index -lt $Remaining.Count) {
    $token = $Remaining[$index]
    if ($token -in @('-p', '-o', '-i', '-F')) {
        $index += 2
        continue
    }
    if ($token -like '-*') {
        $index += 1
        continue
    }
    break
}
if ($index -ge $Remaining.Count) {
    throw 'mock ssh 缺少目标主机'
}
$index += 1
if ($index -lt $Remaining.Count -and $Remaining[$index] -eq '--') {
    $index += 1
}
$command = ($Remaining[$index..($Remaining.Count - 1)] -join ' ')

$probeMatch = [regex]::Match($command, "^if \[ -L '(.+?)' \]; then printf link")
if ($probeMatch.Success) {
    $path = Resolve-MockRemotePath $probeMatch.Groups[1].Value
    $item = Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
    if ($null -eq $item) {
        'missing'
    }
    elseif ($item.LinkType) {
        'link'
    }
    elseif ($item.PSIsContainer) {
        'dir'
    }
    else {
        'file'
    }
    exit 0
}

$listMatch = [regex]::Match($command, '^cd -- ''(.+?)'' && for f in (.+); do if \[ -e "?\$f"? \]; then printf')
if ($listMatch.Success) {
    $root = Resolve-MockRemotePath $listMatch.Groups[1].Value
    foreach ($relative in (Split-PosixQuoted $listMatch.Groups[2].Value)) {
        $candidate = if ($relative -eq '') { $root } else { [System.IO.Path]::Combine($root, $relative.Replace('/', [System.IO.Path]::DirectorySeparatorChar)) }
        if (Test-Path -LiteralPath $candidate) {
            $relative
        }
    }
    exit 0
}

$applyMatch = [regex]::Match($command, "^cd -- '(.+)' && git apply (.+)$")
if ($applyMatch.Success) {
    $root = Resolve-MockRemotePath $applyMatch.Groups[1].Value
    $rest = $applyMatch.Groups[2].Value
    $patchMatch = [regex]::Match($rest, "'(.+)'$")
    if (-not $patchMatch.Success) {
        throw "mock ssh 无法解析补丁路径：$rest"
    }
    $patch = Resolve-MockRemotePath $patchMatch.Groups[1].Value

    $applyArgs = @('-C', $root, 'apply', '--whitespace=nowarn')
    if ($rest.Contains('--check')) {
        $applyArgs += '--check'
    }
    $applyArgs += $patch
    & git @applyArgs
    exit $LASTEXITCODE
}

Write-Error "mock ssh 无法识别的命令：$command"
exit 2
