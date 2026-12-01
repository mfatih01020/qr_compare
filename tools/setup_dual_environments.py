#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - İKİ AYRI İZOLE SUNUCU ORTAMI KURUCU (DUAL ENV SETUP)
Gerçek sunucu cihazında:
  - C:\QRComparePRODUCTION (Port 5000, Canlı Bayi Sunucusu)
  - C:\QRCompareSTAGING (Port 5001, İzole Test Sunucusu)
ortamlarını eksiksiz, güvenli ve izole olarak yapılandırır.
"""

import os
import sys

# Windows Konsolu için UTF-8 Türkçe ve Karakter Desteği
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, 'reconfigure'):
    try:
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

import secrets

def get_base_drive() -> str:
    """Sunucudaki aktif sürücüyü tespit eder (F:\BkstSunucu varsa F:\, aksi halde C:\)."""
    if os.path.exists(r"F:\BkstSunucu") or (os.path.exists(r"F:\\") and os.access(r"F:\\", os.W_OK)):
        return "F:"
    return "C:"

BASE_DRIVE = get_base_drive()
PROD_DIR = os.environ.get("PROD_DIR", f"{BASE_DRIVE}\\QRComparePRODUCTION")
STAGING_DIR = os.environ.get("STAGING_DIR", f"{BASE_DRIVE}\\QRCompareSTAGING")

def setup_environment(env_name: str, target_dir: str, port: int, db_filename: str, is_dev: int) -> bool:
    print(f"\n[+] {env_name.upper()} Ortamı Kuruluyor: {target_dir} (Port: {port})")
    os.makedirs(target_dir, exist_ok=True)
    os.makedirs(os.path.join(target_dir, "data"), exist_ok=True)
    os.makedirs(os.path.join(target_dir, "logs"), exist_ok=True)
    os.makedirs(os.path.join(target_dir, "backups"), exist_ok=True)
    os.makedirs(os.path.join(target_dir, "releases"), exist_ok=True)

    # .env dosyası oluştur (Mevcutsa ezme, koru)
    env_file = os.path.join(target_dir, ".env")
    if not os.path.exists(env_file):
        master_key = secrets.token_hex(32)
        flask_secret = secrets.token_hex(32)
        mobile_salt = secrets.token_hex(16)
        content = (
            f"# QR COMPARE & BKST - {env_name.upper()} ORTAM YAPILANDIRMASI\n"
            f"APP_ENV={env_name.lower()}\n"
            f"DEV_MODE={is_dev}\n"
            f"DATABASE_PATH=data/{db_filename}\n"
            f"PORT={port}\n"
            f"QR_MASTER_KEY={master_key}\n"
            f"FLASK_SECRET_KEY={flask_secret}\n"
            f"MOBILE_QR_SALT={mobile_salt}\n"
            f"QR_SSL_VERIFY=1\n"
        )
        with open(env_file, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"  • .env oluşturuldu ({env_file})")
    else:
        print(f"  • Mevcut .env korundu ({env_file})")

    # Başlatma .bat dosyası
    bat_file = os.path.join(target_dir, f"Start_{env_name.upper()}.bat")
    bat_content = (
        "@echo off\n"
        f"title QR COMPARE - {env_name.upper()} (Port {port})\n"
        "cd /d \"%~dp0\"\n"
        "echo =======================================================\n"
        f"echo  QR COMPARE SUNUCU: {env_name.upper()} (PORT {port})\n"
        "echo =======================================================\n"
        "python sunucu_supervisor.py\n"
        "pause\n"
    )
    with open(bat_file, "w", encoding="utf-8") as f:
        f.write(bat_content)
    print(f"  • Başlatıcı oluşturuldu ({bat_file})")

    return True

def run():
    print("=======================================================")
    print("  QR COMPARE - PRODUCTION VE STAGING ÇİFT KURULUM")
    print("=======================================================")

    # 1. Production Kurulumu
    setup_environment(
        env_name="production",
        target_dir=PROD_DIR,
        port=5000,
        db_filename="cikis_kayitlari.db",
        is_dev=0
    )

    # 2. Staging Kurulumu
    setup_environment(
        env_name="staging",
        target_dir=STAGING_DIR,
        port=5001,
        db_filename="cikis_kayitlari_staging.db",
        is_dev=1
    )

    print("\n[BAŞARILI] İki ortamın altyapısı eksiksiz hazırlandı!")
    print(f"  1. PRODUCTION : {PROD_DIR} (Port 5000 - Canlı Bayi)")
    print(f"  2. STAGING    : {STAGING_DIR} (Port 5001 - Test)")
    print("=======================================================\n")

if __name__ == "__main__":
    run()
