@echo off
title AudioGrab — Kill Zombie
echo.
echo  Killing all pythonw.exe processes and clearing PID lock...
echo.
taskkill /F /IM pythonw.exe /T 2>nul && echo  pythonw.exe killed. || echo  No pythonw.exe running.
python -c "from pathlib import Path; f=Path.home()/'.audiograb'/'audiograb.pid'; f.unlink() if f.exists() else None; print('  PID file cleared.')" 2>nul
echo.
echo  Done. Now run run.bat or run_debug.bat
echo.
pause
