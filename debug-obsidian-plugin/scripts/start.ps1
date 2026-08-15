param(
    [string]$PluginPath = (Get-Location),

    [string]$StateDir,

    [int]$Port = 9222,

    [switch]$Force
)

$ErrorActionPreference = "Stop"

# Obsidian 插件目录的标准文件集，供比较与 bootstrap 复制共用
$PluginFiles = @("main.js", "manifest.json", "styles.css")

function Read-Manifest {
    param($Path)
    $m = Join-Path (Resolve-Path $Path) "manifest.json"
    if (-not (Test-Path $m)) { throw "manifest.json not found at $Path" }
    (Get-Content $m -Raw | ConvertFrom-Json).id
}

# ── 插件文件比较 ──
# 对比源插件目录与 vault 副本的哈希，输出单一总体状态并返回状态码：
# 需要reload(有文件与源不一致) / 缺少源(vault 中存在而源中缺失) / 最新。
# 需要reload 与缺少源并存时在同一行一并列出，不丢弃任一信息；
# 源与 vault 都没有的文件视为正常(如插件无样式)；
# 不修改任何文件，避免覆盖用户有意保留的老版本或手动调整。
function Get-PluginFileStatus {
    param(
        [string]$Source,
        [string]$DestDir
    )

    $staleFiles = @()
    $missingSourceFiles = @()

    foreach ($file in $PluginFiles) {
        $src = Join-Path $Source $file
        $dst = Join-Path $DestDir $file
        $srcExists = Test-Path $src
        $dstExists = Test-Path $dst

        if ($srcExists -and (-not $dstExists -or (Get-FileHash $src).Hash -ne (Get-FileHash $dst).Hash)) {
            $staleFiles += $file
        } elseif (-not $srcExists -and $dstExists) {
            $missingSourceFiles += $file
        }
    }

    if ($staleFiles.Count -gt 0) {
        $code = "需要reload"
        $detail = "$($staleFiles -join '、') 与源不一致"
        if ($missingSourceFiles.Count -gt 0) {
            $detail += "；$($missingSourceFiles -join '、') 存在于 vault 但源中缺失"
        }
    } elseif ($missingSourceFiles.Count -gt 0) {
        $code = "缺少源"
        $detail = "$($missingSourceFiles -join '、') 存在于 vault 但源中缺失"
    } else {
        $code = "最新"
        $detail = ""
    }
    if ($detail) { Write-Host "插件文件状态：$code（$detail）" }
    else { Write-Host "插件文件状态：$code" }

    return $code
}

# ── Pre-checks ──

$PluginId = Read-Manifest $PluginPath
if (-not $StateDir) { $StateDir = Join-Path (Get-Location) ".scratch\obsidian-$PluginId" }

$obsidianExe = "$env:LOCALAPPDATA\Programs\Obsidian\Obsidian.exe"
if (-not (Test-Path $obsidianExe)) { throw "Obsidian.exe not found at $obsidianExe. Install Obsidian or update the path." }

# ── Bootstrap (if vault doesn't exist) ──

$vaultDir = Join-Path $StateDir "vault"
$userDataDir = Join-Path $StateDir "user-data"
$pluginDir = Join-Path $vaultDir ".obsidian\plugins\$PluginId"

