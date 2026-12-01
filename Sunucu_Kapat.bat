@echo off
setlocal
cd /d "%~dp0"
title QR Compare - Sunucu Durdurucu

echo ========================================================================
echo   QR COMPARE - BU KLASORUN SUNUCUSU DURDURULUYOR...
echo   (Ayni cihazdaki diger ortama - PROD/DEV - dokunulmaz)
echo ========================================================================

if exist "%~dp0Ortam.ps1" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Ortam.ps1" Durdur
) else (
    echo [HATA] Ortam.ps1 bulunamadi. Guvenlik icin tum python/cloudflared surecleri OLDURULMEDI.
    echo        Ortam.ps1 dosyasini bu klasore kopyalayip tekrar deneyin.
)

echo ========================================================================
timeout /t 2 > nul
