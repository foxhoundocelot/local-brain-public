@echo off
rem Opens Edge with Local-Brain's usage profile: sign in to Claude (claude.ai) and Google (Gemini) once, then close Edge.
rem After that Local-Brain reads both usage pages every 10 minutes in a hidden window and shows them on the wall board.
python "%~dp0plan_usage.py" --signin
pause
