@echo off
rem Arayuz stillerini Tailwind CSS v3.4.16 ile frontend\css\app.css dosyasina derler.
rem Kullanim: tailwind-derle.bat        (tek sefer)
rem           tailwind-derle.bat izle   (dosya degistikce yeniden derler)
setlocal
cd /d "%~dp0"
set "TW=tools\tailwindcss-3.4.16.exe"
if not exist "%TW%" (
    echo Tailwind 3.4.16 derleyicisi indiriliyor...
    if not exist tools mkdir tools
    powershell -NoProfile -Command "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://github.com/tailwindlabs/tailwindcss/releases/download/v3.4.16/tailwindcss-windows-x64.exe' -OutFile '%TW%'"
    if errorlevel 1 (
        echo Indirme basarisiz. Internet baglantinizi kontrol edin.
        exit /b 1
    )
)
cd frontend
if /i "%~1"=="izle" (
    "..\%TW%" -c tailwind.config.js -i css\input.css -o css\app.css --watch
) else (
    "..\%TW%" -c tailwind.config.js -i css\input.css -o css\app.css --minify
)
endlocal
