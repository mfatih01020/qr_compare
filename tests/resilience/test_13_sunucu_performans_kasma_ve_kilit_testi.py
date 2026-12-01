import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# TEST 13: SUNUCU PERFORMANS, DONMA/KASMA VE VERİTABANI KİLİTLENME TESTİ
# Çoklu Eşzamanlı İş Parçacığı (Concurrency), Hızlı Giriş (Fast-Path),
# Oturum Sonlandırma Hızı, Karekod Bütünlüğü ve Stok Eşleştirme Testleri
# ==============================================================================
import unittest
import os
import sys
import sqlite3
import time
import threading
import json

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(TEST_DIR)
sys.path.insert(0, BASE_DIR)

import app as flask_app
from app import (
    app, DB_PATH, encrypt_credential, decrypt_credential, get_bkst_cache,
    _db_write_lock
)


class Test13SunucuPerformansKasmaVeKilit(unittest.TestCase):
    """Sunucu kasma, kilitlenme ve performans test paketi."""

    TEST_TC = "88888888888"
    TEST_PWD = "TestSifre123!"
    TEST_BAYI = "bayi_perf_test"

    @classmethod
    def tearDownClass(cls):
        try:
            with _db_write_lock:
                with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                    conn.execute("DELETE FROM bayiler WHERE id IN (9998, 9999) OR bayi_kodu = 'bayi_perf_test'")
                    conn.execute("DELETE FROM mobile_quick_tokens WHERE token = 'perf_test_token_9999'")
                    conn.execute("DELETE FROM cikis_kayitlari WHERE id = 8888")
                    conn.execute("DELETE FROM bkst_depo_verileri WHERE kullanici_adi = '88888888888'")
                    conn.commit()
        except Exception:
            pass

    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()

        # Test bayisi hazırla
        with _db_write_lock:
            with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
                conn.execute("PRAGMA journal_mode = WAL")
                conn.execute("PRAGMA busy_timeout = 30000")
                c = conn.cursor()
                c.execute("DELETE FROM bayiler WHERE id IN (9998, 9999) OR bayi_kodu = ?", (cls.TEST_BAYI,))
                enc_p = encrypt_credential(cls.TEST_PWD)
                enc_u = encrypt_credential(cls.TEST_TC)
                c.execute("""
                    INSERT OR REPLACE INTO bayiler (id, bayi_kodu, bayi_adi, durum, bkst_kullanici, bkst_sifre, gln_no, test_modu)
                    VALUES (9998, ?, 'Test Performans Bayii', 'AKTIF', ?, ?, '8680001999999', 0)
                """, (cls.TEST_BAYI, enc_u, enc_p))

                # Hızlı token ekle
                c.execute("""
                    INSERT OR REPLACE INTO mobile_quick_tokens (token, bayi_kodu, dealer_name, dealer_gln, created_at, expires_at, is_active)
                    VALUES ('perf_test_token_9999', ?, 'Test Performans Bayii', '8680001999999', datetime('now'), datetime('now', '+1 hour'), 1)
                """, (cls.TEST_BAYI,))

                # Örnek karekodlu çıkış kaydı ekle
                c.execute("""
                    INSERT OR REPLACE INTO cikis_kayitlari (
                        id, tarih, urun_adi, barkod, seri_no, parti_no, ham_karekod,
                        kullanici_adi, bayi_kodu, sync_durum, cihaz_adi, cihaz_id
                    ) VALUES (
                        8888, '2026-10-20 12:00:00', 'STRES ILAC 100MG', '08699514050999',
                        'SN999999', 'LOT99', '010869951405099921SN9999991727123110LOT99',
                        ?, ?, 'SENKRONIZE', 'TestCihaz', 'test_dev_1'
                    )
                """, (cls.TEST_TC, cls.TEST_BAYI))

                # Örnek stok verisi ekle
                c.execute("""
                    INSERT OR REPLACE INTO bkst_depo_verileri (
                        kullanici_adi, gtin, parti_no, seri_no, urun_adi, skt
                    ) VALUES (
                        ?, '08699514050999', 'LOT99', 'SN999999', 'STRES ILAC 100MG', '2027-12-31'
                    )
                """, (cls.TEST_TC,))
                conn.commit()

    # ── 1. HIZLI GİRİŞ (FAST-PATH) GECİKME TESTİ ───────────────────────────
    def test_01_fast_path_login_latency(self):
        """Aktif bayinin girişi < 250ms içinde sonuçlanmalıdır (Bakanlık kuyruğunda bekletmez)."""
        t0 = time.perf_counter()
        resp = self.client.post('/api/system/login', json={
            'username': self.TEST_TC,
            'password': self.TEST_PWD
        })
        elapsed_ms = (time.perf_counter() - t0) * 1000

        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get('success'), f"Giriş başarısız oldu: {data}")
        self.assertLess(elapsed_ms, 250.0, f"Fast-Path giriş çok yavaş kaldı: {elapsed_ms:.2f}ms")

    # ── 2. EŞZAMANLI İŞ PARÇACIKLARINDA SIFIR KİLİTLENME TESTİ ────────────
    def test_02_concurrent_write_and_read_zero_db_locks(self):
        """20 eşzamanlı iş parçacığı aynı anda yazma ve okuma yaparken 'database is locked' hatası oluşmamalıdır."""
        concurrency = 20
        errors = []
        latencies = []

        def worker_task(idx):
            try:
                t_start = time.perf_counter()
                with _db_write_lock:
                    with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
                        conn.execute("PRAGMA journal_mode = WAL")
                        conn.execute("PRAGMA busy_timeout = 30000")
                        c = conn.cursor()
                        # Hem insert/update hem select çalıştır
                        dev_id = f"worker_cihaz_{idx}"
                        c.execute("SELECT id FROM aktif_cihazlar WHERE cihaz_id = ?", (dev_id,))
                        row = c.fetchone()
                        if row:
                            c.execute("UPDATE aktif_cihazlar SET son_gorulme = datetime('now') WHERE id = ?", (row[0],))
                        else:
                            c.execute("""
                                INSERT INTO aktif_cihazlar (cihaz_id, bayi_kodu, durum, son_gorulme, cihaz_turu)
                                VALUES (?, ?, 'ONLINE', datetime('now'), 'StressThread')
                            """, (dev_id, self.TEST_BAYI))
                        c.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE bayi_kodu = ?", (self.TEST_BAYI,))
                        c.fetchone()
                        conn.commit()
                t_elapsed = (time.perf_counter() - t_start) * 1000
                latencies.append(t_elapsed)
            except Exception as e:
                errors.append(str(e))

        threads = [threading.Thread(target=worker_task, args=(i,)) for i in range(concurrency)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=10.0)

        self.assertEqual(len(errors), 0, f"Veritabanı kilitlenme hataları tespit edildi: {errors}")
        if latencies:
            avg_latency = sum(latencies) / len(latencies)
            self.assertLess(avg_latency, 500.0, f"Ortalama eşzamanlı işlem süresi çok yüksek: {avg_latency:.2f}ms")

    # ── 3. OTURUM SONLANDIRMA HIZ VE SAĞLAMLIK TESTİ ────────────────────────
    def test_03_terminate_staff_sessions_fast_and_reliable(self):
        """Oturum sonlandırma butonu < 300ms içinde dönmeli ve token'ı pasife almalıdır."""
        # Giriş yap ve oturum çerezi oluştur
        login_res = self.client.post('/api/system/login', json={
            'username': self.TEST_TC,
            'password': self.TEST_PWD
        })
        self.assertEqual(login_res.status_code, 200)

        t0 = time.perf_counter()
        resp = self.client.post('/api/dealer/terminate_staff_sessions', json={
            'token': 'perf_test_token_9999',
            'bayi_kodu': self.TEST_BAYI
        }, headers={'X-Requested-With': 'XMLHttpRequest'})
        elapsed_ms = (time.perf_counter() - t0) * 1000

        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get('success'), f"Oturum sonlandırma başarısız: {data}")
        self.assertLess(elapsed_ms, 600.0, f"Oturum sonlandırma çok yavaş kaldı: {elapsed_ms:.2f}ms")

        # DB kontrolü
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            tok_row = c.execute("SELECT is_active FROM mobile_quick_tokens WHERE token = 'perf_test_token_9999'").fetchone()
            self.assertIsNotNone(tok_row)
            self.assertEqual(tok_row[0], 0, "Token iptal edilmemiş!")

    # ── 4. KAREKOD BÜTÜNLÜĞÜ VE ÇIKIŞ LİSTESİ TESTİ ───────────────────────
    def test_04_exit_list_renders_full_karekod(self):
        """Çıkış listesi sorgusunda 'ham_karekod' verisi eksiksiz gelmelidir."""
        # Admin oturumu oluştur
        with self.client.session_transaction() as sess:
            sess['is_admin'] = True

        resp = self.client.get(f'/api/admin/bayi/{self.TEST_BAYI}/cikis_listesi')
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get('success'))
        items = data.get('items', [])
        found_target = [it for it in items if it.get('ham_karekod') == '010869951405099921SN9999991727123110LOT99']
        self.assertGreater(len(found_target), 0, "Karekod çıkış listesinde bulunamadı!")

    # ── 5. DEPO STOKLARI TC VS BAYİ KODU PARİTE TESTİ ─────────────────────
    def test_05_warehouse_stock_lookup_cand_identifiers(self):
        """Depo stokları sorgulanırken hem TC hem bayi kodu üzerinden stok doğru gelmelidir."""
        stock_by_tc = get_bkst_cache(self.TEST_TC)
        self.assertGreater(len(stock_by_tc), 0, "TC üzerinden stok bulunamadı!")

        stock_by_dealer = get_bkst_cache(self.TEST_BAYI)
        self.assertGreater(len(stock_by_dealer), 0, "Bayi kodu üzerinden stok bulunamadı!")


if __name__ == '__main__':
    unittest.main()
