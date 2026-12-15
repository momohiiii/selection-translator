param(
    [ValidateSet('Check', 'Install')]
    [string] $Mode = 'Check'
)

$ErrorActionPreference = 'Stop'
$python = (Get-Command python.exe -CommandType Application | Select-Object -First 1).Source
& $python -B (Join-Path $PSScriptRoot 'login_startup.py') $Mode.ToLowerInvariant()
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
