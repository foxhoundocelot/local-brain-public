@echo off
rem Import-Claude-Chats.bat - puts your claude.ai chats into the Local-Brain library (Library\Claude-Chats).
rem 1. On claude.ai: Settings -> Privacy -> Export data. The zip arrives by email; save it in Downloads.
rem 2. Double-click this file (it takes the newest data-*.zip in Downloads), or drag the zip onto it.
rem Running it again on a newer export updates the chats; nothing is duplicated.
title Import Claude chats
python "%~dp0claude_export_to_library.py" %*
echo.
pause
