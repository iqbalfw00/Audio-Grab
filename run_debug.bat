@echo off
title AudioGrab — Debug Launcher
color 0A
cd /d "%~dp0"

echo.
echo  ==========================================
echo    AudioGrab — Debug Mode
echo  ==========================================
echo.

:: Check Python
echo  [1/4] Checking Python...
python --version
if errorlevel 1 (
    echo.
    echo  [ERROR] Python tidak ditemukan di PATH!
    echo  Install dari: https://python.org/downloads
    echo  PENTING: Centang "Add Python to PATH" saat install!
    echo.
    pause & exit /b 1
)

:: Check yt-dlp
echo  [2/4] Checking yt-dlp...
yt-dlp --version
if errorlevel 1 (
    echo  [WARN] yt-dlp tidak ditemukan. Install dulu.
    pause & exit /b 1
)

:: Check packages
echo  [3/4] Checking packages...
python -c "import customtkinter, fastapi, uvicorn, pystray, PIL; print('  All packages OK')" 2>nul
if errorlevel 1 (
    echo  [!] Package belum lengkap. Jalankan install.bat dulu.
    pause & exit /b 1
)

:: Kill any zombie AudioGrab
echo  [4/4] Killing any leftover AudioGrab processes...
taskkill /F /IM pythonw.exe /T >nul 2>&1
python -c "from pathlib import Path; f=Path.home()/'.audiograb'/'audiograb.pid'; f.unlink() if f.exists() else None; print('  PID file cleared')"

echo.
echo  ==========================================
echo  Launching AudioGrab (output visible below)
echo  ==========================================
echo.

python -u main.py

echo.
echo  ==========================================
echo  AudioGrab exited with code: %errorlevel%
echo  ==========================================
echo.
pause
