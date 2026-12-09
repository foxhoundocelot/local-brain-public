@echo off
rem Lets your own Tailscale devices (phone, work laptop) open Thoth's chat page (with the sidebar), nobody else.
rem Uses "tailscale serve": no firewall port is opened; it only works inside your tailnet. Undo: BigBrain-Remote-Off.bat
"C:\Program Files\Tailscale\tailscale.exe" serve --bg --https=8443 http://127.0.0.1:8087
echo.
echo On your phone / work PC (Tailscale on), open the https address that "serve status" shows below (port 8443)
"C:\Program Files\Tailscale\tailscale.exe" serve status
pause
