@echo off
setlocal EnableExtensions
title Ambulance Green Corridor - Launcher

cd /d "%~dp0"
echo Launching AMBULANCE GREEN CORRIDOR (simulation only - no real traffic hardware)...

start "AGC Backend (FastAPI + SUMO)" /D "%~dp0" cmd /k start_backend.bat
timeout /t 2 /nobreak >nul
start "AGC Frontend (Vite + React)" /D "%~dp0" cmd /k start_frontend.bat

echo.
echo Backend API: http://127.0.0.1:8000/docs
echo Dashboard:   http://127.0.0.1:5173
endlocal
