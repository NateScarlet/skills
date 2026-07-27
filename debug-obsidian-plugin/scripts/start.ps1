param(
    [string]$PluginPath = (Get-Location),

    [string]$StateDir = (Join-Path (Get-Location) ".scratch\obsidian-test"),

    [int]$Port = 9222,

    [switch]$Force
)

$ErrorActionPreference = "Stop"

function Read-Manifest {
    param($Path)
    $m = Join-Path (Resolve-Path $Path) "manifest.json"
    if (-not (Test-Path $m)) { throw "manifest.json not found at $Path" }
    (Get-Content $m -Raw | ConvertFrom-Json).id
}

# ── Pre-checks ──

$PluginId = Read-Manifest $PluginPath

$cliPath = (Get-Command obsidian -ErrorAction Stop).Source
$obsidianExe = Join-Path (Split-Path $cliPath -Parent) "Obsidian.exe"
if (-not (Test-Path $obsidianExe)) { throw "Obsidian.exe not found at $obsidianExe" }

# ── Bootstrap (if vault doesn't exist) ──

$vaultDir = Join-Path $StateDir "vault"
$userDataDir = Join-Path $StateDir "user-data"

if (-not (Test-Path $vaultDir)) {
    Write-Host "Bootstrapping vault for '$PluginId' at $vaultDir"

    $null = New-Item -ItemType Directory -Path $vaultDir -Force
    $null = New-Item -ItemType Directory -Path $userDataDir -Force

    $pluginDir = Join-Path $vaultDir ".obsidian\plugins\$PluginId"
    $null = New-Item -ItemType Directory -Path $pluginDir -Force
    Copy-Item "$PluginPath\main.js", "$PluginPath\manifest.json", "$PluginPath\styles.css" -Destination $pluginDir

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

    @{
        vaults = @{ $PluginId = @{ path = $vaultDir; ts = [int](Get-Date -UFormat %s); open = $true } }
        cli = $false
    } | ConvertTo-Json -Depth 10 | Set-Content (Join-Path $userDataDir "obsidian.json")
    Write-Host "  Wrote config (CLI disabled)"
} else {
    Write-Host "Using existing vault at $vaultDir"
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
    Write-Host "Use -Force to restart."
    exit 0
}

# ── Kill previous instance ──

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
$proc = Start-Process -FilePath $obsidianExe -PassThru -ArgumentList @(
    "--user-data-dir=$userDataDir",
    "--remote-debugging-port=$Port"
)
Start-Sleep -Seconds 2
$proc.Refresh()
if ($proc.HasExited) { throw "Obsidian exited immediately after launch (exit code $($proc.ExitCode))" }

@{ pid = $proc.Id; startTime = $proc.StartTime.ToString("o") } | ConvertTo-Json | Set-Content $pidFile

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

if ($pipe) { $pipe.Dispose(); Write-Host "Released CLI pipe." }

# ── Close non-vault pages ──

$targets = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/json"
$targets | Where-Object { $_.type -eq "page" -and $_.url -notmatch "index\.html$" } | ForEach-Object {
    $null = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/json/close/$($_.id)" -Method POST -ErrorAction SilentlyContinue
}

# ── Find vault page ──

for ($i = 0; $i -lt 20; $i++) {
    $targets = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/json"
    $script:vaultTarget = $targets | Where-Object { $_.url -match "index\.html$" } | Select-Object -First 1
    if ($vaultTarget) { break }
    Start-Sleep -Seconds 1
}
if (-not $vaultTarget) { throw "Vault page (index.html) not found in CDP targets" }

# ── Setup (trust + enable) via agent-browser ──

Write-Host "Setting up vault..."

$evalResult = agent-browser --cdp $Port eval ('
(async()=>{
  var id = "' + $PluginId + '"

  for(var i=0;i<40;i++){if(window.app)break;await new Promise(function(r){setTimeout(r,200)})}
  if(!window.app) return "error: app not available"

  if(app.plugins && app.plugins.plugins && app.plugins.plugins[id]){
    return "already_loaded"
  }

  for(var i=0;i<20;i++){
    var btns = document.querySelectorAll("button")
    for(var j=0;j<btns.length;j++){
      if(btns[j].textContent.indexOf("信任")>=0){ btns[j].click(); i=99; break }
    }
    if(i<99) await new Promise(function(r){setTimeout(r,200)})
  }

  for(var i=0;i<40;i++){if(window.app)break;await new Promise(function(r){setTimeout(r,200)})}

  try {
    await app.plugins.enablePlugin(id)
  } catch(e) { return "error: enablePlugin threw - " + e.message }
  if(!app.plugins.plugins[id]) return "error: enablePlugin returned but plugin not in list"

  await new Promise(function(r){setTimeout(r,500)})
  var notices = document.querySelector(".notice-container")
  if(notices && notices.textContent.indexOf("Plugin failure")>=0) {
    var msg = document.querySelector(".notice")
    return "error: plugin load failed - " + (msg ? msg.textContent : "unknown")
  }

  return "ok"
})()
')

switch ($evalResult.Trim('"')) {
    "ok"             { Write-Host "  Plugin enabled." }
    "already_loaded" { Write-Host "  Plugin already loaded, skipped setup." }
    default          { throw "Setup failed: $evalResult" }
}

Write-Host "`nReady. Connect with: agent-browser --cdp $Port"