if (-not (Test-Path $vaultDir)) {
    Write-Host "Bootstrapping vault for '$PluginId' at $vaultDir"

    $null = New-Item -ItemType Directory -Path $vaultDir -Force
    $null = New-Item -ItemType Directory -Path $userDataDir -Force
    $null = New-Item -ItemType Directory -Path $pluginDir -Force

    foreach ($file in $PluginFiles) {
        $src = Join-Path $PluginPath $file
        if (-not (Test-Path $src)) {
            if ($file -eq "styles.css") { continue }
            throw "构建产物缺失：$src"
        }
        Copy-Item $src -Destination $pluginDir
    }

    @{
        "file-explorer" = $true; "search" = $true; "bookmarks" = $true
        "backlink" = $true; "outgoing-link" = $true; "tag-pane" = $true
        "page-preview" = $true; "daily-notes" = $true; "random-note" = $true
        "word-count" = $true; "outline" = $true; "audio-recorder" = $true
        "open-with-default-app" = $true; "workspaces" = $true
        "command-palette" = $true; "starred" = $true; "markdown-importer" = $true
        "restricted" = $false
    } | ConvertTo-Json | Set-Content (Join-Path $vaultDir ".obsidian\core-plugins.json")

    '[{0}]' -f ($PluginId | ConvertTo-Json) | Set-Content (Join-Path $vaultDir ".obsidian\community-plugins.json")

    $md5 = [System.Security.Cryptography.MD5]::Create()
    $pathBytes = [System.Text.Encoding]::UTF8.GetBytes((Resolve-Path $vaultDir).Path.ToLower())
    $vaultKey = (-join ($md5.ComputeHash($pathBytes) | ForEach-Object { $_.ToString("x2") })).Substring(0, 16)

    @{
        vaults = @{ $vaultKey = @{ path = $vaultDir; ts = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds(); open = $true } }
        cli = $false
        updateDisabled = $true
    } | ConvertTo-Json -Depth 10 | Set-Content (Join-Path $userDataDir "obsidian.json")
    Write-Host "  Wrote config (CLI disabled, updates disabled)"
} else {
    Write-Host "Using existing vault at $vaultDir"
    $fileStatus = Get-PluginFileStatus $PluginPath $pluginDir
}

# ── Check for running instance ──

$pidFile = Join-Path $StateDir "instance.pid"
$running = $false
if (Test-Path $pidFile) {
    $saved = Get-Content $pidFile -Raw | ConvertFrom-Json
    $proc = Get-Process -Id $saved.pid -ErrorAction SilentlyContinue
    if ($proc -and $proc.StartTime -eq $saved.startTime) { $running = $true }
}

if ($running -and -not $Force) {
    Write-Host "Instance already running (PID $($saved.pid), CDP port $Port)."
    Write-Host "Connect with: agent-browser --cdp $Port"
    if ($fileStatus -eq "需要reload") { Write-Host "注意：vault 副本与源不一致，当前实例可能运行旧代码。构建后运行 reload.ps1 同步热重载，或确认这是有意保留的版本。" }
    elseif ($fileStatus -eq "缺少源") { Write-Host "注意：源目录缺少 vault 中存在的文件，请确认是否为有意删除。" }
    Write-Host "Use -Force to restart."
    exit 0
}

# ── Kill previous instance ──

# 源与 vault 不一致时，本次启动将加载 vault 中的旧版本
if ($fileStatus -eq "需要reload") {
    Write-Host "警告：源与 vault 不一致，本次启动将加载 vault 中的旧版本。如需最新代码请先构建并运行 reload.ps1，或确认这是有意保留的版本。"
}

if (Test-Path $pidFile) {
    $saved = Get-Content $pidFile -Raw | ConvertFrom-Json
    $proc = Get-Process -Id $saved.pid -ErrorAction SilentlyContinue
    if (-not $proc) {
        Remove-Item $pidFile -Force
    } elseif ($proc.StartTime -ne $saved.startTime) {
        throw "PID $($saved.pid) was reclaimed by another process. Remove $pidFile manually."
    } else {
        Write-Host "Killing previous instance (PID $($saved.pid))..."
        taskkill /PID $saved.pid /T /F
        for ($i = 0; $i -lt 10; $i++) {
            Start-Sleep -Milliseconds 500
            $gone = try { Get-Process -Id $saved.pid -ErrorAction Stop; $false } catch { $true }
            if ($gone) { break }
        }
        if (-not $gone) { throw "Previous instance (PID $($saved.pid)) did not terminate" }
        Remove-Item $pidFile -Force
        Start-Sleep -Seconds 1
    }
}

# ── Check for port occupation (Safety First: Never force-kill unknown processes) ──

