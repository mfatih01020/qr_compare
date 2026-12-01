@echo off
setlocal
cd /d "%~dp0"
title QR Compare - Kurumsal Merkez Sunucu

cls
echo.
echo ========================================================================
echo   * * *   Q R   C O M P A R E   -   M E R K E Z   S U N U C U   * * *
echo ========================================================================
echo   [+] Calisma Dizini   : %~dp0
echo   [+] Port Dinleme     : 0.0.0.0:5000 (Yerel ve Uzak Baglantilar)
echo   [+] Mimari           : Waitress Multi-Thread (64 Workers) + SQLite WAL
echo   [+] Canli Tunel      : Cloudflare Zero-Trust Otomatik Senkronizasyon
echo   [+] Guvenlik         : Kesintisiz Gozetmen Motoru (Watchdog) Devrede
echo ========================================================================
echo.

if not exist "SUNUCU_CIHAZ.txt" (
    echo SUNUCU_MERKEZ_CIHAZ > SUNUCU_CIHAZ.txt
)
if not exist "SERVER_MODE" (
    echo SUNUCU_MERKEZ_CIHAZ > SERVER_MODE
)

set IS_SERVER=1
set QR_ROLE=SERVER
set SUPERVISOR_MANAGED_TUNNEL=1

:RESTART_LOOP
if exist "sunucu_supervisor.py" (
    python sunucu_supervisor.py
) else (
    python app.py --server
)

echo.
echo ========================================================================
echo   [UYARI] Sunucu durdu. 3 saniye icinde YENIDEN BASLATILIYOR...
echo ========================================================================
timeout /t 3 > nul
goto RESTART_LOOP
