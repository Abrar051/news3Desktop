@echo off
rem NEWS2+ — Bluetooth Monitor (simulation mode + Pi-Health SPP receiver).
rem Pair "Pi-Health" once in Settings > Bluetooth & devices first.
cd /d "%~dp0"
start "" "%~dp0news2.exe" --simulate --bluetooth
