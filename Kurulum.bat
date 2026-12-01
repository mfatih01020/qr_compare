@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
title QR Compare - Yeni Cihaz Otomatik Kurulum Sihirbazi

echo ============================================================
echo      QR COMPARE - YENI CIHAZ OTOMATIK KURULUM SIHIRBAZI
echo ============================================================
echo.

REM 1. Python kontrolu
echo [1/3] Python kontrol ediliyor...
where python >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [UYARI] Python bu bilgisayarda bulunamadi.
    where winget >nul 2>&1
    if !ERRORLEVEL! EQU 0 (
        echo     Python 3.11 otomatik yuklenebilir ^(internet gerekir^).
        choice /c EH /n /m "     Simdi yuklensin mi? [E=Evet, H=Hayir]: "
        if !ERRORLEVEL! EQU 1 (
            winget install -e --id Python.Python.3.11 --scope user --accept-package-agreements --accept-source-agreements
            echo.
            echo     Python yuklendi. Degisikligin gecerli olmasi icin bu pencereyi kapatip
            echo     Kurulum.bat dosyasini TEKRAR calistirin.
            pause
            exit /b 0
        )
    )
    echo.
    echo     Lutfen https://www.python.org/downloads/ adresinden Python 3.11 veya ustunu
    echo     indirip kurun. Kurulum sirasinda 'Add python.exe to PATH' kutusunu MUTLAKA isaretleyin.
    echo.
    pause
    exit /b 1
)
python --version

REM 2. Kutuphaneleri yukle
echo.
echo [2/3] Gerekli Python kutuphaneleri yukleniyor ^(requirements.txt^)...
python -m pip install --upgrade pip >nul 2>&1
python -m pip install -r requirements.txt
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [UYARI] Kutuphaneler yuklenirken hata olustu.
    echo     Internet baglantinizi kontrol edip tekrar deneyiniz.
    pause
    exit /b 1
)

REM 3. Calisma dizinlerini hazirla
echo.
echo [3/3] Calisma dizinleri hazirlaniyor...
if not exist "data" mkdir "data"
if not exist "logs" mkdir "logs"

echo.
echo ============================================================
echo  [BASARILI] Kurulum eksiksiz tamamlandi!
echo  Uygulamayi baslatmak icin 'Calistir.bat' dosyasini calistirin.
echo ============================================================
echo.
pause
exit /b 0
