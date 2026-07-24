# -----------------------------------------------------------------------------
# run.ps1 - Windows convenience wrapper for the QuestaSim RTL compile check.
#
# Resolves the QuestaSim `bin` directory in this order:
#   1. $env:QUESTA_HOME  (set this in your environment or .env)
#   2. `vsim` already on PATH
#   3. the known local install C:\questasim64_10.2c\win64
#
# Runs run.do (compile + elaborate the AXI4 slave RTL). No testbench yet — GUI
# waveform viewing returns in the verification phase once a TB exists.
#
# Usage (from anywhere):
#     powershell -ExecutionPolicy Bypass -File hw\sim\run.ps1
# -----------------------------------------------------------------------------
$ErrorActionPreference = "Stop"

function Resolve-VsimDir {
    if ($env:QUESTA_HOME -and (Test-Path (Join-Path $env:QUESTA_HOME "vsim.exe"))) {
        return $env:QUESTA_HOME
    }
    $onPath = Get-Command vsim.exe -ErrorAction SilentlyContinue
    if ($onPath) { return (Split-Path $onPath.Source) }

    $fallback = "C:\questasim64_10.2c\win64"
    if (Test-Path (Join-Path $fallback "vsim.exe")) { return $fallback }

    throw "vsim.exe not found. Set QUESTA_HOME to your QuestaSim 'win64' bin directory."
}

$vsimDir = Resolve-VsimDir
$env:PATH = "$vsimDir;$env:PATH"

# Make sure a license is visible. Prefer an already-set LM_LICENSE_FILE,
# otherwise fall back to a LICENSE.dat sitting next to vsim.exe.
if (-not $env:LM_LICENSE_FILE) {
    $lic = Join-Path $vsimDir "LICENSE.dat"
    if (Test-Path $lic) { $env:LM_LICENSE_FILE = $lic }
}

Write-Host "Using QuestaSim at: $vsimDir" -ForegroundColor Cyan
Write-Host "LM_LICENSE_FILE  : $env:LM_LICENSE_FILE" -ForegroundColor Cyan

Push-Location $PSScriptRoot
try {
    # Batch: compile + elaborate the RTL, report any errors on the console.
    & (Join-Path $vsimDir "vsim.exe") -c -do run.do
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}

if ($code -ne 0) {
    Write-Host "Simulation exited with code $code" -ForegroundColor Yellow
}
exit $code
