@echo off
setlocal EnableExtensions
title Ambulance Green Corridor - Frontend

cd /d "%~dp0frontend"
echo Starting Vite dev server on http://127.0.0.1:5173 ...
call npm run dev
endlocal
