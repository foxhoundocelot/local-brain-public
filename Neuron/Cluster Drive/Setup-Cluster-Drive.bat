@echo off
title Cluster drive (N:)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Setup-Cluster-Drive.ps1"
echo.
pause
