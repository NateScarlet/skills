param(
    [string]$PluginPath = (Get-Location),

    [string]$StateDir,

    [int]$Port = 9222
)

$ErrorActionPreference = "Stop"

$manifestPath = Join-Path (Resolve-Path $PluginPath) "manifest.json"
if (-not (Test-Path $manifestPath)) { throw "manifest.json not found at $PluginPath" }
$Id = (Get-Content $manifestPath -Raw | ConvertFrom-Json).id
if (-not $StateDir) { $StateDir = Join-Path (Get-Location) ".scratch\obsidian-$Id" }

$pluginDir = Join-Path $StateDir "vault\.obsidian\plugins\$Id"
if (-not (Test-Path $pluginDir)) { throw "Plugin directory not found: $pluginDir. Run start.ps1 first." }
Copy-Item "$PluginPath\main.js", "$PluginPath\manifest.json", "$PluginPath\styles.css" -Destination $pluginDir
Write-Host "  Copied build output."

Write-Host "  Reloading plugin '$Id'..."
$result = agent-browser --cdp $Port eval "debug.reloadPlugin('$Id')"
if ($result.Trim('"') -ne "ok") { throw "Reload failed: $result" }
Write-Host "  Done."