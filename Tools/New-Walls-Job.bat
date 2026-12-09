@echo off
rem New-Walls-Job.bat - start the asset queue's walls branch for a new building (shape method). Double-click it.
rem Needs C:\LocalAI\Assets\Code\town_src\walls\plan_<skin>.json and style_<skin>.json (examples: Handoff\kc-tools-nov25\examples).
rem The queue then writes guides + Gemini prompts to town_src\walls\<skin>\ and builds each face once you save its painting
rem as town_src\kc_w_<skin>_<side>.png. Results land in town_art\new\ - nothing goes live until you install.
setlocal
set "W=C:\LocalAI\Assets\Code\town_src\walls"
set /p SKIN=Building skin name (for example apartments2):
if "%SKIN%"=="" exit /b 0
if not exist "%W%\plan_%SKIN%.json" ( echo Missing %W%\plan_%SKIN%.json & pause & exit /b 1 )
if not exist "%W%\style_%SKIN%.json" ( echo Missing %W%\style_%SKIN%.json & pause & exit /b 1 )
set /p DESC=Short description (optional):
if "%DESC%"=="" set "DESC=walls for %SKIN%"
> "C:\LocalAI\Queue\Inbox\walls_%SKIN%.txt" echo set = Town
>> "C:\LocalAI\Queue\Inbox\walls_%SKIN%.txt" echo %SKIN% ^| 1 ^| %DESC% ^| ^| ^| ^| ^| ^| walls
echo.
echo Queued. Within a minute the guides and prompts appear in %W%\%SKIN%\
echo (the Asset queue log says what it wants next). Opening that folder when it is there...
timeout /t 75 /nobreak >nul
if exist "%W%\%SKIN%" start "" "%W%\%SKIN%"
pause
