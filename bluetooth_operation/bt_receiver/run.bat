@echo off
rem One-command launcher for the Bluetooth receiver on Windows.
rem Requirements: python on PATH and: pip install pybluez2
cd /d "%~dp0"
python bt_receive.py %*
pause
