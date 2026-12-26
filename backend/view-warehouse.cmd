@echo off
setlocal
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
pushd "%~dp0"
if not exist ".venv\Scripts\python.exe" goto missing
".venv\Scripts\python.exe" -c "import mesa" >nul 2>&1
if errorlevel 1 goto missing
".venv\Scripts\python.exe" -m app.simulation.cli --input examples/simulation/warehouse_mesa.json --output outputs/simulation/warehouse
if errorlevel 1 goto failed
if /I not "%~1"=="--no-open" start "" "%~dp0outputs\simulation\warehouse\replay.html"
popd
exit /b 0
:missing
echo Install backend dependencies first: python -m pip install -r requirements.txt
:failed
echo Warehouse simulation failed. See the error above.
pause
popd
exit /b 1
