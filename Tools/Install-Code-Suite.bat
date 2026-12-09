@echo off
title Local-Brain - Code tab setup
echo.
echo  Local-Brain's Code tab needs two things (Claude Code is already installed):
echo    1. pywinpty, for the Python that runs Local-Brain (the real terminal in the page)
echo    2. OpenCode, the open-source coding agent, into D:\LocalAI-Tools\opencode
echo  Nothing else on this PC is changed.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-Code-Suite.ps1"
echo.
pause
