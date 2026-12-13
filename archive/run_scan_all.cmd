@echo off
taskkill /F /PID 61816 >nul 2>&1
ping -n 2 127.0.0.1 >nul
python "C:\path\to\SonyRecovery\scan_all.py" >> "C:\path\to\SonyRecovery\scan_all_console.log" 2>&1
