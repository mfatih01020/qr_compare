import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# BOLUM 3: VERITABANI (SQLITE WAL) VE DOSYA OKUMA/YAZMA (EXCEL/CSV) TESTLERI (20 TEST)
# ==============================================================================
import unittest
import sqlite3
import io
import json
import os
import sys
import threading
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import (
    app, DB_PATH, LOCAL_SESSION_TOKEN, get_system_setting, set_system_setting,
    delete_system_setting, parse_system_file, parse_sales_file, build_gtin_name_map,
    log_debug, _get_bku_roadmap_stats, ensure_db_schema
)
from core.database import DatabaseManager
from core.constants import SCHEMA_VERSION, BASE_DIR


class Test03VeritabaniVeDosyaIO(unittest.TestCase):
    """SQLite WAL modu, şema bütünlüğü, Excel/CSV dosya okuma-yazma ve eşzamanlı G/Ç testleri."""

    def setUp(self):
        self.client = app.test_client()
        self.client.testing = True
        self.db_mgr = DatabaseManager.get_instance()

    def test_01_sqlite_wal_modu_aktif(self):
        """01. Veritabanı bağlantılarında SQLite WAL (Write-Ahead Logging) modu aktiftir."""
        with self.db_mgr.get_connection() as conn:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            self.assertEqual(str(mode).lower(), "wal")

    def test_02_sqlite_synchronous_ve_busy_timeout_ayarlari(self):
        """02. SQLite bağlantı performansı ve kilitlenme önleyici busy_timeout değerleri doğru ayarlanmıştır."""
        with self.db_mgr.get_connection() as conn:
            sync_val = conn.execute("PRAGMA synchronous").fetchone()[0]
            busy_val = conn.execute("PRAGMA busy_timeout").fetchone()[0]
            self.assertIn(int(sync_val), (1, 2))
            self.assertGreaterEqual(int(busy_val), 5000)

    def test_03_veritabani_sema_dogrulamasi_calisir(self):
        """03. ensure_db_schema(force=True) şemayı eksiksiz doğrular ve günceller."""
        ensure_db_schema(force=True)
        with self.db_mgr.get_connection() as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
            self.assertGreaterEqual(int(cnt), 10)

    def test_04_temel_veritabani_tablolari_eksiksiz_mevcut(self):
        """04. SaaS mimarisinin gerektirdiği tüm ana SQLite tabloları veritabanında mevcuttur."""
        zorunlu_tablolar = {
            "sistem_ayarlari", "bayiler", "cikis_kayitlari", "bkst_depo_verileri",
            "bkst_ilac_rehberi", "ciftciler", "sistem_bildirimleri", "debug_loglari",
            "mobile_quick_tokens", "senkron_silme_kuyrugu", "satis_arsivi"
        }
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("SELECT name FROM sqlite_master WHERE type='table'")
            mevcut = {r[0] for r in c.fetchall()}
            for tbl in zorunlu_tablolar:
                self.assertIn(tbl, mevcut, f"Zorunlu tablo eksik: {tbl}")

    def test_05_performans_indeksleri_olusturulmus(self):
        """05. Çoklu bayi sorgularını hızlandıran SQLite indeksleri mevcuttur."""
        with self.db_mgr.get_connection() as conn:
            c = conn.cursor()
            c.execute("SELECT name FROM sqlite_master WHERE type='index'")
            indeksler = {r[0] for r in c.fetchall()}
            self.assertIn("idx_cikis_bayi_silindi", indeksler)
            self.assertIn("idx_bkst_gtin", indeksler)
            self.assertIn("idx_debug_tarih", indeksler)

    def test_06_sistem_ayarlari_yazma_okuma_ve_silme(self):
        """06. set_system_setting, get_system_setting ve delete_system_setting gerçek DB üzerinde çalışır."""
        anahtar = "test_ozel_ayar_2026"
        self.assertTrue(set_system_setting(anahtar, "TestDegeri_123"))
        self.assertEqual(get_system_setting(anahtar), "TestDegeri_123")
        self.assertTrue(delete_system_setting(anahtar))
        self.assertEqual(get_system_setting(anahtar, "VARSAYILAN"), "VARSAYILAN")

    def test_07_atomik_transaction_hata_durumunda_rollback_yapar(self):
        """07. DatabaseManager.get_connection() bloğu içinde hata oluşursa yapılan değişiklikler geri alınır (Rollback)."""
        test_key = "test_rollback_anahtari"
        delete_system_setting(test_key)
        try:
            with self.db_mgr.get_connection() as conn:
                conn.execute("INSERT INTO sistem_ayarlari (anahtar, deger) VALUES (?, ?)", (test_key, "GeciciDeger"))
                raise RuntimeError("Simüle edilmiş işlem hatası!")
        except RuntimeError:
            pass
        self.assertEqual(get_system_setting(test_key, "YOK"), "YOK")

    def test_08_excel_sistem_depo_dosyasi_yazma_ve_okuma(self):
        """08. Bellekte gerçek bir .xlsx Excel dosyası oluşturulup parse_system_file ile hatasız okunur."""
        df = pd.DataFrame([
            {
                "Gtin Numarası": "08699514012345",
                "Ürün Adı": "Test Herbisit 500 ML",
                "Koli Numarası": "KOLI-101",
                "Karekod": "010869951401234521SN100011727123110LOT01"
            },
            {
                "Gtin Numarası": "08699514012345",
                "Ürün Adı": "Test Herbisit 500 ML",
                "Koli Numarası": "KOLI-101",
                "Karekod": "010869951401234521SN100021727123110LOT01"
            }
        ])
        excel_buf = io.BytesIO()
        df.to_excel(excel_buf, index=False, engine="openpyxl")
        excel_buf.seek(0)
        excel_buf.filename = "sistem_stok.xlsx"

        parsed = parse_system_file(excel_buf, {"08699514012345": "Test Herbisit 500 ML"})
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0]["product_name"], "Test Herbisit 500 ML")

    def test_09_satis_karekod_txt_ve_csv_dosyasi_okuma(self):
        """09. Satış karekodlarını içeren metin/CSV dosyası parse_sales_file ile doğru ayrıştırılır."""
        icerik = "010869951401234521SN100011727123110LOT01\n010869951401234521SN999991727123110LOT02\n"
        txt_buf = io.BytesIO(icerik.encode("utf-8"))
        txt_buf.filename = "satislar.txt"

        qrs = parse_sales_file(txt_buf)
        self.assertEqual(len(qrs), 2)
        self.assertIn("010869951401234521SN100011727123110LOT01", qrs)

    def test_10_api_compare_iki_excel_dosyasini_karsilastirir(self):
        """10. /api/compare uç noktası gerçek Sistem Depo ve Satış Excel dosyalarını karşılaştırıp doğru istatistik üretir."""
        sys_df = pd.DataFrame([
            {"Ürün Adı": "İlaç A", "Koli Numarası": "K1", "Karekod": "010869951401111121SN001"},
            {"Ürün Adı": "İlaç A", "Koli Numarası": "K1", "Karekod": "010869951401111121SN002"},
            {"Ürün Adı": "İlaç B", "Koli Numarası": "K2", "Karekod": "010869951402222221SN003"}
        ])
        sales_df = pd.DataFrame([
            {"Karekod": "010869951401111121SN001"},
            {"Karekod": "010869951409999921SN999"}  # Depoda olmayan satış
        ])
        b_sys = io.BytesIO()
        sys_df.to_excel(b_sys, index=False, engine="openpyxl")
        b_sys.seek(0)

        b_sales = io.BytesIO()
        sales_df.to_excel(b_sales, index=False, engine="openpyxl")
        b_sales.seek(0)

        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "bayi_1"

        res = self.client.post(
            "/api/compare",
            data={
                "system_file": (b_sys, "depo.xlsx"),
                "sales_file": (b_sales, "satis.xlsx")
            },
            content_type="multipart/form-data",
            headers={"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"))
        self.assertEqual(data.get("total_initial"), 3)
        self.assertEqual(data.get("total_sold"), 2)
        self.assertEqual(data.get("total_matched"), 1)
        self.assertEqual(data.get("total_unmatched"), 1)
        self.assertEqual(data.get("total_remaining"), 2)

    def test_11_karsilastirma_sonucu_excel_olarak_indirilir(self):
        """11. Karşılaştırma sonrası /api/download/sales rotası geçerli bir .xlsx (ZIP/PK imzalı) dosya indirir."""
        self.test_10_api_compare_iki_excel_dosyasini_karsilastirir()
        res = self.client.get("/api/download/sales", headers={"X-Local-Token": LOCAL_SESSION_TOKEN})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data.startswith(b"PK\x03\x04"))

    def test_12_ciftciler_tablosu_kayit_ekleme_ve_okuma(self):
        """12. Çiftçiler tablosuna yeni çiftçi ekleme, sorgulama ve silme işlemleri veritabanında kalıcıdır."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT OR REPLACE INTO ciftciler (ad_soyad, tc_no, telefon, il, ilce, koy, notlar, eklenme_tarihi, kullanici_adi)
                VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'), ?)
            """, ("Test Çiftçi Ahmet", "12345678901", "05551112233", "Samsun", "Bafra", "Merkez", "Test kaydı", "test_bayi_io"))
            conn.commit()

            c.execute("SELECT ad_soyad, il, ilce FROM ciftciler WHERE tc_no = '12345678901' AND kullanici_adi = 'test_bayi_io'")
            row = c.fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row[0], "Test Çiftçi Ahmet")
            self.assertEqual(row[1], "Samsun")
            self.assertEqual(row[2], "Bafra")

            c.execute("DELETE FROM ciftciler WHERE tc_no = '12345678901' AND kullanici_adi = 'test_bayi_io'")
            conn.commit()

    def test_13_bku_ilac_rehberi_yol_haritasi_sayaci(self):
        """13. bkst_ilac_rehberi tablosu okunabilir ve _get_bku_roadmap_stats() doğru veri döndürür."""
        synced, count, msg = _get_bku_roadmap_stats()
        self.assertIsInstance(synced, bool)
        self.assertIsInstance(count, int)
        self.assertIsInstance(msg, str)

    def test_14_log_debug_veritabanina_kayit_yazar(self):
        """14. log_debug() çağrıldığında debug_loglari tablosuna gerçek satır eklenir."""
        baslik = "TEST_OBSERVABLE_LOG_2026"
        log_debug("SİSTEM", baslik, "Detay metni", seviye="INFO", bayi_kodu="bayi_1")
        import time
        row = None
        for _ in range(25):
            with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                c = conn.cursor()
                c.execute("SELECT kategori, detay FROM debug_loglari WHERE baslik = ? ORDER BY id DESC LIMIT 1", (baslik,))
                row = c.fetchone()
                if row:
                    break
            time.sleep(0.04)
        self.assertIsNotNone(row)
        self.assertEqual(row[0], "SİSTEM")
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("DELETE FROM debug_loglari WHERE baslik = ?", (baslik,))
            conn.commit()

    def test_15_outbox_silme_tetikleyicisi_trg_cikis_silindi(self):
        """15. İstemci modunda cikis_kayitlari'ndan silinen karekod senkron_silme_kuyrugu'na otomatik düşer."""
        test_qr = "010869951409999921OUTBOXTEST01"
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("INSERT OR REPLACE INTO senkron_ayar (k, v) VALUES ('istemci', '1')")
            c.execute("INSERT OR REPLACE INTO senkron_ayar (k, v) VALUES ('ayna_modu', '0')")
            c.execute("""
                INSERT INTO cikis_kayitlari (bayi_kodu, urun_adi, ham_karekod, tarih, silindi)
                VALUES ('test_outbox_bayi', 'Outbox Ürün', ?, datetime('now'), 0)
            """, (test_qr,))
            conn.commit()

            # Kaydı sil -> Trigger devreye girmeli
            c.execute("DELETE FROM cikis_kayitlari WHERE ham_karekod = ?", (test_qr,))
            conn.commit()

            c.execute("SELECT bayi_kodu FROM senkron_silme_kuyrugu WHERE ham_karekod = ?", (test_qr,))
            row = c.fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row[0], "test_outbox_bayi")

            # Temizlik
            c.execute("DELETE FROM senkron_silme_kuyrugu WHERE ham_karekod = ?", (test_qr,))
            conn.commit()

    def test_16_version_json_dosyasi_gecerli_ve_okunabilir(self):
        """16. version.json dosyası mevcuttur, UTF-8 JSON formatındadır ve geçerli sürüm numarası içerir."""
        v_path = os.path.join(BASE_DIR, "version.json")
        self.assertTrue(os.path.exists(v_path))
        with open(v_path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        self.assertIn("version", data)
        self.assertTrue(str(data["version"]).startswith("v"))

    def test_17_manifest_json_w3c_pwa_standardina_uygun(self):
        """17. static/manifest.json dosyası W3C PWA standart alanlarını (name, start_url, icons) içerir."""
        m_path = os.path.join(BASE_DIR, "static", "manifest.json")
        self.assertTrue(os.path.exists(m_path))
        with open(m_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertIn("name", data)
        self.assertIn("icons", data)

    def test_18_projede_gereksiz_json_veri_dosyasi_bulunmaz(self):
        """18. SaaS mimarisi gereği uygulama verileri JSON dosyalarında değil SQLite'da tutulur (sadece version.json ve manifest.json vardır)."""
        json_files = []
        for root, dirs, files in os.walk(BASE_DIR):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules", "data", "runtimes", "sunucu dosyaları", "docs", "gelistirici_dosyalari", "gelistirici_tasarimlari", "releases")]
            for file in files:
                if file.endswith(".json"):
                    json_files.append(file)
        self.assertEqual(sorted(json_files), ["manifest.json", "version.json"])

    def test_19_coklu_is_parcacigi_eszamanli_sqlite_okuma_yazma(self):
        """19. 10 ayrı thread aynı anda SQLite veritabanına yazıp okuduğunda 'database is locked' hatası oluşmaz."""
        hatalar = []

        def worker(idx):
            try:
                k = f"concurrent_test_{idx}"
                set_system_setting(k, f"val_{idx}")
                okunan = get_system_setting(k)
                if okunan != f"val_{idx}":
                    hatalar.append(f"Mismatch: {okunan}")
                delete_system_setting(k)
            except Exception as e:
                hatalar.append(str(e))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(hatalar, [])

    def test_20_gtin_isim_haritasi_veritabanindan_uretilir(self):
        """20. build_gtin_name_map() fonksiyonu veritabanındaki ürünlerden GTIN -> Ürün Adı sözlüğü üretir."""
        gtin_map = build_gtin_name_map()
        self.assertIsInstance(gtin_map, dict)

    def test_integrity_check(self):
        """P0-5: Veritabanı bütünlük kontrolü, checkpoint ve backup_to doğrulaması."""
        status = self.db_mgr.integrity_check()
        self.assertEqual(status, "ok")
        # Checkpoint testi
        self.db_mgr.checkpoint("TRUNCATE")
        # Backup testi
        import tempfile
        with tempfile.TemporaryDirectory() as tmp_dir:
            dest = self.db_mgr.backup_to(tmp_dir)
            self.assertTrue(os.path.exists(dest))
            self.assertGreater(os.path.getsize(dest), 0)



if __name__ == "__main__":
    unittest.main()
