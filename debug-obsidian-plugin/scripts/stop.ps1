param(
    [string]$PluginPath = (Get-Location),

    [string]$StateDir
)

$ErrorActionPreference = "Stop"

if (-not $StateDir) {
    $manifestPath = Join-Path (Resolve-Path $PluginPath) "manifest.json"
    $Id = (Get-Content $manifestPath -Raw | ConvertFrom-Json).id
    $StateDir = Join-Path (Get-Location) ".scratch\obsidian-$Id"
}

$pidFile = Join-Path $StateDir "instance.pid"
if (-not (Test-Path $pidFile)) {
    Write-Host "No instance PID file found. Run start.ps1 first."
    return
}

$saved = Get-Content $pidFile -Raw | ConvertFrom-Json
$proc = Get-Process -Id $saved.pid -ErrorAction SilentlyContinue
if (-not $proc) {
    Write-Host "Process (PID $($saved.pid)) no longer running. Removing stale PID file."
    Remove-Item $pidFile -Force
    return
}

if ($proc.StartTime -ne $saved.startTime) {
    Write-Host "Saved PID $($saved.pid) does not match process start time. Skipping."
    Remove-Item $pidFile -Force
    return
}

Write-Host "Stopping Obsidian (PID $($saved.pid))..."
taskkill /PID $saved.pid /T /F
Remove-Item $pidFile -Force
Write-Host "Stopped."