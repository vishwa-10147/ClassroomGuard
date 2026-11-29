@echo off
rem Double-click to run ClassroomGuard on this PC (see scripts\start-local.ps1).
rem   start-local.cmd           start the database, API and website
rem   start-local.cmd -Desktop  also start the desktop app
rem   start-local.cmd -Stop     stop everything
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-local.ps1" %*
if errorlevel 1 pause
