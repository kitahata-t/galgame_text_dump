@echo off
setlocal ENABLEEXTENSIONS ENABLEDELAYEDEXPANSION

REM Simple launcher for the GUI (Windows)
where python >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
  echo Python not found. Please install Python 3.10+ from python.org.
  pause
  exit /b 1
)

if not exist .venv (
  echo Creating virtual environment (.venv)...
  python -m venv .venv
)

call .venv\Scripts\activate
if %ERRORLEVEL% NEQ 0 (
  echo Failed to activate virtual environment.
  pause
  exit /b 1
)

echo Installing dependencies...
python -m pip install --upgrade pip
pip install -r requirements.txt
if %ERRORLEVEL% NEQ 0 (
  echo Failed to install dependencies.
  pause
  exit /b 1
)

echo Starting GUI...
python main.py
echo.
echo (Press any key to close)
pause >nul

