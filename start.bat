@echo off
chcp 65001 >nul
title Claude Kontrol
cd /d "%~dp0"

echo ========================================
echo   Claude Kontrol baslatiliyor...
echo   URL: http://localhost:5000  (uzaktan: Tailscale Funnel adresin)
echo   (Bu pencereyi kapatma - sunucu kapanir)
echo ========================================
echo.

REM Activate local virtualenv if present (optional)
if exist "venv\Scripts\activate.bat" call "venv\Scripts\activate.bat"

python app.py
