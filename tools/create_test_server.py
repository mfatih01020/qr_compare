#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - TEST SUNUCUSU KURUCU (CREATE TEST SERVER)
F:\BkstSunucu içindeki tüm çalışan kodları, şablonları ve servisleri
otomatik olarak F:\BkstSunucu_TEST klasörüne kopyalar.

GÜVENLİK:
Gerçek bayinin veritabanını (cikis_kayitlari.db) ve logları KOPYALAMAZ.
Test sunucusu için izole Port 5001 ve data/cikis_kayitlari_test.db yapılandırır.
Gereksiz boş klasörleri (QRComparePRODUCTION, QRCompareSTAGING) temizler.
"""

import os
import sys

if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

import shutil
import secrets

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE_DIR)

# Sürücü tespiti
DRIVE = "F:" if os.path.exists(r"F:\BkstSunucu") else "C:"
SOURCE_DIR = os.path.join(f"{DRIVE}\\", "BkstSunucu") if os.path.exists(os.path.join(f"{DRIVE}\\", "BkstSunucu")) else BASE_DIR
TARGET_TEST_DIR = os.path.join(f"{DRIVE}\\", "BkstSunucu_TEST")

EXCLUDE_NAMES = {
    "cikis_kayitlari.db", "cikis_kayitlari.db-wal", "cikis_kayitlari.db-shm",
    "bkst_offline.db", "database.db", "depo.db", "qr_compare.db",
    ".master_key", ".flask_secret", ".session_token", ".mobile_qr_salt",
    ".env", ".git", ".ruff_cache", "__pycache__", "backups", "logs",
    "browser_profile", "server_browser_profile"
}

def create_test_server():
    print(f"\n=======================================================")
    print(f"  🛠️ BKST TEST SUNUCUSU OLUŞTURULUYOR")
    print(f"  📁 Kaynak Sunucu: {SOURCE_DIR}")
    print(f"  🎯 Test Hedefi  : {TARGET_TEST_DIR} (Port 5001)")
    print(f"=======================================================")

    # 1. Eski boş/işe yaramayan klasörleri temizle
    for useless in [f"{DRIVE}\\QRComparePRODUCTION", f"{DRIVE}\\QRCompareSTAGING", r"C:\QRComparePRODUCTION", r"C:\QRCompareSTAGING"]:
        if os.path.exists(useless):
            try:
                shutil.rmtree(useless, ignore_errors=True)
                print(f"  [-] Gereksiz boş klasör silindi: {useless}")
            except Exception:
                pass

    os.makedirs(TARGET_TEST_DIR, exist_ok=True)
    os.makedirs(os.path.join(TARGET_TEST_DIR, "data"), exist_ok=True)
    os.makedirs(os.path.join(TARGET_TEST_DIR, "logs"), exist_ok=True)
    os.makedirs(os.path.join(TARGET_TEST_DIR, "backups"), exist_ok=True)

    # 2. Kod dosyalarını eksiksiz kopyala
    copied = 0
    for item in os.listdir(SOURCE_DIR):
        if item in EXCLUDE_NAMES or item.endswith((".db", ".log", ".tmp")):
            continue
        s_item = os.path.join(SOURCE_DIR, item)
        d_item = os.path.join(TARGET_TEST_DIR, item)

        if os.path.isdir(s_item):
            for root, dirs, files in os.walk(s_item):
                dirs[:] = [d for d in dirs if d not in EXCLUDE_NAMES and not d.startswith(".")]
                rel_p = os.path.relpath(root, s_item)
                target_sub = d_item if rel_p == "." else os.path.join(d_item, rel_p)
                os.makedirs(target_sub, exist_ok=True)
                for f in files:
                    ext = os.path.splitext(f.lower())[1]
                    if f in EXCLUDE_NAMES or ext in (".db", ".log", ".tmp", ".pyc"):
                        continue
                    try:
                        shutil.copy2(os.path.join(root, f), os.path.join(target_sub, f))
                    except Exception:
                        pass
            copied += 1
        elif os.path.isfile(s_item):
            shutil.copy2(s_item, d_item)
            copied += 1

    print(f"  [+] Tüm kodlar, şablonlar ve servisler test klasörüne aktarıldı ({copied} ana bileşen).")

    # 3. İzole Test .env Yapılandırması (Port 5001)
    test_env = os.path.join(TARGET_TEST_DIR, ".env")
    source_env = os.path.join(SOURCE_DIR, ".env")
    master_key = ""
    flask_secret = ""
    mobile_salt = ""

    if os.path.exists(source_env):
        try:
            with open(source_env, "r", encoding="utf-8", errors="ignore") as f_senv:
                for line in f_senv:
                    line = line.strip()
                    if line.startswith("QR_MASTER_KEY="):
                        master_key = line.split("=", 1)[1].strip()
                    elif line.startswith("FLASK_SECRET_KEY="):
                        flask_secret = line.split("=", 1)[1].strip()
                    elif line.startswith("MOBILE_QR_SALT="):
                        mobile_salt = line.split("=", 1)[1].strip()
        except Exception:
            pass

    if not master_key:
        master_key = secrets.token_hex(32)
    if not flask_secret:
        flask_secret = secrets.token_hex(32)
    if not mobile_salt:
        mobile_salt = secrets.token_hex(16)
    
    with open(test_env, "w", encoding="utf-8") as f:
        f.write(
            "# BKST TEST SUNUCUSU YAPILANDIRMASI\n"
            "APP_ENV=staging\n"
            "DEV_MODE=1\n"
            "DATABASE_PATH=data/cikis_kayitlari_test.db\n"
            "PORT=5001\n"
            "FIREBASE_RELAY_URL=https://qr-stok-64d79-default-rtdb.europe-west1.firebasedatabase.app/server_info_staging.json\n"
            f"QR_MASTER_KEY={master_key}\n"
            f"FLASK_SECRET_KEY={flask_secret}\n"
            f"MOBILE_QR_SALT={mobile_salt}\n"
            "QR_SSL_VERIFY=1\n"
        )
    print("  [+] Test ortamı .env yapılandırıldı (Port 5001, İzole Test Veritabanı).")

    # 4. Yönetici Giriş Bilgilerini ve Sistem Ayarlarını Eşitle (Parola Çakışmasını Önler)
    try:
        from tools.sync_admin_to_test import sync_admin_credentials
        sync_admin_credentials()
    except Exception as e_sync:
        print(f"  [!] Admin senkronizasyon bildirimi: {e_sync}")

    # 5. Başlatıcı Start_TEST.bat Oluştur
    bat_file = os.path.join(TARGET_TEST_DIR, "Start_TEST.bat")
    with open(bat_file, "w", encoding="utf-8") as f:
        f.write(
            "@echo off\n"
            "title BKST TEST SUNUCUSU (PORT 5001)\n"
            "cd /d \"%~dp0\"\n"
            "echo =======================================================\n"
            "echo   BKST IZOLE TEST SUNUCUSU BASLATILIYOR (PORT 5001)\n"
            "echo   Burada yapilan denemeler asil bayiyi ETKILEMEZ.\n"
            "echo =======================================================\n"
            "python sunucu_supervisor.py\n"
            "pause\n"
        )
    print(f"  [+] Başlatıcı oluşturuldu: {bat_file}")

    print(f"\n[BAŞARILI] F:\\BkstSunucu_TEST ortamı dopdolu hazırlandı!")
    print(f"  👉 Test sunucusunu açmak için: F:\\BkstSunucu_TEST\\Start_TEST.bat")
    print(f"=======================================================\n")

if __name__ == "__main__":
    create_test_server()
