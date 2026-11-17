# git-rebase helper.py 的验证
# 夹具全部在 .scratch 内，不需要提权；交互式 todo 路径依赖 sh.exe 命名管道，
# 沙箱内不可用，因此该路径的失败/成功判定用单元方式直接驱动 cmd_rebase 覆盖。
# 用法：pwsh -NoProfile -File scripts/test-helper.ps1
$ErrorActionPreference = "Stop"
$helper = Join-Path $PSScriptRoot "helper.py"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$fixtureRoot = Join-Path $repoRoot ".scratch\2026-09-15-git-rebase-helper-tests"

# python 以 UTF-8 写 stdout，pwsh 需按同一编码解码，否则中文断言文本会乱码
$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

$passed = 0
$failed = 0

function Assert-True {
    param([string]$Name, [bool]$Condition)
    if ($Condition) {
        Write-Host "PASS $Name"
        $script:passed++
    } else {
        Write-Host "FAIL $Name"
        $script:failed++
    }
}

function Invoke-Git {
    # 在指定仓库内执行 git 并返回输出；失败直接抛错
    param([string]$WorkDir, [string[]]$GitArgs)
    $out = & git -C $WorkDir @GitArgs 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "git $($GitArgs -join ' ') 失败：$out"
    }
    return ($out -join "`n")
}

function New-TestRepo {
    # 建一个 base -> second 的临时仓库，返回仓库路径
    param([string]$Name)
    $repo = Join-Path $fixtureRoot $Name
    if (Test-Path $repo) { Remove-Item $repo -Recurse -Force }
    New-Item -ItemType Directory -Path $repo -Force | Out-Null
    Invoke-Git $repo @("init", "-q", "-b", "main") | Out-Null
    Invoke-Git $repo @("config", "user.email", "test@example.com") | Out-Null
    Invoke-Git $repo @("config", "user.name", "Test") | Out-Null
    Set-Content -Path (Join-Path $repo "a.txt") -Encoding UTF8 -Value "a"
    Invoke-Git $repo @("add", ".") | Out-Null
    Invoke-Git $repo @("commit", "-q", "-m", "base") | Out-Null
    Invoke-Git $repo @("branch", "base") | Out-Null
    # base 之上再留一个提交，保证 base..main 非空，cmd_rebase 不会走空提交早退
    Set-Content -Path (Join-Path $repo "second.txt") -Encoding UTF8 -Value "second"
    Invoke-Git $repo @("add", ".") | Out-Null
    Invoke-Git $repo @("commit", "-q", "-m", "second commit") | Out-Null
    return $repo
}

New-Item -ItemType Directory -Path $fixtureRoot -Force | Out-Null

# #region 用例 1：git_errors 识别 error/fatal 且不误判正常输出

$unitFile = Join-Path $fixtureRoot "check-git-errors.py"
Set-Content -Path $unitFile -Encoding UTF8 -Value @"
import importlib.util

spec = importlib.util.spec_from_file_location("helper", r"$helper")
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)

# 沙箱拒绝写 rebase 状态目录时 git 的实际 stderr
assert helper.git_errors("error: could not create temporary E:/repo.git/rebase-merge: Permission denied\n")
assert helper.git_errors("fatal: something went wrong\n")
assert helper.git_errors("") == []
assert helper.git_errors("Current branch main is up to date.\n") == []
assert helper.git_errors("Successfully rebased and updated refs/heads/main.\n") == []
print("OK")
"@
$unitOut = (python $unitFile 2>&1 | Out-String).Trim()
Assert-True "git_errors 识别 error/fatal 且不误判正常输出" ($unitOut -eq "OK")
if ($unitOut -ne "OK") { Write-Host "  实际输出：$unitOut" }

# #endregion

# #region 用例 2：静默吞错回归——git 退出 0 但 stderr 有 error 时必须报错

# 需要真实仓库承载 cmd_rebase 的前置检查（工作区干净、目标分支存在、有可重放提交），
# 只把 rebase 调用本身替换为假实现
$repo = New-TestRepo "repo"

$silentFile = Join-Path $fixtureRoot "check-silent-failure.py"
Set-Content -Path $silentFile -Encoding UTF8 -Value @"
import importlib.util
import io
import os
import sys
import contextlib

