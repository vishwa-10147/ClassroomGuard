@echo off
rem Builds the tables and figures from the finished video results. No GPU needed.
rem Output: ai\runs\event_eval\report.md (+ figures once labels.csv exists)
cd /d "%~dp0"
.venv\Scripts\python.exe scripts\evaluate_events.py report
pause
