# Install-DshSkills 的验证：不触碰 ~/.dsh，运行期夹具全部在 .scratch 下
# 用法：pwsh -NoProfile -File scripts/test-install.ps1
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "install-core.ps1")

# 夹具根目录按用户路径规则放项目 .scratch，与仓库测试脚本分离
$fixtureRoot = Join-Path (Resolve-Path (Join-Path $PSScriptRoot "..")).Path ".scratch\2026-09-15-install-junction-tests"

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

function New-IsolatedCase {
    # 每个用例独立的链接根目录与源目录，互不污染；先清空保证用例可重复运行
    param([string]$CaseName)
    $caseRoot = Join-Path $script:fixtureRoot $CaseName
    if (Test-Path $caseRoot) {
        Remove-Item $caseRoot -Recurse -Force
    }
    $linkRoot = Join-Path $caseRoot "linkroot"
    $srcRoot = Join-Path $caseRoot "src"
    New-Item -ItemType Directory -Path $linkRoot -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $srcRoot "demo-skill") -Force | Out-Null
    Set-Content -Path (Join-Path $srcRoot "demo-skill" "SKILL.md") -Encoding UTF8 -Value "test"
    return @{ CaseRoot = $caseRoot; LinkRoot = $linkRoot; SrcRoot = $srcRoot }
}

function Invoke-Catching {
    # 执行脚本块并捕获异常，返回异常消息（无异常返回 $null）
    param([scriptblock]$Action)
    try {
        & $Action
        return $null
    } catch {
        return $_.Exception.Message
    }
}

# #region 用例 1：LinkRoot 不存在时自动创建并完成链接

$c = New-IsolatedCase "case1"
$c.LinkRoot | Remove-Item -Recurse -Force
Install-DshSkills -SourceRoot $c.SrcRoot -LinkRoot $c.LinkRoot
$joined = Get-Item (Join-Path $c.LinkRoot "demo-skill") -Force
Assert-True "LinkRoot 不存在时自动创建" (Test-Path $c.LinkRoot)
Assert-True "Junction 创建成功" ($joined.LinkType -eq "Junction")
Assert-True "Junction 指向源目录" ($joined.LinkTarget -eq (Get-Item (Join-Path $c.SrcRoot "demo-skill")).FullName)

# #endregion

# #region 用例 2：已存在的 Junction 幂等跳过

$c = New-IsolatedCase "case2"
Install-DshSkills -SourceRoot $c.SrcRoot -LinkRoot $c.LinkRoot
$msg = Invoke-Catching { Install-DshSkills -SourceRoot $c.SrcRoot -LinkRoot $c.LinkRoot }
$joined = Get-Item (Join-Path $c.LinkRoot "demo-skill") -Force
Assert-True "重复运行不报错" ($null -eq $msg)
Assert-True "重复运行保留原 Junction" ($joined.LinkType -eq "Junction")

# #endregion

# #region 用例 3：同名普通目录报错中止

$c = New-IsolatedCase "case3"
New-Item -ItemType Directory -Path (Join-Path $c.LinkRoot "demo-skill") -Force | Out-Null
$msg = Invoke-Catching { Install-DshSkills -SourceRoot $c.SrcRoot -LinkRoot $c.LinkRoot }
Assert-True "同名普通目录冲突时抛错" ($null -ne $msg)
Write-Host "  报错内容：$msg"

# #endregion

# #region 用例 4：同名文件报错中止

$c = New-IsolatedCase "case4"
Set-Content -Path (Join-Path $c.LinkRoot "demo-skill") -Encoding UTF8 -Value "not a dir"
$msg = Invoke-Catching { Install-DshSkills -SourceRoot $c.SrcRoot -LinkRoot $c.LinkRoot }
Assert-True "同名文件冲突时抛错" ($null -ne $msg)

# #endregion

# #region 用例 5：悬空 Junction 报错，不静默跳过

$c = New-IsolatedCase "case5"
# 构造真实悬空场景：链接指向一个已删除的旧目录，而源目录仍然在
$oldTarget = Join-Path $c.CaseRoot "old-target"
New-Item -ItemType Directory -Path $oldTarget -Force | Out-Null
New-Item -ItemType Junction -Path (Join-Path $c.LinkRoot "demo-skill") -Target $oldTarget | Out-Null
Remove-Item $oldTarget -Recurse -Force
$msg = Invoke-Catching { Install-DshSkills -SourceRoot $c.SrcRoot -LinkRoot $c.LinkRoot }
Assert-True "悬空 Junction 抛错" ($null -ne $msg)
Write-Host "  报错内容：$msg"

# #endregion

Write-Host "`n$passed passed, $failed failed"
exit ($failed -gt 0 ? 1 : 0)