os.chdir(sys.argv[1])

spec = importlib.util.spec_from_file_location("helper", r"$helper")
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)

# 沙箱拒绝创建 rebase-merge 时的真实表现：git 退出码 0，错误只在 stderr
SANDBOX_STDERR = "error: could not create temporary E:/repo.git/rebase-merge: Permission denied\n"
_orig_run_git = helper.run_git


def run_unit_case(rebase_result):
    def fake_run_git(args, env=None, check=True):
        if args and args[0] == 'rebase':
            return rebase_result
        return _orig_run_git(args, env=env, check=check)

    helper.run_git = fake_run_git
    stdout_buf, stderr_buf = io.StringIO(), io.StringIO()
    exit_code = None
    with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
        try:
            helper.cmd_rebase("base", commands=None, todo_file=None)
        except SystemExit as e:
            exit_code = e.code
    return exit_code, stdout_buf.getvalue(), stderr_buf.getvalue()


# 失败场景：退出码 0 + stderr 报错 ⇒ 必须明确报错，不得谎报成功
exit_code, out, err = run_unit_case((0, "", SANDBOX_STDERR))
assert exit_code == 1, f"应以退出码 1 失败，实际 {exit_code}"
assert "Rebase completed successfully" not in out, "不得谎报成功"
assert "Permission denied" in err, f"应转发 git 的错误到 stderr，实际 {err!r}"

# 对照场景：退出码 0 + stderr 干净 + 无 rebase 残留 ⇒ 正常成功
exit_code, out, err = run_unit_case((0, "Successfully rebased and updated refs/heads/main.\n", ""))
assert exit_code is None, f"成功路径不应退出，实际 {exit_code}"
assert "Rebase completed successfully" in out
print("OK")
"@
$silentOut = (python $silentFile $repo 2>&1 | Out-String).Trim()
Assert-True "静默吞错回归：退出 0 + stderr 报错时必须明确报错" ($silentOut -eq "OK")
if ($silentOut -ne "OK") { Write-Host "  实际输出：$silentOut" }

# #endregion

# #region 用例 3：正常 rebase（非交互，分叉分支）成功执行

# 制造分叉：other 分支从 base 另起一个提交，main 上的提交需被重放到 other 之上
Invoke-Git $repo @("switch", "-q", "-c", "other", "base") | Out-Null
Set-Content -Path (Join-Path $repo "other.txt") -Encoding UTF8 -Value "other"
Invoke-Git $repo @("add", ".") | Out-Null
Invoke-Git $repo @("commit", "-q", "-m", "other commit") | Out-Null
Invoke-Git $repo @("switch", "-q", "main") | Out-Null
Set-Content -Path (Join-Path $repo "b.txt") -Encoding UTF8 -Value "b"
Invoke-Git $repo @("add", ".") | Out-Null
Invoke-Git $repo @("commit", "-q", "-m", "second commit") | Out-Null

Push-Location $repo
try {
    $out = (python $helper rebase other 2>&1 | Out-String)
} finally {
    Pop-Location
}
Write-Host "  helper 输出：$(($out.Trim() -split "`n") -join ' | ')"
Assert-True "正常 rebase 报告成功" ($out -match "Rebase completed successfully")
$subjects = (Invoke-Git $repo @("log", "--format=%s")) -split "`n"
Assert-True "被重放的提交仍在" ($subjects -contains "second commit")
Assert-True "目标分支的提交成为基底" ($subjects -contains "other commit")
Assert-True "工作区干净" ((Invoke-Git $repo @("status", "--porcelain")).Trim() -eq "")
Assert-True "无 rebase 残留状态" (-not (Test-Path (Join-Path $repo ".git\rebase-merge")))

# #endregion

# #region 用例 4：无效目标分支报错并非零退出

Push-Location $repo
try {
    $out = (python $helper rebase no-such-branch 2>&1 | Out-String)
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
Assert-True "无效目标分支报错并非零退出" ($out -match "does not exist" -and $code -ne 0)

# #endregion

# #region 用例 5（接缝 A）：rebase 与 --continue 在 git 边界禁用提交签名，且不写持久配置

$gpgUnitRepo = New-TestRepo "gpg-unit-repo"
$signingFile = Join-Path $fixtureRoot "check-signing-suppression.py"
Set-Content -Path $signingFile -Encoding UTF8 -Value @"
import contextlib
import importlib.util
import io
import os
import sys

os.chdir(sys.argv[1])

spec = importlib.util.spec_from_file_location("helper", r"$helper")
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)

