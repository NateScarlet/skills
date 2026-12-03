#Requires -Version 7.0
<#
.SYNOPSIS
验证 clone.ps1 与 deploy.ps1 的三条路由（自由文件 / git 仓库 / SSH 目标）及失败分支。

.DESCRIPTION
仓库、克隆与备份都建在 workspace 的 .scratch/tests-clone-deploy/run-<时间戳> 下，运行后保留；
文件模式的备份落在伪造工作区 fake-ws/.trash，不污染真实工作区的 .trash。
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$pwshExe = (Get-Process -Id $PID).Path
$skillDir = Split-Path -Parent $PSScriptRoot
$cloneScript = Join-Path $PSScriptRoot 'clone.ps1'
$deployScript = Join-Path $PSScriptRoot 'deploy.ps1'
$fetchScript = Join-Path $PSScriptRoot 'fetch-remote.ps1'
$makePatchScript = Join-Path $PSScriptRoot 'make-patch.ps1'
$applyScript = Join-Path $PSScriptRoot 'apply-remote.ps1'
$mockScriptDir = Join-Path $PSScriptRoot 'test-mocks'

$workspaceRoot = (& git -C $skillDir rev-parse --show-toplevel 2>$null | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrEmpty($workspaceRoot)) {
    throw "无法从技能目录定位 workspace：$skillDir"
}
$runRoot = Join-Path $workspaceRoot ('.scratch\tests-clone-deploy\run-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
New-Item -ItemType Directory -Force -Path $runRoot | Out-Null

# 伪造工作区：deploy-file 的备份目录由来源路径里的 .scratch 推导，这样备份只落在 run 目录
$fakeWorkspace = Join-Path $runRoot 'fake-ws'
New-Item -ItemType Directory -Force -Path $fakeWorkspace | Out-Null

$results = [System.Collections.Generic.List[object]]::new()

function Invoke-SkillScript {
    # CeilingDirectory 模拟不受 git 管理的目录树：run 目录整体位于 skills 仓库内，
    # 不设上限时脚本会把测试用的 Target 判定成 git 仓库
    param([string]$ScriptPath, [string[]]$Arguments, [string]$CeilingDirectory)

    $previousCeiling = $env:GIT_CEILING_DIRECTORIES
    $env:GIT_CEILING_DIRECTORIES = $CeilingDirectory
    try {
        $output = & $pwshExe -NoProfile -File $ScriptPath @Arguments 2>&1
        return [pscustomobject]@{
            ExitCode = $LASTEXITCODE
            Output   = ($output -join "`n")
        }
    }
    finally {
        $env:GIT_CEILING_DIRECTORIES = $previousCeiling
    }
}

function Read-GitOutput {
    param([string[]]$Arguments)

    $output = & git @Arguments 2>$null
    if ($LASTEXITCODE -ne 0) {
        throw "git 命令失败（exit $LASTEXITCODE）：git $($Arguments -join ' ')"
    }
    return ($output -join "`n").Trim()
}

function Assert-That {
    param([bool]$Condition, [string]$Message)

    if (-not $Condition) { throw $Message }
}

function Assert-Equal {
    param([string]$Actual, [string]$Expected, [string]$Label)

    if ($Actual -cne $Expected) {
        throw "$Label 不一致：期望 [$Expected]，实际 [$Actual]"
    }
}

function Assert-OutputContains {
    # 子进程输出会按控制台宽度换行（续行带 "|" 前缀，还可能带颜色转义），比较前去掉这些格式噪声
    param([string]$Output, [string]$Text)

    $compactOutput = $Output -replace "`e\[[0-9;]*[A-Za-z]", '' -replace '[\s|]', ''
    $compactText = $Text -replace '[\s|]', ''
    if (-not $compactOutput.Contains($compactText)) {
        throw "输出缺少 [$Text]：$Output"
    }
}

function New-TestRepo {
    param([string]$Path)

    & git init --quiet --initial-branch=main $Path 2>$null
    Assert-That ($LASTEXITCODE -eq 0) "git init 失败：$Path"
    & git -C $Path config user.name probe 2>$null
    & git -C $Path config user.email probe@example.com 2>$null
    Set-Content -LiteralPath (Join-Path $Path 'conf.txt') -Value 'v1' -Encoding utf8
    # 标记内容带上路径，避免两个测试仓库产生相同的提交哈希（会让「不相关仓库」用例失真）
    Set-Content -LiteralPath (Join-Path $Path 'marker.txt') -Value $Path -Encoding utf8
    & git -C $Path add -A 2>$null
    & git -C $Path commit --quiet --no-gpg-sign -m 'init' 2>$null
    Assert-That ($LASTEXITCODE -eq 0) "初始提交失败：$Path"
}

function New-ScratchCase {
    param([string]$Name)

    $caseDir = Join-Path $fakeWorkspace ".scratch\$Name"
    New-Item -ItemType Directory -Force -Path $caseDir | Out-Null
    return $caseDir
}

function Write-CloneCommit {
    param([string]$ClonePath, [string]$Content)

    Set-Content -LiteralPath (Join-Path $ClonePath 'conf.txt') -Value $Content -Encoding utf8
    & git -C $ClonePath switch --quiet -c ("agent/$([System.IO.Path]::GetFileName($ClonePath))") 2>$null
    Assert-That ($LASTEXITCODE -eq 0) "在克隆里建工作分支失败：$ClonePath"
    & git -C $ClonePath commit --quiet --no-gpg-sign -am "update conf" 2>$null
    Assert-That ($LASTEXITCODE -eq 0) "在克隆里提交失败：$ClonePath"
}

function New-FakeRemoteBin {
    # 在用例目录生成 ssh/scp 的 .cmd 包装，转发到 test-mocks 里的 PowerShell 替身
    param([string]$CaseDir)

    $binDir = Join-Path $CaseDir 'fake-bin'
    New-Item -ItemType Directory -Force -Path $binDir | Out-Null
    foreach ($name in @('ssh', 'scp')) {
        $mockScript = Join-Path $mockScriptDir ("mock-$name.ps1")
        $wrapper = @(
            '@echo off'
            ('"' + $pwshExe + '" -NoProfile -File "' + $mockScript + '" %*')
        )
        Set-Content -LiteralPath (Join-Path $binDir "$name.cmd") -Value ($wrapper -join "`r`n") -Encoding ascii
    }
    return $binDir
}

function Invoke-RemoteScript {
    # 让脚本里的 ssh/scp 命中替身，并把远端路径映射到当前用例的 fake-remote
    param([string]$ScriptPath, [string[]]$Arguments, [string]$CaseDir, [string]$FakeRemote)

    $binDir = New-FakeRemoteBin -CaseDir $CaseDir
    $previousPath = $env:Path
    $previousRemote = $env:MOCK_REMOTE_ROOT
    $env:Path = "$binDir;$previousPath"
    $env:MOCK_REMOTE_ROOT = $FakeRemote
    try {
        return Invoke-SkillScript $ScriptPath $Arguments -CeilingDirectory $runRoot
    }
    finally {
        $env:Path = $previousPath
        $env:MOCK_REMOTE_ROOT = $previousRemote
    }
}

function New-FakeRemote {
    param([string]$CaseDir)

    $root = Join-Path $CaseDir 'fake-remote'
    New-Item -ItemType Directory -Force -Path $root | Out-Null
    return $root
}

function Set-FakeRemoteFile {
    # 把 POSIX 路径写到 fake-remote 下，返回对应的本地路径
    param([string]$FakeRemote, [string]$PosixPath, [string]$Content)

    $localPath = Join-Path $FakeRemote ($PosixPath.TrimStart('/').Replace('/', [System.IO.Path]::DirectorySeparatorChar))
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $localPath) | Out-Null
    Set-Content -LiteralPath $localPath -Value $Content -Encoding utf8NoBOM
    return $localPath
}

