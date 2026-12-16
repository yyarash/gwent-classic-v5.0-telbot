@echo off
rem Starts the Gwent bot and restarts it if it stops. Keep this window open (and your VPN on).
cd /d "%~dp0"
:loop
python gwentbot.py
echo.
echo The bot stopped. Restarting in 10 seconds... (close this window to quit)
timeout /t 10 /nobreak >nul
goto loop
