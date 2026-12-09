@echo off
rem Starts Local-Brain's "local web" (kiwix-serve over every .zim in D:\LocalAI-Data\Reference).
rem Also rebuilds the book list, so run it again after downloading new .zim files. Safe to run twice.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Kiwix-Server.ps1" -Start
echo.
echo Open http://127.0.0.1:8194 in a browser to look through the books.
timeout /t 10
