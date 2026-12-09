@echo off
rem Adds the "no ink outlines / no glare" wording to the 3D-paint styles in Queue\styles.json (Dec 3, mvpaint dial-in).
rem The old file is kept beside it as styles.json.before-no-ink. Safe to run twice.
python "%~dp0mvpaint\styles_no_ink.py" --apply
echo.
pause
