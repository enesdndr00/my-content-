@echo off
title FiyatRadar AI Sunucusu
echo FiyatRadar AI baslatiliyor...
cd backend
if exist venv\Scripts\activate.bat (
    call venv\Scripts\activate.bat
)
start http://127.0.0.1:8000/docs
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
pause
