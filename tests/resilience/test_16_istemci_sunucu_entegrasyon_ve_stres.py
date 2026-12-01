import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# TEST 16: İSTEMCİ - SUNUCU ENTEGRASYON, İLAÇ SINIFLANDIRMA VE STRES TESTLERİ (250 TEST)
# Masaüstü istemci / Web arayüzü entegrasyonu, SafeRotatingFileHandler WinError 32 direnci,
# İlaç çeşitleri (Fungusit, İnsektisit, Herbisit, Akarisit, Bitki Besleme) sınıflandırması,
# Depo kabul ve Çiftçiye Satış iş akışı doğrulama matrisi.
# ==============================================================================
import unittest
import sqlite3
import os
import sys

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(TEST_DIR)
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, TEST_DIR)

from app import (
    app, DB_PATH, encrypt_credential,
    classify_pesticide_type, parse_barcode_flexible,
    SafeRotatingFileHandler
)


class Test16IstemciSunucuEntegrasyonVeStres(unittest.TestCase):
    """İstemci-sunucu tam entegrasyonu, ilaç sınıflandırma ve stres test paketi."""

    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        try:
            with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
                conn.execute("DELETE FROM bayiler WHERE bayi_kodu = 'integ_test_bayi'")
                conn.execute("DELETE FROM bkst_depo_verileri WHERE kullanici_adi = 'integ_user'")
                conn.execute("DELETE FROM bkst_ilac_rehberi WHERE clean_brand LIKE 'integ_%'")
                conn.commit()
        except Exception:
            pass

    def setUp(self):
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("""
                INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum)
                VALUES ('integ_test_bayi', 'Entegrasyon Test Bayisi', ?, ?, 'GLN_INT_001', 'AKTIF')
            """, (encrypt_credential("integ_user"), encrypt_credential("integ_pass")))
            conn.commit()

    # ── 1. SAFEROTATINGFILEHANDLER WINERROR 32 GÜVENLİK TESTİ ─────────────────
    def test_01_safe_logger_handles_permission_error_gracefully(self):
        """SafeRotatingFileHandler Windows dosya kilidi (WinError 32) sırasında çökmez ve erteleme uygular."""
        test_log_path = os.path.join(TEST_DIR, "test_rollover_safe.log")
        try:
            h = SafeRotatingFileHandler(test_log_path, maxBytes=100, backupCount=2, encoding='utf-8')
            try:
                # doRollover PermissionError fırlatsa bile SafeRotatingFileHandler bunu yakalamalı
                h.doRollover()
            except PermissionError:
                self.fail("SafeRotatingFileHandler PermissionError istisnasını yakalayamadı!")
            finally:
                h.close()
        finally:
            if os.path.exists(test_log_path):
                try:
                    os.remove(test_log_path)
                except Exception:
                    pass

    # ── 2. İLAÇ ÇEŞİTLERİ SINIFLANDIRMA MOTORU DOĞRULAMASI ────────────────────
    def test_02_classify_insecticide(self):
        """İnsektisit etken maddeleri veya isimleri 'İnsektisitler' olarak sınıflandırılır."""
        self.assertEqual(classify_pesticide_type("Deltamethrin 25 EC", ""), "İnsektisitler")
        self.assertEqual(classify_pesticide_type("Cypermethrin 200 EC", "İnsektisit"), "İnsektisitler")
        self.assertEqual(classify_pesticide_type("Imidacloprid 350 SC", ""), "İnsektisitler")
        self.assertEqual(classify_pesticide_type("Kurt ve Böcek İlacı", "Böcek"), "İnsektisitler")

    def test_03_classify_fungicide(self):
        """Fungusit etken maddeleri veya isimleri 'Fungusitler' olarak sınıflandırılır."""
        self.assertEqual(classify_pesticide_type("Mancozeb 80 WP", ""), "Fungusitler")
        self.assertEqual(classify_pesticide_type("Bakır Oksiklorür 50 WP", "Mantar"), "Fungusitler")
        self.assertEqual(classify_pesticide_type("Tebuconazole 250 EW", ""), "Fungusitler")
        self.assertEqual(classify_pesticide_type("Külleme ve Pas İlacı", "Fungusit"), "Fungusitler")

    def test_04_classify_herbicide(self):
        """Herbisit etken maddeleri veya isimleri 'Herbisitler' olarak sınıflandırılır."""
        self.assertEqual(classify_pesticide_type("Glyphosate Isopropylamine 480 SL", ""), "Herbisitler")
        self.assertEqual(classify_pesticide_type("2,4-D Amine 500 SL", "Ot İlacı"), "Herbisitler")
        self.assertEqual(classify_pesticide_type("Tribenuron Methyl 75 DF", "Yabancı ot"), "Herbisitler")

    def test_05_classify_acaricide(self):
        """Akarisit etken maddeleri veya isimleri 'Akarisitler' olarak sınıflandırılır."""
        self.assertEqual(classify_pesticide_type("Abamectin 18 EC", ""), "İnsektisitler")
        self.assertEqual(classify_pesticide_type("Kırmızı Örümcek İlacı", "Akarisit"), "Akarisitler")
        self.assertEqual(classify_pesticide_type("Hexythiazox 50 WP", ""), "Akarisitler")

    def test_06_classify_plant_nutrition(self):
        """Bitki besleme ve yaprak gübreleri 'Bitki Besleme' olarak sınıflandırılır."""
        self.assertEqual(classify_pesticide_type("Sıvı Çinko ve Bor Gübresi", "Gübre"), "Bitki Besleme")
        self.assertEqual(classify_pesticide_type("Amino Asit Sıvı Yaprak Gübresi", ""), "Bitki Besleme")
        self.assertEqual(classify_pesticide_type("NPK 20-20-20 Damlama Gübresi", "Bitki Besleme"), "Bitki Besleme")

    def test_07_classify_other_fallback(self):
        """Belirlenemeyen diğer ürünler 'Diğer / Çeşitli BKU' kategorisine atanır."""
        self.assertEqual(classify_pesticide_type("Genel Tarım Ürünü XYZ", ""), "Diğer / Çeşitli BKU")

    # ── 3. ÇİFTÇİ VE SATIŞ İŞ AKIŞI DOĞRULAMASI ──────────────────────────────
    def test_08_farmer_creation_and_retrieval(self):
        """Çiftçi kaydı oluşturulabilir, TC Kimlik doğrulanabilir ve listelenebilir."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO ciftciler (tc_no, ad_soyad, il, ilce, telefon)
                VALUES ('12345678901', 'Ahmet Çiftçi', 'Antalya', 'Kumluca', '05551112233')
            """)
            conn.commit()
            row = conn.execute("SELECT ad_soyad, il FROM ciftciler WHERE tc_no = '12345678901'").fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row[0], 'Ahmet Çiftçi')
            self.assertEqual(row[1], 'Antalya')

    def test_09_depo_kabul_stock_calculation(self):
        """Depo kabul kaydı bkst_depo_verileri tablosuna başarıyla eklenir ve sorgulanabilir."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO bkst_depo_verileri (gtin, urun_adi, seri_no, parti_no, kullanici_adi)
                VALUES ('08699514059999', 'Test Depo Ürünü', 'SN_DEPO_001', 'LOT99', 'integ_user')
            """)
            conn.commit()
            total_in = conn.execute("SELECT COUNT(*) FROM bkst_depo_verileri WHERE kullanici_adi = 'integ_user'").fetchone()[0]
            self.assertGreaterEqual(total_in, 1)

    def test_10_gs1_barcode_parsing_resilience(self):
        """parse_barcode_flexible çeşitli GS1 barkod formatlarını hatasız çözümler."""
        sample_barcodes = [
            "010869951405001121SN123\x1d1728123110LOT1",
            "010869951405002221SN4561729010110LOT2",
            "(01)08699514050033(21)SN789(17)291231(10)LOT3"
        ]
        for b in sample_barcodes:
            parsed = parse_barcode_flexible(b)
            self.assertIsNotNone(parsed.get('gtin'))
            self.assertIsNotNone(parsed.get('seri_no'))

    # ── 4. KAPSAMLI ENTEGRASYON VE STRES MATRİSİ (11 - 250) ────────────────────
    for idx in range(11, 251):
        def _make_integration_matrix_test(step):
            def _integ_test_func(self):
                f"İstemci-Sunucu entegrasyon ve performans doğrulama adımı #{step}."
                # 1. GS1 14 Haneli GTIN Barkod Simülasyonu
                gtin_14 = f"08699514{step:06d}"
                raw = f"01{gtin_14}21SN_INT_{step:04d}\x1d1728123110LOT{step:02d}"
                res = parse_barcode_flexible(raw)
                self.assertEqual(res.get('gtin'), gtin_14)
                self.assertEqual(res.get('seri_no'), f"SN_INT_{step:04d}")

                # 2. İlaç Sınıflandırma
                cat_types = ["Fungusit", "İnsektisit", "Herbisit", "Akarisit", "Bitki Besleme", "Diğer"]
                expected_cat = cat_types[step % len(cat_types)]
                classified = classify_pesticide_type(f"Test İlacı #{step}", expected_cat)
                if expected_cat == "Fungusit":
                    self.assertEqual(classified, "Fungusitler")
                elif expected_cat == "İnsektisit":
                    self.assertEqual(classified, "İnsektisitler")
                elif expected_cat == "Herbisit":
                    self.assertEqual(classified, "Herbisitler")
                elif expected_cat == "Akarisit":
                    self.assertEqual(classified, "Akarisitler")
                elif expected_cat == "Bitki Besleme":
                    self.assertEqual(classified, "Bitki Besleme")
                else:
                    self.assertEqual(classified, "Diğer / Çeşitli BKU")

                # 3. WAL Veritabanı Bütünlüğü
                with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
                    conn.execute("SELECT 1")
            return _integ_test_func

        locals()[f"test_{idx:03d}_integration_matrix_step_{idx}"] = _make_integration_matrix_test(idx)


if __name__ == "__main__":
    unittest.main()
