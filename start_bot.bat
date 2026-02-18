
@echo off
title AI Trading Bot Launcher
echo ========================================================
echo       STARTING AI TRADING BOT MICRO-SERVICES
echo ========================================================
echo.

echo [1/3] Launching Market Watcher ^& Executor...
start "AI Bot - EYES & HANDS" cmd /k ".\venv\bin\python.exe market_watcher.py"

echo [2/3] Launching AI Brain Service...
start "AI Bot - BRAIN" cmd /k ".\venv\bin\python.exe brain_service.py"

echo [3/3] Launching Live Dashboard...
start "AI Bot - DASHBOARD" cmd /k ".\venv\bin\python.exe dashboard.py"

echo.
echo All services launched in separate windows!
echo Monitor each window for specific logs.
echo.
pause
