@echo off
title AudioGrab — Installer
color 0A
echo.
echo  ============================================
echo    AudioGrab Installer
echo  ============================================
echo.

:: Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo  [ERROR] Python not found. Install from https://python.org
    pause & exit /b 1
)

:: Check yt-dlp
yt-dlp --version >nul 2>&1
if errorlevel 1 (
    echo  [WARN] yt-dlp not in PATH. Installing via pip...
    pip install yt-dlp
)

:: Install Python deps
echo  Installing Python dependencies...
pip install -r requirements.txt
if errorlevel 1 (
    echo  [ERROR] Failed to install dependencies.
    pause & exit /b 1
)

:: Generate extension icons
echo  Generating Chrome extension icons...
python generate_icons.py

echo.
echo  ============================================
echo    Installation complete!
echo.
echo    To start AudioGrab:
echo      > run.bat
echo.
echo    Chrome Extension:
echo      1. Open chrome://extensions
echo      2. Enable Developer Mode (top-right toggle)
echo      3. Click "Load unpacked"
echo      4. Select the "extension" folder inside AudioGrab
echo  ============================================
echo.
pause
