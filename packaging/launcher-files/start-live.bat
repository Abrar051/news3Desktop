@echo off
rem NEWS2+ — Live mode (hardware sensors when present; the app
rem self-degrades and the PPG agent synthesizes waveforms otherwise).
cd /d "%~dp0"
start "" "%~dp0news2.exe"
