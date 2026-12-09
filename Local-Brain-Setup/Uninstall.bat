@echo off
rem Uninstall.bat - removes Local-Brain, Neuron and Cortex from this PC (tasks, firewall rules, program folders).
rem It asks before deleting your own files (assets, chats, libraries, models).
rem Nov 23 (audit A104): the folder goes through an environment variable, so an apostrophe in it can't break this line
set "LB_UNINST=%~dp0setup\Uninstall.ps1"
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-NoExit','-File',('\"' + $env:LB_UNINST + '\"'))"
