@echo off
set WORKER_VPS_WS_URL=ws://154.21.88.68:9000/ws/worker
set WORKER_KEY=6908b88b1f2e169234ad141c56befd0a060f43c1475ca0cb
set WORKER_LOCAL_INTAKE_URL=http://127.0.0.1:8000/parse-inventory-intake
set WORKER_LOCAL_ASR_PARSE_URL=http://127.0.0.1:8000/asr/transcribe-and-parse-intake
set WORKER_LOCAL_TIMEOUT_SECONDS=120
""C:\Users\kagur\Desktop\SFsysServ\.venv\Scripts\python.exe"" -u service/worker/worker.py
