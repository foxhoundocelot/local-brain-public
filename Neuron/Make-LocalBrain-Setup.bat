@echo off
REM ==========================================================================
REM  Make-LocalBrain-Setup.bat  -  builds LocalBrain-Setup.exe: ONE file you can hand to someone (your brother) so
REM  their PC joins Local-Brain as a Neuron, at home or away (Tailscale). Double-click it on the Dell. No admin.
REM  Output: C:\LocalAI\Neuron-Installer\
REM    LocalBrain-Setup.exe        the one file to hand over (built with IExpress, which comes with Windows)
REM    LocalBrain-Setup.zip        the same thing as a zip, in case a virus scanner blocks the .exe
REM    LocalBrain-Setup-HowTo.txt  the steps for whoever runs it
REM  What goes in: the Neuron app (no neuron.ini, logs or unpacked Python), the setup .bat files, and from the hub's own
REM  copy (C:\LocalAI\Neuron\Neuron) the newest hub.json (hub names incl. Tailscale), hub_pub.json (PUBLIC key) and the
REM  Python zips. It refuses to build if anything secret-looking ends up in the package.
REM  Run it again after a Neuron update so the installer carries the newest Neuron (Neuron also updates itself later).
REM ==========================================================================
setlocal
set "MK_SELF=%~f0"
set "MK_HERE=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:MK_SELF); $i=$t.IndexOf('#'+'#PS-START'); iex $t.Substring($i)"
echo.
if not defined MK_NOPAUSE pause
exit /b

