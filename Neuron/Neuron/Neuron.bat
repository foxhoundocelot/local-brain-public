@echo off
rem Neuron: this PC as a Local-Brain node. Starts Neuron (hidden) and opens its window. Safe to run twice.
rem Works from any drive or folder, including the USB stick. Problems are written to logs\launch.log.
powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0Neuron.ps1" %*