function Get-FakeRemotePath {
    param([string]$FakeRemote, [string]$PosixPath)

    return Join-Path $FakeRemote ($PosixPath.TrimStart('/').Replace('/', [System.IO.Path]::DirectorySeparatorChar))
}

function Test-Case {
    param([string]$Name, [scriptblock]$Body)

    try {
        & $Body
        $results.Add([pscustomobject]@{ Name = $Name; Ok = $true; Detail = '' })
        Write-Output "PASS  $Name"
    }
    catch {
        $results.Add([pscustomobject]@{ Name = $Name; Ok = $false; Detail = $_.Exception.Message })
        Write-Output "FAIL  $Name"
        Write-Output "      $($_.Exception.Message)"
    }
}

# #region clone.ps1
Test-Case 'clone-copies-free-file' {
    $caseDir = New-ScratchCase 'clone-free-file'
    $source = Join-Path $caseDir 'source.txt'
    Set-Content -LiteralPath $source -Value 'hello' -Encoding utf8
    $target = Join-Path $caseDir 'sub\copy.txt'

    $result = Invoke-SkillScript $cloneScript @('-Source', $source, '-Target', $target) -CeilingDirectory $runRoot
    Assert-Equal ([string]$result.ExitCode) '0' '退出码'
    Assert-That (Test-Path -LiteralPath $target -PathType Leaf) '副本文件不存在'
    Assert-Equal (Get-Content -LiteralPath $target -Raw) (Get-Content -LiteralPath $source -Raw) '副本内容'
    Assert-OutputContains -Output $result.Output -Text 'Mode: file'
}

Test-Case 'clone-rejects-existing-target' {
    $caseDir = New-ScratchCase 'clone-existing-target'
    $source = Join-Path $caseDir 'source.txt'
    Set-Content -LiteralPath $source -Value 'hello' -Encoding utf8
    $target = Join-Path $caseDir 'copy.txt'
    Set-Content -LiteralPath $target -Value 'occupied' -Encoding utf8

    $result = Invoke-SkillScript $cloneScript @('-Source', $source, '-Target', $target) -CeilingDirectory $runRoot
    Assert-That ($result.ExitCode -ne 0) 'Target 已存在时应当失败'
    Assert-Equal ((Get-Content -LiteralPath $target -Raw).Trim()) 'occupied' '已存在的 Target 不应被改写'
}

Test-Case 'clone-copies-git-repo-with-full-history' {
    $caseDir = New-ScratchCase 'clone-repo'
    $repo = Join-Path $runRoot 'repos\clone-repo'
    New-TestRepo $repo
    Set-Content -LiteralPath (Join-Path $repo 'conf.txt') -Value 'v2' -Encoding utf8
    & git -C $repo commit --quiet --no-gpg-sign -am 'second' 2>$null
    $clone = Join-Path $caseDir 'clone'

    $result = Invoke-SkillScript $cloneScript @('-Source', $repo, '-Target', $clone)
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-OutputContains -Output $result.Output -Text 'Mode: git'
    # 纯文件复制保留完整 .git，不再存在浅克隆边界
    Assert-Equal (Read-GitOutput @('-C', $clone, 'rev-parse', '--is-shallow-repository')) 'false' '不应是浅克隆'
    Assert-Equal (Read-GitOutput @('-C', $clone, 'rev-list', '--count', 'HEAD')) '2' '副本历史长度'
    Assert-Equal (Read-GitOutput @('-C', $clone, 'branch', '--show-current')) 'main' '副本检出的分支'
    Assert-Equal (Read-GitOutput @('-C', $clone, 'status', '--porcelain')) '' '副本工作树应当干净'
    Assert-OutputContains -Output $result.Output -Text ('Work path: ' + $clone)
}

Test-Case 'clone-file-inside-repo-clones-repo' {
    $caseDir = New-ScratchCase 'clone-file-in-repo'
    $repo = Join-Path $runRoot 'repos\clone-file-in-repo'
    New-TestRepo $repo
    $clone = Join-Path $caseDir 'clone'

    $result = Invoke-SkillScript $cloneScript @('-Source', (Join-Path $repo 'conf.txt'), '-Target', $clone)
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-Equal (Read-GitOutput @('-C', $clone, 'rev-parse', '--is-shallow-repository')) 'false' '不应是浅克隆'
    Assert-Equal (Read-GitOutput @('-C', $clone, 'status', '--porcelain')) '' '副本工作树应当干净'
    Assert-OutputContains -Output $result.Output -Text ('Work path: ' + (Join-Path $clone 'conf.txt'))
}

Test-Case 'clone-rejects-non-git-directory' {
    $caseDir = New-ScratchCase 'clone-non-git-dir'
    $sourceDir = Join-Path $caseDir 'plain'
    New-Item -ItemType Directory -Force -Path $sourceDir | Out-Null

    $result = Invoke-SkillScript $cloneScript @('-Source', $sourceDir, '-Target', (Join-Path $caseDir 'clone')) -CeilingDirectory $runRoot
    Assert-That ($result.ExitCode -ne 0) '非 git 目录应当失败'
    Assert-OutputContains -Output $result.Output -Text '不受 git 管理'
}

