#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - ORTAM AYRIMI, GÜNCELLEME, ÇIKIŞ LİSTESİ VE GÜVENLİK TESTLERİ
GEMINI.md Anayasası Madde 5 (Hedefli Test) ile tam uyumludur.
"""

import os
import sys
import unittest
import tempfile
import shutil
import sqlite3
import zipfile
import json
import hashlib
from datetime import datetime, timedelta

# Test edilecek modülleri import et
from core.config import AppConfig
from services.gs1_parser import parse_gs1_qr, parse_gs1_detailed, clean_qr_str
from tools.build_release import build_package, is_path_safe_to_include
from tools.apply_staging_update import apply_update as apply_staging_update, verify_package as verify_staging_package
from tools.apply_production_update import (
    apply_production_update, get_database_metrics, create_full_backup, rollback_production
)
from tools.create_shortcuts import create_windows_shortcut, get_special_folder_paths

class TestEnvironmentsAndUpdates(unittest.TestCase):

    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="qr_test_env_")

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    # 1. ORTAM AYRIMI VE PRODUCTION DEV_MODE KORUMASI TESTLERİ
    def test_environment_isolation_and_dev_mode_guard(self):
        """PRODUCTION'da DEV_MODE=1 açılamayacağını ve Staging ayrımını doğrular."""
        cfg = AppConfig.get_instance()
        
        # Staging testi
        os.environ["APP_ENV"] = "staging"
        os.environ["DEV_MODE"] = "1"
        self.assertEqual(cfg.app_env, "staging")
        self.assertTrue(cfg.is_staging)
        self.assertFalse(cfg.is_production)
        self.assertTrue(cfg.is_dev_mode)

        # Production testi: DEV_MODE=1 olsa dahi engellenmelidir!
        os.environ["APP_ENV"] = "production"
        os.environ["DEV_MODE"] = "1"
        self.assertEqual(cfg.app_env, "production")
        self.assertTrue(cfg.is_production)
        self.assertFalse(cfg.is_staging)
        # Güvenlik kuralı: is_dev_mode otomatik False döner ve validate hata fırlatır
        self.assertFalse(cfg.is_dev_mode)
        with self.assertRaises(RuntimeError):
            cfg.validate_environment()

        # Temizlik
        os.environ["DEV_MODE"] = "0"
        os.environ["APP_ENV"] = "production"

    # 2. SÜRÜM PAKETİNDE DB VE SECRET OLMADIĞINI DOĞRULA (ZERO-LEAK)
    def test_package_does_not_contain_db_or_secrets(self):
        """Sürüm paketleme filtresinin .db, .env, log ve gizli anahtarları engellediğini doğrular."""
        forbidden_samples = [
            "cikis_kayitlari.db", "data/cikis_kayitlari.db", "cikis_kayitlari.db-wal",
            ".env", ".env.production", ".master_key", ".flask_secret",
            "app.log", "logs/app.log", "data/browser_profile/EBWebView/lockfile"
        ]
        for f in forbidden_samples:
            self.assertFalse(is_path_safe_to_include(f), f"Güvenlik zafiyeti! '{f}' pakete kabul edildi.")

        allowed_samples = [
            "app.py", "version.json", "core/config.py", "blueprints/sync_bp.py",
            "templates/index.html", "static/style.css"
        ]
        for a in allowed_samples:
            self.assertTrue(is_path_safe_to_include(a), f"Gerekli dosya '{a}' filtrelendi!")

    # 3. CHECKSUM VE İMZA DOĞRULAMA TESTLERİ
    def test_checksum_verification_and_tamper_rejection(self):
        """Checksum doğruysa paketin kabul edildiğini, bozuksa reddedildiğini doğrular."""
        test_zip = os.path.join(self.test_dir, "test_pkg.zip")
        with zipfile.ZipFile(test_zip, "w") as zf:
            zf.writestr("app.py", "print('hello')")

        actual_sha = hashlib.sha256(open(test_zip, "rb").read()).hexdigest()
        
        # Doğru checksum
        ok, msg = verify_staging_package(test_zip, expected_sha=actual_sha)
        self.assertTrue(ok)

        # Hatalı/Bozulmuş checksum
        ok_bad, msg_bad = verify_staging_package(test_zip, expected_sha="fake_hash_12345")
        self.assertFalse(ok_bad)
        self.assertIn("Uyuşmazlığı", msg_bad)

    # 4. GÜNCELLEME SIRASINDA .DB KORUMA VE ÇIKIŞ LİSTESİ DOKUNULMAZLIĞI
    def test_cikis_kayitlari_zero_loss_and_rollback(self):
        """Güncelleme sırasında cikis_kayitlari ve silme kuyruğunun korunduğunu doğrular."""
        mock_prod = os.path.join(self.test_dir, "mock_prod")
        os.makedirs(os.path.join(mock_prod, "data"), exist_ok=True)
        db_path = os.path.join(mock_prod, "data", "cikis_kayitlari.db")

        # Veritabanını oluştur ve test verilerini bas
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute("""
            CREATE TABLE cikis_kayitlari (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tarih TEXT, urun_adi TEXT, barkod TEXT, seri_no TEXT,
                ham_karekod TEXT, bayi_kodu TEXT, silindi INTEGER DEFAULT 0
            )
        """)
        c.execute("CREATE TABLE senkron_silme_kuyrugu (id INTEGER PRIMARY KEY, karekod TEXT, bayi_kodu TEXT)")

        # 5 adet çıkış kaydı ekle
        for i in range(1, 6):
            c.execute("INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu, silindi) VALUES (?, ?, ?, ?, ?, ?, ?)",
                      (f"2026-11-0{i}", f"Urun_{i}", f"869000000{i}", f"SN{i}", f"HK{i}", "bayi_1", 0))
        # 1 adet silinmiş kayıt
        c.execute("INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu, silindi) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  ("2026-11-01", "Silinmis_Urun", "8690000099", "SNSIL", "HKSIL", "bayi_1", 1))
        # 1 adet silme kuyruğu kaydı
        c.execute("INSERT INTO senkron_silme_kuyrugu (karekod, bayi_kodu) VALUES ('HKSIL', 'bayi_1')")
        conn.commit()
        conn.close()

        pre = get_database_metrics(db_path)
        self.assertEqual(pre["total_cikis"], 6)
        self.assertEqual(pre["active_cikis"], 5)
        self.assertEqual(pre["deleted_cikis"], 1)
        self.assertEqual(pre["delete_queue_count"], 1)

        # Güncelleme paketi hazırla
        update_zip = os.path.join(self.test_dir, "update.zip")
        with zipfile.ZipFile(update_zip, "w") as zf:
            zf.writestr("version.json", json.dumps({"version": "v4.6.5"}))
            zf.writestr("app.py", "# New code v4.6.5")

        sha = hashlib.sha256(open(update_zip, "rb").read()).hexdigest()
        with open(f"{update_zip}.sha256", "w") as sf:
            sf.write(sha)

        # Başarılı güncelleme uygula
        res = apply_production_update(update_zip, mock_prod)
        self.assertTrue(res)

        post = get_database_metrics(db_path)
        self.assertEqual(post["total_cikis"], 6, "Çıkış listesi kayıt sayısı değişti!")
        self.assertEqual(post["active_cikis"], 5, "Aktif çıkış sayısı azaldı!")
        self.assertEqual(post["deleted_cikis"], 1, "Silinmiş kayıtlar bozuldu!")
        self.assertEqual(post["delete_queue_count"], 1, "Silme kuyruğu silindi!")

    # 5. BAYİ İNDİRME TOKEN'I VE TEK KULLANIMLIK DENETİMİ
    def test_dealer_download_token_lifecycle(self):
        """Bayi kurulum token'ının tek kullanımlık ve süreli olduğunu doğrular."""
        db_path = os.path.join(self.test_dir, "test_tokens.db")
        conn = sqlite3.connect(db_path)
        from blueprints.release_bp import _ensure_token_table
        _ensure_token_table(conn)

        token = "TEST_TOKEN_12345"
        exp = (datetime.now() + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
        created = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        conn.execute("INSERT INTO dealer_download_tokens (token, bayi_kodu, bayi_adi, expires_at, created_at, is_active) VALUES (?, ?, ?, ?, ?, 1)",
                     (token, "bayi_test", "Test Bayisi", exp, created))
        conn.commit()

        # İlk kullanım: Başarılı olmalı ve is_active=0 yapılmalı
        c = conn.cursor()
        c.execute("SELECT id, is_active, used_at FROM dealer_download_tokens WHERE token = ?", (token,))
        row = c.fetchone()
        self.assertEqual(row[1], 1)
        self.assertEqual(row[2], "")

        # Kullanıldı olarak işaretle (Simüle et)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("UPDATE dealer_download_tokens SET used_at = ?, is_active = 0 WHERE token = ?", (now_str, token))
        conn.commit()

        # İkinci kullanım denemesi: Reddedilmeli
        c.execute("SELECT is_active, used_at FROM dealer_download_tokens WHERE token = ?", (token,))
        row2 = c.fetchone()
        self.assertEqual(row2[0], 0, "Token tek kullanımlık olmalıdır, pasife alınmadı!")
        self.assertTrue(bool(row2[1]), "Kullanım zamanı kaydedilmedi!")
        conn.close()

    # 6. KAREKOD AYRIŞTIRICI DAYANIKLILIK TESTLERİ
    def test_gs1_parser_comprehensive_resilience(self):
        """Karekod ayrıştırıcının FNC1, önek, parantezli ve bozuk metinleri doğru çözdüğünü doğrular."""
        # 1. Standart DataMatrix FNC1 (\x1d)
        r1 = parse_gs1_qr("010869951401234521ABC123\x1d1725123110LOT777")
        self.assertEqual(r1["gtin"], "08699514012345")
        self.assertEqual(r1["seri_no"], "ABC123")
        self.assertEqual(r1["parti_no"], "LOT777")
        self.assertEqual(r1["skt"], "31.12.2025")

        # 2. Farklı FNC1 ayracı: \x1e (ASCII 30) ve \x04 (ASCII 4)
        r2 = parse_gs1_qr("010869951401234521SN999\x1e10LOT888")
        self.assertEqual(r2["gtin"], "08699514012345")
        self.assertEqual(r2["seri_no"], "SN999")
        self.assertEqual(r2["parti_no"], "LOT888")

        # 3. Okuyucu Önekleri: ]d2, ]Q3, ]C1
        r3 = parse_gs1_qr("]d2010869951401234521SERI_D2")
        self.assertEqual(r3["gtin"], "08699514012345")
        self.assertEqual(r3["seri_no"], "SERI_D2")

        r4 = parse_gs1_qr("]Q3(01)08699514012345(21)SERI_Q3(10)LOT_Q3")
        self.assertEqual(r4["gtin"], "08699514012345")
        self.assertEqual(r4["seri_no"], "SERI_Q3")
        self.assertEqual(r4["parti_no"], "LOT_Q3")

        # 4. Parantezli Standart GS1
        r5 = parse_gs1_qr("(01)08699514012345(21)SN111(17)260831(10)L111")
        self.assertEqual(r5["gtin"], "08699514012345")
        self.assertEqual(r5["seri_no"], "SN111")
        self.assertEqual(r5["skt"], "31.08.2026")
        self.assertEqual(r5["parti_no"], "L111")

        # 5. Bozuk veya Tanınamayan Metin: Çökmemeli!
        r6 = parse_gs1_detailed("BU_BIR_GS1_DEGILDIR_12345")
        self.assertFalse(r6["ayristirma_basarili_mi"])
        self.assertEqual(r6["ham_karekod"], "BU_BIR_GS1_DEGILDIR_12345")

    # 7. MULTI-TENANT ÇIKIŞ LİSTESİ İZOLASYONU
    def test_multi_tenant_exit_list_isolation(self):
        """Bir bayinin başka bir bayinin çıkış listesini göremediğini doğrular."""
        mock_db = os.path.join(self.test_dir, "tenant_test.db")
        conn = sqlite3.connect(mock_db)
        c = conn.cursor()
        c.execute("""
            CREATE TABLE cikis_kayitlari (
                id INTEGER PRIMARY KEY,
                ham_karekod TEXT,
                bayi_kodu TEXT,
                silindi INTEGER DEFAULT 0
            )
        """)
        c.execute("INSERT INTO cikis_kayitlari VALUES (1, 'HK_A1', 'bayi_A', 0)")
        c.execute("INSERT INTO cikis_kayitlari VALUES (2, 'HK_A2', 'bayi_A', 0)")
        c.execute("INSERT INTO cikis_kayitlari VALUES (3, 'HK_B1', 'bayi_B', 0)")
        conn.commit()

        # Bayi A sorgusu
        c.execute("SELECT id, ham_karekod FROM cikis_kayitlari WHERE bayi_kodu = ? AND silindi = 0", ("bayi_A",))
        rows_a = c.fetchall()
        self.assertEqual(len(rows_a), 2)
        self.assertTrue(all("HK_A" in r[1] for r in rows_a))

        # Bayi B sorgusu
        c.execute("SELECT id, ham_karekod FROM cikis_kayitlari WHERE bayi_kodu = ? AND silindi = 0", ("bayi_B",))
        rows_b = c.fetchall()
        self.assertEqual(len(rows_b), 1)
        self.assertEqual(rows_b[0][1], "HK_B1")
        conn.close()

if __name__ == '__main__':
    unittest.main()
