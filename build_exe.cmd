@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

where python >nul 2>&1
if errorlevel 1 (
  echo 未找到 Python。请安装 Python 3.9+ 并加入 PATH。
  pause
  exit /b 1
)

rem 使用独立的构建环境，避免污染系统 Python。
if not exist ".build-venv\Scripts\python.exe" (
  echo 正在创建构建环境 .build-venv ...
  python -m venv .build-venv
  if errorlevel 1 goto :err
)
call ".build-venv\Scripts\activate.bat"

python -c "import PyInstaller, numpy" >nul 2>&1
if errorlevel 1 (
  echo 正在安装打包依赖 PyInstaller / numpy ...
  python -m pip install --disable-pip-version-check -r requirements-build.txt
  if errorlevel 1 goto :err
)

python build_exe.py %*
if errorlevel 1 goto :err

echo.
echo 完成：dist\SonyRecovery.exe
pause
exit /b 0

:err
echo.
echo 构建失败，请查看上方错误信息。
pause
exit /b 1