Test-Case 'clone-copies-only-committed-content' {
    $caseDir = New-ScratchCase 'clone-normalize'
    $repo = Join-Path $runRoot 'repos\clone-normalize'
    New-TestRepo $repo
    # 来源工作树制造未提交改动与未跟踪文件，副本不应把它们带进去
    Set-Content -LiteralPath (Join-Path $repo 'conf.txt') -Value 'uncommitted' -Encoding utf8
    Set-Content -LiteralPath (Join-Path $repo 'untracked.tmp') -Value 'junk' -Encoding utf8
    $clone = Join-Path $caseDir 'clone'

    $result = Invoke-SkillScript $cloneScript @('-Source', $repo, '-Target', $clone)
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-Equal ((Get-Content -LiteralPath (Join-Path $clone 'conf.txt') -Raw).Trim()) 'v1' '副本应取 HEAD 内容而非未提交改动'
    Assert-That (-not (Test-Path -LiteralPath (Join-Path $clone 'untracked.tmp'))) '副本不应含未跟踪文件'
    Assert-Equal (Read-GitOutput @('-C', $clone, 'status', '--porcelain')) '' '副本工作树应当干净'
}

Test-Case 'clone-works-when-git-clone-is-unavailable' {
    $caseDir = New-ScratchCase 'clone-no-clone-subcommand'
    $repo = Join-Path $runRoot 'repos\clone-no-clone-subcommand'
    New-TestRepo $repo
    $clone = Join-Path $caseDir 'clone'

    # 代理 git：拒绝 clone 子命令，其余转发给真实 git。模拟沙箱里 git clone 无法 spawn upload-pack/sh.exe 的情形
    $gitDir = Join-Path $caseDir 'fake-bin'
    New-Item -ItemType Directory -Force -Path $gitDir | Out-Null
    $realGit = (Get-Command git).Source
    $wrapperLines = @(
        '@echo off'
        'if /I "%~1"=="clone" (echo git clone is unavailable & exit /b 1)'
        ('"' + $realGit + '" %*')
    )
    Set-Content -LiteralPath (Join-Path $gitDir 'git.cmd') -Value ($wrapperLines -join "`r`n") -Encoding ascii

    $previousPath = $env:Path
    $env:Path = "$gitDir;$previousPath"
    try {
        $result = Invoke-SkillScript $cloneScript @('-Source', $repo, '-Target', $clone)
    }
    finally {
        $env:Path = $previousPath
    }
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-OutputContains -Output $result.Output -Text 'Mode: git'
    Assert-Equal (Read-GitOutput @('-C', $clone, 'status', '--porcelain')) '' '副本工作树应当干净'
}
# #endregion

# #region deploy.ps1 - 文件模式
Test-Case 'deploy-file-backups-and-overwrites' {
    $caseDir = New-ScratchCase 'deploy-file'
    $target = Join-Path $fakeWorkspace 'original.txt'
    Set-Content -LiteralPath $target -Value 'original' -Encoding utf8
    $source = Join-Path $caseDir 'original.txt'
    Set-Content -LiteralPath $source -Value 'updated' -Encoding utf8

    $result = Invoke-SkillScript $deployScript @('-Source', $source, '-Target', $target) -CeilingDirectory $runRoot
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-OutputContains -Output $result.Output -Text 'Mode: file'
    Assert-Equal ((Get-Content -LiteralPath $target -Raw).Trim()) 'updated' '部署后内容'
    $backups = @(Get-ChildItem -LiteralPath (Join-Path $fakeWorkspace '.trash') -File)
    Assert-Equal ([string]$backups.Count) '1' '备份文件数量'
    Assert-Equal ((Get-Content -LiteralPath $backups[0].FullName -Raw).Trim()) 'original' '备份内容'
    Assert-OutputContains -Output $result.Output -Text $backups[0].Name
}

Test-Case 'deploy-file-creates-missing-target' {
    $caseDir = New-ScratchCase 'deploy-file-new'
    $target = Join-Path $fakeWorkspace 'created.txt'
    $source = Join-Path $caseDir 'created.txt'
    Set-Content -LiteralPath $source -Value 'brand new' -Encoding utf8

    $result = Invoke-SkillScript $deployScript @('-Source', $source, '-Target', $target) -CeilingDirectory $runRoot
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-Equal ((Get-Content -LiteralPath $target -Raw).Trim()) 'brand new' '新建内容'
    Assert-OutputContains -Output $result.Output -Text 'Backup: none'
}

