@echo off
setlocal
cd /d "%~dp0"
title QR Compare - Akilli Karekod ve BKST Sistemi

REM Baska bir uygulamanin (eski surum vb.) portuna ve islemlerine dokunulmaz.
REM Port sirasi: PORT ortam degiskeni, sonra .env icindeki PORT, sonra 5050.
REM Port doluysa yalnizca bu klasorun sunucusu ise acik pencere one getirilir (launcher.py kontrol eder).

where python >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [!] HATA: Python bulunamadi!
    echo     Lutfen once 'Kurulum.bat' dosyasini calistirin.
    echo     Kurulum Python'u sizin icin yukleyebilir.
    echo.
    pause
    exit /b 1
)

where pythonw >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    start "" pythonw launcher.py
) else (
    start "" python launcher.py
)
exit /b 0
