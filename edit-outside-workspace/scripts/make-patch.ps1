#Requires -Version 7.0
<#
.SYNOPSIS
从 fetch-remote.ps1 建立的基线副本生成补丁，并在本地校验补丁与当前工作树一致。

.DESCRIPTION
- 用 git diff --binary 导出工作树相对基线 HEAD 的差异（含新增文件），不创建提交。
- 补丁为空时报错，避免生成无内容文件。
- 用 git apply --check --reverse 在本地反向校验，防止导出损坏或与工作树不一致的补丁。
Source 必须是 .scratch 下副本的 git 根目录；Patch 写到 .scratch 下、Source 之外的新文件。
#>
[CmdletBinding()]
param(
    # fetch-remote.ps1 输出的 Git root
    [Parameter(Mandatory)]
    [string]$Source,

    # 新补丁文件路径，必须位于 .scratch 下且不在 Source 内
    [Parameter(Mandatory)]
    [string]$Patch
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

function Assert-UnderScratch {
    param([string]$Path)

    $separator = [System.IO.Path]::DirectorySeparatorChar
    $normalized = [System.IO.Path]::GetFullPath($Path).Replace([System.IO.Path]::AltDirectorySeparatorChar, $separator)
    $marker = '{0}.scratch{0}' -f $separator
    if (-not $normalized.Contains($marker, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "路径必须位于 workspace 的 .scratch 目录下：$Path"
    }
}

# #region 参数校验
$sourcePath = (Resolve-Path -LiteralPath $Source).Path
Assert-UnderScratch -Path $sourcePath

$toplevel = Invoke-CommandCapture -Executable 'git' -Arguments @('-C', $sourcePath, 'rev-parse', '--show-toplevel')
if ($toplevel.ExitCode -ne 0) {
    throw "Source 不是 git 仓库：$sourcePath；$($toplevel.Text)"
}
$toplevelPath = [System.IO.Path]::GetFullPath($toplevel.Text.Trim())
if (-not [string]::Equals($toplevelPath, $sourcePath, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Source 必须是副本的 Git 根目录（当前指向 $toplevelPath）：$sourcePath"
}

$patchPath = [System.IO.Path]::GetFullPath($Patch)
Assert-UnderScratch -Path $patchPath
if (Test-Path -LiteralPath $patchPath) {
    throw "Patch 已存在，为避免覆盖已有补丁请换一个新文件名：$patchPath"
}
$relative = [System.IO.Path]::GetRelativePath($sourcePath, $patchPath)
if (-not $relative.StartsWith('..', [System.StringComparison]::Ordinal)) {
    throw "Patch 不能位于 Source 内，否则会污染工作树差异：$patchPath"
}
$patchDir = Split-Path -Parent $patchPath
if (-not (Test-Path -LiteralPath $patchDir -PathType Container)) {
    New-Item -ItemType Directory -Force -Path $patchDir | Out-Null
}
# #endregion

# #region 生成补丁
$baseline = Invoke-CommandCapture -Executable 'git' -Arguments @('-C', $sourcePath, 'rev-parse', '--short', 'HEAD')
if ($baseline.ExitCode -ne 0) {
    throw "读取基线提交失败（exit $($baseline.ExitCode)）：$($baseline.Text)"
}

# 新文件默认不出现在 git diff 里，intent-to-add 让它们以新增文件的形式进入补丁
$addResult = Invoke-CommandCapture -Executable 'git' -Arguments @('-C', $sourcePath, 'add', '--intent-to-add', '--all')
if ($addResult.ExitCode -ne 0) {
    throw "git add --intent-to-add 失败（exit $($addResult.ExitCode)）：$($addResult.Text)"
}

$diffResult = Invoke-CommandCapture -Executable 'git' -Arguments @('-C', $sourcePath, 'diff', '--binary', 'HEAD')
if ($diffResult.ExitCode -ne 0) {
    throw "git diff 失败（exit $($diffResult.ExitCode)）：$($diffResult.Text)"
}
if ([string]::IsNullOrWhiteSpace($diffResult.Text)) {
    throw '没有改动可生成补丁：工作树相对基线 HEAD 没有差异。SSH 分支的改动应留在工作树且不要提交；如果已经部署过补丁，也会得到空差异'
}

$patchText = $diffResult.Text.TrimEnd("`r", "`n") + "`n"
[System.IO.File]::WriteAllText($patchPath, $patchText, [System.Text.UTF8Encoding]::new($false))

$reverseCheck = Invoke-CommandCapture -Executable 'git' -Arguments @(
    '-C', $sourcePath, 'apply', '--check', '--reverse', '--whitespace=nowarn', $patchPath
)
if ($reverseCheck.ExitCode -ne 0) {
    throw "补丁反向校验失败，补丁与当前工作树不一致（补丁保留供排查）：$patchPath；$($reverseCheck.Text)"
}
# #endregion

$fileCount = ([regex]::Matches($patchText, '(?m)^diff --git ')).Count
Write-Output "Patch: $patchPath"
Write-Output "Baseline: $($baseline.Text.Trim())"
Write-Output "Files: $fileCount"
Write-Output "Bytes: $([System.Text.Encoding]::UTF8.GetByteCount($patchText))"
