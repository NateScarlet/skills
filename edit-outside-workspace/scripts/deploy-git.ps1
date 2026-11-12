#Requires -Version 7.0
<#
.SYNOPSIS
把 .scratch worktree 里已提交的改动合并进 workspace 外仓库的当前分支。

.DESCRIPTION
只做部署：校验来源没有未提交改动、来源 HEAD 领先目标当前分支后，以 --no-ff 合并来源的 HEAD 提交。
不创建提交，也不要求来源检出分支。
来源与目标必须属于同一个仓库；目标处于 detached HEAD 时中止，因为合并没有落到任何分支上。
合并失败不做任何清理；成功后打印合并提交与清理 worktree 的命令。
#>
[CmdletBinding()]
param(
    # workspace 内 .scratch 下的 worktree
    [Parameter(Mandatory)]
    [string]$Source,

    # workspace 外的仓库目录
    [Parameter(Mandatory)]
    [string]$Target
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Invoke-Git {
    param([string[]]$Arguments)

    & git @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "git 命令失败（exit $LASTEXITCODE）：git $($Arguments -join ' ')"
    }
}

function Read-GitOutput {
    param([string[]]$Arguments)

    $output = & git @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "git 命令失败（exit $LASTEXITCODE）：git $($Arguments -join ' ')"
    }
    return ($output -join "`n").Trim()
}

# git 可能输出相对路径（如 .git），按基准目录展开成绝对路径再比较
function Resolve-GitPath {
    param([string]$Base, [string]$Path)

    if ([System.IO.Path]::IsPathRooted($Path)) {
        return [System.IO.Path]::GetFullPath($Path)
    }
    return [System.IO.Path]::GetFullPath((Join-Path $Base $Path))
}

# #region 前置校验
$sourceRoot = [System.IO.Path]::GetFullPath((Read-GitOutput @('-C', $Source, 'rev-parse', '--show-toplevel')))
$targetRoot = [System.IO.Path]::GetFullPath((Read-GitOutput @('-C', $Target, 'rev-parse', '--show-toplevel')))

if ($sourceRoot -ieq $targetRoot) {
    throw "Source 与 Target 是同一个工作树：$sourceRoot"
}

# 同一个仓库的 worktree 共享 common dir；不共享说明 Source 与 Target 不是同一个仓库
$sourceCommon = Resolve-GitPath $sourceRoot (Read-GitOutput @('-C', $sourceRoot, 'rev-parse', '--git-common-dir'))
$targetCommon = Resolve-GitPath $targetRoot (Read-GitOutput @('-C', $targetRoot, 'rev-parse', '--git-common-dir'))
if ($sourceCommon -ine $targetCommon) {
    throw "Source 与 Target 不属于同一个仓库：$sourceRoot / $targetRoot"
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

$ahead = Read-GitOutput @('-C', $targetRoot, 'rev-list', '--count', "$targetBranch..$sourceHead")
if ($ahead -eq '0') {
    throw "没有可部署的内容：$sourceHead 没有领先目标分支 '$targetBranch' 的提交"
}
# #endregion

# #region 合并
& git -C $targetRoot merge --no-ff $sourceHead
if ($LASTEXITCODE -ne 0) {
    throw "合并失败（exit $LASTEXITCODE）。仓库可能处于冲突状态，由用户解决后重试"
}
# #endregion

$mergeCommit = Read-GitOutput @('-C', $targetRoot, 'log', '-1', '--format=%H')

Write-Output "Repo: $targetRoot"
Write-Output "Source commit: $sourceHead"
Write-Output "Target branch: $targetBranch"
Write-Output "Merge commit: $mergeCommit"
Write-Output ''
Write-Output '确认合并无误后，由用户执行清理：'
Write-Output ('  git -C "{0}" worktree remove --force "{1}"' -f $targetRoot, $sourceRoot)
