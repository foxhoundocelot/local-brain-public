@echo off
rem Intranet drives (Z440 / Cortex): pick which drives Local-Brain and Claude may use through N:\Drives. Asks for admin.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0intranet-drives.ps1"
