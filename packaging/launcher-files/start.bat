@echo off
rem NEWS2+ — Simulation mode (no sensors required).
cd /d "%~dp0"
start "" "%~dp0news2.exe" --simulate
