@echo off
title FiyatRadar AI Sunucusu
cd /d "%~dp0backend"
if not exist "venv\Scripts\activate.bat" (
    echo Sanal ortam olusturuluyor...
    py -3.14 -m venv venv
    if errorlevel 1 py -3 -m venv venv
    call venv\Scripts\activate.bat
    python -m pip install -r requirements.txt
) else (
    call venv\Scripts\activate.bat
)
echo FiyatRadar AI baslatiliyor...
start "" http://127.0.0.1:8000/docs
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
pause
