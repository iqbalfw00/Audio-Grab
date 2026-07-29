@echo off
title AudioGrab
cd /d "%~dp0"

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Install from https://python.org
    echo Make sure to check "Add Python to PATH" during install.
    pause & exit /b 1
)

start "" /min pythonw.exe main.py
