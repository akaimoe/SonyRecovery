@echo off
taskkill /F /PID 3736 >nul 2>&1
ping -n 2 127.0.0.1 >nul
python "C:\path\to\SonyRecovery\probe3.py" >> "C:\path\to\SonyRecovery\probe3_console.log" 2>&1
