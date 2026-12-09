@echo off
rem Install-Ghidra.bat  (Claude, 2026-11-15, for Local-Brain v39's firmware agent)
rem Puts Ghidra (the free NSA decompiler) and the Java it needs into Tools\Ghidra (next to this file). No admin, nothing is
rem installed into Windows: it only downloads two zip files and unpacks them. Safe to run again (it skips what is there).
rem   Java  : Eclipse Temurin JDK 25 (Ghidra 12.2 needs 25 or newer), from adoptium.net (the official builds)
rem   Ghidra: the newest release from github.com/NationalSecurityAgency/ghidra (the official repo)
rem Local-Brain finds it by itself afterwards. Log: Install-Ghidra-Log.txt next to this file.
set "LB_TOOLS=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText('%~f0'); iex $t.Substring($t.IndexOf('#'+'PS-START'))"
echo.
pause
exit /b

#PS-START
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = 'Tls12'
$Tools = $env:LB_TOOLS.TrimEnd('\'); $Root = Join-Path $Tools 'Ghidra'; $Log = Join-Path $Tools 'Install-Ghidra-Log.txt'      # E1: next to this file, wherever Local-Brain is
function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c; Add-Content -Path $Log -Value ((Get-Date -Format 'MM-dd HH:mm:ss') + '  ' + $m) -ErrorAction SilentlyContinue }
New-Item -ItemType Directory -Force -Path $Root | Out-Null
Say 'Ghidra + Java for the firmware agent' 'Cyan'
$free = [math]::Round((Get-PSDrive C).Free / 1GB)
if ($free -lt 5) { Say "Only $free GB free on C:. This needs about 2 GB: make room first." 'Red'; return }

# ---- 1. Java 25 (Ghidra 12 needs 25; the old Java 21 folder is left alone)
$jdk = Get-ChildItem $Root -Directory -Filter 'jdk-25*' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($jdk -and (Test-Path (Join-Path $jdk.FullName 'bin\java.exe'))) { Say "1. Java is already here: $($jdk.Name)" 'Green' }
else {
  Say '1. Downloading Java 25 (about 200 MB)...' 'Cyan'
  $zip = Join-Path $Root 'jdk25.zip'
  & curl.exe -L --fail --retry 3 -C - -o $zip 'https://api.adoptium.net/v3/binary/latest/25/ga/windows/x64/jdk/hotspot/normal/eclipse'
  if ($LASTEXITCODE -ne 0) { Say '   Java download failed. Check the internet and run this again.' 'Red'; return }
  Expand-Archive -Path $zip -DestinationPath $Root -Force; Remove-Item $zip
  $jdk = Get-ChildItem $Root -Directory -Filter 'jdk-25*' | Select-Object -First 1
  if (-not $jdk) { Say '   Java did not unpack.' 'Red'; return }
  Say "   Java ready: $($jdk.Name)" 'Green'
}
$java = Join-Path $jdk.FullName 'bin\java.exe'
$jv = cmd /c "`"$java`" -version 2>&1" | Select-Object -First 1      # via cmd: PowerShell 5.1 treats Java's normal stderr output as an error
Say "   $jv"

# ---- 2. Ghidra (newest official release)
$gh = Get-ChildItem $Root -Directory -Filter 'ghidra_*' -ErrorAction SilentlyContinue | Sort-Object Name -Descending | Select-Object -First 1
if ($gh -and (Test-Path (Join-Path $gh.FullName 'support\analyzeHeadless.bat'))) { Say "2. Ghidra is already here: $($gh.Name)" 'Green' }
else {
  Say '2. Finding the newest Ghidra release...' 'Cyan'
  $rel = Invoke-RestMethod 'https://api.github.com/repos/NationalSecurityAgency/ghidra/releases/latest' -Headers @{ 'User-Agent' = 'Local-Brain' }
  $asset = $rel.assets | Where-Object { $_.name -like 'ghidra_*_PUBLIC_*.zip' } | Select-Object -First 1
  if (-not $asset) { Say '   Could not find the Ghidra download on GitHub.' 'Red'; return }
  if ($asset.browser_download_url -notlike 'https://github.com/NationalSecurityAgency/ghidra/releases/download/*') { Say '   Unexpected download address, stopping.' 'Red'; return }
  Say ("   Downloading $($asset.name) (" + [math]::Round($asset.size / 1MB) + ' MB)...')
  $zip = Join-Path $Root $asset.name
  & curl.exe -L --fail --retry 3 -C - -o $zip $asset.browser_download_url
  if ($LASTEXITCODE -ne 0) { Say '   Ghidra download failed. Run this again to resume.' 'Red'; return }
  if ((Get-Item $zip).Length -ne $asset.size) { Say '   The download is the wrong size. Run this again.' 'Red'; return }
  Say '   Unpacking (a minute or two)...'
  Expand-Archive -Path $zip -DestinationPath $Root -Force; Remove-Item $zip
  $gh = Get-ChildItem $Root -Directory -Filter 'ghidra_*' | Sort-Object Name -Descending | Select-Object -First 1
  Say "   Ghidra ready: $($gh.Name)" 'Green'
}

# ---- 3. where things are, for Local-Brain (Tools\Ghidra\ghidra.json)
$info = [ordered]@{ ghidra = $gh.FullName; headless = (Join-Path $gh.FullName 'support\analyzeHeadless.bat'); java_home = $jdk.FullName; installed = (Get-Date -Format s) }
$info | ConvertTo-Json | Set-Content -Path (Join-Path $Root 'ghidra.json') -Encoding UTF8
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'projects') | Out-Null
# a launcher so you can open Ghidra's own window with this Java
Set-Content -Path (Join-Path $Root 'Open-Ghidra.bat') -Encoding ASCII -Value ("@echo off`r`nset `"JAVA_HOME=" + $jdk.FullName + "`"`r`nstart `"`" `"" + (Join-Path $gh.FullName 'ghidraRun.bat') + "`"`r`n")
Say '3. Saved the paths for Local-Brain (Tools\Ghidra\ghidra.json).' 'Green'
Say ''
Say 'Done. The firmware agent can now list functions and decompile. To open Ghidra yourself: Tools\Ghidra\Open-Ghidra.bat' 'Green'
