@echo off
rem After the part-holds merge (Dec 3): copies the board notes with the new part names to where the chats read them
rem (Handoff\Notes\notes-callosum.txt). The old notes are kept beside it as notes-callosum.txt.before-part-holds.
set "DST=%~dp0..\Handoff\Notes\notes-callosum.txt"
if exist "%DST%" if not exist "%DST%.before-part-holds" copy /y "%DST%" "%DST%.before-part-holds" >nul
copy /y "%~dp0callosum-notes.txt" "%DST%"
echo.
pause
