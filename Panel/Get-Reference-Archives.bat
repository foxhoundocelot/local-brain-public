@echo off
setlocal EnableDelayedExpansion
title Get reference archives for the cluster
rem ============================================================================
rem  Get-Reference-Archives.bat   (written by Claude, 2026-11-14)
rem
rem  Downloads free, offline reference libraries (Kiwix ZIM archives) plus the
rem  BioCLIP 2 species-ID vision model, and the Kiwix server that lets every PC
rem  on the network read them in a browser. Safe to stop and run again: half-
rem  finished downloads carry on where they stopped, finished ones are skipped.
rem
rem  It only downloads. It does not touch Local-Brain, the queue or the AI.
rem  Every archive is checked against Kiwix's own SHA-256 checksum.
rem
rem  WHAT (turn a group off by setting it to 0):
rem    CODE     C, C++, CMake, Git, Python, PowerShell docs; GameDev Q&A   ~531 MB
rem    PREP     survival manual, post-disaster, water, knots, food, ready.gov ~3 GB
rem    MEDICAL  Wikipedia medicine, MDWiki, LibreTexts med, NHS medicines,
rem             CDC travel health, pathology, Gutenberg medicine          ~7 GB
rem    REPAIR   iFixit, Q&A for electronics, Arduino, Raspberry Pi, reverse
rem             engineering, robotics, 3D printing, DIY, mechanics, ham ... ~15 GB
rem    NATURE   Wikispecies, gardening, biology, outdoors Q&A, LibreTexts
rem             biology, Gutenberg agriculture + science (old field guides) ~28 GB
rem    SHOP     Gutenberg technology (old machine-shop, metalwork, electrical
rem             textbooks), LibreTexts engineering + trades, Wikibooks,
rem             Appropedia, Low-tech Magazine, physics/chem/maths           ~26 GB
rem    BIG      all of English Wikipedia with pictures (~119 GB) and all of
rem             Stack Overflow (~107 GB). Downloaded last.                   ~226 GB
rem    BIOCLIP  BioCLIP 2 (MIT licence): identifies plants, animals, fungi
rem             from a photo, ~1.6 GB. Local-Brain does not use it yet.
rem
rem  Where it goes: N:\Reference (the Z440's cluster drive) when N: exists,
rem  otherwise C:\LocalAI\Reference. Change DEST below to put it elsewhere.
rem  A file is skipped if the drive would be left with under 20 GB free.
rem ============================================================================
set "DEST="
if exist "N:\" set "DEST=N:\Reference"
if not defined DEST set "DEST=C:\LocalAI\Reference"
set GET_CODE=1
set GET_PREP=1
set GET_MEDICAL=1
set GET_REPAIR=1
set GET_NATURE=1
set GET_SHOP=1
set GET_BIG=1
set GET_BIOCLIP=1
set VERIFY=1
set "KIWIX=https://download.kiwix.org/zim"
set "KTOOLS=https://download.kiwix.org/release/kiwix-tools/kiwix-tools_win-x86_64-3.8.1.zip"
set "HF=https://huggingface.co/imageomics/bioclip-2/resolve/main"

where curl >nul 2>nul || (echo curl.exe was not found. It comes with Windows 10 and 11. & pause & exit /b 1)
if not exist "%DEST%\Archives" mkdir "%DEST%\Archives" 2>nul
if not exist "%DEST%\Archives" (echo Could not make %DEST%\Archives. & pause & exit /b 1)
set "LOG=%DEST%\get-reference.log"
set /a OK=0, SKIP=0, FAIL=0, ROOM=0
echo ==== %date% %time% start, to %DEST% >> "%LOG%"
echo Saving to %DEST%   (log: %LOG%)
echo.

rem ----- the Kiwix server (lets any PC read the archives at http://^<this PC^>:8095)
if not exist "%DEST%\kiwix-tools\kiwix-serve.exe" (
  echo --- Kiwix server
  curl.exe -L --fail --retry 5 --retry-delay 10 -o "%DEST%\kiwix-tools.zip" "%KTOOLS%"
  if not errorlevel 1 (
    mkdir "%DEST%\kiwix-tools" 2>nul
    tar -xf "%DEST%\kiwix-tools.zip" -C "%DEST%\kiwix-tools"
    for /r "%DEST%\kiwix-tools" %%E in (kiwix-serve.exe kiwix-manage.exe) do if exist "%%E" if /i not "%%~dpE"=="%DEST%\kiwix-tools\" copy /y "%%~dpE*" "%DEST%\kiwix-tools\" >nul
    del "%DEST%\kiwix-tools.zip"
  ) else (echo     could not download the Kiwix server & echo kiwix-tools FAILED >> "%LOG%")
)
call :server_script

rem ----- the archives: group, Kiwix folder, file, size in MB
call :zim code     devdocs         devdocs_en_cpp_2026-10.zim 8
call :zim code     devdocs         devdocs_en_c_2026-10.zim 1
call :zim code     devdocs         devdocs_en_cmake_2026-10.zim 3
call :zim code     devdocs         devdocs_en_git_2026-10.zim 2
call :zim code     devdocs         devdocs_en_python_2026-10.zim 5
call :zim code     devdocs         devdocs_en_powershell_2026-10.zim 2
call :zim code     devdocs         devdocs_en_bash_2026-10.zim 1
call :zim code     stack_exchange  gamedev.stackexchange.com_en_all_2026-10.zim 509
call :zim prep     other           survivors_en_all_maxi_2026-09.zim 131
call :zim prep     other           zimgit-post-disaster_en_2024-05.zim 615
call :zim prep     other           zimgit-water_en_2024-08.zim 20
call :zim prep     other           zimgit-knots_en_2024-08.zim 27
call :zim prep     other           zimgit-food-preparation_en_2025-04.zim 93
call :zim prep     zimit           ready.gov_en_all_2026-10.zim 1946
call :zim medical  wikipedia       wikipedia_en_medicine_maxi_2026-10.zim 1741
call :zim medical  other           mdwiki_en_all_maxi_2025-11.zim 2150
call :zim medical  libretexts      libretexts.org_en_med_2025-01.zim 1126
call :zim medical  zimit           nhs.uk_en_medicines_2026-09b.zim 15
call :zim medical  zimit           wwwnc.cdc.gov_en_all_2024-11.zim 170
call :zim medical  other           librepathology_en_all_maxi_2026-09.zim 91
call :zim medical  other           zimgit-medicine_en_2024-08.zim 67
call :zim medical  zimit           irp.fas.org_en_military-medicine_2026-10.zim 62
call :zim medical  gutenberg       gutenberg_en_lcc-r_2026-03.zim 1946
call :zim repair   ifixit          ifixit_en_all_2025-12.zim 3379
call :zim repair   stack_exchange  electronics.stackexchange.com_en_all_2026-10.zim 4096
call :zim repair   stack_exchange  arduino.stackexchange.com_en_all_2026-10.zim 248
call :zim repair   stack_exchange  raspberrypi.stackexchange.com_en_all_2026-10.zim 285
call :zim repair   stack_exchange  reverseengineering.stackexchange.com_en_all_2026-10.zim 110
call :zim repair   stack_exchange  retrocomputing.stackexchange.com_en_all_2026-10.zim 120
call :zim repair   stack_exchange  robotics.stackexchange.com_en_all_2026-10.zim 232
call :zim repair   stack_exchange  3dprinting.stackexchange.com_en_all_2026-10.zim 115
call :zim repair   stack_exchange  engineering.stackexchange.com_en_all_2026-10.zim 247
call :zim repair   stack_exchange  woodworking.stackexchange.com_en_all_2026-10.zim 102
call :zim repair   stack_exchange  diy.stackexchange.com_en_all_2026-10.zim 1946
call :zim repair   stack_exchange  mechanics.stackexchange.com_en_all_2026-10.zim 326
call :zim repair   stack_exchange  ham.stackexchange.com_en_all_2026-10.zim 74
call :zim repair   stack_exchange  iot.stackexchange.com_en_all_2026-10.zim 20
call :zim repair   stack_exchange  networkengineering.stackexchange.com_en_all_2026-10.zim 124
call :zim repair   stack_exchange  superuser.com_en_all_2026-10.zim 3789
call :zim repair   stack_exchange  android.stackexchange.com_en_all_2026-10.zim 393
call :zim repair   stack_exchange  crafts.stackexchange.com_en_all_2026-10.zim 56
call :zim nature   other           wikispecies_en_all_maxi_2026-10.zim 3379
call :zim nature   stack_exchange  gardening.stackexchange.com_en_all_2026-10.zim 890
call :zim nature   stack_exchange  biology.stackexchange.com_en_all_2026-10.zim 405
call :zim nature   stack_exchange  outdoors.stackexchange.com_en_all_2026-10.zim 135
call :zim nature   libretexts      libretexts.org_en_bio_2025-01.zim 2150
call :zim nature   gutenberg       gutenberg_en_lcc-s_2026-03.zim 4301
call :zim nature   gutenberg       gutenberg_en_lcc-q_2026-03.zim 16896
call :zim nature   other           wikivet.net_en_all_maxi_2026-07a.zim 54
call :zim shop     gutenberg       gutenberg_en_lcc-t_2026-03.zim 12595
call :zim shop     libretexts      libretexts.org_en_eng_2025-01.zim 647
call :zim shop     libretexts      libretexts.org_en_workforce_2026-01.zim 490
call :zim shop     wikibooks       wikibooks_en_all_maxi_2026-10.zim 4506
call :zim shop     other           appropedia_en_all_maxi_2026-02.zim 555
call :zim shop     zimit           solar.lowtechmagazine.com_mul_all_2025-01.zim 668
call :zim shop     wikipedia       wikipedia_en_physics_maxi_2026-10.zim 870
call :zim shop     wikipedia       wikipedia_en_chemistry_maxi_2026-10.zim 366
call :zim shop     wikipedia       wikipedia_en_mathematics_maxi_2026-09.zim 950
call :zim shop     libretexts      libretexts.org_en_phys_2026-01.zim 534
call :zim shop     libretexts      libretexts.org_en_chem_2025-01.zim 2048
call :zim shop     stack_exchange  chemistry.stackexchange.com_en_all_2026-10.zim 400
call :zim shop     stack_exchange  physics.stackexchange.com_en_all_2026-10.zim 1741
call :zim big      wikipedia       wikipedia_en_all_maxi_2026-08.zim 121549
call :zim big      stack_exchange  stackoverflow.com_en_all_2026-07.zim 109568

rem ----- BioCLIP 2, the species-ID vision model
if "%GET_BIOCLIP%"=="1" (
  echo.
  echo --- BioCLIP 2
  mkdir "%DEST%\Models\BioCLIP-2" 2>nul
  for %%F in (open_clip_config.json tokenizer.json tokenizer_config.json special_tokens_map.json vocab.json merges.txt README.md open_clip_model.safetensors) do (
    if not exist "%DEST%\Models\BioCLIP-2\%%F" (
      curl.exe -L --fail --retry 5 --retry-delay 10 -C - -o "%DEST%\Models\BioCLIP-2\%%F.part" "%HF%/%%F" && move /y "%DEST%\Models\BioCLIP-2\%%F.part" "%DEST%\Models\BioCLIP-2\%%F" >nul
    )
  )
  if exist "%DEST%\Models\BioCLIP-2\open_clip_model.safetensors" (echo     ready & echo BioCLIP-2 ok >> "%LOG%") else (echo     FAILED & echo BioCLIP-2 FAILED >> "%LOG%")
)

echo.
echo ============================================================
echo  Done: !OK! downloaded, !SKIP! already here, !FAIL! failed, !ROOM! skipped for space.
echo  Archives: %DEST%\Archives
echo  To read them on any PC: run %DEST%\Start-Reference-Server.bat
echo  on the PC that holds them, then open http://^<that PC^>:8095
echo  Log: %LOG%
echo ============================================================
echo ==== %date% %time% done: !OK! ok, !SKIP! already, !FAIL! failed, !ROOM! no room >> "%LOG%"
pause
exit /b 0

rem ---------------------------------------------------------------------------
:zim
rem  %1 group  %2 Kiwix folder  %3 file  %4 size in MB
if not "!GET_%~1!"=="1" goto :eof
set "DIR=%DEST%\Archives\%~1"
set "OUT=!DIR!\%~3"
echo --- %~1: %~3 (%~4 MB)
if exist "!OUT!" (echo     already here & set /a SKIP+=1 & goto :eof)
if not exist "!DIR!" mkdir "!DIR!"
set "FREE="
for /f "usebackq" %%M in (`powershell -NoProfile -Command "[math]::Floor((New-Object System.IO.DriveInfo('%DEST:~0,2%')).AvailableFreeSpace/1MB)"`) do set "FREE=%%M"
if defined FREE (
  set /a NEED=%~4 + 20480
  if !FREE! LSS !NEED! (echo     skipped: !FREE! MB free, needs %~4 MB and 20 GB to spare & echo %~3 NO ROOM >> "%LOG%" & set /a ROOM+=1 & goto :eof)
)
curl.exe -L --fail --retry 5 --retry-delay 15 -C - -o "!OUT!.part" "%KIWIX%/%~2/%~3"
if errorlevel 1 (echo     FAILED to download - run this again later to carry on & echo %~3 FAILED download >> "%LOG%" & set /a FAIL+=1 & goto :eof)
if "%VERIFY%"=="1" (
  set "WANT=" & set "GOT="
  for /f "tokens=1" %%H in ('curl.exe -sL --fail "%KIWIX%/%~2/%~3.sha256"') do if not defined WANT set "WANT=%%H"
  for /f "skip=1 tokens=*" %%H in ('certutil -hashfile "!OUT!.part" SHA256') do if not defined GOT set "GOT=%%H"
  set "GOT=!GOT: =!"
  if defined WANT if /i not "!WANT!"=="!GOT!" (
    echo     checksum does NOT match - deleted, it will download again next run
    del "!OUT!.part" & echo %~3 FAILED checksum >> "%LOG%" & set /a FAIL+=1 & goto :eof
  )
  if not defined WANT echo     ^(no checksum published; not checked^)
)
move /y "!OUT!.part" "!OUT!" >nul
echo     ready & echo %~3 ok >> "%LOG%"
set /a OK+=1
goto :eof

rem ---------------------------------------------------------------------------
:server_script
> "%DEST%\Start-Reference-Server.bat" (
  echo @echo off
  echo setlocal EnableDelayedExpansion
  echo title Reference library server
  echo rem Serves every .zim under Archives to the home network on port 8095.
  echo rem Windows may ask once whether kiwix-serve may use the network: allow Private networks.
  echo cd /d "%%~dp0"
  echo if exist library.xml del library.xml
  echo for /r Archives %%%%Z in ^(*.zim^) do kiwix-tools\kiwix-manage.exe library.xml add "%%%%Z" ^>nul
  echo echo Reference library: open http://localhost:8095 here, or http://%%COMPUTERNAME%%:8095 on another PC.
  echo kiwix-tools\kiwix-serve.exe --library --port=8095 library.xml
  echo pause
)
goto :eof
