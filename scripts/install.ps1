pnpx skills add -g -y "$PSScriptRoot/.."
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

. (Join-Path $PSScriptRoot "_install.ps1")
Install-DshSkills
