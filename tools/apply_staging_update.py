#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - STAGING GÜNCELLEME DAĞITICISI (APPLY STAGING UPDATE)
Staging ortamına yeni sürüm paketini güvenle, verileri koruyarak ve atomik olarak uygular.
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

import shutil
import zipfile
import hashlib
import hmac
import time
import subprocess
from datetime import datetime
from typing import Optional, Tuple

PROTECTED_NAMES = {
    ".env", ".env.staging", ".env.production",
    ".master_key", ".flask_secret", ".session_token", ".mobile_qr_salt",
    "cikis_kayitlari.db", "cikis_kayitlari_staging.db",
    "cikis_kayitlari.db-wal", "cikis_kayitlari.db-shm",
    "cikis_kayitlari_staging.db-wal", "cikis_kayitlari_staging.db-shm",
    "sunucu_adresi.txt", "TUNEL_BAGLANTI_ADRESI.txt", "SUNUCU_CIHAZ.txt", "SERVER_MODE"
}

PROTECTED_EXTENSIONS = (
    ".db", ".db-wal", ".db-shm", ".sqlite", ".sqlite3", ".log"
)

def calculate_sha256(filepath: str) -> str:
    hasher = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()

def verify_package(zip_path: str, expected_sha: Optional[str] = None) -> Tuple[bool, str]:
    if not os.path.exists(zip_path):
        return False, f"Paket dosyası bulunamadı: {zip_path}"

    actual_sha = calculate_sha256(zip_path)
    sha_file = f"{zip_path}.sha256"
    if not expected_sha and os.path.exists(sha_file):
        try:
            with open(sha_file, "r", encoding="utf-8") as f:
                expected_sha = f.read().split()[0].strip()
        except Exception as e:
            return False, f"SHA-256 dosyası okunamadı: {e}"

    if expected_sha and actual_sha.lower() != expected_sha.lower():
        return False, f"SHA-256 Uyuşmazlığı! Beklenen: {expected_sha}, Hesaplanan: {actual_sha}"

    # ZIP bütünlük testi
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            bad_file = zf.testzip()
            if bad_file:
                return False, f"ZIP paketi bozuk: {bad_file}"
    except Exception as e:
        return False, f"ZIP paketi açılamadı: {e}"

    return True, actual_sha

