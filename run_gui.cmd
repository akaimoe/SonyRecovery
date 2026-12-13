@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem 读写裸卷需要管理员权限；不是管理员时自动弹 UAC 重新启动自己。
fltmc >nul 2>&1
if errorlevel 1 (
  echo 正在请求管理员权限...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)

rem 优先使用 pythonw，避免留下黑色控制台窗口。
where pythonw >nul 2>&1
if not errorlevel 1 (
  start "" pythonw "%~dp0gui.py"
  exit /b
)

python "%~dp0gui.py"
if errorlevel 1 (
  echo.
  echo GUI 启动失败。请确认已安装 Python 3.9+ 并加入 PATH。
  pause
)
endlocal
