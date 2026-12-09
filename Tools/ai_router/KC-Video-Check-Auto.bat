@echo off
rem KC-Video-Check-Auto.bat - drag the test run folder (the -kcshots folder, or its video folder) onto this file.
rem Like KC-Video-Check.bat, but the AI router picks who looks at the stills: the free Gemma key first, then the
rem local vision models, agy last. When one runs out the next one takes over. Add --allow-gpu after the folder to
rem let it use the video eye on the P40 (only when the Callosum board shows the card free).
set "F=%~1"
if "%F%"=="" set /p "F=Folder of the test run (the -kcshots folder): "
python "%~dp0kc_video_auto.py" "%F%" %2 %3 %4 %5
echo.
pause
