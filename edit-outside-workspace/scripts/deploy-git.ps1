#Requires -Version 7.0
<#
.SYNOPSIS
把 .scratch worktree 中的改动提交并合并回 workspace 外的 git 仓库。

.DESCRIPTION
提交 worktree 中全部改动（含未跟踪的新文件），再以 --no-ff 合并到仓库当前分支。
合并失败不做任何清理；成功后打印清理 worktree 与分支的命令，由用户决定是否执行。
#>
[CmdletBinding()]
param(
    # workspace 外的仓库根
    [Parameter(Mandatory)]
    [string]$Repo,

    # worktree 里的分支
    [Parameter(Mandatory)]
    [string]$Branch,

    # workspace 内的 worktree 路径
    [Parameter(Mandatory)]
    [string]$Worktree,

    # worktree 改动的提交消息
    [Parameter(Mandatory)]
    [string]$Message,

    # 仓库应处的分支；与执行时不一致则中止，防止合并到错误分支
    [string]$ExpectedBranch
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
$repoRoot = [System.IO.Path]::GetFullPath((Read-GitOutput @('-C', $Repo, 'rev-parse', '--show-toplevel')))
$worktreeRoot = [System.IO.Path]::GetFullPath((Read-GitOutput @('-C', $Worktree, 'rev-parse', '--show-toplevel')))

# 同一个仓库的 worktree 共享 common dir；不共享说明 Worktree 不属于 Repo
$repoCommon = Resolve-GitPath $repoRoot (Read-GitOutput @('-C', $repoRoot, 'rev-parse', '--git-common-dir'))
$worktreeCommon = Resolve-GitPath $worktreeRoot (Read-GitOutput @('-C', $worktreeRoot, 'rev-parse', '--git-common-dir'))
if ($repoCommon -ine $worktreeCommon) {
    throw "Worktree 不属于 Repo：$worktreeRoot"
}

$worktreeBranch = Read-GitOutput @('-C', $worktreeRoot, 'branch', '--show-current')
if ($worktreeBranch -ne $Branch) {
    throw "Worktree 当前分支是 '$worktreeBranch'，不是 '$Branch'"
}

$repoBranch = Read-GitOutput @('-C', $repoRoot, 'branch', '--show-current')
if ([string]::IsNullOrEmpty($repoBranch)) {
    throw 'Repo 处于 detached HEAD，无法确定合并目标'
}
if ($PSBoundParameters.ContainsKey('ExpectedBranch') -and $repoBranch -ne $ExpectedBranch) {
    throw "Repo 当前分支是 '$repoBranch'，与预期的 '$ExpectedBranch' 不一致；确认后再部署"
}

& git -C $repoRoot rev-parse --verify --quiet "refs/heads/$Branch" | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "分支不存在：$Branch"
}
# #endregion

# #region 提交 worktree 改动
Invoke-Git @('-C', $worktreeRoot, 'add', '-A')

& git -C $worktreeRoot diff --cached --quiet
if ($LASTEXITCODE -eq 1) {
    Invoke-Git @('-C', $worktreeRoot, 'commit', '--no-gpg-sign', '-m', $Message)
}
elseif ($LASTEXITCODE -eq 0) {
    # 没有可提交的改动时，分支上必须已有提交，否则没有可部署内容
    $ahead = Read-GitOutput @('-C', $repoRoot, 'rev-list', '--count', "$repoBranch..$Branch")
    if ($ahead -eq '0') {
        throw "Worktree 没有改动，也没有领先 $repoBranch 的提交，无需部署"
    }
    Write-Output 'Worktree 没有未提交改动，直接合并已有提交'
}
else {
    throw "git diff 失败（exit $LASTEXITCODE）"
}
# #endregion

# #region 合并
& git -C $repoRoot merge --no-ff $Branch
if ($LASTEXITCODE -ne 0) {
    throw "合并失败（exit $LASTEXITCODE）。仓库可能处于冲突状态，由用户解决后重试"
}
# #endregion

$mergeCommit = Read-GitOutput @('-C', $repoRoot, 'log', '-1', '--format=%H')

Write-Output "Repo: $repoRoot"
Write-Output "Merged branch: $Branch"
Write-Output "Target branch: $repoBranch"
Write-Output "Merge commit: $mergeCommit"
Write-Output ''
Write-Output '确认合并无误后，由用户执行清理：'
Write-Output ('  git -C "{0}" worktree remove --force "{1}"' -f $repoRoot, $worktreeRoot)
Write-Output ('  git -C "{0}" branch -d "{1}"' -f $repoRoot, $Branch)
