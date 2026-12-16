@echo off
cd /d "%~dp0"
rem Re-run the event evaluation on the held-out room 207-B with the retrained detector.
set V1=sample_videos\207-B.mp4 sample_videos\207-B-3.mp4
set V2=sample_videos\207-B-1.mp4 sample_videos\207-B-2.mp4
start "Eval new detector 1/2" cmd /c ".venv\Scripts\python.exe -u scripts\evaluate_events.py --out runs\event_eval_own run --weights models\exam_detector_own.pt --videos %V1% > runs\eval_own_1.log 2>&1"
start "Eval new detector 2/2" cmd /c ".venv\Scripts\python.exe -u scripts\evaluate_events.py --out runs\event_eval_own run --weights models\exam_detector_own.pt --videos %V2% > runs\eval_own_2.log 2>&1"
