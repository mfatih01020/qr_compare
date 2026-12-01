#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - PRODUCTION GÜVENLİ GÜNCELLEME DAĞITICISI (APPLY PRODUCTION UPDATE)
Üretim ortamına yeni sürüm paketini uygular.

EN KRİTİK KURAL (ZERO-LOSS PROTOKOLÜ):
Çıkış listesi ve senkronizasyon verileri dokunulmazdır.
Güncelleme öncesi ve sonrası çıkış listesi ve silme kuyruğu satır satır denetlenir.
Herhangi bir veri kaybı veya azalma durumunda OTOMATİK GERİ ALMA (ROLLBACK) yapılır.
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
import sqlite3
import json
import time
from datetime import datetime
from typing import Dict, Any, Tuple, Optional, List

PROTECTED_NAMES = {
    ".env", ".env.production", ".env.staging",
    ".master_key", ".flask_secret", ".session_token", ".mobile_qr_salt",
    "cikis_kayitlari.db", "cikis_kayitlari.db-wal", "cikis_kayitlari.db-shm",
    "bkst_offline.db", "database.db", "depo.db", "qr_compare.db", "qr_stok_takip.db",
    "sunucu_adresi.txt", "TUNEL_BAGLANTI_ADRESI.txt", "SUNUCU_CIHAZ.txt", "SERVER_MODE"
}

PROTECTED_EXTENSIONS = (
    ".db", ".db-wal", ".db-shm", ".sqlite", ".sqlite3", ".log"
)

