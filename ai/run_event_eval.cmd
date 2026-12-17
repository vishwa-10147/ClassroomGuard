@echo off
rem Full event-level evaluation on all recordings in sample_videos (about 3.5 h on the GPU).
rem Starts two processes in parallel, each on half of the videos, in their own windows.
rem Safe to stop and start again: finished videos are skipped. Logs: ai\runs\event_eval_shard1.log, _shard2.log
cd /d "%~dp0"
powershell -NoProfile -Command "if (Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -like '*evaluate_events.py run*' }) { exit 1 }"
if errorlevel 1 (
    echo The evaluation is already running. Use check_progress.cmd to see how far it is.
    pause
    exit /b
)
start "Event eval 1/2" cmd /c ".venv\Scripts\python.exe -u scripts\evaluate_events.py run --shard 1/2 > runs\event_eval_shard1.log 2>&1"
start "Event eval 2/2" cmd /c ".venv\Scripts\python.exe -u scripts\evaluate_events.py run --shard 2/2 > runs\event_eval_shard2.log 2>&1"
echo Started. Two windows are running the evaluation; closing them stops it.
echo Use check_progress.cmd to see how far it is.
pause
