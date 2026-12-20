@echo off
setlocal EnableExtensions
title Ambulance Green Corridor - Setup

echo ============================================================
echo  AMBULANCE GREEN CORRIDOR - Environment Setup
echo ============================================================

cd /d "%~dp0"

if not exist ".env" (
    echo [1/4] Creating .env from .env.example...
    copy /Y ".env.example" ".env" >nul
) else (
    echo [1/4] .env already exists, keeping existing file.
)

echo [2/4] Setting up Python virtual environment (.venv)...
if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>&1
    if %errorlevel%==0 (
        py -3 -m venv .venv
    ) else (
        python -m venv .venv
    )
    if %errorlevel% neq 0 (
        echo ERROR: Failed to create Python virtual environment. Ensure Python 3.10+ is installed.
        exit /b 1
    )
)

echo [3/4] Installing Python dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\pip.exe" install -r requirements.txt
if %errorlevel% neq 0 (
    echo ERROR: Failed to install Python dependencies.
    exit /b 1
)

echo [4/4] Installing frontend dependencies...
cd frontend
call npm install
if %errorlevel% neq 0 (
    echo ERROR: Failed to install frontend dependencies.
    exit /b 1
)
cd ..

echo.
echo Setup complete. Run start_all.bat to launch backend and frontend.
endlocal
