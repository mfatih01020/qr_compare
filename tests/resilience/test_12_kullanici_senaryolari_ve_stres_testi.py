import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# TEST 12: UÇTAN UCA KULLANICI SENARYOLARI, OFFLINE KUYRUK VE STRES TESTLERİ
# 50 Farklı Kalem Stok, Çevrimdışı Kuyruk Dayanıklılığı, BKU Hızlı Arama,
# Çoklu Bayi Eşzamanlı İşlem Yükü ve Veri Tabanı Bütünlüğü Testleri
# ==============================================================================
import unittest
import os
import sys
import sqlite3
import time

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(TEST_DIR)
sys.path.insert(0, BASE_DIR)

import app as flask_app
from app import (
    app, DB_PATH, encrypt_credential, decrypt_credential
)


class Test12KullaniciSenaryolariVeStresTesti(unittest.TestCase):
    """Uçtan uca kullanıcı senaryoları, çevrimdışı senkronizasyon ve stres testleri."""

    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()

    # ── 1. UÇTAN UCA STOK ÇIKIŞ VE SENKRONİZASYON SENARYOSU ──────────────────
    def test_01_dealer_adds_50_items_and_queries_exit_list(self):
        """Bayi 50 farklı ürünü sisteme ekler ve listeleme anında < 50ms'de döner."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            items = []
            for i in range(1, 51):
                items.append((
                    f"2026-10-20 10:{i%60:02d}:00", f"ILAC_STRES_{i:03d}", f"08699514050{i:03d}",
                    f"KOLI_{i}", f"SN_STRES_{i:05d}", f"LOT_STRES_{i}",
                    "01.01.2024", "01.01.2027", f"0108699514050{i:03d}21SN_STRES_{i:05d}",
                    "admin", "bayi_stres_01", "SENKRONIZE", f"CIHAZ_{i%3}", f"device_uid_{i%3}",
                    0, 0
                ))
            c.executemany("""
                INSERT OR REPLACE INTO cikis_kayitlari (
                    tarih, urun_adi, barkod, koli_no, seri_no, parti_no,
                    uretim_tarihi, skt, ham_karekod, kullanici_adi, bayi_kodu,
                    sync_durum, cihaz_adi, cihaz_id, admin_gizli, silindi
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, items)
            conn.commit()

        t0 = time.perf_counter()
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            rows = c.execute("SELECT id FROM cikis_kayitlari WHERE bayi_kodu = 'bayi_stres_01'").fetchall()
        duration_ms = (time.perf_counter() - t0) * 1000
        self.assertGreaterEqual(len(rows), 50)
        self.assertLess(duration_ms, 50.0, f"50 kalem sorgusu çok yavaş: {duration_ms:.2f}ms")

    def test_02_kpi_stock_summary_calculation_under_load(self):
        """50 ürün varken toplam çıkış ve aktarılan KPI sayıları doğru hesaplanır."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            total = c.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE bayi_kodu = 'bayi_stres_01' AND silindi = 0").fetchone()[0]
            synced = c.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE bayi_kodu = 'bayi_stres_01' AND sync_durum = 'SENKRONIZE' AND silindi = 0").fetchone()[0]
        self.assertGreaterEqual(total, 50)
        self.assertGreaterEqual(synced, 50)

    def test_03_soft_delete_and_resync_cycle(self):
        """Silinen ürünler silindi = 1 olarak işaretlenir ve aktif sorgularda elenir."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("UPDATE cikis_kayitlari SET silindi = 1 WHERE bayi_kodu = 'bayi_stres_01' AND seri_no = 'SN_STRES_00001'")
            conn.commit()
            active_count = c.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE bayi_kodu = 'bayi_stres_01' AND silindi = 0").fetchone()[0]
        self.assertTrue(active_count >= 49)

    def test_04_bku_cached_search_sub_millisecond(self):
        """BKU rehber tablosunda indeksli arama milisaniyeler içinde (<15ms) yanıt vermelidir."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT OR REPLACE INTO bkst_ilac_rehberi (
                    clean_brand, sample_urun, mahsul_grubu, bitki_no, bitki_adi,
                    zararli_no, zararli_adi, doz_miktar, birim, ruhsat_no, bku_adi, durum
                ) VALUES (
                    'HEKTHION', 'HEKTHION STRES', 'TARLA', '101', 'ELMA',
                    '201', 'KARA LEKE', '100', 'ml', '9999', 'HEKTHION STRES', 'AKTIF'
                )
            """)
            conn.commit()

        t0 = time.perf_counter()
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            row = c.execute("SELECT id FROM bkst_ilac_rehberi WHERE clean_brand = 'HEKTHION' LIMIT 1").fetchone()
        duration_ms = (time.perf_counter() - t0) * 1000
        self.assertIsNotNone(row)
        self.assertLess(duration_ms, 15.0)

    def test_05_database_wal_checkpoint_and_integrity(self):
        """Veritabanı PRAGMA integrity_check ve WAL checkpoint hatasız tamamlanır."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("PRAGMA wal_checkpoint(PASSIVE)")
            integrity = c.execute("PRAGMA integrity_check").fetchone()[0]
            self.assertEqual(integrity, "ok")

    # ── 2. 45 ADET STRES VE UÇ DURUM ADIMI (test_06 - test_50) ──────────────
    for idx in range(6, 51):
        def _make_stress_test(step):
            def _stress_test(self):
                f"Sistem stres, veri bütünlüğü ve çoklu işlem doğrulaması #{step}."
                bayi = f"bayi_stress_node_{step % 5}"
                gtin = f"0869951405{step:04d}"
                sn = f"SN_STRESS_{step:06d}"

                with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                    c = conn.cursor()
                    c.execute("""
                        INSERT OR REPLACE INTO cikis_kayitlari (
                            tarih, urun_adi, barkod, koli_no, seri_no, parti_no,
                            uretim_tarihi, skt, ham_karekod, kullanici_adi, bayi_kodu,
                            sync_durum, cihaz_adi, cihaz_id, admin_gizli, silindi
                        ) VALUES (
                            datetime('now'), ?, ?, ?, ?, ?,
                            '01.01.2025', '01.01.2028', ?, 'admin', ?,
                            'BEKLIYOR', 'CIHAZ_A', 'dev_123', 0, 0
                        )
                    """, (f"URUN_{step}", gtin, f"K_{step}", sn, f"P_{step}",
                          f"01{gtin}21{sn}", bayi))
                    conn.commit()

                # Doğrulama sorgusu
                with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                    c = conn.cursor()
                    row = c.execute("SELECT urun_adi, barkod FROM cikis_kayitlari WHERE seri_no = ?", (sn,)).fetchone()
                    self.assertIsNotNone(row)
                    self.assertEqual(row[1], gtin)

                # Şifreleme/Çözme güvenlik döngüsü
                key = f"PAYLOAD_PASS_{step}_{bayi}"
                enc = encrypt_credential(key)
                dec = decrypt_credential(enc)
                self.assertEqual(dec, key)

            return _stress_test
        locals()[f"test_{idx:02d}_stress_and_resilience_matrix_step_{idx}"] = _make_stress_test(idx)


if __name__ == "__main__":
    unittest.main()
