@echo off
taskkill /F /IM python.exe >nul 2>&1
ping -n 2 127.0.0.1 >nul
python "C:\path\to\SonyRecovery\carve_live.py" >> "C:\path\to\SonyRecovery\carve_live_console.log" 2>&1
