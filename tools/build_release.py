#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - GÜVENLİ SÜRÜM PAKETLEME ARACI (RELEASE BUILDER)
Üretim ve Staging ortamları için temiz, doğrulanabilir ve imzalı sürüm paketleri üretir.

GÜVENLİK VE VERİ KORUMA KURALI:
Veritabanları (*.db, *.sqlite), loglar (*.log), .env dosyaları, gizli anahtarlar (.master_key, .flask_secret,
.session_token, .mobile_qr_salt) ve canlı tünel adresleri PAKETE KESİNLİKLE DAHİL EDİLEMEZ.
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

import json
import zipfile
import hashlib
import hmac
import shutil
from datetime import datetime
from typing import Dict, Any, List, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE_DIR)

RELEASES_DIR = os.path.join(BASE_DIR, "releases")
VERSION_FILE = os.path.join(BASE_DIR, "version.json")

# KESİNLİKLE HARİÇ TUTULACAK UZANTILAR VE DOSYA/KLASÖR ADLARI
EXCLUDED_EXTENSIONS = (
    ".db", ".db-wal", ".db-shm", ".sqlite", ".sqlite3",
    ".log", ".bak", ".old", ".tmp", ".pyc",
    ".apk", ".jar", ".jks"
)

EXCLUDED_FILENAMES = {
    ".env", ".env.production", ".env.staging", ".env.example",
    ".master_key", ".flask_secret", ".session_token", ".mobile_qr_salt",
    "sunucu_adresi.txt", "TUNEL_BAGLANTI_ADRESI.txt", "SUNUCU_CIHAZ.txt", "SERVER_MODE",
    "cloudflared_output.log", "supervisor.log", "cikis_kayitlari.db", "bkst_offline.db",
    "database.db", "depo.db", "qr_compare.db", "qr_stok_takip.db", "veritabani.db",
    "SUNUCU_GUNCELLEME_PAKETI_v3.9.1.zip"
}

# Yalnizca BAYI ISTEMCISINE ait dosyalar: sunucu paketine girmez. QR_Compare.exe ve .bat/.ps1'ler acilista
# tum python.exe sureclerini ve 5000. portu dinleyen sureci oldurur; sunucu cihazinda canli ortami dusurur.
SERVER_EXCLUDED_FILENAMES = {
    "QR_Compare.exe", "Calistir.bat", "Calistir.exe", "Kapat.bat", "Guncelle.bat",
    "kur.ps1", "kur.py", "build_exe.ps1",
    "Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll",
}

EXCLUDED_DIRS = {
    ".git", ".github", ".ruff_cache", ".pytest_cache", "__pycache__",
    "backups", "releases", "logs", "scratch", ".system_generated",
    "browser_profile", "server_browser_profile", "EBWebView", "Crashpad",
    "gelistirici_dosyalari", "gelistirici_tasarimlari", "demo_tasarimlar", "jre"
}

