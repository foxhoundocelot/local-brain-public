# Start-ComfyUI.ps1 - runs ComfyUI on the Tesla P40 and opens it in your browser.
# -NoBrowser: don't open the browser (used by the startup launcher).
param([switch]$NoBrowser)
$Root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { Split-Path -Parent $PSScriptRoot }      # E1: no fixed C:\LocalAI
$comfy = Join-Path $Root 'ComfyUI'
$py    = Join-Path $comfy '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
    Write-Host "ComfyUI isn't set up yet - run Setup-ComfyUI.bat first." -ForegroundColor Red
    Read-Host "Press Enter to exit"; exit 1
}

$smi = @("$env:SystemRoot\System32\nvidia-smi.exe", "$env:ProgramFiles\NVIDIA Corporation\NVSMI\nvidia-smi.exe") |
       Where-Object { Test-Path $_ } | Select-Object -First 1
$p40 = & $smi --query-gpu=index,name --format=csv,noheader | Where-Object { $_ -match 'P40' } |
       ForEach-Object { ($_ -split ',')[0].Trim() } | Select-Object -First 1
if (-not $p40) { Write-Host "P40 not found." -ForegroundColor Red; Read-Host "Press Enter to exit"; exit 1 }

$env:CUDA_DEVICE_ORDER    = 'PCI_BUS_ID'
$env:CUDA_VISIBLE_DEVICES = $p40   # P40 only - the M40 isn't supported by this PyTorch, the 1660 drives the screen

Write-Host ""
Write-Host "  Starting ComfyUI on the Tesla P40 (full precision - the P40 is slow at half precision)." -ForegroundColor Cyan
Write-Host "  The page opens in your browser at http://127.0.0.1:8188 - close this window to stop ComfyUI." -ForegroundColor Cyan
Write-Host "  Chat AI belongs on the M40 - don't run Start-AI option 1 while ComfyUI is up." -ForegroundColor Yellow
Write-Host ""

$Host.UI.RawUI.WindowTitle = 'ComfyUI (Tesla P40)'
Set-Location $comfy
# --disable-cuda-malloc: the P40 in TCC (compute-only) mode doesn't support CUDA's async allocator
$cargs = @('main.py', '--listen', '127.0.0.1', '--port', '8188', '--force-fp32', '--disable-cuda-malloc')
if (-not $NoBrowser) { $cargs += '--auto-launch' }
& $py @cargs
Write-Host ""
Write-Host "ComfyUI stopped. If it stopped right away, read the last lines above (or send them to Claude)." -ForegroundColor Yellow
Read-Host "Press Enter to close"
