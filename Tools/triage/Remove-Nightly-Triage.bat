@echo off
rem Remove-Nightly-Triage.bat - stops the 6:30 overnight check.
schtasks /Delete /F /TN "Local-Brain Nightly Triage"
pause
