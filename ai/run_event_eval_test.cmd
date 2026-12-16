@echo off
rem Quick test: first 2 minutes of one recording. Output: ai\runs\event_eval\quick_test
cd /d "%~dp0"
.venv\Scripts\python.exe scripts\evaluate_events.py run --videos sample_videos\306-B.mp4 --limit-seconds 120 > runs\event_eval_test.log 2>&1
echo Finished. See runs\event_eval_test.log
pause
