@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================================
echo  SonyRecovery - Sony XAVC S read-only recovery pipeline
echo  Make sure config.py points to the correct card drive,
echo  and run this console as Administrator.
echo ============================================================
echo.

python pipeline\01_probe_final.py
if errorlevel 1 goto :err
python pipeline\02_resolve.py
if errorlevel 1 goto :err
python pipeline\04_batch_recover.py
if errorlevel 1 goto :err
python pipeline\05_verify_out.py
python pipeline\06_moov_times.py
python pipeline\07_rename_by_time.py
python pipeline\08_build_report.py

echo.
echo ============================================================
echo  DONE. Outputs are in the out\ folder.
echo ============================================================
goto :end

:err
echo.
echo [ERROR] Pipeline stopped. See logs\ for details.

:end
pause
endlocal
