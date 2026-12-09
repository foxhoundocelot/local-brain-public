@echo off
rem Kiosk remote: pair a tablet. Opens Local-Brain on this PC with the "Add a kiosk remote" window (QR code + one-time code).
title Kiosk remote - pair a tablet
start "" "http://127.0.0.1:8190/?kremote=1"