##PS-START
$ErrorActionPreference = 'Stop'
$Here  = $env:MK_HERE.TrimEnd('\')
$Live  = 'C:\LocalAI\Neuron\Neuron'                         # the hub keeps hub.json current here; the Python zips live here
$Out   = if ($env:MK_OUT) { $env:MK_OUT } else { 'C:\LocalAI\Neuron-Installer' }
$Work  = Join-Path $env:TEMP 'LocalBrain-Setup-build'
$Pkg   = Join-Path $Work 'pkg'
$Stage = Join-Path $Work 'stage'
function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c }
try {
  Say '== Building LocalBrain-Setup.exe ==' Magenta
  if (-not (Test-Path (Join-Path $Here 'Neuron\neuron.py'))) { throw "the Neuron app is not next to this file ($Here\Neuron)" }
  foreach ($f in @('LocalBrain-Install.bat', 'LocalBrain-Setup-HowTo.txt', 'Neuron-Setup.bat', 'Neuron-Tailscale.bat', 'Fix-Neuron-PC.bat', 'Update-Neuron.bat')) {
    if (-not (Test-Path (Join-Path $Here $f))) { throw "$f is missing next to this file" }
  }
  Remove-Item $Work -Recurse -Force -ErrorAction SilentlyContinue
  New-Item -ItemType Directory -Force $Pkg, $Stage, $Out | Out-Null

  # 1. the package: Neuron app + setup scripts
  & robocopy (Join-Path $Here 'Neuron') (Join-Path $Pkg 'Neuron') /E /XF neuron.ini hub_pub.pending.json '*-Log.txt' '*.log' /XD logs __pycache__ _update _prev amd64 arm64 /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "copying the Neuron app failed (robocopy $LASTEXITCODE)" }
  $global:LASTEXITCODE = 0
  foreach ($f in @('Neuron-Setup.bat', 'Neuron-Tailscale.bat', 'Fix-Neuron-PC.bat', 'Update-Neuron.bat')) { Copy-Item (Join-Path $Here $f) $Pkg }
  # newest hub names / public key / Python from the hub's own copy
  if (Test-Path $Live) {
    foreach ($f in @('hub.json', 'hub_pub.json')) { if (Test-Path (Join-Path $Live $f)) { Copy-Item (Join-Path $Live $f) (Join-Path $Pkg "Neuron\$f") -Force } }
    New-Item -ItemType Directory -Force (Join-Path $Pkg 'Neuron\python') | Out-Null
    Get-ChildItem (Join-Path $Live 'python') -Filter 'python-*.zip' -ErrorAction SilentlyContinue | Copy-Item -Destination (Join-Path $Pkg 'Neuron\python') -Force
  }
  $hj = Get-Content (Join-Path $Pkg 'Neuron\hub.json') -Raw | ConvertFrom-Json
  Say ('1. Package: Neuron app + setup scripts. Hub names: ' + ($hj.names -join ', ') + "  port $($hj.port)") Green
  if (-not (Test-Path (Join-Path $Pkg 'Neuron\hub_pub.json'))) { Say '   No hub_pub.json: the new PC pairs by code instead (Accept on the Neurons page).' Yellow }
  $py = @(Get-ChildItem (Join-Path $Pkg 'Neuron\python') -Filter 'python-*.zip' -ErrorAction SilentlyContinue)
  Say ('   Python: ' + $(if ($py) { ($py | ForEach-Object Name) -join ', ' } else { 'none packed (Neuron downloads it on first start)' })) Gray

  # 2. secrets guard: never hand out anything from Keys\, the panel's configs, a PC's own neuron.ini, private keys
  $bad = @(Get-ChildItem $Pkg -Recurse -File | Where-Object {
    $_.Name -match '^(panel-config|remote|nodes)\.json$|^neuron\.ini$|\.(pem|key|pfx|p12|kdbx|env)$|id_rsa|id_ed25519|hub_priv|private' -or $_.FullName -match '\\Keys\\'
  })
  if ($bad) { throw ('refusing to build, secret-looking files in the package: ' + (($bad | ForEach-Object { $_.FullName.Substring($Pkg.Length + 1) }) -join ', ')) }
  foreach ($f in (Get-ChildItem $Pkg -Recurse -File -Include '*.json', '*.txt', '*.ini')) {
    if ((Get-Content $f.FullName -Raw -ErrorAction SilentlyContinue) -match 'PRIVATE KEY|"d"\s*:\s*"|tskey-') { throw "refusing to build, $($f.Name) looks like it holds a private key" }
  }
  Say '2. Secrets check passed (no keys, no panel configs, no neuron.ini).' Green

  # 3. zip it, plus the installer .bat and the how-to
  Compress-Archive -Path (Join-Path $Pkg '*') -DestinationPath (Join-Path $Stage 'neuron-package.zip') -CompressionLevel Optimal -Force
  Copy-Item (Join-Path $Here 'LocalBrain-Install.bat'), (Join-Path $Here 'LocalBrain-Setup-HowTo.txt') $Stage
  $zipOut = Join-Path $Out 'LocalBrain-Setup.zip'
  Remove-Item $zipOut -ErrorAction SilentlyContinue
  Compress-Archive -Path (Join-Path $Stage '*') -DestinationPath $zipOut -Force
  Copy-Item (Join-Path $Here 'LocalBrain-Setup-HowTo.txt') $Out -Force
  Say ("3. $zipOut (" + [math]::Round((Get-Item $zipOut).Length / 1MB, 1) + ' MB)') Green

  # 4. the one-file .exe (IExpress: unpacks to a temp folder and runs LocalBrain-Install.bat, which copies itself on)
  $exe = Join-Path $Out 'LocalBrain-Setup.exe'
  Remove-Item $exe -ErrorAction SilentlyContinue
  $sed = Join-Path $Work 'LocalBrain-Setup.sed'
  $lines = @(
    '[Version]', 'Class=IEXPRESS', 'SEDVersion=3',
    '[Options]', 'PackagePurpose=InstallApp', 'ShowInstallProgramWindow=0', 'HideExtractAnimation=1', 'UseLongFileName=1',
    'InsideCompressed=0', 'CAB_FixedSize=0', 'CAB_ResvCodeSigning=0', 'RebootMode=N',
    'InstallPrompt=%InstallPrompt%', 'DisplayLicense=%DisplayLicense%', 'FinishMessage=%FinishMessage%', 'TargetName=%TargetName%',
    'FriendlyName=%FriendlyName%', 'AppLaunched=%AppLaunched%', 'PostInstallCmd=%PostInstallCmd%',
    'AdminQuietInstCmd=%AdminQuietInstCmd%', 'UserQuietInstCmd=%UserQuietInstCmd%', 'SourceFiles=SourceFiles',
    '[Strings]', 'InstallPrompt=', 'DisplayLicense=', 'FinishMessage=', "TargetName=$exe", 'FriendlyName=Local-Brain Setup',
    'AppLaunched=cmd /c .\LocalBrain-Install.bat', 'PostInstallCmd=<None>', 'AdminQuietInstCmd=', 'UserQuietInstCmd=',
    'FILE0="LocalBrain-Install.bat"', 'FILE1="neuron-package.zip"', 'FILE2="LocalBrain-Setup-HowTo.txt"',
    '[SourceFiles]', "SourceFiles0=$Stage\", '[SourceFiles0]', '%FILE0%=', '%FILE1%=', '%FILE2%='
  )
  Set-Content -Path $sed -Value $lines -Encoding ASCII
  $p = Start-Process (Join-Path $env:SystemRoot 'System32\iexpress.exe') -ArgumentList '/N', '/Q', 'LocalBrain-Setup.sed' -WorkingDirectory $Work -Wait -PassThru   # a quoted full path makes IExpress fail
  if (-not (Test-Path $exe)) { throw "IExpress did not make the .exe (exit $($p.ExitCode)). Hand over LocalBrain-Setup.zip instead." }
  Say ("4. $exe (" + [math]::Round((Get-Item $exe).Length / 1MB, 1) + ' MB)') Green
  Remove-Item $Work -Recurse -Force -ErrorAction SilentlyContinue
  Write-Host ''
  Say "DONE. Hand over LocalBrain-Setup.exe (or the .zip) from $Out, with LocalBrain-Setup-HowTo.txt." Magenta
} catch {
  Say ('FAILED: ' + $_.Exception.Message) Red
  exit 1
}
