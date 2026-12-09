# Uninstall.ps1 - removes Local-Brain / Neuron / Cortex from this PC: tasks, firewall rules, shortcuts and the program folders.
# Asks before touching your own things: Assets, Brain (chats and memory), Library, models, ComfyUI (it holds model files).
# audit A101 (Nov 26): -UserSid / -UserDesktop / -UserStartup are the person who ran Setup (passed by Setup.ps1), so their
# LOCALAI_ROOT, desktop shortcuts and Startup link are found even when another admin's password was typed at the prompt.
param([string]$Root = '', [string]$UserSid = '', [string]$UserDesktop = '', [string]$UserStartup = '')
$ErrorActionPreference = 'Continue'
. (Join-Path $PSScriptRoot 'Engines.ps1')
function Ask($q) { (Read-Host "$q (Y/N)") -match '^[Yy]' }
Write-Host ''; Write-Host '  Remove Local-Brain from this PC' -ForegroundColor Magenta; Write-Host ''
if (-not $Root) { $Root = Get-LBUserEnv $UserSid 'LOCALAI_ROOT' }
if (-not $Root) { $Root = [Environment]::GetEnvironmentVariable('LOCALAI_ROOT', 'User') }
$roots = @($Root) + @(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.TaskName -match '^(Local-Brain|Neuron|Cortex)' } |
         ForEach-Object { $_.Actions.Arguments } | ForEach-Object { if ($_ -match '-File "([^"]+)\\(Panel\\Start-Panel|Neuron)\.ps1"') { $Matches[1] } }) | Where-Object { $_ } | Select-Object -Unique
Write-Host ('Found: ' + $(if ($roots) { $roots -join ', ' } else { 'no install' }))
if (-not (Ask 'Remove Local-Brain, Neuron and Cortex from this PC?')) { return }

foreach ($t in Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.TaskName -match '^(Local-Brain|Neuron|Cortex|LocalAI-HardwareMonitor)' }) {
    Stop-ScheduledTask -TaskName $t.TaskName -ErrorAction SilentlyContinue; Unregister-ScheduledTask -TaskName $t.TaskName -Confirm:$false; Write-Host "  task removed: $($t.TaskName)" }
Get-Process pythonw, python -ErrorAction SilentlyContinue | Where-Object { $p = $_.Path; $roots | Where-Object { $p -like "$_*" } } | Stop-Process -Force -ErrorAction SilentlyContinue
foreach ($r in Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -match '^(Local-Brain|Neuron - LM Studio server)' }) { Remove-NetFirewallRule -Name $r.Name; Write-Host "  firewall rule removed: $($r.DisplayName)" }
foreach ($desk in @($UserDesktop, [Environment]::GetFolderPath('Desktop')) | Where-Object { $_ } | Select-Object -Unique) {
    Get-ChildItem $desk -Filter 'Local-Brain*.lnk' -ErrorAction SilentlyContinue | Remove-Item -Force
    Get-ChildItem $desk -Filter 'Neuron*.lnk' -ErrorAction SilentlyContinue | Remove-Item -Force }
foreach ($st in @($UserStartup, [Environment]::GetFolderPath('Startup')) | Where-Object { $_ } | Select-Object -Unique) {
    Remove-Item (Join-Path $st 'Neuron.lnk') -ErrorAction SilentlyContinue }

foreach ($R in $roots) {
    if (-not (Test-Path $R)) { continue }
    if (Test-Path (Join-Path $R 'neuron.py')) {      # a Neuron folder - audit A93: only one the setup made, never a drive, never without asking
        if ($R -match '^[A-Za-z]:\\?$') { Write-Host "  $R is a whole drive: not deleted (remove Neuron's files by hand)"; continue }
        if (-not (Test-Path (Join-Path $R '.installed-by-local-brain'))) {
            if (-not (Ask "  $R has Neuron in it but was not made by this setup. Delete the WHOLE folder anyway")) { Write-Host "  kept $R"; continue } }
        Remove-Item $R -Recurse -Force; Write-Host "  removed $R"; continue }
    foreach ($d in 'Panel', 'Tools', 'Neuron', 'Python', 'llama.cpp', 'Logs', 'Plugins', 'Updates', 'Switchyard', 'Reference\kiwix-tools') {
        $p = Join-Path $R $d; if (Test-Path $p) { Remove-Item $p -Recurse -Force; Write-Host "  removed $p" } }
    foreach ($d in 'Assets', 'Brain', 'Library', 'Chats', 'Memory', 'models', 'ComfyUI', 'Reference', 'Queue', 'Old') {     # audit A93: Queue (job state) and Old (backups) ask first
        $p = Join-Path $R $d
        if ((Test-Path $p) -and (Ask "  Delete $p too? It holds your own files")) { Remove-Item $p -Recurse -Force; Write-Host "  removed $p" } }
    if (-not (Get-ChildItem $R -Force -ErrorAction SilentlyContinue)) { Remove-Item $R -Force }
}
Set-LBUserEnv $UserSid 'LOCALAI_ROOT' $null
[Environment]::SetEnvironmentVariable('LOCALAI_ROOT', $null, 'User')
Write-Host ''; Write-Host 'Done. LM Studio, Git and uv stay installed (remove them in Windows Settings > Apps if you want).' -ForegroundColor Green
