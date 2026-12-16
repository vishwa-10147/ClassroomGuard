@echo off
cd /d "%~dp0"
rem Fine-tune the deployed detector on our own exam-hall crops (data/own_cctv); the deployed model is not overwritten.
start "Fine-tune detector" cmd /c ".venv\Scripts\python.exe -u training\train_exam_detector.py --model models\exam_detector.pt --data data\exam_own\exam_own.yaml --epochs 30 --close-mosaic 8 --name exam_detector_own --out models\exam_detector_own.pt > runs\finetune_own.log 2>&1"
