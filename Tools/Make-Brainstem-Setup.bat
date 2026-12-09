@echo off
rem ==========================================================================
rem  Make-Brainstem-Setup.bat - builds Brainstem-Setup.exe, the one file that puts Brainstem on a laptop.
rem  Double-click it on the hub. No admin. Output: C:\LocalAI\Builds\Brainstem\
rem    Brainstem-Setup.exe        (IExpress, comes with Windows)
rem    Brainstem-Setup.zip        the same, for when a virus scanner blocks the .exe
rem    Brainstem-HowTo.txt
rem  The package is the SAME for the public release and for your own laptop: it holds no hub address, no key and no
rem  name. The laptop learns the hub when it pairs. It refuses to build if anything secret-looking gets in.
rem ==========================================================================
setlocal
set "MK_SELF=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:MK_SELF); $i=$t.IndexOf('#'+'#PS-START'); iex $t.Substring($i)"
echo.
if not defined MK_NOPAUSE pause
exit /b

##PS-START
$ErrorActionPreference = 'Stop'
$Root = if ($env:MK_ROOT) { $env:MK_ROOT } else { 'C:\LocalAI' }
$App  = Join-Path $Root 'Brainstem'
$Py   = Join-Path $Root 'Neuron\Neuron\python'
$Out  = if ($env:MK_OUT) { $env:MK_OUT } else { Join-Path $Root 'Builds\Brainstem' }
$Work = Join-Path $env:TEMP 'Brainstem-Setup-build'; $Pkg = Join-Path $Work 'pkg'; $Stage = Join-Path $Work 'stage'
function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c }
try {
  Say '== Building Brainstem-Setup.exe ==' Magenta
  foreach ($f in @('brainstem.py', 'brainstem.html', 'Brainstem.bat', 'Brainstem-Install.bat', 'Brainstem-HowTo.txt')) {
    if (-not (Test-Path (Join-Path $App $f))) { throw "$f is missing in $App" }
  }
  Remove-Item $Work -Recurse -Force -ErrorAction SilentlyContinue
  New-Item -ItemType Directory -Force $Pkg, $Stage, $Out, (Join-Path $Pkg 'python') | Out-Null
  foreach ($f in @('brainstem.py', 'brainstem.html', 'Brainstem.bat', 'Brainstem-HowTo.txt')) { Copy-Item (Join-Path $App $f) $Pkg }
  $ico = @((Join-Path $App 'brainstem.ico'), (Join-Path $Root 'Neuron\Neuron\neuron.ico')) | Where-Object { Test-Path $_ } | Select-Object -First 1
  if ($ico) { Copy-Item $ico (Join-Path $Pkg 'brainstem.ico') }
  $zips = @(Get-ChildItem $Py -Filter 'python-*.zip' -ErrorAction SilentlyContinue)
  $zips | Copy-Item -Destination (Join-Path $Pkg 'python')
  Say ('1. Package: Brainstem ' + ((Select-String -Path (Join-Path $App 'brainstem.py') -Pattern "^VERSION = '(.+)'").Matches.Groups[1].Value) +
       ', Python: ' + $(if ($zips) { ($zips | ForEach-Object Name) -join ', ' } else { 'none (the laptop needs its own Python)' })) Green

  $bad = @(Get-ChildItem $Pkg -Recurse -File | Where-Object { $_.Name -match '\.(json|ini|pem|key|pfx|p12|env)$|private|hub_priv' -or $_.FullName -match '\\Keys\\' })
  if ($bad) { throw ('refusing to build, unexpected files in the package: ' + (($bad | ForEach-Object Name) -join ', ')) }
  foreach ($f in (Get-ChildItem $Pkg -File -Include '*.py', '*.html', '*.txt', '*.bat' -Recurse)) {
    $t = Get-Content $f.FullName -Raw
    if ($t -match 'PRIVATE KEY|tskey-|100\.\d+\.\d+\.\d+|192\.168\.\d+|C:\\Users\\' -or $t -match ('\b' + [regex]::Escape($env:COMPUTERNAME) + '\b')) { throw "refusing to build, $($f.Name) holds a key, an address or this PC's name" }
  }
  Say '2. Secrets check passed (no keys, no addresses, no settings).' Green

  Compress-Archive -Path (Join-Path $Pkg '*') -DestinationPath (Join-Path $Stage 'brainstem-package.zip') -Force
  Copy-Item (Join-Path $App 'Brainstem-Install.bat'), (Join-Path $App 'Brainstem-HowTo.txt') $Stage
  $zipOut = Join-Path $Out 'Brainstem-Setup.zip'; Remove-Item $zipOut -ErrorAction SilentlyContinue
  Compress-Archive -Path (Join-Path $Stage '*') -DestinationPath $zipOut -Force
  Copy-Item (Join-Path $App 'Brainstem-HowTo.txt') $Out -Force
  Say "3. $zipOut" Green

  $exe = Join-Path $Out 'Brainstem-Setup.exe'; Remove-Item $exe -ErrorAction SilentlyContinue
  $sed = Join-Path $Work 'Brainstem-Setup.sed'
  Set-Content -Path $sed -Encoding ASCII -Value @(
    '[Version]', 'Class=IEXPRESS', 'SEDVersion=3',
    '[Options]', 'PackagePurpose=InstallApp', 'ShowInstallProgramWindow=0', 'HideExtractAnimation=1', 'UseLongFileName=1',
    'InsideCompressed=0', 'CAB_FixedSize=0', 'CAB_ResvCodeSigning=0', 'RebootMode=N',
    'InstallPrompt=%InstallPrompt%', 'DisplayLicense=%DisplayLicense%', 'FinishMessage=%FinishMessage%', 'TargetName=%TargetName%',
    'FriendlyName=%FriendlyName%', 'AppLaunched=%AppLaunched%', 'PostInstallCmd=%PostInstallCmd%',
    'AdminQuietInstCmd=%AdminQuietInstCmd%', 'UserQuietInstCmd=%UserQuietInstCmd%', 'SourceFiles=SourceFiles',
    '[Strings]', 'InstallPrompt=', 'DisplayLicense=', 'FinishMessage=', "TargetName=$exe", 'FriendlyName=Brainstem Setup',
    'AppLaunched=cmd /c .\Brainstem-Install.bat', 'PostInstallCmd=<None>', 'AdminQuietInstCmd=', 'UserQuietInstCmd=',
    'FILE0="Brainstem-Install.bat"', 'FILE1="brainstem-package.zip"', 'FILE2="Brainstem-HowTo.txt"',
    '[SourceFiles]', "SourceFiles0=$Stage\", '[SourceFiles0]', '%FILE0%=', '%FILE1%=', '%FILE2%=')
  $p = Start-Process (Join-Path $env:SystemRoot 'System32\iexpress.exe') -ArgumentList '/N', '/Q', 'Brainstem-Setup.sed' -WorkingDirectory $Work -Wait -PassThru
  if (-not (Test-Path $exe)) { throw "IExpress did not make the .exe (exit $($p.ExitCode)). Use Brainstem-Setup.zip instead." }
  Say "4. $exe" Green
  Remove-Item $Work -Recurse -Force -ErrorAction SilentlyContinue
  Say "DONE. Copy Brainstem-Setup.exe (or the .zip) from $Out to the laptop and run it." Magenta
} catch { Say ('FAILED: ' + $_.Exception.Message) Red; exit 1 }
