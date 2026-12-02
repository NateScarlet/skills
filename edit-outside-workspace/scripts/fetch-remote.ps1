#Requires -Version 7.0
<#
.SYNOPSIS
把 SSH 目标只读复制到 workspace 的 .scratch 下，并提交一次基线，供 make-patch.ps1 生成补丁。

.DESCRIPTION
先用 ssh 探测远端路径类型（文件 / 目录），拒绝符号链接；再用 scp 复制到 Target。
复制完成后在副本里建立 git 仓库（远端目录自带 .git 时沿用），把复制到的内容提交为基线。
输出 Copy、Git root、Work path 与远端补丁应用根（Apply root）。
本脚本只读取远端；需要 ssh / scp 客户端。默认非交互（BatchMode），口令认证用 -Interactive。
#>
[CmdletBinding()]
param(
    # ssh 目标，形如 user@host（主机别名、IP 或 ssh 配置里的别名）
    [Parameter(Mandatory)]
    [Alias('Host')]
    [string]$RemoteHost,

    # 远端绝对路径，文件或目录；不支持符号链接，也不做 ~ 展开
    [Parameter(Mandatory)]
    [string]$RemotePath,

    # 远端 SSH 端口；0 表示使用 SSH 默认端口
    [ValidateRange(0, 65535)]
    [int]$Port = 0,

    # workspace 内 .scratch 下的新副本目录；脚本成功后才创建
    [Parameter(Mandatory)]
    [string]$Target,

    # 允许 ssh 交互提示（口令、主机指纹）；默认 BatchMode 以免非交互环境挂起
    [switch]$Interactive
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Invoke-CommandCapture {
    param([string]$Executable, [string[]]$Arguments)

    $output = & $Executable @Arguments 2>&1
    $exitCode = $LASTEXITCODE
    $text = ($output | ForEach-Object { $_.ToString() }) -join "`n"
    return [pscustomobject]@{
        ExitCode = $exitCode
        Text     = $text
    }
}

function ConvertTo-PosixSingleQuoted {
    param([string]$Text)

    return "'" + ($Text -replace "'", "'\''") + "'"
}

function Assert-UnderScratch {
    param([string]$Path)

    $separator = [System.IO.Path]::DirectorySeparatorChar
    $normalized = [System.IO.Path]::GetFullPath($Path).Replace([System.IO.Path]::AltDirectorySeparatorChar, $separator)
    $marker = '{0}.scratch{0}' -f $separator
    if (-not $normalized.Contains($marker, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Target 必须位于 workspace 的 .scratch 目录下：$Path"
    }
}

function Get-RemoteClientOptions {
    param([switch]$ForScp)

    $options = @()
    if ($Port -gt 0) {
        if ($ForScp) {
            $options += @('-P', [string]$Port)
        }
        else {
            $options += @('-p', [string]$Port)
        }
    }
    if (-not $Interactive) {
        $options += @('-o', 'BatchMode=yes')
    }
    $options += @('-o', 'ConnectTimeout=15')
    return $options
}

# #region 参数校验
$hostName = $RemoteHost.Trim()
if ([string]::IsNullOrEmpty($hostName) -or $hostName -ne $RemoteHost) {
    throw "Host 不能为空或包含首尾空白：[$RemoteHost]"
}
if ($hostName -match '\s') {
    throw "Host 不能包含空白：$RemoteHost"
}
if ($hostName.StartsWith('-')) {
    throw "Host 不能以 - 开头，否则会被 ssh 当作选项：$RemoteHost"
}

$remote = $RemotePath
if ([string]::IsNullOrWhiteSpace($remote) -or $remote -match '[\r\n\t]') {
    throw "RemotePath 不能为空或包含控制字符：[$RemotePath]"
}
if (-not $remote.StartsWith('/')) {
    throw "RemotePath 必须是远端绝对路径：$RemotePath"
}
while ($remote.Length -gt 1 -and $remote.EndsWith('/')) {
    $remote = $remote.Substring(0, $remote.Length - 1)
}
if ($remote -eq '/') {
    throw '不支持把远端根目录作为目标，请指向具体文件或子目录'
}
$baseName = ($remote -split '/')[-1]
if ($baseName -eq '' -or $baseName -eq '.' -or $baseName -eq '..') {
    throw "无法从 RemotePath 推断副本名：$RemotePath"
}

$targetPath = [System.IO.Path]::GetFullPath($Target)
Assert-UnderScratch -Path $targetPath
if (Test-Path -LiteralPath $targetPath) {
    throw "Target 已存在，本脚本只建立新副本：$targetPath"
}
# #endregion

# #region 探测远端路径
$quotedRemote = ConvertTo-PosixSingleQuoted -Text $remote
$probeCommand = "if [ -L $quotedRemote ]; then printf link; elif [ -d $quotedRemote ]; then printf dir; elif [ -f $quotedRemote ]; then printf file; else printf missing; fi"
# Host 已校验不以 - 开头；ssh 在 host 之后不再解析选项，无需也不应插入 --
$sshArgs = @(Get-RemoteClientOptions) + @($hostName, $probeCommand)
$probe = Invoke-CommandCapture -Executable 'ssh' -Arguments $sshArgs
if ($probe.ExitCode -ne 0) {
    throw "ssh 探测远端路径失败（exit $($probe.ExitCode)）：$($probe.Text)"
}

# ssh 可能把主机警告等文本混进输出，取最后一个可识别的类型标记
$kind = ($probe.Text -split "`n" |
        ForEach-Object { $_.Trim() } |
        Where-Object { $_ -in @('dir', 'file', 'link', 'missing') } |
        Select-Object -Last 1)
if ($null -eq $kind) {
    throw "ssh 探测输出无法识别：$($probe.Text)"
}
switch ($kind) {
    'link' {
        # 补丁按普通文件应用，会把远端符号链接替换成普通文件，链接指向的目标不再生效
        throw "RemotePath 是符号链接，补丁流程会替换链接本身；请改指向链接的真实路径：$remote"
    }
    'missing' {
        throw "远端路径不存在：$remote"
    }
    'dir' { }
    'file' { }
}
# #endregion

# #region 复制到暂存目录
# 先落到暂存目录，失败时不留下半成品 Target；成功后整体改名
$stagingPath = '{0}.partial-{1}' -f $targetPath, (Get-Date -Format 'yyyyMMdd-HHmmss-fff')
New-Item -ItemType Directory -Force -Path $stagingPath | Out-Null

$scpArgs = @(Get-RemoteClientOptions -ForScp)
if ($kind -eq 'dir') {
    $scpArgs += '-r'
}
$scpArgs += @("${hostName}:$remote", $stagingPath)
$copyResult = Invoke-CommandCapture -Executable 'scp' -Arguments $scpArgs
if ($copyResult.ExitCode -ne 0) {
    throw "scp 复制失败（exit $($copyResult.ExitCode)）：$($copyResult.Text)；暂存目录保留在 $stagingPath"
}

$copiedItem = Join-Path $stagingPath $baseName
if (-not (Test-Path -LiteralPath $copiedItem)) {
    throw "scp 完成后找不到副本：$copiedItem；暂存目录保留在 $stagingPath"
}
# #endregion

# #region 建立基线提交
$gitRootStaging = if ($kind -eq 'file') { $stagingPath } else { $copiedItem }
$gitMarker = Join-Path $gitRootStaging '.git'
if (Test-Path -LiteralPath $gitMarker -PathType Leaf) {
    # worktree 的 .git 是指向远端绝对路径的指针，复制后在本机无法解析
    throw "远端目录的 .git 是 worktree 指针文件，复制后无法使用；请改指向主工作树或子目录：$copiedItem"
}
if (-not (Test-Path -LiteralPath $gitMarker -PathType Container)) {
    $initResult = Invoke-CommandCapture -Executable 'git' -Arguments @('-C', $gitRootStaging, 'init', '--quiet')
    if ($initResult.ExitCode -ne 0) {
        throw "git init 失败（exit $($initResult.ExitCode)）：$($initResult.Text)；暂存目录保留在 $stagingPath"
    }
}

# 远端目录自带 .git 时会带进它的钩子，禁用钩子避免执行远端可控脚本
$hooksDir = Join-Path (Split-Path -Parent $targetPath) '.no-hooks'
New-Item -ItemType Directory -Force -Path $hooksDir | Out-Null

$gitDefaults = @('-C', $gitRootStaging, '-c', "core.hooksPath=$hooksDir")
$addResult = Invoke-CommandCapture -Executable 'git' -Arguments ($gitDefaults + @('add', '-A'))
if ($addResult.ExitCode -ne 0) {
    throw "git add 失败（exit $($addResult.ExitCode)）：$($addResult.Text)；暂存目录保留在 $stagingPath"
}

$commitResult = Invoke-CommandCapture -Executable 'git' -Arguments ($gitDefaults + @(
        '-c', 'user.name=edit-outside-workspace',
        '-c', 'user.email=edit-outside-workspace@localhost',
        'commit', '--quiet', '--no-gpg-sign', '--allow-empty', '-m', 'baseline: remote snapshot'
    ))
if ($commitResult.ExitCode -ne 0) {
    throw "建立基线提交失败（exit $($commitResult.ExitCode)）：$($commitResult.Text)；暂存目录保留在 $stagingPath"
}

$baseline = Invoke-CommandCapture -Executable 'git' -Arguments @('-C', $gitRootStaging, 'rev-parse', '--short', 'HEAD')
if ($baseline.ExitCode -ne 0) {
    throw "读取基线提交失败（exit $($baseline.ExitCode)）：$($baseline.Text)"
}
# #endregion

Move-Item -LiteralPath $stagingPath -Destination $targetPath

$copyPath = Join-Path $targetPath $baseName
$gitRoot = if ($kind -eq 'file') { $targetPath } else { $copyPath }
$applyRoot = if ($kind -eq 'file') {
    $slashIndex = $remote.LastIndexOf('/')
    if ($slashIndex -le 0) { '/' } else { $remote.Substring(0, $slashIndex) }
}
else {
    $remote
}

Write-Output "Mode: ssh-$kind"
Write-Output "Host: $hostName"
Write-Output "Remote path: $remote"
Write-Output "Copy: $copyPath"
Write-Output "Git root: $gitRoot"
Write-Output "Work path: $copyPath"
Write-Output "Apply root: $applyRoot"
Write-Output "Baseline: $($baseline.Text.Trim())"