captured = []
_orig_run_git = helper.run_git


def fake_run_git(args, env=None, check=True):
    captured.append((list(args), dict(env) if env else None))
    if args and args[0] == 'rebase':
        return (0, '', '')
    return _orig_run_git(args, env=env, check=check)


def signing_disabled(args, env):
    if any(a == 'commit.gpgsign=false' for a in args):
        return True
    if not env:
        return False
    try:
        count = int(env.get('GIT_CONFIG_COUNT', '0') or '0')
    except ValueError:
        return False
    for i in range(count):
        if env.get('GIT_CONFIG_KEY_%d' % i) == 'commit.gpgsign' and env.get('GIT_CONFIG_VALUE_%d' % i) in ('false', 'off', 'no', '0'):
            return True
    return False


helper.run_git = fake_run_git
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    helper.cmd_rebase('base')

rebase_calls = [(a, e) for a, e in captured if a and a[0] == 'rebase']
assert len(rebase_calls) == 1, f'应恰好发起一次 rebase，实际 {len(rebase_calls)}'
assert signing_disabled(*rebase_calls[0]), '初始 rebase 必须在 git 边界禁用提交签名'

state = {'checks': 0}
def fake_is_rebasing():
    state['checks'] += 1
    return state['checks'] == 1

helper.is_rebasing = fake_is_rebasing
helper.get_conflict_files = lambda: []
captured.clear()
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    helper.cmd_continue()

continue_calls = [(a, e) for a, e in captured if a[:2] == ['rebase', '--continue']]
assert len(continue_calls) == 1, f'应恰好发起一次 rebase --continue，实际 {len(continue_calls)}'
assert signing_disabled(*continue_calls[0]), 'rebase --continue 必须在 git 边界禁用提交签名'

config_writes = [a for a, _ in captured if a and 'config' in a]
assert not config_writes, f'不得通过 git config 写回持久配置，实际 {config_writes}'
print('OK')
"@
$signingOut = (python $signingFile $gpgUnitRepo 2>&1 | Out-String).Trim()
Assert-True "接缝A：rebase 与 --continue 在 git 边界禁用提交签名且不写持久配置" ($signingOut -eq "OK")
if ($signingOut -ne "OK") { Write-Host "  实际输出：$signingOut" }

# #endregion

# #region 用例 6（接缝 B）：全局开启 GPG 签名时真实 rebase 仍能完成

$gpgRepo = New-TestRepo "gpg-real-repo"
Invoke-Git $gpgRepo @("switch", "-q", "-c", "gpg-other", "base") | Out-Null
Set-Content -Path (Join-Path $gpgRepo "gpg-other.txt") -Encoding UTF8 -Value "gpg other"
Invoke-Git $gpgRepo @("add", ".") | Out-Null
Invoke-Git $gpgRepo @("commit", "-q", "-m", "gpg other commit") | Out-Null
Invoke-Git $gpgRepo @("switch", "-q", "main") | Out-Null
Set-Content -Path (Join-Path $gpgRepo "gpg-main.txt") -Encoding UTF8 -Value "gpg main"
Invoke-Git $gpgRepo @("add", ".") | Out-Null
Invoke-Git $gpgRepo @("commit", "-q", "-m", "gpg replay commit") | Out-Null

$gpgConfig = Join-Path $fixtureRoot "gpg-global.config"
Set-Content -Path $gpgConfig -Encoding UTF8 -Value @"
[core]
    autocrlf = input
[commit]
    gpgsign = true
[gpg]
    program = definitely-not-a-real-gpg-binary
"@
$emptyGnupg = Join-Path $fixtureRoot "empty-gnupg"
New-Item -ItemType Directory -Path $emptyGnupg -Force | Out-Null

