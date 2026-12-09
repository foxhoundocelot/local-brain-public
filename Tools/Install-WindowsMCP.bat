@echo off
rem Install-WindowsMCP.bat - installs Windows-MCP (lets the local chat AI click, type and open apps) once.
rem After this it runs offline. Double-click it; it takes a minute. A log goes to C:\LocalAI\Logs\install-windows-mcp.log
setlocal
set LOG=C:\LocalAI\Logs\install-windows-mcp.log
set UV=%USERPROFILE%\.local\bin\uv.exe
if not exist "%UV%" set UV=uv
echo Installing Windows-MCP... (needs the internet once)
echo ===== %date% %time% ===== > "%LOG%"
"%UV%" tool install --upgrade windows-mcp >> "%LOG%" 2>&1
echo ----- where it went >> "%LOG%"
dir "%USERPROFILE%\.local\bin\windows-mcp*.exe" >> "%LOG%" 2>&1
echo ----- help >> "%LOG%"
"%USERPROFILE%\.local\bin\windows-mcp.exe" --help >> "%LOG%" 2>&1
"%USERPROFILE%\.local\bin\windows-mcp.exe" serve --help >> "%LOG%" 2>&1
if exist "%USERPROFILE%\.local\bin\windows-mcp.exe" (
  echo DONE >> "%LOG%"
  echo.
  echo Windows-MCP is installed. Tell Claude "done" - it finishes the setup from here.
) else (
  echo FAILED >> "%LOG%"
  echo.
  echo Something went wrong. Tell Claude - the log is in C:\LocalAI\Logs\install-windows-mcp.log
)
pause
