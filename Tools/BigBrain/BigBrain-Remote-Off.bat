@echo off
rem Stops sharing Thoth's chat page over Tailscale.
"C:\Program Files\Tailscale\tailscale.exe" serve --https=8443 off
"C:\Program Files\Tailscale\tailscale.exe" serve status
pause
