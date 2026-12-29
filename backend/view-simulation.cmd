@echo off
setlocal
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
pushd "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python virtual environment not found: backend\.venv
  pause
  popd
  exit /b 1
)
".venv\Scripts\python.exe" -m app.simulation.cli --input examples/simulation/crossing_baseline.json --output outputs/simulation/baseline
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m app.simulation.cli --input examples/simulation/crossing_speed_limit.json --output outputs/simulation/speed_limit --compare outputs/simulation/baseline/summary.json
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m app.simulation.cli --input examples/simulation/crossing_yield.json --output outputs/simulation/yield --compare outputs/simulation/baseline/summary.json
if errorlevel 1 goto failed
if /I not "%~1"=="--no-open" start "" "%~dp0outputs\simulation\yield\replay.html"
popd
exit /b 0
:failed
echo Simulation failed. See the error above.
pause
popd
exit /b 1
