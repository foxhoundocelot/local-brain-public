@echo off
rem Gemini-Review-Replies.bat - Dec 8. Lists the Review Queue and shows the newest answered item's replies.
rem   Gemini-Review-Replies.bat <id>   shows that item.   Archive one: python review_queue.py archive <id>
setlocal
if not "%~1"=="" ( python "%~dp0review_queue.py" show %1 & echo. & pause & exit /b )
python "%~dp0review_queue.py" list all
echo.
for /f "tokens=1" %%i in ('python "%~dp0review_queue.py" list answered') do ( set "LAST=%%i" & goto :got )
:got
if defined LAST if not "%LAST%"=="Nothing" ( echo ===== newest answered: %LAST% ===== & python "%~dp0review_queue.py" show %LAST% )
echo.
pause