try {
    $null = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/json/version" -ErrorAction Stop
    $netstat = netstat -ano | Select-String ":$Port\s+.*LISTENING\s+(\d+)"
    if ($netstat) {
        $stalePid = [int]($netstat.Matches[0].Groups[1].Value)
        if ($stalePid -gt 0) {
            $procInfo = Get-Process -Id $stalePid -ErrorAction SilentlyContinue
            $procName = if ($procInfo) { $procInfo.ProcessName } else { "Unknown" }
            throw "CDP port $Port is already in use by process PID $stalePid ($procName). Please close it safely or specify a different -Port."
        }
    }
} catch {
    # Port is free or not responding to CDP json/version, safe to proceed
}

# ── Occupy CLI pipe (prevent this instance from becoming CLI server) ──

$pipeName = "obsidian-cli-$env:USERNAME"
$pipeFull = "\\.\pipe\$pipeName"
$pipe = $null

if ([System.IO.Directory]::GetFiles("\\.\pipe\") -contains $pipeFull) {
    Write-Host "CLI pipe already held by another instance, skipping."
} else {
    $pipe = [System.IO.Pipes.NamedPipeServerStream]::new($pipeName,
        [System.IO.Pipes.PipeDirection]::InOut,
        1,
        [System.IO.Pipes.PipeTransmissionMode]::Byte)
    Write-Host "Occupied CLI pipe (\\.\pipe\$pipeName)."
}

# ── Launch ──

Write-Host "Launching Obsidian on port $Port..."
$cmdLine = "`"$obsidianExe`" --user-data-dir=`"$userDataDir`" --remote-debugging-port=$Port"
$res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmdLine }
if ($res.ReturnValue -ne 0) { throw "Failed to launch Obsidian process via WMI (ReturnValue $($res.ReturnValue))" }
$pidVal = $res.ProcessId

Start-Sleep -Seconds 2
$proc = Get-Process -Id $pidVal -ErrorAction SilentlyContinue
if (-not $proc) { throw "Obsidian process exited immediately after launch." }

@{ pid = $pidVal; startTime = $proc.StartTime.ToString("o") } | ConvertTo-Json | Set-Content $pidFile

# ── Wait for CDP, then release pipe ──

Write-Host "Waiting for CDP..."
$ready = $false
for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Seconds 1
    try {
        $null = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/json/version" -ErrorAction Stop
        $ready = $true; break
    } catch { if ($i -eq 0) { Write-Host "  Waiting..." } }
}
if (-not $ready) { throw "CDP not ready after 20s" }

if ($pipe) {
    try { $pipe.Close() } catch {}
    try { $pipe.Dispose() } catch {}
    Write-Host "Released CLI pipe."
}

# ── Find vault page ──

for ($i = 0; $i -lt 20; $i++) {
    try { $targets = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/json" } catch { Start-Sleep -Seconds 1; continue }

    $script:vaultTarget = $targets | Where-Object { $_.url -match "index\.html$" } | Select-Object -First 1
    if ($vaultTarget) { break }
    Start-Sleep -Seconds 1
}
if (-not $vaultTarget) { throw "Vault page (index.html) not found in CDP targets" }

# ── Close non-vault pages ──

$targets | Where-Object { $_.type -eq "page" -and $_.id -ne $vaultTarget.id } | ForEach-Object {
    $null = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/json/close/$($_.id)" -Method POST -ErrorAction SilentlyContinue
}

# ── Setup (trust + enable) via agent-browser ──

Write-Host "Setting up vault..."

$js = (Get-Content (Join-Path $PSScriptRoot "debug.js") -Raw) -replace "PLUGIN_ID", "'$PluginId'"
$result = agent-browser --cdp $Port eval $js
if ($result.Trim('"') -ne "ok") { throw "Setup failed: $result" }
Write-Host "  Plugin enabled."

# ── Final Verification ──

Start-Sleep -Milliseconds 500
$proc = Get-Process -Id $pidVal -ErrorAction SilentlyContinue
if (-not $proc) {
    throw "Obsidian process (PID $pidVal) terminated unexpectedly after setup."
}

try {
    $null = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/json/version" -ErrorAction Stop
} catch {
    throw "CDP endpoint (http://127.0.0.1:$Port) unreachable after setup."
}

Write-Host "`nReady. Connect with: agent-browser --cdp $Port"