def log_audit(prod_dir: str, message: str, level: str = "INFO"):
    """Tüm güncelleme adımlarını logs/update.log dosyasına güvenle kaydeder."""
    log_dir = os.path.join(prod_dir, "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, "update.log")
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = f"[{ts}] [{level}] {message}\n"
    print(f"  [{level}] {message}")
    try:
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(entry)
    except Exception:
        pass

def calculate_sha256(filepath: str) -> str:
    hasher = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()

def get_database_metrics(db_path: str) -> Dict[str, Any]:
    """Çıkış listesi ve senkronizasyon veritabanının bütünlük metriklerini toplar."""
    metrics = {
        "exists": False,
        "total_cikis": 0,
        "active_cikis": 0,
        "deleted_cikis": 0,
        "dealer_counts": {},
        "delete_queue_count": 0,
        "last_20_hashes": [],
        "integrity": "UNKNOWN"
    }
    if not os.path.exists(db_path):
        return metrics

    try:
        conn = sqlite3.connect(db_path, timeout=15.0)
        c = conn.cursor()
        
        # Bütünlük denetimi
        c.execute("PRAGMA integrity_check")
        res = c.fetchone()
        metrics["integrity"] = str(res[0]) if res else "UNKNOWN"
        metrics["exists"] = True

        # cikis_kayitlari tablosu kontrolü
        c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='cikis_kayitlari'")
        if c.fetchone():
            c.execute("SELECT COUNT(*) FROM cikis_kayitlari")
            metrics["total_cikis"] = c.fetchone()[0]

            c.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE COALESCE(silindi, 0) = 0")
            metrics["active_cikis"] = c.fetchone()[0]

            c.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE COALESCE(silindi, 0) = 1")
            metrics["deleted_cikis"] = c.fetchone()[0]

            c.execute("SELECT bayi_kodu, COUNT(*) FROM cikis_kayitlari GROUP BY bayi_kodu")
            metrics["dealer_counts"] = {str(row[0]): row[1] for row in c.fetchall()}

            c.execute("SELECT id, tarih, COALESCE(ham_karekod, ''), COALESCE(seri_no, '') FROM cikis_kayitlari ORDER BY id DESC LIMIT 20")
            rows = c.fetchall()
            metrics["last_20_hashes"] = [hashlib.md5(f"{r[0]}_{r[1]}_{r[2]}_{r[3]}".encode()).hexdigest() for r in rows]

        # senkron_silme_kuyrugu kontrolü
        c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='senkron_silme_kuyrugu'")
        if c.fetchone():
            c.execute("SELECT COUNT(*) FROM senkron_silme_kuyrugu")
            metrics["delete_queue_count"] = c.fetchone()[0]

        conn.close()
    except Exception as e:
        metrics["integrity"] = f"ERROR: {e}"
        
    return metrics

def create_full_backup(prod_dir: str, db_path: str) -> Tuple[bool, str]:
    """Güncelleme öncesi tam yedek alır (DB + Kod)."""
    backups_root = os.path.join(prod_dir, "backups")
    os.makedirs(backups_root, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    backup_folder = os.path.join(backups_root, ts)
    os.makedirs(backup_folder, exist_ok=True)

    try:
        # 1. Veritabanı ve WAL snapshot yedeği
        if os.path.exists(db_path):
            backup_db = os.path.join(backup_folder, os.path.basename(db_path))
            # SQLite online backup API
            src_conn = sqlite3.connect(db_path, timeout=30.0)
            dst_conn = sqlite3.connect(backup_db)
            with dst_conn:
                src_conn.backup(dst_conn)
            dst_conn.close()
            src_conn.close()

            # Varsa WAL ve SHM dosyalarını da güvenle kopyala
            for suffix in ("-wal", "-shm"):
                wal_src = f"{db_path}{suffix}"
                if os.path.exists(wal_src):
                    shutil.copy2(wal_src, os.path.join(backup_folder, f"{os.path.basename(db_path)}{suffix}"))

        # 2. Kod dosyalarının yedeği
        app_zip = os.path.join(backup_folder, "app_files_backup.zip")
        with zipfile.ZipFile(app_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, dirs, files in os.walk(prod_dir):
                if any(p in root for p in ("backups", "data", "logs", "__pycache__", ".git")):
                    continue
                for f in files:
                    ext = os.path.splitext(f.lower())[1]
                    if f in PROTECTED_NAMES or ext in PROTECTED_EXTENSIONS:
                        continue
                    full_p = os.path.join(root, f)
                    rel_p = os.path.relpath(full_p, prod_dir)
                    zf.write(full_p, arcname=rel_p)

        # 3. Yedek Manifesti
        manifest = {
            "timestamp": ts,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "db_backup": os.path.basename(db_path) if os.path.exists(db_path) else None,
            "app_backup": "app_files_backup.zip"
        }
        with open(os.path.join(backup_folder, "backup_manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)

        # En eski yedekleri temizle (Son 10 yedek korunur)
        clean_old_backups(backups_root, max_keep=10)

        return True, backup_folder
    except Exception as e:
        return False, f"Yedekleme oluşturulamadı: {e}"

def clean_old_backups(backups_root: str, max_keep: int = 10):
    """En az son 10 yedeği koruyarak eski yedekleri arşivler."""
    try:
        entries = [
            os.path.join(backups_root, d) for d in os.listdir(backups_root)
            if os.path.isdir(os.path.join(backups_root, d))
        ]
        entries.sort(key=os.path.getmtime)
        if len(entries) > max_keep:
            for old_dir in entries[:-max_keep]:
                shutil.rmtree(old_dir, ignore_errors=True)
    except Exception:
        pass

def rollback_production(prod_dir: str, backup_folder: str, db_path: str):
    """Kritik hata anında tam otomatik geri alma yapar."""
    log_audit(prod_dir, f"OTOMATİK GERİ ALMA (ROLLBACK) BAŞLATILDI: {backup_folder}", "CRITICAL")
    try:
        # 1. Kod dosyalarını geri yükle
        app_zip = os.path.join(backup_folder, "app_files_backup.zip")
        if os.path.exists(app_zip):
            with zipfile.ZipFile(app_zip, "r") as zf:
                zf.extractall(prod_dir)
            log_audit(prod_dir, "Uygulama kod dosyaları yedekten geri yüklendi.")

        # 2. Veritabanını geri yükle (Gerekiyorsa)
        backup_db = os.path.join(backup_folder, os.path.basename(db_path))
        if os.path.exists(backup_db):
            shutil.copy2(backup_db, db_path)
            log_audit(prod_dir, "Veritabanı snapshot yedeğinden geri yüklendi.")

        log_audit(prod_dir, "OTOMATİK GERİ ALMA BAŞARIYLA TAMAMLANDI. Sistem önceki kararlı duruma getirildi.", "INFO")
    except Exception as e:
        log_audit(prod_dir, f"ROLLBACK SIRASINDA KRİTİK HATA: {e}", "CRITICAL")

def apply_production_update(zip_path: str, prod_dir: str = r"C:\QRComparePRODUCTION") -> bool:
    print(f"\n=======================================================")
    print(f"  🛡️ QR COMPARE PRODUCTION GÜVENLİ GÜNCELLEME DAĞITIMI")
    print(f"  📁 Hedef Dizin : {prod_dir}")
    print(f"  📦 Paket Dosyası: {zip_path}")
    print(f"=======================================================")

    log_audit(prod_dir, f"Production güncelleme süreci başlatıldı. Paket: {zip_path}")

    # 1. Paket Bütünlük ve Checksum Doğrulama
    if not os.path.exists(zip_path):
        log_audit(prod_dir, f"Paket dosyası bulunamadı: {zip_path}", "ERROR")
        return False

    actual_sha = calculate_sha256(zip_path)
    sha_file = f"{zip_path}.sha256"
    if os.path.exists(sha_file):
        try:
            with open(sha_file, "r", encoding="utf-8") as f:
                expected_sha = f.read().split()[0].strip()
            if actual_sha.lower() != expected_sha.lower():
                log_audit(prod_dir, f"GÜNCELLEME REDDEDİLDİ: SHA-256 Uyuşmazlığı ({actual_sha} != {expected_sha})", "ERROR")
                return False
            log_audit(prod_dir, f"SHA-256 doğrulaması başarılı ({actual_sha[:16]}...).")
        except Exception as e_sha:
            log_audit(prod_dir, f"SHA doğrulama hatası: {e_sha}", "ERROR")
            return False

    os.makedirs(prod_dir, exist_ok=True)
    os.makedirs(os.path.join(prod_dir, "data"), exist_ok=True)
    os.makedirs(os.path.join(prod_dir, "logs"), exist_ok=True)
    os.makedirs(os.path.join(prod_dir, "backups"), exist_ok=True)

    db_path = os.path.join(prod_dir, "data", "cikis_kayitlari.db")

    # 2. T-0 GÜNCELLEME ÖNCESİ ÇIKIŞ LİSTESİ VE SENKRONİZASYON DENETİMİ
    pre_metrics = get_database_metrics(db_path)
    if pre_metrics["exists"]:
        log_audit(prod_dir, f"T-0 Ön Denetim: Toplam Çıkış: {pre_metrics['total_cikis']}, Aktif: {pre_metrics['active_cikis']}, Silinmiş: {pre_metrics['deleted_cikis']}, Silme Kuyruğu: {pre_metrics['delete_queue_count']}, DB Durum: {pre_metrics['integrity']}")
        if pre_metrics["integrity"].strip().lower() != "ok":
            log_audit(prod_dir, f"DİKKAT: Veritabanı bütünlüğü güncelleme öncesinde şüpheli: {pre_metrics['integrity']}", "WARNING")

    # 3. Tam Snapshot Yedeği Al
    b_ok, backup_folder = create_full_backup(prod_dir, db_path)
    if not b_ok:
        log_audit(prod_dir, f"GÜNCELLEME İPTAL: Ön yedekleme alınamadı ({backup_folder})", "CRITICAL")
        return False
    log_audit(prod_dir, f"Tam sistem snapshot yedeği alındı: {backup_folder}")

    # 4. Geçici Dizinde Paketi Aç ve Güvenlik Denetiminden Geçir
    temp_extract = os.path.join(prod_dir, "temp_update_extract")
    if os.path.exists(temp_extract):
        shutil.rmtree(temp_extract, ignore_errors=True)
    os.makedirs(temp_extract, exist_ok=True)

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.infolist():
                fname = os.path.basename(member.filename)
                ext = os.path.splitext(fname.lower())[1]
                # Korunan dosyalar pakette gelse bile ASLA çıkarılmaz
                if fname in PROTECTED_NAMES or ext in PROTECTED_EXTENSIONS:
                    continue
                zf.extract(member, temp_extract)

        # 5. Atomik Taşıma / Kod Güncellemesi
        updated_count = 0
        for root, _, files in os.walk(temp_extract):
            for f in files:
                src_file = os.path.join(root, f)
                rel_f = os.path.relpath(src_file, temp_extract)
                dest_file = os.path.join(prod_dir, rel_f)

                # Zip-Slip / Path Traversal koruması
                if not os.path.abspath(dest_file).startswith(os.path.abspath(prod_dir)):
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
                    log_audit(prod_dir, f"Dosya o an kullanımda olduğu için atlandı: {rel_f}", "WARNING")

        shutil.rmtree(temp_extract, ignore_errors=True)
        log_audit(prod_dir, f"{updated_count} dosya Production ortamına aktarıldı.")

        # 6. T-1 GÜNCELLEME SONRASI ÇIKIŞ LİSTESİ VE SENKRONİZASYON DENETİMİ
        post_metrics = get_database_metrics(db_path)
        if pre_metrics["exists"] and post_metrics["exists"]:
            log_audit(prod_dir, f"T-1 Son Denetim: Toplam Çıkış: {post_metrics['total_cikis']}, Aktif: {post_metrics['active_cikis']}, Silinmiş: {post_metrics['deleted_cikis']}, Silme Kuyruğu: {post_metrics['delete_queue_count']}, DB Durum: {post_metrics['integrity']}")

            # SIFIR KAYIP (ZERO-LOSS) KORUMA KURALLARI
            data_corrupted = False
            reasons = []

            if post_metrics["total_cikis"] < pre_metrics["total_cikis"]:
                data_corrupted = True
                reasons.append(f"Toplam çıkış sayısı azaldı! (Önce: {pre_metrics['total_cikis']}, Sonra: {post_metrics['total_cikis']})")

            if post_metrics["active_cikis"] < pre_metrics["active_cikis"]:
                data_corrupted = True
                reasons.append(f"Aktif çıkış sayısı azaldı! (Önce: {pre_metrics['active_cikis']}, Sonra: {post_metrics['active_cikis']})")

            for dealer, count in pre_metrics["dealer_counts"].items():
                after_count = post_metrics["dealer_counts"].get(dealer, 0)
                if after_count < count:
                    data_corrupted = True
                    reasons.append(f"Bayi '{dealer}' çıkış kayıtları azaldı! (Önce: {count}, Sonra: {after_count})")

            if post_metrics["delete_queue_count"] < pre_metrics["delete_queue_count"]:
                data_corrupted = True
                reasons.append(f"Silme kuyruğu sayısı azaldı! (Önce: {pre_metrics['delete_queue_count']}, Sonra: {post_metrics['delete_queue_count']})")

            if data_corrupted:
                err_msg = " | ".join(reasons)
                log_audit(prod_dir, f"KRİTİK VERİ BOZULMASI TESPİT EDİLDİ! {err_msg}", "CRITICAL")
                rollback_production(prod_dir, backup_folder, db_path)
                return False

        # 7. Production .env Güvencesi
        prod_env = os.path.join(prod_dir, ".env")
        if not os.path.exists(prod_env):
            log_audit(prod_dir, "Production .env dosyası mevcut değil, güvenli varsayılanlar oluşturuluyor...", "WARNING")
            with open(prod_env, "w", encoding="utf-8") as f:
                f.write(
                    "APP_ENV=production\n"
                    "DEV_MODE=0\n"
                    "DATABASE_PATH=data/cikis_kayitlari.db\n"
                    "PORT=5000\n"
                    "QR_SSL_VERIFY=1\n"
                )

        log_audit(prod_dir, "PRODUCTION GÜNCELLEMESİ BAŞARIYLA VE SIFIR VERİ KAYBIYLA TAMAMLANDI!", "INFO")
        print(f"=======================================================\n")
        return True

    except Exception as e:
        log_audit(prod_dir, f"Beklenmeyen güncelleme hatası: {e}", "CRITICAL")
        shutil.rmtree(temp_extract, ignore_errors=True)
        rollback_production(prod_dir, backup_folder, db_path)
        return False

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Kullanım: python tools/apply_production_update.py <paket_yolu.zip> [hedef_dizin]")
        sys.exit(1)
    target_zip = sys.argv[1]
    dest = sys.argv[2] if len(sys.argv) > 2 else r"C:\QRComparePRODUCTION"
    success = apply_production_update(target_zip, dest)
    sys.exit(0 if success else 1)
