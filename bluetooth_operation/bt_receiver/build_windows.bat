@echo off
rem Build a standalone bt_receive.exe - the target PC needs NO Python.
rem Run this ONCE on a Windows machine that has Python:
rem   1) pip install pyinstaller pybluez2
rem   2) build_windows.bat
rem Then copy dist\bt_receive.exe to any Windows PC and double-click it.
cd /d "%~dp0"
pip install pyinstaller pybluez2
pyinstaller --onefile --name bt_receive bt_receive.py
echo.
echo Done - the standalone app is dist\bt_receive.exe
pause
