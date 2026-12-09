@echo off
setlocal EnableDelayedExpansion
title Get code libraries for Local-Brain
rem ============================================================================
rem  Get-Code-Libraries.bat   (written by Claude, 2026-11-14)
rem  Downloads official example code and reference docs into C:\LocalAI\Library
rem  so the chat AI can look things up. Each folder shows up as a library on
rem  Local-Brain's chat page. Run it again any time to update. About 300 MB.
rem  It only downloads files. It does not touch Local-Brain, the queue or the AI.
rem
rem  VERSIONS: leave a TAG empty to get the newest. To match the version your
rem  PlatformIO projects build against, put the release tag here, e.g.
rem      set "ESP32_ARDUINO_TAG=2.0.17"
rem  then delete that library's folder and run this again.
rem ============================================================================
set "LIB=C:\LocalAI\Library"
set "LOG=C:\LocalAI\Logs\get-code-libraries.log"
set "ESP32_ARDUINO_TAG="
set "ESP_IDF_TAG="
set "PICO_SDK_TAG="
set "ARDUINO_PICO_TAG="
set "RAYLIB_TAG="

set /a OK=0
set /a FAILS=0
where git >nul 2>nul
if errorlevel 1 goto :nogit
if not exist "%LIB%" mkdir "%LIB%"
if not exist "C:\LocalAI\Logs" mkdir "C:\LocalAI\Logs"
echo ==== %date% %time% start >> "%LOG%"

call :get "ESP32-Arduino"       "https://github.com/espressif/arduino-esp32.git"         "%ESP32_ARDUINO_TAG%" "libraries cores/esp32 docs/en"
call :get "ESP-IDF-Examples"    "https://github.com/espressif/esp-idf.git"               "%ESP_IDF_TAG%"       "examples"
call :get "ESP-NOW"             "https://github.com/espressif/esp-now.git"               ""                    ""
call :get "ESP32-AudioI2S"      "https://github.com/schreibfaul1/ESP32-audioI2S.git"     ""                    ""
call :get "Pico-Examples"       "https://github.com/raspberrypi/pico-examples.git"       ""                    ""
call :get "Pico-SDK"            "https://github.com/raspberrypi/pico-sdk.git"            "%PICO_SDK_TAG%"      "src docs"
call :get "Arduino-Pico"        "https://github.com/earlephilhower/arduino-pico.git"     "%ARDUINO_PICO_TAG%"  "libraries cores/rp2040 docs"
call :get "Raylib"              "https://github.com/raysan5/raylib.git"                  "%RAYLIB_TAG%"        "examples src"
call :get "PlatformIO-Examples" "https://github.com/platformio/platformio-examples.git"  ""                    ""
call :get "CSharp-Docs"         "https://github.com/dotnet/docs.git"                     ""                    "docs/csharp"

echo.
echo ============================================================
echo  Done: !OK! libraries ready, !FAILS! failed.
echo  Folder: %LIB%
echo  Log:    %LOG%
echo  Pick a library on Local-Brain's chat page to use it.
echo ============================================================
echo ==== %date% %time% done: !OK! ok, !FAILS! failed >> "%LOG%"
echo.
pause
exit /b 0

:nogit
echo Git was not found on this PC. Install Git for Windows, then run this again.
pause
exit /b 1

rem ---------------------------------------------------------------------------
rem  :get  name  url  tag  "folders to keep (empty = the whole repo)"
rem ---------------------------------------------------------------------------
:get
set "NAME=%~1"
set "URL=%~2"
set "TAG=%~3"
set "PATHS=%~4"
set "DIR=%LIB%\%NAME%\src"
echo.
echo --- %NAME%
if exist "%DIR%\.git" goto :update
if exist "%DIR%" rmdir /s /q "%DIR%"
if not exist "%LIB%\%NAME%" mkdir "%LIB%\%NAME%"
set "BR="
if not "%TAG%"=="" set "BR=--branch %TAG%"
if "%PATHS%"=="" goto :clonefull
git -c core.longpaths=true clone --quiet --depth 1 --filter=blob:none --sparse %BR% "%URL%" "%DIR%"
if errorlevel 1 goto :failed
git -C "%DIR%" -c core.longpaths=true sparse-checkout set %PATHS%
if errorlevel 1 goto :failed
goto :finish
:clonefull
git -c core.longpaths=true clone --quiet --depth 1 %BR% "%URL%" "%DIR%"
if errorlevel 1 goto :failed
goto :finish
:update
echo     already here, checking for updates
git -C "%DIR%" -c core.longpaths=true pull --quiet --ff-only --depth 1
if errorlevel 1 echo     no update taken - a pinned version stays as it is
:finish
rem  Arduino sketches are .ino files, which Local-Brain's library does not read.
rem  Keep a .ino.cpp copy next to each one so the AI can find them.
for /r "%DIR%" %%F in (*.ino) do copy /y "%%F" "%%F.cpp" >nul 2>nul
set "VER=unknown"
for /f "delims=" %%V in ('git -C "%DIR%" log -1 "--format=%%h  %%cs"') do set "VER=%%V"
if not "%TAG%"=="" set "VER=%TAG%  !VER!"
> "%LIB%\%NAME%\VERSION.txt" echo %NAME% from %URL%
>> "%LIB%\%NAME%\VERSION.txt" echo version: !VER!
>> "%LIB%\%NAME%\VERSION.txt" echo fetched: %date% %time%
echo     ready: !VER!
echo %NAME% ok !VER! >> "%LOG%"
set /a OK+=1
goto :eof
:failed
echo     FAILED to download %NAME% - see the message above. The others carry on.
echo %NAME% FAILED >> "%LOG%"
set /a FAILS+=1
goto :eof
