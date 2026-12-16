# Builds dist\DeskPilot.exe (one file, no console window).
# Usage:  .\build.ps1            core app
#         .\build.ps1 -Voice     also bundle push-to-talk (much larger download)
param([switch]$Voice)

$ErrorActionPreference = "Continue"
function Assert-Ok($step) { if ($LASTEXITCODE -ne 0) { Write-Error "$step failed (exit $LASTEXITCODE)"; exit $LASTEXITCODE } }
Set-Location $PSScriptRoot

if (-not (Test-Path .venv)) { py -3 -m venv .venv }
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

$extras = if ($Voice) { "dev,voice" } else { "dev" }
& $python -m pip install --quiet -e ".[$extras]" 2>$null
Assert-Ok "pip install"
& $python tools\make_icon.py
Assert-Ok "Icon"

$pyiArgs = @(
    "--noconfirm", "--clean", "--onefile", "--windowed",
    "--name", "DeskPilot",
    "--icon", "deskpilot\assets\deskpilot.ico",
    "--collect-submodules", "uiautomation",
    "--collect-data", "uiautomation",
    "--hidden-import", "keyring.backends.Windows"
)
if ($Voice) {
    $pyiArgs += @("--collect-all", "faster_whisper", "--collect-all", "ctranslate2", "--collect-all", "sounddevice",
               "--hidden-import", "pyttsx3.drivers.sapi5")
} else {
    $pyiArgs += @("--exclude-module", "faster_whisper", "--exclude-module", "ctranslate2",
               "--exclude-module", "sounddevice", "--exclude-module", "pyttsx3")
}
& $python -m PyInstaller @pyiArgs tools\launcher.py 2>&1 | Out-Host
Assert-Ok "PyInstaller"

Write-Host "Built $(Join-Path $PSScriptRoot 'dist\DeskPilot.exe')"
