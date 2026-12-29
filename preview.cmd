@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist frontend\simulation\dist\index.html (
  pushd frontend
  if not exist node_modules call npm.cmd ci
  node simulation/build.mjs
  if errorlevel 1 goto failed
  popd
)
cd backend
set "PYTHONUTF8=1"
set "PYTHON=python"
if exist ".venv\Scripts\python.exe" (
  set "PYTHON=.venv\Scripts\python.exe"
) else if exist ".env.simulation-path" (
  set "PYTHON=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
  set /p "PYTHONPATH="<".env.simulation-path"
)
"%PYTHON%" -m app.preview
if not errorlevel 1 exit /b 0
:failed
echo See docs/web-simulation.md for setup.
pause
exit /b 1
