# Start-AI.ps1 - starts Minerva and opens it in your browser.
# Picks the cards BY NAME from llama.cpp's own device list, so it can't land on the wrong card.
# Card roles on the T5610: P40 = ComfyUI / Hunyuan 3D, M40 = chat AI, GTX 1660 = screen/Unity/Blender.
# -Auto: M40 only, no questions, no browser (used by the startup launcher).
param([switch]$Auto)
$Host.UI.RawUI.WindowTitle = 'Minerva (Tesla M40)'
$Root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { Split-Path -Parent $PSScriptRoot }      # E1: no fixed C:\LocalAI

$root   = $Root
$server = Join-Path $root 'llama.cpp\llama-server.exe'
$model  = Get-ChildItem (Join-Path $root 'models') -Filter '*.gguf' -ErrorAction SilentlyContinue | Select-Object -First 1

if (-not (Test-Path $server) -or -not $model) {
    Write-Host "Local AI isn't set up yet - run Setup-LocalAI.bat first." -ForegroundColor Red
    Read-Host "Press Enter to exit"; exit 1
}

# don't let any leftover setting hide or reorder cards; llama.cpp picks them by name below
Remove-Item Env:CUDA_VISIBLE_DEVICES -ErrorAction SilentlyContinue
Remove-Item Env:CUDA_DEVICE_ORDER -ErrorAction SilentlyContinue

# llama.cpp's own list, lines like:  CUDA1: Tesla M40 (12210 MiB, 12100 MiB free)
$rawDevs = & $server --list-devices 2>&1 | ForEach-Object { "$_" }
$devs = $rawDevs | ForEach-Object {
    if ($_ -match '^\s*(CUDA\d+)\s*:\s*(.+?)\s*\(') { [pscustomobject]@{ Id = $Matches[1]; Name = $Matches[2] } }
}
$p40 = ($devs | Where-Object Name -match 'P40' | Select-Object -First 1).Id
$m40 = ($devs | Where-Object Name -match 'M40' | Select-Object -First 1).Id
if (-not $m40) {
    Write-Host "llama.cpp can't see the Tesla M40. Its device list says:" -ForegroundColor Red
    $rawDevs | ForEach-Object { Write-Host "  $_" }
    Read-Host "Press Enter to exit"; exit 1
}

# is ComfyUI running? (it owns the P40)
$comfyUp = [bool](Get-NetTCPConnection -LocalPort 8188 -State Listen -ErrorAction SilentlyContinue)

Write-Host ""
Write-Host "  Local AI - $($model.Name)" -ForegroundColor Cyan
Write-Host ""
Write-Host "  2) M40 only     (default - leaves the P40 free for ComfyUI / Hunyuan 3D)"
if ($comfyUp) {
    Write-Host "  1) Both Teslas  (not available - ComfyUI is running on the P40)" -ForegroundColor DarkGray
} else {
    Write-Host "  1) Both Teslas  (P40 + M40, faster - only when ComfyUI isn't running)"
}
Write-Host ""
if ($Auto) { $choice = '2'; Write-Host "  Startup mode: M40 only" } else { $choice = Read-Host "  Press Enter for M40 only, or type 1" }
if (-not $choice) { $choice = '2' }
if ($choice -eq '1' -and $comfyUp) {
    Write-Host "  ComfyUI is using the P40 - starting on the M40 only instead." -ForegroundColor Yellow
    $choice = '2'
}
if ($choice -eq '1' -and -not $p40) {
    Write-Host "  P40 not found - starting on the M40 only." -ForegroundColor Yellow
    $choice = '2'
}

$common = @('-m', $model.FullName, '-c', '16384', '--host', '127.0.0.1', '--port', '8080', '-ngl', '99', '--jinja')

# Blender tools (set up by Setup-LocalAI). Blender must be open with BlenderMCP > Connect clicked.
$mcpCfg = Join-Path $root 'mcp.json'
# fully offline: no Blender MCP telemetry, and uvx runs from its local cache without checking the internet
$env:DISABLE_TELEMETRY = 'true'
$env:BLENDER_MCP_DISABLE_TELEMETRY = 'true'
$env:MCP_DISABLE_TELEMETRY = 'true'
$env:UV_OFFLINE = '1'
if (Test-Path $mcpCfg) {
    $common += @('--mcp-servers-config', $mcpCfg)
    Write-Host "  Blender tools: ON (open Blender and click BlenderMCP > Connect before asking for Blender work)" -ForegroundColor Green
}

if ($choice -eq '2') {
    # keep some of the model's expert layers in system RAM so the rest fits in the M40's 12 GB
    $args2 = $common + @('--device', $m40, '--n-cpu-moe', '26')
    $using = "Tesla M40 ($m40) only"
} else {
    $args2 = $common + @('--device', "$p40,$m40", '--tensor-split', '2,1')   # P40 24 GB, M40 12 GB
    $using = "Tesla P40 ($p40) + Tesla M40 ($m40)"
}

Write-Host ""
Write-Host "  Chat AI is using: $using" -ForegroundColor Cyan
Write-Host "  Loading the model (about a minute). The chat page opens in your browser;" -ForegroundColor Green
Write-Host "  if it says 'Loading model', give it a moment. Close this window to stop the AI." -ForegroundColor Green
Write-Host ""

if (-not $Auto) { Start-Job -ScriptBlock { Start-Sleep 15; Start-Process 'http://127.0.0.1:8080' } | Out-Null }
& $server @args2
Write-Host ""
Write-Host "The AI stopped. If it stopped right away, read the last lines above (or send them to Claude)." -ForegroundColor Yellow
Read-Host "Press Enter to close"
