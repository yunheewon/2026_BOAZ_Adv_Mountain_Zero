@echo off
setlocal
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
pushd "%~dp0"
if not exist ".venv\Scripts\python.exe" goto failed
".venv\Scripts\python.exe" -m app.simulation.editor_server
if errorlevel 1 goto failed
popd
exit /b 0
:failed
echo Editor failed. Install backend dependencies: python -m pip install -r requirements.txt
pause
popd
exit /b 1