$env:GIT_CONFIG_GLOBAL = $gpgConfig
$env:GIT_CONFIG_NOSYSTEM = "1"
$env:GNUPGHOME = $emptyGnupg
Push-Location $gpgRepo
try {
    $gpgOut = (python $helper rebase gpg-other 2>&1 | Out-String)
    $gpgCode = $LASTEXITCODE
} finally {
    Pop-Location
    Remove-Item Env:\GIT_CONFIG_GLOBAL -ErrorAction SilentlyContinue
    Remove-Item Env:\GIT_CONFIG_NOSYSTEM -ErrorAction SilentlyContinue
    Remove-Item Env:\GNUPGHOME -ErrorAction SilentlyContinue
}
Write-Host "  helper 输出：$(($gpgOut.Trim() -split "`n") -join ' | ')"
Assert-True "接缝B：全局 GPG 签名开启时 rebase 报告成功" ($gpgOut -match "Rebase completed successfully" -and $gpgCode -eq 0)
Assert-True "接缝B：输出中无 GPG 签名失败" ($gpgOut -notmatch "gpg failed to sign|gpg 签名|需要.*口令")
$gpgSubjects = (Invoke-Git $gpgRepo @("log", "--format=%s")) -split "`n"
Assert-True "接缝B：被重放的提交仍在" ($gpgSubjects -contains "gpg replay commit")
Assert-True "接缝B：目标分支提交成为基底" ($gpgSubjects -contains "gpg other commit")
Assert-True "接缝B：工作区干净" ((Invoke-Git $gpgRepo @("status", "--porcelain")).Trim() -eq "")
Assert-True "接缝B：无 rebase 残留状态" (-not (Test-Path (Join-Path $gpgRepo ".git\rebase-merge")))
$localGpgSign = (& git -C $gpgRepo config --local --get commit.gpgsign 2>$null)
Assert-True "接缝B：未向仓库写入持久签名配置" ([string]::IsNullOrWhiteSpace($localGpgSign))

# #endregion

# #region 用例 7（接缝 B 补充）：全局签名开启时 fixup!/squash! 自动压缩仍能完成

$squashRepo = New-TestRepo "gpg-autosquash-repo"
Set-Content -Path (Join-Path $squashRepo "sq.txt") -Encoding UTF8 -Value "sq1"
Invoke-Git $squashRepo @("add", ".") | Out-Null
Invoke-Git $squashRepo @("commit", "-q", "-m", "feature commit") | Out-Null
Set-Content -Path (Join-Path $squashRepo "sq.txt") -Encoding UTF8 -Value "sq2"
Invoke-Git $squashRepo @("add", ".") | Out-Null
Invoke-Git $squashRepo @("commit", "-q", "-m", "fixup! feature commit") | Out-Null

$env:GIT_CONFIG_GLOBAL = $gpgConfig
$env:GIT_CONFIG_NOSYSTEM = "1"
$env:GNUPGHOME = $emptyGnupg
Push-Location $squashRepo
try {
    $squashOut = (python $helper rebase base 2>&1 | Out-String)
    $squashCode = $LASTEXITCODE
} finally {
    Pop-Location
    Remove-Item Env:\GIT_CONFIG_GLOBAL -ErrorAction SilentlyContinue
    Remove-Item Env:\GIT_CONFIG_NOSYSTEM -ErrorAction SilentlyContinue
    Remove-Item Env:\GNUPGHOME -ErrorAction SilentlyContinue
}
Write-Host "  helper 输出：$(($squashOut.Trim() -split "`n") -join ' | ')"
Assert-True "接缝B补充：全局签名开启时自动压缩 rebase 成功" ($squashOut -match "Rebase completed successfully" -and $squashCode -eq 0)
Assert-True "接缝B补充：自动压缩输出中无 GPG 签名失败" ($squashOut -notmatch "gpg failed to sign|gpg 签名|需要.*口令")
$squashSubjects = (Invoke-Git $squashRepo @("log", "--format=%s")) -split "`n"
Assert-True "接缝B补充：fixup 提交已被压缩进目标提交" (($squashSubjects -contains "feature commit") -and -not ($squashSubjects -contains "fixup! feature commit"))

# #endregion

Write-Host "`n$passed passed, $failed failed"
exit ($failed -gt 0 ? 1 : 0)
