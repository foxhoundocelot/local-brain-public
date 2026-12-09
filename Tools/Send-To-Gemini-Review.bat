@echo off
rem Send-To-Gemini-Review.bat - Dec 8. Drag a Staged\<feature> folder onto this file: its brief (.md) and diff (.patch/.diff)
rem go into the Review Queue as a code review. Then in Gemini (bridge on) say: "check the Local-Brain review inbox".
if "%~1"=="" ( echo Drag a Staged folder onto this file. & pause & exit /b 1 )
python "%~dp0review_queue.py" add-staged "%~1"
echo.
pause
