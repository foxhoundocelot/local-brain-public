@echo off
title Kiosk: turn on silent updates
rem Makes the Local-Brain app the board's "device owner", so hub updates install without pressing Install.
rem Needs: USB debugging (or ADB over network) turned on in the board's Developer options, and NO Google account on the board.
rem Undo: on the board, Local-Brain Settings > Silent updates > Turn off silent updates.
set ADB=C:\Android\Sdk\platform-tools\adb.exe
if not exist "%ADB%" ( echo No adb at %ADB%. & pause & exit /b 1 )
set IP=192.168.1.28
set /p IP=Board address [%IP%] (or type usb if it is plugged into this PC by USB cable): 
if /i not "%IP%"=="usb" (
  "%ADB%" connect %IP%:5555
)
echo.
echo Devices adb can see:
"%ADB%" devices
echo If the board shows "unauthorized", press OK on the board to allow this PC, then run this again.
echo.
echo Accounts on the board (must be none):
"%ADB%" shell dumpsys account | findstr /i "Account {"
echo.
"%ADB%" shell dpm set-device-owner com.exampleuser.localbrain/.LbAdmin
echo.
echo "Success: Device owner set" above means silent updates are on.
if /i "%IP%"=="usb" (
  echo Turning on ADB over Wi-Fi for next time ^(lasts until the board restarts^)...
  "%ADB%" tcpip 5555
)
echo "already some accounts" means a Google account is on the board: remove it (or factory reset) and run this again.
pause
