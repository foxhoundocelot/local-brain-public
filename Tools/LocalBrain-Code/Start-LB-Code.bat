@echo off
rem Local-Brain Code: VS Code with the Continue side panel, using Local-Brain's chat AI (port 8080).
rem Double-click = opens the test project. Drag a project folder onto this file = opens that folder.
set "BASE=D:\LocalAI-Tools\lb-code"
if not exist "D:\" set "BASE=%LOCALAPPDATA%\lb-code"
if not exist "%BASE%\ext" (
  echo Local-Brain Code is not installed yet. Run Install-LB-Code.bat first.
  pause
  exit /b 1
)
set "CONTINUE_GLOBAL_DIR=%BASE%\continue"
set "PLATFORMIO_CORE_DIR=D:\LocalAI-Tools\platformio"
if not exist "D:\" set "PLATFORMIO_CORE_DIR=%LOCALAPPDATA%\lb-platformio"
set "PATH=%PLATFORMIO_CORE_DIR%\penv\Scripts;%PATH%"
set "FOLDER=%~1"
if "%FOLDER%"=="" set "FOLDER=%BASE%\TestProject"
start "" code --user-data-dir "%BASE%\data" --extensions-dir "%BASE%\ext" "%FOLDER%"
