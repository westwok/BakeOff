@echo off
rem Start BakeOff and open it in your browser. Close this window to stop it.
title BakeOff
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Setting up for the first time...
  python -m venv .venv || goto :error
  ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt || goto :error
)
echo BakeOff is starting at http://localhost:5000  - close this window to stop it.
".venv\Scripts\python.exe" run.py
if errorlevel 3 if not errorlevel 4 (
  pause
  goto :eof
)
goto :eof

:error
echo.
echo Something went wrong setting up BakeOff. Is Python installed?
pause
