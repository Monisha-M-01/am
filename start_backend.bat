@echo off
setlocal EnableExtensions
title Ambulance Green Corridor - Backend

cd /d "%~dp0"

if not defined SUMO_HOME (
    if exist "C:\Program Files\SUMO" (
        set "SUMO_HOME=C:\Program Files\SUMO"
    )
)

if defined SUMO_HOME (
    set "PATH=%SUMO_HOME%\bin;%PATH%"
)

if exist ".venv\Scripts\python.exe" (
    set "PY_EXE=.venv\Scripts\python.exe"
) else (
    set "PY_EXE=python"
)

echo Starting FastAPI backend on http://127.0.0.1:8000 ...
echo SUMO_HOME=%SUMO_HOME%
"%PY_EXE%" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
endlocal
