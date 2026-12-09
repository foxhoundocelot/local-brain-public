# Local-Brain Code: VS Code + Continue wired to Local-Brain's chat AI. Safe to run again (it only adds what is missing).
# Everything lands in D:\LocalAI-Tools\lb-code (its own VS Code settings and extensions; your normal VS Code is untouched).
$ErrorActionPreference = 'Continue'
$Here = $PSScriptRoot
$Base = if (Test-Path 'D:\') { 'D:\LocalAI-Tools\lb-code' } else { "$env:LOCALAPPDATA\lb-code" }
foreach ($d in 'ext', 'data\User', 'continue', 'cli', 'TestProject') { New-Item -ItemType Directory -Force -Path "$Base\$d" | Out-Null }
$code = Get-Command code.cmd -ErrorAction SilentlyContinue
if (-not $code) { Write-Host "VS Code is not installed (code.cmd not found). Install VS Code first." -ForegroundColor Red; exit 1 }
# 1) Continue extension into Local-Brain Code's own extensions folder
$have = & $code.Source --extensions-dir "$Base\ext" --list-extensions 2>$null
if ($have -match '^continue\.continue$') { Write-Host "Continue is already installed." -ForegroundColor Green }
else {
    Write-Host "Installing the Continue extension ..." -ForegroundColor Cyan
    & $code.Source --extensions-dir "$Base\ext" --user-data-dir "$Base\data" --install-extension Continue.continue
}
# 2) Continue's config (the old one is kept as config.yaml.bak) and VS Code settings for this copy
$cfg = "$Base\continue\config.yaml"
if (Test-Path $cfg) { Copy-Item $cfg "$cfg.bak" -Force }
$pyCfg = @('C:\Program Files\Python311\python.exe', (Get-Command python.exe -ErrorAction SilentlyContinue).Source) | Where-Object { $_ -and (Test-Path $_) -and ($_ -notmatch 'WindowsApps|python_embeded') } | Select-Object -First 1
$text = (Get-Content "$Here\config.yaml" -Raw).Replace('{PY}', $pyCfg).Replace('{HERE}', $Here)
[IO.File]::WriteAllText($cfg, $text, (New-Object Text.UTF8Encoding $false))
if (-not (Test-Path "$Base\data\User\settings.json")) { Copy-Item "$Here\settings.json" "$Base\data\User\settings.json" }
# 3) Continue's command-line twin (cn), used for headless test runs
$npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
if ($npm -and -not (Test-Path "$Base\cli\cn.cmd")) { Write-Host "Installing the Continue CLI ..." -ForegroundColor Cyan; & $npm.Source install -g @continuedev/cli --prefix "$Base\cli" }
# 4) PlatformIO (ESP32 / Arduino builds and uploads): its core lives on D: (PLATFORMIO_CORE_DIR), the VS Code extension uses it
$Pio = if (Test-Path 'D:') { 'D:\LocalAI-Tools\platformio' } else { "$env:LOCALAPPDATA\lb-platformio" }
[Environment]::SetEnvironmentVariable('PLATFORMIO_CORE_DIR', $Pio, 'User'); $env:PLATFORMIO_CORE_DIR = $Pio
if (-not (Test-Path "$Pio\penv\Scripts\pio.exe")) {
    $py = @('C:\Program Files\Python311\python.exe', (Get-Command python.exe -ErrorAction SilentlyContinue).Source) | Where-Object { $_ -and (Test-Path $_) -and ($_ -notmatch 'WindowsApps|python_embeded') } | Select-Object -First 1
    if ($py) {
        Write-Host "Installing PlatformIO into $Pio ..." -ForegroundColor Cyan
        & $py -m venv "$Pio\penv"
        & "$Pio\penv\Scripts\python.exe" -m pip install --quiet --upgrade pip platformio
    } else { Write-Host "No Python 3 found for PlatformIO." -ForegroundColor Red }
}
if (Test-Path "$Pio\penv\Scripts\pio.exe") { Write-Host "PlatformIO is ready: $Pio" -ForegroundColor Green }
if (-not ($have -match '^platformio\.platformio-ide$')) {
    Write-Host "Installing the PlatformIO extension ..." -ForegroundColor Cyan
    & $code.Source --extensions-dir "$Base\ext" --user-data-dir "$Base\data" --install-extension platformio.platformio-ide
}
# 5) A small test project to try it on (never your real repos)
if (-not (Test-Path "$Base\TestProject\calc.py")) { Copy-Item "$Here\TestProject\*" "$Base\TestProject" -Recurse -Force }
Write-Host ""
Write-Host "Done. Start it with Start-LB-Code.bat (or drag a project folder onto that .bat)." -ForegroundColor Green
