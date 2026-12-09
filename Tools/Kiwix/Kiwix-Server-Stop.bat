@echo off
rem Stops Local-Brain's "local web" (kiwix-serve). Chats then fall back to the internet search.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Kiwix-Server.ps1" -Stop
timeout /t 5