def get_current_version() -> Tuple[str, str, str]:
    """version.json dosyasından sürüm bilgisini okur."""
    ver = "v4.6.4"
    commit = ""
    msg = "Sistem Güncellemesi"
    if os.path.exists(VERSION_FILE):
        try:
            with open(VERSION_FILE, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
                ver = str(data.get("version", ver)).strip()
                commit = str(data.get("commit", commit)).strip()
                msg = str(data.get("message", msg)).strip()
        except Exception as e:
            print(f"[UYARI] version.json okunamadı: {e}")
    if not ver.startswith("v"):
        ver = f"v{ver}"
    return ver, commit, msg

def calculate_sha256(filepath: str) -> str:
    """Bir dosyanın SHA-256 özetini hesaplar."""
    hasher = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()

def is_path_safe_to_include(rel_path: str) -> bool:
    """Dosyanın sürüm paketine girmesinin güvenli olup olmadığını doğrular."""
    parts = rel_path.replace("\\", "/").split("/")
    
    # data/ klasöründen yalnızca kod modülleri (.py) pakete girer; veritabanı, anahtar ve profil dosyaları asla girmez
    if parts[0] == "data":
        return len(parts) == 2 and parts[1].endswith(".py")

    # Yasaklı klasör kontrolü
    for part in parts[:-1]:
        if part in EXCLUDED_DIRS or part.startswith("."):
            return False
            
    filename = parts[-1]
    
    # Yasaklı dosya adı veya gizli dosya kontrolü
    if filename in EXCLUDED_FILENAMES or filename.startswith("."):
        return False
        
    # Yasaklı uzantı kontrolü
    _, ext = os.path.splitext(filename.lower())
    if ext in EXCLUDED_EXTENSIONS:
        return False
        
    # Data klasöründeki veritabanı dosyaları kesinlikle hariç
    if len(parts) > 1 and parts[0] == "data" and (ext in EXCLUDED_EXTENSIONS or filename.startswith(".")):
        return False

    return True

def build_package(version: str, target_channel: str = "server") -> Dict[str, Any]:
    """
    Belirtilen sürüm için temiz bir ZIP paketi, SHA-256 ve manifest üretir.
    target_channel: 'server' (Merkez Sunucu) veya 'client' (Bayi İstemcisi)
    """
    os.makedirs(RELEASES_DIR, exist_ok=True)
    clean_ver = version.strip()
    if not clean_ver.startswith("v"):
        clean_ver = f"v{clean_ver}"
        
    pkg_basename = f"qrcompare-{target_channel}-{clean_ver}"
    zip_filename = f"{pkg_basename}.zip"
    zip_path = os.path.join(RELEASES_DIR, zip_filename)
    sha_path = os.path.join(RELEASES_DIR, f"{zip_filename}.sha256")
    sig_path = os.path.join(RELEASES_DIR, f"{zip_filename}.sig")
    manifest_path = os.path.join(RELEASES_DIR, "release-manifest.json")

    print(f"\n=======================================================")
    print(f"  📦 QR COMPARE SÜRÜM PAKETLEME: {clean_ver} ({target_channel})")
    print(f"=======================================================")

    included_files: List[str] = []
    
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for root, dirs, files in os.walk(BASE_DIR):
            # Yasaklı klasörleri gezinmeden çıkar
            dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS and not d.startswith(".")]
            
            for file in files:
                abs_path = os.path.join(root, file)
                rel_path = os.path.relpath(abs_path, BASE_DIR)
                
                if target_channel == "server" and rel_path in SERVER_EXCLUDED_FILENAMES:
                    continue
                if is_path_safe_to_include(rel_path):
                    # Windows / Linux yol ayrımı uyumluluğu
                    arcname = rel_path.replace("\\", "/")
                    zf.write(abs_path, arcname=arcname)
                    included_files.append(arcname)

    sha256_hash = calculate_sha256(zip_path)
    
    # SHA-256 dosyasını yaz
    with open(sha_path, "w", encoding="utf-8") as f:
        f.write(f"{sha256_hash}  {zip_filename}\n")

    # HMAC İmzası (Varsa QR_RELEASE_SIGN_KEY veya yerleşik güvenlik tuzu ile)
    sign_key_txt = os.environ.get("QR_RELEASE_SIGN_KEY", "").strip()
    if not sign_key_txt:
        # Kaynak koda gömülü imza anahtarı kullanılmaz; kuruluma özel anahtar data/.release_sign_key içinde üretilir
        import secrets as _secrets
        key_path = os.path.join(BASE_DIR, "data", ".release_sign_key")
        if os.path.exists(key_path):
            with open(key_path, "r", encoding="utf-8") as kf:
                sign_key_txt = kf.read().strip()
        if not sign_key_txt:
            os.makedirs(os.path.dirname(key_path), exist_ok=True)
            sign_key_txt = _secrets.token_hex(32)
            with open(key_path, "w", encoding="utf-8") as kf:
                kf.write(sign_key_txt)
    sign_key = sign_key_txt.encode("utf-8")
    with open(zip_path, "rb") as f:
        sig = hmac.new(sign_key, f.read(), hashlib.sha256).hexdigest()
    with open(sig_path, "w", encoding="utf-8") as f:
        f.write(sig)

    file_size_bytes = os.path.getsize(zip_path)
    
    manifest_data = {
        "version": clean_ver,
        "channel": target_channel,
        "package_file": zip_filename,
        "sha256": sha256_hash,
        "signature": sig,
        "size_bytes": file_size_bytes,
        "file_count": len(included_files),
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "minimum_client_version": "v3.9.0",
        "release_notes": f"QR Compare {clean_ver} Güvenli Sürüm Paketi"
    }
    
    # Genel manifest dosyasını güncelle
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest_data, f, indent=2, ensure_ascii=False)

    print(f"  [+] Paket Dosyası   : {zip_path}")
    print(f"  [+] Dosya Sayısı    : {len(included_files)} dosya güvenle eklendi.")
    print(f"  [+] Paket Boyutu    : {file_size_bytes / (1024*1024):.2f} MB")
    print(f"  [+] SHA-256 Özeti   : {sha256_hash}")
    print(f"  [+] Paket İmzası    : {sig[:16]}...")
    print(f"  [+] Manifest Kaydı  : {manifest_path}")
    print(f"=======================================================\n")
    
    return manifest_data

if __name__ == "__main__":
    cli_ver = sys.argv[1] if len(sys.argv) > 1 else None
    if not cli_ver:
        cli_ver, _, _ = get_current_version()
    channel = sys.argv[2] if len(sys.argv) > 2 else "server"
    build_package(cli_ver, channel)
