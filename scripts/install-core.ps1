# 安装核心逻辑：把 <SourceRoot> 下每个 skill 目录 Junction 到 <LinkRoot>\<name>
# 独立成函数是为了让测试注入临时目录；正常安装由 install.ps1 以默认值调用

function Install-DshSkills {
    param(
        # skill 源目录（仓库内 dsh/），默认取本脚本所在仓库的 dsh 目录
        [string]$SourceRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\dsh")).Path,
        # Junction 目标根目录，默认 ~/.dsh/skills
        [string]$LinkRoot = (Join-Path $HOME ".dsh" "skills")
    )

    if (-not (Test-Path -LiteralPath $SourceRoot)) {
        throw "skill 源目录不存在：$SourceRoot"
    }

    # ~/.dsh/skills 不存在则自动创建
    if (-not (Test-Path -LiteralPath $LinkRoot)) {
        New-Item -ItemType Directory -Path $LinkRoot | Out-Null
    }

    Get-ChildItem -LiteralPath $SourceRoot -Directory | ForEach-Object {
        $linkPath = Join-Path $LinkRoot $_.Name
        # Get-Item -Force 能看到悬空 Junction，避免把已存在的断链误判为"不存在"
        $existing = Get-Item -LiteralPath $linkPath -Force -ErrorAction SilentlyContinue

        if ($null -ne $existing) {
            # 非 Junction 的同名项（普通目录 / 文件 / 符号链接）属于冲突，报错中止
            if ($existing.LinkType -ne "Junction") {
                throw "冲突：$linkPath 已存在且不是 Junction（LinkType=$($existing.LinkType ?? '非链接项')）。请手动处理后重跑 install.ps1。"
            }
            # 悬空 Junction 指向的目标已不存在，链接永远无法生效，报错让用户清理
            $linkTarget = $existing.Target
            if (-not $linkTarget) {
                throw "无法解析 Junction 目标：$linkPath。请手动处理后重跑 install.ps1。"
            }
            if (-not (Test-Path -LiteralPath ($linkTarget | Select-Object -First 1))) {
                throw "悬空 Junction：$linkPath 指向的目标 $($linkTarget -join ', ') 已不存在。请删除该链接后重跑 install.ps1。"
            }
            # 已指向有效目标的 Junction 不劫持、不重建，保持幂等
            Write-Host "跳过 $($_.Name)：Junction 已存在（$($existing.LinkTarget)）"
            return
        }

        New-Item -ItemType Junction -Path $linkPath -Target $_.FullName | Out-Null
        Write-Host "已链接 $($_.Name) -> $($_.FullName)"
    }
}
