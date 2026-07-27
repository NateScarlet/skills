param(
    [string]$PluginPath = (Get-Location),

    [string]$StateDir = (Join-Path (Get-Location) ".scratch\obsidian-test"),

    [int]$Port = 9222
)

$ErrorActionPreference = "Stop"

$manifestPath = Join-Path (Resolve-Path $PluginPath) "manifest.json"
if (-not (Test-Path $manifestPath)) { throw "manifest.json not found at $PluginPath" }
$Id = (Get-Content $manifestPath -Raw | ConvertFrom-Json).id

$pluginDir = Join-Path $StateDir "vault\.obsidian\plugins\$Id"
if (-not (Test-Path $pluginDir)) { throw "Plugin directory not found: $pluginDir. Run start.ps1 first." }
Copy-Item "$PluginPath\main.js", "$PluginPath\manifest.json", "$PluginPath\styles.css" -Destination $pluginDir
Write-Host "  Copied build output."

Write-Host "  Reloading plugin '$Id'..."
$js = (Get-Content (Join-Path $PSScriptRoot "reload-plugin.js") -Raw) -replace "PLUGIN_ID", "'$Id'"
$result = agent-browser --cdp $Port eval $js
if ($result.Trim('"') -ne "ok") { throw "Reload failed: $result" }
Write-Host "  Done."