Test-Case 'deploy-file-rejects-source-outside-scratch' {
    # run 目录本身在 .scratch 下，这里用系统临时目录充当「不在 .scratch 下」的来源
    $caseDir = Join-Path ([System.IO.Path]::GetTempPath()) ('deploy-stray-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Force -Path $caseDir | Out-Null
    $source = Join-Path $caseDir 'stray.txt'
    Set-Content -LiteralPath $source -Value 'x' -Encoding utf8
    $target = Join-Path $fakeWorkspace 'stray-target.txt'
    Set-Content -LiteralPath $target -Value 'keep' -Encoding utf8

    $result = Invoke-SkillScript $deployScript @('-Source', $source, '-Target', $target) -CeilingDirectory $runRoot
    Assert-That ($result.ExitCode -ne 0) '来源不在 .scratch 下时应当失败'
    Assert-Equal ((Get-Content -LiteralPath $target -Raw).Trim()) 'keep' '失败的部署不应改动目标'
}
# #endregion

# #region deploy.ps1 - git 模式
Test-Case 'deploy-git-merges-clone-commit' {
    $caseDir = New-ScratchCase 'deploy-git'
    $repo = Join-Path $runRoot 'repos\deploy-git'
    New-TestRepo $repo
    $clone = Join-Path $caseDir 'clone'
    $cloneResult = Invoke-SkillScript $cloneScript @('-Source', $repo, '-Target', $clone)
    Assert-Equal ([string]$cloneResult.ExitCode) '0' "克隆失败：$($cloneResult.Output)"
    Write-CloneCommit -ClonePath $clone -Content 'deployed'
    $sourceHead = Read-GitOutput @('-C', $clone, 'rev-parse', 'HEAD')

    $result = Invoke-SkillScript $deployScript @('-Source', $clone, '-Target', $repo)
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-OutputContains -Output $result.Output -Text 'Mode: git'
    $parents = (Read-GitOutput @('-C', $repo, 'log', '-1', '--format=%P')) -split '\s+'
    Assert-Equal ([string]$parents.Count) '2' '合并提交的父提交数量'
    Assert-Equal $parents[1] $sourceHead '合并提交的第二父提交'
    Assert-Equal ((Get-Content -LiteralPath (Join-Path $repo 'conf.txt') -Raw).Trim()) 'deployed' '目标工作树内容'
    Assert-Equal (Read-GitOutput @('-C', $repo, 'status', '--porcelain')) '' '目标工作树应当干净'
    Assert-Equal (Read-GitOutput @('-C', $repo, 'rev-parse', '--is-shallow-repository')) 'false' '目标仓库不应变成浅仓库'
    Assert-OutputContains -Output $result.Output -Text $sourceHead
}

Test-Case 'deploy-git-rejects-nothing-to-deploy' {
    $caseDir = New-ScratchCase 'deploy-git-empty'
    $repo = Join-Path $runRoot 'repos\deploy-git-empty'
    New-TestRepo $repo
    $clone = Join-Path $caseDir 'clone'
    $cloneResult = Invoke-SkillScript $cloneScript @('-Source', $repo, '-Target', $clone)
    Assert-Equal ([string]$cloneResult.ExitCode) '0' "克隆失败：$($cloneResult.Output)"
    $headBefore = Read-GitOutput @('-C', $repo, 'rev-parse', 'HEAD')

    $result = Invoke-SkillScript $deployScript @('-Source', $clone, '-Target', $repo)
    Assert-That ($result.ExitCode -ne 0) '没有新提交时应当失败'
    Assert-OutputContains -Output $result.Output -Text '没有可部署的内容'
    Assert-Equal (Read-GitOutput @('-C', $repo, 'rev-parse', 'HEAD')) $headBefore '目标 HEAD 不应变化'
}

Test-Case 'deploy-git-rejects-dirty-source' {
    $caseDir = New-ScratchCase 'deploy-git-dirty'
    $repo = Join-Path $runRoot 'repos\deploy-git-dirty'
    New-TestRepo $repo
    $clone = Join-Path $caseDir 'clone'
    $cloneResult = Invoke-SkillScript $cloneScript @('-Source', $repo, '-Target', $clone)
    Assert-Equal ([string]$cloneResult.ExitCode) '0' "克隆失败：$($cloneResult.Output)"
    Write-CloneCommit -ClonePath $clone -Content 'committed'
    Set-Content -LiteralPath (Join-Path $clone 'conf.txt') -Value 'uncommitted' -Encoding utf8
    $headBefore = Read-GitOutput @('-C', $repo, 'rev-parse', 'HEAD')

    $result = Invoke-SkillScript $deployScript @('-Source', $clone, '-Target', $repo)
    Assert-That ($result.ExitCode -ne 0) '来源有未提交改动时应当失败'
    Assert-OutputContains -Output $result.Output -Text '未提交'
    Assert-Equal (Read-GitOutput @('-C', $repo, 'rev-parse', 'HEAD')) $headBefore '目标 HEAD 不应变化'
}

Test-Case 'deploy-git-rejects-detached-target' {
    $caseDir = New-ScratchCase 'deploy-git-detached'
    $repo = Join-Path $runRoot 'repos\deploy-git-detached'
    New-TestRepo $repo
    $clone = Join-Path $caseDir 'clone'
    $cloneResult = Invoke-SkillScript $cloneScript @('-Source', $repo, '-Target', $clone)
    Assert-Equal ([string]$cloneResult.ExitCode) '0' "克隆失败：$($cloneResult.Output)"
    Write-CloneCommit -ClonePath $clone -Content 'deployed'
    & git -C $repo checkout --quiet --detach HEAD 2>$null
    Assert-That ($LASTEXITCODE -eq 0) '目标仓库切到 detached HEAD 失败'
    $headBefore = Read-GitOutput @('-C', $repo, 'rev-parse', 'HEAD')

    $result = Invoke-SkillScript $deployScript @('-Source', $clone, '-Target', $repo)
    Assert-That ($result.ExitCode -ne 0) '目标处于 detached HEAD 时应当失败'
    Assert-OutputContains -Output $result.Output -Text 'detached'
    Assert-Equal (Read-GitOutput @('-C', $repo, 'rev-parse', 'HEAD')) $headBefore '目标 HEAD 不应变化'
}

Test-Case 'deploy-git-merges-when-target-advanced' {
    $caseDir = New-ScratchCase 'deploy-git-advanced'
    $repo = Join-Path $runRoot 'repos\deploy-git-advanced'
    New-TestRepo $repo
    $clone = Join-Path $caseDir 'clone'
    $cloneResult = Invoke-SkillScript $cloneScript @('-Source', $repo, '-Target', $clone)
    Assert-Equal ([string]$cloneResult.ExitCode) '0' "克隆失败：$($cloneResult.Output)"
    Write-CloneCommit -ClonePath $clone -Content 'from clone'
    Set-Content -LiteralPath (Join-Path $repo 'other.txt') -Value 'from repo' -Encoding utf8
    & git -C $repo add -A 2>$null
    & git -C $repo commit --quiet --no-gpg-sign -m 'repo advanced' 2>$null

    $result = Invoke-SkillScript $deployScript @('-Source', $clone, '-Target', $repo)
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-Equal ((Get-Content -LiteralPath (Join-Path $repo 'conf.txt') -Raw).Trim()) 'from clone' '克隆改动落地'
    Assert-Equal ((Get-Content -LiteralPath (Join-Path $repo 'other.txt') -Raw).Trim()) 'from repo' '目标原有改动保留'
    $parents = (Read-GitOutput @('-C', $repo, 'log', '-1', '--format=%P')) -split '\s+'
    Assert-Equal ([string]$parents.Count) '2' '合并提交的父提交数量'
}

Test-Case 'deploy-git-routes-file-target-inside-repo' {
    $caseDir = New-ScratchCase 'deploy-git-file-target'
    $repo = Join-Path $runRoot 'repos\deploy-git-file-target'
    New-TestRepo $repo
    $clone = Join-Path $caseDir 'clone'
    $cloneResult = Invoke-SkillScript $cloneScript @('-Source', (Join-Path $repo 'conf.txt'), '-Target', $clone)
    Assert-Equal ([string]$cloneResult.ExitCode) '0' "克隆失败：$($cloneResult.Output)"
    Write-CloneCommit -ClonePath $clone -Content 'edited in clone'

    $result = Invoke-SkillScript $deployScript @('-Source', $clone, '-Target', (Join-Path $repo 'conf.txt'))
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-OutputContains -Output $result.Output -Text 'Mode: git'
    Assert-Equal ((Get-Content -LiteralPath (Join-Path $repo 'conf.txt') -Raw).Trim()) 'edited in clone' '目标文件内容'
    $parents = (Read-GitOutput @('-C', $repo, 'log', '-1', '--format=%P')) -split '\s+'
    Assert-Equal ([string]$parents.Count) '2' '合并提交的父提交数量'
}

Test-Case 'deploy-git-rejects-unrelated-source' {
    $caseDir = New-ScratchCase 'deploy-git-unrelated'
    $targetRepo = Join-Path $runRoot 'repos\deploy-git-unrelated-target'
    $sourceRepo = Join-Path $runRoot 'repos\deploy-git-unrelated-source'
    New-TestRepo $targetRepo
    New-TestRepo $sourceRepo
    $clone = Join-Path $caseDir 'clone'
    $cloneResult = Invoke-SkillScript $cloneScript @('-Source', $sourceRepo, '-Target', $clone)
    Assert-Equal ([string]$cloneResult.ExitCode) '0' "克隆失败：$($cloneResult.Output)"
    Write-CloneCommit -ClonePath $clone -Content 'unrelated'
    $headBefore = Read-GitOutput @('-C', $targetRepo, 'rev-parse', 'HEAD')

    $result = Invoke-SkillScript $deployScript @('-Source', $clone, '-Target', $targetRepo)
    Assert-That ($result.ExitCode -ne 0) '来源与目标不相关时应当失败'
    # 首次 fetch 可能被 git 以浅克隆边界不可更新的理由拒绝，第二次才会走到共同历史校验
    $retry = Invoke-SkillScript $deployScript @('-Source', $clone, '-Target', $targetRepo)
    Assert-That ($retry.ExitCode -ne 0) '重试仍应失败'
    Assert-OutputContains -Output $retry.Output -Text '共同历史'
    Assert-Equal (Read-GitOutput @('-C', $targetRepo, 'rev-parse', 'HEAD')) $headBefore '目标 HEAD 不应变化'
}

Test-Case 'deploy-git-reports-merge-conflict' {
    $caseDir = New-ScratchCase 'deploy-git-conflict'
    $repo = Join-Path $runRoot 'repos\deploy-git-conflict'
    New-TestRepo $repo
    $clone = Join-Path $caseDir 'clone'
    $cloneResult = Invoke-SkillScript $cloneScript @('-Source', $repo, '-Target', $clone)
    Assert-Equal ([string]$cloneResult.ExitCode) '0' "克隆失败：$($cloneResult.Output)"
    Write-CloneCommit -ClonePath $clone -Content 'from clone'
    # 目标仓库同时改同一个文件，合并必然冲突
    Set-Content -LiteralPath (Join-Path $repo 'conf.txt') -Value 'from repo' -Encoding utf8
    & git -C $repo commit --quiet --no-gpg-sign -am 'repo edit' 2>$null
    $headBefore = Read-GitOutput @('-C', $repo, 'rev-parse', 'HEAD')
    $targetDir = Read-GitOutput @('-C', $repo, 'rev-parse', '--absolute-git-dir')

    $result = Invoke-SkillScript $deployScript @('-Source', $clone, '-Target', $repo)
    Assert-That ($result.ExitCode -ne 0) '合并冲突时应当失败'
    Assert-OutputContains -Output $result.Output -Text '冲突'
    Assert-OutputContains -Output $result.Output -Text 'merge --abort'
    Assert-Equal (Read-GitOutput @('-C', $repo, 'rev-parse', 'HEAD')) $headBefore '冲突时目标 HEAD 不应前进'
    Assert-That (Test-Path -LiteralPath (Join-Path $targetDir 'MERGE_HEAD')) '冲突现场应留给用户处理'
}
# #endregion

# #region SSH 目标：fetch-remote / make-patch / apply-remote
Test-Case 'remote-fetch-file-creates-baseline' {
    $caseDir = New-ScratchCase 'remote-fetch-file'
    $fakeRemote = New-FakeRemote $caseDir
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/app/conf.txt' -Content 'v1' | Out-Null
    $target = Join-Path $caseDir 'copy'

    $result = Invoke-RemoteScript $fetchScript @('-Host', 'probe@host', '-RemotePath', '/srv/app/conf.txt', '-Target', $target) -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-OutputContains -Output $result.Output -Text 'Mode: ssh-file'
    Assert-OutputContains -Output $result.Output -Text 'Apply root: /srv/app'
    Assert-OutputContains -Output $result.Output -Text ('Work path: ' + (Join-Path $target 'conf.txt'))
    Assert-Equal ((Get-Content -LiteralPath (Join-Path $target 'conf.txt') -Raw).Trim()) 'v1' '副本内容'
    Assert-Equal (Read-GitOutput @('-C', $target, 'status', '--porcelain')) '' '基线副本应当干净'
    Assert-Equal (Read-GitOutput @('-C', $target, 'rev-list', '--count', 'HEAD')) '1' '基线提交数'
}

Test-Case 'remote-fetch-dir-creates-baseline' {
    $caseDir = New-ScratchCase 'remote-fetch-dir'
    $fakeRemote = New-FakeRemote $caseDir
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/site/index.html' -Content '<h1>hi</h1>' | Out-Null
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/site/css/site.css' -Content 'body{}' | Out-Null
    $target = Join-Path $caseDir 'copy'
    $copy = Join-Path $target 'site'

    $result = Invoke-RemoteScript $fetchScript @('-Host', 'probe@host', '-RemotePath', '/srv/site', '-Target', $target) -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-OutputContains -Output $result.Output -Text 'Mode: ssh-dir'
    Assert-OutputContains -Output $result.Output -Text 'Apply root: /srv/site'
    Assert-OutputContains -Output $result.Output -Text ('Git root: ' + $copy)
    Assert-OutputContains -Output $result.Output -Text ('Work path: ' + $copy)
    Assert-Equal ((Get-Content -LiteralPath (Join-Path $copy 'index.html') -Raw).Trim()) '<h1>hi</h1>' '首页内容'
    Assert-Equal ((Get-Content -LiteralPath (Join-Path $copy 'css\site.css') -Raw).Trim()) 'body{}' '样式内容'
    Assert-Equal (Read-GitOutput @('-C', $copy, 'status', '--porcelain')) '' '基线副本应当干净'
    Assert-Equal (Read-GitOutput @('-C', $copy, 'rev-list', '--count', 'HEAD')) '1' '基线提交数'
}

Test-Case 'remote-fetch-rejects-missing-path' {
    $caseDir = New-ScratchCase 'remote-fetch-missing'
    $fakeRemote = New-FakeRemote $caseDir
    $target = Join-Path $caseDir 'copy'

    $result = Invoke-RemoteScript $fetchScript @('-Host', 'probe@host', '-RemotePath', '/srv/missing', '-Target', $target) -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-That ($result.ExitCode -ne 0) '远端路径不存在时应当失败'
    Assert-OutputContains -Output $result.Output -Text '不存在'
    Assert-That (-not (Test-Path -LiteralPath $target)) '失败时不应留下 Target'
}

Test-Case 'remote-fetch-rejects-existing-target' {
    $caseDir = New-ScratchCase 'remote-fetch-existing-target'
    $fakeRemote = New-FakeRemote $caseDir
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/app/conf.txt' -Content 'v1' | Out-Null
    $target = Join-Path $caseDir 'copy'
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    Set-Content -LiteralPath (Join-Path $target 'keep.txt') -Value 'keep' -Encoding utf8

    $result = Invoke-RemoteScript $fetchScript @('-Host', 'probe@host', '-RemotePath', '/srv/app/conf.txt', '-Target', $target) -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-That ($result.ExitCode -ne 0) 'Target 已存在时应当失败'
    Assert-OutputContains -Output $result.Output -Text 'Target 已存在'
    Assert-Equal ((Get-Content -LiteralPath (Join-Path $target 'keep.txt') -Raw).Trim()) 'keep' '已存在的 Target 不应被改写'
}

Test-Case 'make-patch-includes-tracked-and-new-files' {
    $caseDir = New-ScratchCase 'make-patch'
    $repo = Join-Path $runRoot 'repos\make-patch'
    New-TestRepo $repo
    Set-Content -LiteralPath (Join-Path $repo 'conf.txt') -Value 'v2' -Encoding utf8
    Set-Content -LiteralPath (Join-Path $repo 'extra.txt') -Value 'added' -Encoding utf8
    $patchPath = Join-Path $caseDir 'changes.patch'

    $result = Invoke-SkillScript $makePatchScript @('-Source', $repo, '-Patch', $patchPath)
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-That (Test-Path -LiteralPath $patchPath -PathType Leaf) '补丁文件不存在'
    $patchText = Get-Content -LiteralPath $patchPath -Raw
    Assert-That ($patchText.Contains('diff --git a/conf.txt b/conf.txt')) '补丁应包含已跟踪文件的修改'
    Assert-That ($patchText.Contains('new file mode')) '补丁应包含新增文件'
    Assert-That ($patchText.Contains('extra.txt')) '补丁应包含新增文件路径'
    Assert-OutputContains -Output $result.Output -Text 'Files: 2'
    Assert-OutputContains -Output $result.Output -Text 'Baseline:'
}

Test-Case 'make-patch-rejects-no-changes' {
    $caseDir = New-ScratchCase 'make-patch-empty'
    $repo = Join-Path $runRoot 'repos\make-patch-empty'
    New-TestRepo $repo
    $patchPath = Join-Path $caseDir 'changes.patch'

    $result = Invoke-SkillScript $makePatchScript @('-Source', $repo, '-Patch', $patchPath)
    Assert-That ($result.ExitCode -ne 0) '没有改动时应当失败'
    Assert-OutputContains -Output $result.Output -Text '没有改动'
    Assert-That (-not (Test-Path -LiteralPath $patchPath)) '失败时不应留下空补丁'
}

Test-Case 'apply-remote-applies-after-check' {
    $caseDir = New-ScratchCase 'remote-apply'
    $repo = Join-Path $runRoot 'repos\remote-apply'
    New-TestRepo $repo
    Set-Content -LiteralPath (Join-Path $repo 'conf.txt') -Value 'v2' -Encoding utf8
    Set-Content -LiteralPath (Join-Path $repo 'extra.txt') -Value 'added' -Encoding utf8
    $patchPath = Join-Path $caseDir 'changes.patch'
    $makeResult = Invoke-SkillScript $makePatchScript @('-Source', $repo, '-Patch', $patchPath)
    Assert-Equal ([string]$makeResult.ExitCode) '0' "生成补丁失败：$($makeResult.Output)"

    $fakeRemote = New-FakeRemote $caseDir
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/app/conf.txt' -Content 'v1' | Out-Null

    $result = Invoke-RemoteScript $applyScript @('-Host', 'probe@host', '-RemoteRoot', '/srv/app', '-Patch', $patchPath) -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-OutputContains -Output $result.Output -Text 'Mode: ssh-apply'
    Assert-OutputContains -Output $result.Output -Text 'Remote patch: /tmp/'
    Assert-Equal ((Get-Content -LiteralPath (Get-FakeRemotePath -FakeRemote $fakeRemote -PosixPath '/srv/app/conf.txt') -Raw).Trim()) 'v2' '远端文件应已更新'
    Assert-Equal ((Get-Content -LiteralPath (Get-FakeRemotePath -FakeRemote $fakeRemote -PosixPath '/srv/app/extra.txt') -Raw).Trim()) 'added' '远端新增文件应已创建'
}

Test-Case 'apply-remote-rejects-check-failure' {
    $caseDir = New-ScratchCase 'remote-apply-drift'
    $repo = Join-Path $runRoot 'repos\remote-apply-drift'
    New-TestRepo $repo
    Set-Content -LiteralPath (Join-Path $repo 'conf.txt') -Value 'v2' -Encoding utf8
    $patchPath = Join-Path $caseDir 'changes.patch'
    $makeResult = Invoke-SkillScript $makePatchScript @('-Source', $repo, '-Patch', $patchPath)
    Assert-Equal ([string]$makeResult.ExitCode) '0' "生成补丁失败：$($makeResult.Output)"

    $fakeRemote = New-FakeRemote $caseDir
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/app/conf.txt' -Content 'drifted' | Out-Null

    $result = Invoke-RemoteScript $applyScript @('-Host', 'probe@host', '-RemoteRoot', '/srv/app', '-Patch', $patchPath) -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-That ($result.ExitCode -ne 0) '--check 不通过时应失败'
    Assert-OutputContains -Output $result.Output -Text '远端未改动'
    Assert-Equal ((Get-Content -LiteralPath (Get-FakeRemotePath -FakeRemote $fakeRemote -PosixPath '/srv/app/conf.txt') -Raw).Trim()) 'drifted' 'check 失败时远端不应被改动'
}

Test-Case 'apply-remote-whatif-prints-plan' {
    $caseDir = New-ScratchCase 'remote-apply-whatif'
    $repo = Join-Path $runRoot 'repos\remote-apply-whatif'
    New-TestRepo $repo
    Set-Content -LiteralPath (Join-Path $repo 'conf.txt') -Value 'v2' -Encoding utf8
    $patchPath = Join-Path $caseDir 'changes.patch'
    $makeResult = Invoke-SkillScript $makePatchScript @('-Source', $repo, '-Patch', $patchPath)
    Assert-Equal ([string]$makeResult.ExitCode) '0' "生成补丁失败：$($makeResult.Output)"

    $fakeRemote = New-FakeRemote $caseDir
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/app/conf.txt' -Content 'v1' | Out-Null

    $result = Invoke-RemoteScript $applyScript @('-Host', 'probe@host', '-RemoteRoot', '/srv/app', '-Patch', $patchPath, '-WhatIf') -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-OutputContains -Output $result.Output -Text 'git apply --check'
    Assert-Equal ((Get-Content -LiteralPath (Get-FakeRemotePath -FakeRemote $fakeRemote -PosixPath '/srv/app/conf.txt') -Raw).Trim()) 'v1' 'WhatIf 不应改动远端'
    Assert-That (-not (Test-Path -LiteralPath (Get-FakeRemotePath -FakeRemote $fakeRemote -PosixPath '/tmp'))) 'WhatIf 不应上传补丁'
}
# #endregion

# #region SSH 路由：clone.ps1 / deploy.ps1 直接接受 ssh://
Test-Case 'clone-routes-ssh-file' {
    $caseDir = New-ScratchCase 'clone-ssh-file'
    $fakeRemote = New-FakeRemote $caseDir
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/app/conf.txt' -Content 'v1' | Out-Null
    $target = Join-Path $caseDir 'copy'

    $result = Invoke-RemoteScript $cloneScript @('-Source', 'ssh://probe@host/srv/app/conf.txt', '-Target', $target) -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-OutputContains -Output $result.Output -Text 'Mode: ssh-file'
    Assert-OutputContains -Output $result.Output -Text 'Apply root: /srv/app'
    Assert-Equal ((Get-Content -LiteralPath (Join-Path $target 'conf.txt') -Raw).Trim()) 'v1' '副本内容'
    Assert-Equal (Read-GitOutput @('-C', $target, 'rev-list', '--count', 'HEAD')) '1' '基线提交数'
}

Test-Case 'clone-routes-ssh-dir-with-port' {
    $caseDir = New-ScratchCase 'clone-ssh-dir-port'
    $fakeRemote = New-FakeRemote $caseDir
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/site/index.html' -Content '<h1>hi</h1>' | Out-Null
    $target = Join-Path $caseDir 'copy'
    $copy = Join-Path $target 'site'

    $result = Invoke-RemoteScript $cloneScript @('-Source', 'ssh://probe@host:2222/srv/site', '-Target', $target) -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-OutputContains -Output $result.Output -Text 'Mode: ssh-dir'
    Assert-OutputContains -Output $result.Output -Text ('Work path: ' + $copy)
    Assert-Equal ((Get-Content -LiteralPath (Join-Path $copy 'index.html') -Raw).Trim()) '<h1>hi</h1>' '副本内容'
}

Test-Case 'clone-rejects-ssh-uri-without-host' {
    $caseDir = New-ScratchCase 'clone-ssh-no-host'
    $target = Join-Path $caseDir 'copy'

    $result = Invoke-SkillScript $cloneScript @('-Source', 'ssh:///srv/app/conf.txt', '-Target', $target) -CeilingDirectory $runRoot
    Assert-That ($result.ExitCode -ne 0) '缺少主机时应当失败'
    Assert-OutputContains -Output $result.Output -Text '主机'
    Assert-That (-not (Test-Path -LiteralPath $target)) '失败时不应留下 Target'
}

Test-Case 'clone-rejects-ssh-uri-with-invalid-port' {
    $caseDir = New-ScratchCase 'clone-ssh-bad-port'
    $target = Join-Path $caseDir 'copy'

    $result = Invoke-SkillScript $cloneScript @('-Source', 'ssh://probe@host:70000/srv/app/conf.txt', '-Target', $target) -CeilingDirectory $runRoot
    Assert-That ($result.ExitCode -ne 0) '端口越界时应当失败'
    Assert-OutputContains -Output $result.Output -Text '端口'
}

Test-Case 'deploy-routes-ssh-dir' {
    $caseDir = New-ScratchCase 'deploy-ssh-dir'
    $fakeRemote = New-FakeRemote $caseDir
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/site/index.html' -Content 'v1' | Out-Null
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/site/css/site.css' -Content 'body{}' | Out-Null
    $target = Join-Path $caseDir 'copy'
    $cloneResult = Invoke-RemoteScript $cloneScript @('-Source', 'ssh://probe@host/srv/site', '-Target', $target) -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-Equal ([string]$cloneResult.ExitCode) '0' "克隆失败：$($cloneResult.Output)"
    $workPath = Join-Path $target 'site'
    Set-Content -LiteralPath (Join-Path $workPath 'index.html') -Value 'v2' -Encoding utf8
    Set-Content -LiteralPath (Join-Path $workPath 'new.txt') -Value 'added' -Encoding utf8

    $result = Invoke-RemoteScript $deployScript @('-Source', $workPath, '-Target', 'ssh://probe@host/srv/site') -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-OutputContains -Output $result.Output -Text 'Mode: ssh-apply'
    Assert-OutputContains -Output $result.Output -Text 'Backup: '
    Assert-Equal ((Get-Content -LiteralPath (Get-FakeRemotePath -FakeRemote $fakeRemote -PosixPath '/srv/site/index.html') -Raw).Trim()) 'v2' '远端文件应已更新'
    Assert-Equal ((Get-Content -LiteralPath (Get-FakeRemotePath -FakeRemote $fakeRemote -PosixPath '/srv/site/new.txt') -Raw).Trim()) 'added' '远端新增文件应已创建'

    $trash = Join-Path $fakeWorkspace '.trash'
    Assert-That (Test-Path -LiteralPath $trash -PathType Container) '.trash 应已创建'
    $backupDirs = @(Get-ChildItem -LiteralPath $trash -Directory | Where-Object { $_.Name -like 'ssh-*' })
    Assert-That ($backupDirs.Count -ge 1) '应生成远端备份目录'
    $backupFile = Get-ChildItem -LiteralPath $backupDirs[-1].FullName -Recurse -File | Where-Object { $_.Name -eq 'index.html' } | Select-Object -First 1
    Assert-That ($null -ne $backupFile) '备份应包含原始 index.html'
    Assert-Equal ((Get-Content -LiteralPath $backupFile.FullName -Raw).Trim()) 'v1' '备份内容应为改动前'
}

Test-Case 'deploy-routes-ssh-file' {
    $caseDir = New-ScratchCase 'deploy-ssh-file'
    $fakeRemote = New-FakeRemote $caseDir
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/app/conf.txt' -Content 'v1' | Out-Null
    $target = Join-Path $caseDir 'copy'
    $cloneResult = Invoke-RemoteScript $cloneScript @('-Source', 'ssh://probe@host/srv/app/conf.txt', '-Target', $target) -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-Equal ([string]$cloneResult.ExitCode) '0' "克隆失败：$($cloneResult.Output)"
    Set-Content -LiteralPath (Join-Path $target 'conf.txt') -Value 'v2' -Encoding utf8

    $result = Invoke-RemoteScript $deployScript @('-Source', $target, '-Target', 'ssh://probe@host/srv/app/conf.txt') -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-OutputContains -Output $result.Output -Text 'Mode: ssh-apply'
    Assert-Equal ((Get-Content -LiteralPath (Get-FakeRemotePath -FakeRemote $fakeRemote -PosixPath '/srv/app/conf.txt') -Raw).Trim()) 'v2' '远端文件应已更新'
}

Test-Case 'deploy-ssh-rejects-drift' {
    $caseDir = New-ScratchCase 'deploy-ssh-drift'
    $fakeRemote = New-FakeRemote $caseDir
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/site/index.html' -Content 'v1' | Out-Null
    $target = Join-Path $caseDir 'copy'
    $cloneResult = Invoke-RemoteScript $cloneScript @('-Source', 'ssh://probe@host/srv/site', '-Target', $target) -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-Equal ([string]$cloneResult.ExitCode) '0' "克隆失败：$($cloneResult.Output)"
    $workPath = Join-Path $target 'site'
    Set-Content -LiteralPath (Join-Path $workPath 'index.html') -Value 'v2' -Encoding utf8
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/site/index.html' -Content 'drifted' | Out-Null

    $result = Invoke-RemoteScript $deployScript @('-Source', $workPath, '-Target', 'ssh://probe@host/srv/site') -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-That ($result.ExitCode -ne 0) '--check 不通过时应当失败'
    Assert-OutputContains -Output $result.Output -Text '远端未改动'
    Assert-Equal ((Get-Content -LiteralPath (Get-FakeRemotePath -FakeRemote $fakeRemote -PosixPath '/srv/site/index.html') -Raw).Trim()) 'drifted' 'check 失败时远端不应被改动'
}

Test-Case 'deploy-ssh-whatif-prints-plan' {
    $caseDir = New-ScratchCase 'deploy-ssh-whatif'
    $fakeRemote = New-FakeRemote $caseDir
    Set-FakeRemoteFile -FakeRemote $fakeRemote -PosixPath '/srv/site/index.html' -Content 'v1' | Out-Null
    $target = Join-Path $caseDir 'copy'
    $cloneResult = Invoke-RemoteScript $cloneScript @('-Source', 'ssh://probe@host/srv/site', '-Target', $target) -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-Equal ([string]$cloneResult.ExitCode) '0' "克隆失败：$($cloneResult.Output)"
    $workPath = Join-Path $target 'site'
    Set-Content -LiteralPath (Join-Path $workPath 'index.html') -Value 'v2' -Encoding utf8

    $result = Invoke-RemoteScript $deployScript @('-Source', $workPath, '-Target', 'ssh://probe@host/srv/site', '-WhatIf') -CaseDir $caseDir -FakeRemote $fakeRemote
    Assert-Equal ([string]$result.ExitCode) '0' "退出码，输出：$($result.Output)"
    Assert-OutputContains -Output $result.Output -Text 'WhatIf'
    Assert-Equal ((Get-Content -LiteralPath (Get-FakeRemotePath -FakeRemote $fakeRemote -PosixPath '/srv/site/index.html') -Raw).Trim()) 'v1' 'WhatIf 不应改动远端'
    $patchFiles = @(Get-ChildItem -LiteralPath $target -Filter 'deploy-*.patch' -File -ErrorAction SilentlyContinue)
    Assert-Equal ([string]$patchFiles.Count) '0' 'WhatIf 不应生成补丁'
}

Test-Case 'deploy-rejects-ssh-uri-without-path' {
    $repo = Join-Path $runRoot 'repos\deploy-ssh-no-path'
    New-TestRepo $repo

    $result = Invoke-SkillScript $deployScript @('-Source', $repo, '-Target', 'ssh://probe@host') -CeilingDirectory $runRoot
    Assert-That ($result.ExitCode -ne 0) '缺少远端路径时应当失败'
    Assert-OutputContains -Output $result.Output -Text '绝对路径'
}
# #endregion

$failed = @($results | Where-Object { -not $_.Ok })
Write-Output ''
Write-Output ("合计 {0} 个用例，通过 {1}，失败 {2}" -f $results.Count, ($results.Count - $failed.Count), $failed.Count)
Write-Output "运行目录：$runRoot"
if ($failed.Count -gt 0) { exit 1 }

