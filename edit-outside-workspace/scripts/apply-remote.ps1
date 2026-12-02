#Requires -Version 7.0
<#
.SYNOPSIS
把 make-patch.ps1 生成的补丁上传到 SSH 目标，先 git apply --check 再应用。

.DESCRIPTION
- 用 scp 把补丁上传到远端 /tmp 下的唯一路径，不覆盖远端已有文件。
- 在远端应用根执行 git apply --check，通过后才执行 git apply；应用失败时远端文件保持原状。
- 远端临时补丁保留在 /tmp 供核对，脚本不删除。
- -WhatIf 只打印将要执行的 scp / ssh 命令，不上传、不修改远端。
需要远端有 git 与 POSIX shell；默认非交互（BatchMode），口令认证用 -Interactive。
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    # ssh 目标，形如 user@host
    [Parameter(Mandatory)]
    [Alias('Host')]
    [string]$RemoteHost,

    # 远端补丁应用根：fetch-remote.ps1 输出的 Apply root
    [Parameter(Mandatory)]
    [string]$RemoteRoot,

    # 本地补丁文件，必须位于 workspace 的 .scratch 下
    [Parameter(Mandatory)]
    [string]$Patch,

    # 远端 SSH 端口；0 表示使用 SSH 默认端口
    [ValidateRange(0, 65535)]
    [int]$Port = 0,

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
        throw "Path 必须位于 workspace 的 .scratch 目录下：$Path"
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

function Format-CommandLine {
    param([string]$Executable, [string[]]$Arguments)

    $parts = foreach ($argument in $Arguments) {
        if ($argument -match '[\s"]') {
            '"' + ($argument -replace '"', '\"') + '"'
        }
        else {
            $argument
        }
    }
    return ((@($Executable) + @($parts)) -join ' ')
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

$root = $RemoteRoot
if ([string]::IsNullOrWhiteSpace($root) -or $root -match '[\r\n\t]') {
    throw "RemoteRoot 不能为空或包含控制字符：[$RemoteRoot]"
}
if (-not $root.StartsWith('/')) {
    throw "RemoteRoot 必须是远端绝对路径：$RemoteRoot"
}
while ($root.Length -gt 1 -and $root.EndsWith('/')) {
    $root = $root.Substring(0, $root.Length - 1)
}

if (-not (Test-Path -LiteralPath $Patch -PathType Leaf)) {
    throw "Patch 不存在或不是文件：$Patch"
}
$patchPath = (Resolve-Path -LiteralPath $Patch).Path
Assert-UnderScratch -Path $patchPath
# #endregion

# 每次上传到独立临时路径，避免并发部署互相覆盖
$remotePatch = '/tmp/edit-outside-workspace-{0}.patch' -f [guid]::NewGuid().ToString('N').Substring(0, 8)
$quotedRoot = ConvertTo-PosixSingleQuoted -Text $root
$quotedPatch = ConvertTo-PosixSingleQuoted -Text $remotePatch

$scpArgs = @(Get-RemoteClientOptions -ForScp) + @($patchPath, "${hostName}:$remotePatch")
$sshOptions = @(Get-RemoteClientOptions)
$checkCommand = "cd -- $quotedRoot && git apply --check --whitespace=nowarn $quotedPatch"
$applyCommand = "cd -- $quotedRoot && git apply --whitespace=nowarn $quotedPatch"
# Host 已校验不以 - 开头；ssh 在 host 之后不再解析选项，无需也不应插入 --
$checkArgs = $sshOptions + @($hostName, $checkCommand)
$applyArgs = $sshOptions + @($hostName, $applyCommand)

$target = "${hostName}:$root"
if (-not $PSCmdlet.ShouldProcess($target, '上传补丁并 git apply（--check 通过后应用）')) {
    Write-Output 'WhatIf：未执行，计划命令如下'
    Write-Output (Format-CommandLine -Executable 'scp' -Arguments $scpArgs)
    Write-Output (Format-CommandLine -Executable 'ssh' -Arguments $checkArgs)
    Write-Output (Format-CommandLine -Executable 'ssh' -Arguments $applyArgs)
    return
}

$upload = Invoke-CommandCapture -Executable 'scp' -Arguments $scpArgs
if ($upload.ExitCode -ne 0) {
    throw "上传补丁失败（exit $($upload.ExitCode)），远端未改动：$($upload.Text)"
}

$check = Invoke-CommandCapture -Executable 'ssh' -Arguments $checkArgs
if ($check.ExitCode -ne 0) {
    throw "git apply --check 未通过（exit $($check.ExitCode)），远端未改动；远端文件可能已变化，请重新 fetch 并生成补丁：$($check.Text)"
}

# git apply 默认原子：任一文件失败则整体不落地，因此这里失败时远端文件仍保持原状
$apply = Invoke-CommandCapture -Executable 'ssh' -Arguments $applyArgs
if ($apply.ExitCode -ne 0) {
    throw "git apply 失败（exit $($apply.ExitCode)），请核对远端状态：$($apply.Text)"
}

Write-Output 'Mode: ssh-apply'
Write-Output "Host: $hostName"
Write-Output "Remote root: $root"
Write-Output "Patch: $patchPath"
Write-Output "Remote patch: $remotePatch"
