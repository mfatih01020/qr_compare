@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
title QR Compare - Sonlandirma Servisi

echo ============================================================
echo [QR COMPARE] BU KLASORUN UYGULAMASI SONLANDIRILIYOR...
echo ============================================================
echo.

REM Port: .env icindeki PORT, yoksa 5050. Yalnizca bu portu dinleyen islem kapatilir.
REM Diger python/cloudflared islemlerine ve baska uygulamalara (eski surum vb.) dokunulmaz.
set "QR_PORT=5050"
if exist ".env" (
    for /f "usebackq tokens=1,* delims==" %%a in (".env") do (
        if /i "%%a"=="PORT" set "QR_PORT=%%b"
    )
)

for /f "tokens=5" %%a in ('netstat -aon ^| findstr :!QR_PORT! ^| findstr LISTENING') do (
    taskkill /F /PID %%a /T >nul 2>&1
)

REM Bu klasore ait tunel (varsa) pid dosyasindan kapatilir
if exist "cloudflared.pid" (
    set /p CF_PID=<cloudflared.pid
    if defined CF_PID taskkill /F /PID !CF_PID! /T >nul 2>&1
)

echo [BASARILI] QR Compare (port !QR_PORT!) sonlandirildi.
echo.
ping 127.0.0.1 -n 2 >nul
exit