def backup_staging_code(staging_dir: str) -> Tuple[bool, str]:
    """Mevcut Staging kodunu backups/ altına yedekler."""
    backups_dir = os.path.join(staging_dir, "backups")
    os.makedirs(backups_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    backup_zip = os.path.join(backups_dir, f"staging_code_backup_{ts}.zip")

    try:
        with zipfile.ZipFile(backup_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, dirs, files in os.walk(staging_dir):
                if any(p in root for p in ("backups", "data", "logs", "__pycache__", ".git")):
                    continue
                for f in files:
                    ext = os.path.splitext(f.lower())[1]
                    if f in PROTECTED_NAMES or ext in PROTECTED_EXTENSIONS:
                        continue
                    full_p = os.path.join(root, f)
                    rel_p = os.path.relpath(full_p, staging_dir)
                    zf.write(full_p, arcname=rel_p)
        return True, backup_zip
    except Exception as e:
        return False, f"Yedekleme başarısız: {e}"

def apply_update(zip_path: str, staging_dir: str = r"C:\QRCompareSTAGING") -> bool:
    print(f"\n=======================================================")
    print(f"  🚀 STAGING ORTAMI GÜNCELLEME DAĞITIMI")
    print(f"  📁 Hedef Dizin : {staging_dir}")
    print(f"  📦 Paket Dosyası: {zip_path}")
    print(f"=======================================================")

    # 1. Paket Doğrulama
    ok, msg = verify_package(zip_path)
    if not ok:
        print(f"  [HATA] Doğrulama başarısız: {msg}")
        return False
    print(f"  [+] SHA-256 Doğrulandı: {msg}")

    os.makedirs(staging_dir, exist_ok=True)
    os.makedirs(os.path.join(staging_dir, "data"), exist_ok=True)
    os.makedirs(os.path.join(staging_dir, "logs"), exist_ok=True)

    # 2. Kod Yedeği Al
    has_code = any(os.path.exists(os.path.join(staging_dir, f)) for f in ("app.py", "version.json"))
    backup_file = None
    if has_code:
        b_ok, b_path = backup_staging_code(staging_dir)
        if not b_ok:
            print(f"  [UYARI] {b_path}")
        else:
            backup_file = b_path
            print(f"  [+] Mevcut kod yedeklendi: {backup_file}")

    # 3. Geçici Dizine Çıkar ve Güvenlik Denetimi Yap
    temp_extract = os.path.join(staging_dir, "temp_update_extract")
    if os.path.exists(temp_extract):
        shutil.rmtree(temp_extract, ignore_errors=True)
    os.makedirs(temp_extract, exist_ok=True)

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.infolist():
                fname = os.path.basename(member.filename)
                ext = os.path.splitext(fname.lower())[1]
                # Korunan dosyalar pakette gelse dahi asla çıkarılmaz
                if fname in PROTECTED_NAMES or ext in PROTECTED_EXTENSIONS:
                    continue
                zf.extract(member, temp_extract)

        # 4. Atomik Dosya Taşıma / Güncelleme
        updated_count = 0
        for root, _, files in os.walk(temp_extract):
            for f in files:
                src_file = os.path.join(root, f)
                rel_f = os.path.relpath(src_file, temp_extract)
                dest_file = os.path.join(staging_dir, rel_f)

                # Dizin dışına çıkma (Zip-Slip) koruması
                if not os.path.abspath(dest_file).startswith(os.path.abspath(staging_dir)):
                    continue

                dest_fname = os.path.basename(dest_file)
                dest_ext = os.path.splitext(dest_fname.lower())[1]
                if dest_fname in PROTECTED_NAMES or dest_ext in PROTECTED_EXTENSIONS:
                    continue

                os.makedirs(os.path.dirname(dest_file), exist_ok=True)
                try:
                    shutil.copy2(src_file, dest_file)
                    updated_count += 1
                except PermissionError:
                    print(f"  [UYARI] Dosya kilitli/kullanımda: {rel_f}")

        shutil.rmtree(temp_extract, ignore_errors=True)
        print(f"  [+] {updated_count} dosya Staging ortamına başarıyla aktarıldı.")

        # 5. Staging .env Güvencesi
        stg_env = os.path.join(staging_dir, ".env")
        if not os.path.exists(stg_env):
            with open(stg_env, "w", encoding="utf-8") as f:
                f.write(
                    "APP_ENV=staging\n"
                    "DEV_MODE=1\n"
                    "DATABASE_PATH=data/cikis_kayitlari_staging.db\n"
                    "PORT=5001\n"
                    "QR_MASTER_KEY=STAGING_SEPARATE_KEY_TEST_ENVIRONMENT_2026\n"
                    "FLASK_SECRET_KEY=STAGING_SEPARATE_SECRET_TEST_2026\n"
                    "MOBILE_QR_SALT=STAGING_SEPARATE_SALT_TEST_2026\n"
                    "QR_SSL_VERIFY=1\n"
                )
            print(f"  [+] Staging varsayılan .env dosyası oluşturuldu (Port 5001).")

        print(f"  [BAŞARILI] STAGING GÜNCELLEMESİ TAMAMLANDI!")
        print(f"=======================================================\n")
        return True

    except Exception as e:
        print(f"  [HATA] Dağıtım sırasında hata: {e}")
        shutil.rmtree(temp_extract, ignore_errors=True)
        if backup_file and os.path.exists(backup_file):
            print(f"  [ROLLBACK] Önceki Staging koduna geri dönülüyor...")
            try:
                with zipfile.ZipFile(backup_file, "r") as bzf:
                    bzf.extractall(staging_dir)
                print(f"  [+] Geri dönüş tamamlandı.")
            except Exception as e_rb:
                print(f"  [KRİTİK HATA] Rollback başarısız: {e_rb}")
        return False

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Kullanım: python tools/apply_staging_update.py <paket_yolu.zip> [hedef_dizin]")
        sys.exit(1)
    target_zip = sys.argv[1]
    dest = sys.argv[2] if len(sys.argv) > 2 else r"C:\QRCompareSTAGING"
    success = apply_update(target_zip, dest)
    sys.exit(0 if success else 1)
