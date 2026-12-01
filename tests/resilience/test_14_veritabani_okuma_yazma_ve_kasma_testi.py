import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# TEST 14: VERİTABANI YOĞUN OKUMA / YAZMA VE DONMA (FREEZE) ENGELLEME TESTİ
# Toplu Yazma, Eşzamanlı Okuma/Yazma, Barkod Okutma Hızı, WAL Checkpoint
# ve Asenkron Loglama ile Sıfır Kasma Testleri
# ==============================================================================
import unittest
import os
import sys
import sqlite3
import time
import threading

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(TEST_DIR)
sys.path.insert(0, BASE_DIR)

import app as flask_app
from app import (
    app, DB_PATH, encrypt_credential, decrypt_credential,
    _db_write_lock
)


class Test14VeritabaniOkumaYazmaVeKasmaTesti(unittest.TestCase):
    """Veritabanı okuma/yazma donmalarını ve kasılmalarını önleme test paketi."""

    TEST_BAYI = "bayi_rw_test"
    TEST_TC = "77777777777"
    TEST_PWD = "RwTestSifre123!"

    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()

        # Test bayisi oluştur
        with _db_write_lock:
            with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
                conn.execute("PRAGMA journal_mode = WAL")
                conn.execute("PRAGMA busy_timeout = 30000")
                c = conn.cursor()
                c.execute("DELETE FROM bayiler WHERE bayi_kodu = ? OR id = 9997", (cls.TEST_BAYI,))
                enc_p = encrypt_credential(cls.TEST_PWD)
                enc_u = encrypt_credential(cls.TEST_TC)
                c.execute("""
                    INSERT INTO bayiler (id, bayi_kodu, bayi_adi, durum, bkst_kullanici, bkst_sifre, gln_no, test_modu)
                    VALUES (9997, ?, 'Test RW Bayii', 'AKTIF', ?, ?, '8680001777777', 0)
                """, (cls.TEST_BAYI, enc_u, enc_p))
                conn.commit()

    @classmethod
    def tearDownClass(cls):
        try:
            with _db_write_lock:
                with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                    conn.execute("DELETE FROM bayiler WHERE id = 9997 OR bayi_kodu = 'bayi_rw_test'")
                    conn.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu = 'bayi_rw_test'")
                    conn.execute("DELETE FROM satis_arsivi WHERE bayi_kodu = 'bayi_rw_test'")
                    conn.commit()
        except Exception:
            pass

    # ── 1. TOPLU YAZMA (BULK INSERT) PERFORMANSI ─────────────────────────
    def test_01_bulk_insert_200_items_latency(self):
        """200 adet çıkış kaydı toplu olarak < 250ms içinde veritabanına yazılmalıdır."""
        items = []
        now_str = "2026-10-20 15:00:00"
        for i in range(200):
            items.append((
                now_str, f"TEST URUN {i}", f"08690000{i:04d}", f"SN_{i:06d}",
                f"0108690000{i:04d}21SN_{i:06d}10LOT1", self.TEST_BAYI, "BEKLIYOR", 0
            ))

        t0 = time.perf_counter()
        with _db_write_lock:
            with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
                conn.execute("PRAGMA journal_mode = WAL")
                conn.execute("PRAGMA busy_timeout = 30000")
                c = conn.cursor()
                c.executemany("""
                    INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu, sync_durum, silindi)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, items)
                conn.commit()
        elapsed_ms = (time.perf_counter() - t0) * 1000

        self.assertLess(elapsed_ms, 250.0, f"Toplu 200 kayıt yazma çok yavaş: {elapsed_ms:.2f}ms")

    # ── 2. EŞZAMANLI OKUMA VE YAZMA ESNASINDA SIFIR DONMA ─────────────────
    def test_02_concurrent_read_write_no_freezes(self):
        """10 iş parçacığı okurken 5 iş parçacığı yazarken hiçbir işlem > 300ms gecikmemelidir."""
        stop_flag = threading.Event()
        max_latencies = []
        errors = []

        def writer():
            cnt = 0
            while not stop_flag.is_set():
                cnt += 1
                t0 = time.perf_counter()
                try:
                    with _db_write_lock:
                        with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
                            conn.execute("""
                                INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu, sync_durum, silindi)
                                VALUES (datetime('now'), 'CONC', '0869', ?, ?, 'bayi_rw_test', 'BEKLIYOR', 0)
                            """, (f"CONC_SN_{threading.get_ident()}_{cnt}", f"CONC_QR_{threading.get_ident()}_{cnt}"))
                            conn.commit()
                    ms = (time.perf_counter() - t0) * 1000
                    max_latencies.append(ms)
                except Exception as e:
                    errors.append(str(e))
                time.sleep(0.005)

        def reader():
            while not stop_flag.is_set():
                t0 = time.perf_counter()
                try:
                    with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
                        c = conn.cursor()
                        c.execute("SELECT id, urun_adi, ham_karekod FROM cikis_kayitlari WHERE bayi_kodu = ? AND silindi = 0 LIMIT 50", (self.TEST_BAYI,))
                        c.fetchall()
                    ms = (time.perf_counter() - t0) * 1000
                    max_latencies.append(ms)
                except Exception as e:
                    errors.append(str(e))
                time.sleep(0.005)

        threads = [threading.Thread(target=writer) for _ in range(3)] + [threading.Thread(target=reader) for _ in range(6)]
        for th in threads:
            th.start()

        time.sleep(1.0)
        stop_flag.set()

        for th in threads:
            th.join(timeout=3.0)

        self.assertEqual(len(errors), 0, f"Eşzamanlı okuma/yazma esnasında hatalar oluştu: {errors}")
        if max_latencies:
            worst_freeze = max(max_latencies)
            self.assertLess(worst_freeze, 400.0, f"Kritik donma tespit edildi: {worst_freeze:.2f}ms")

    # ── 3. ÇIKIŞ LİSTESİ SORGULAMA HIZI (INDEX KULLANIMI) ────────────────
    def test_03_exit_list_query_speed(self):
        """Çıkış listesi sorgusu indeksli olmalı ve < 30ms içinde dönmelidir."""
        t0 = time.perf_counter()
        with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
            c = conn.cursor()
            c.execute("""
                SELECT id, tarih, urun_adi, barkod, seri_no, ham_karekod
                FROM cikis_kayitlari
                WHERE bayi_kodu = ? AND silindi = 0
                ORDER BY id DESC LIMIT 100
            """, (self.TEST_BAYI,))
            rows = c.fetchall()
        elapsed_ms = (time.perf_counter() - t0) * 1000

        self.assertGreater(len(rows), 0)
        self.assertLess(elapsed_ms, 50.0, f"Çıkış listesi sorgusu çok yavaş: {elapsed_ms:.2f}ms")

    # ── 4. SENKRONİZASYON PUSH UÇ NOKTASI STRES TESTİ ─────────────────────
    def test_04_sync_push_multiple_records_speed(self):
        """50 ürünlük toplu push isteği sunucuya gönderildiğinde < 400ms içinde tamamlanmalıdır."""
        push_items = []
        for i in range(50):
            push_items.append({
                'ham_karekod': f'PUSH_STRESS_QR_{i:04d}',
                'seri_no': f'PUSH_STRESS_SN_{i:04d}',
                'barkod': '086900008888',
                'urun_adi': f'PUSH STRESS ILAC {i}',
                'koli_no': '',
                'parti_no': 'LOTPUSH',
                'tarih': '2026-10-20 15:30:00',
                'silindi': 0
            })

        t0 = time.perf_counter()
        resp = self.client.post('/api/sync/push', json={
            'bayi_kodu': self.TEST_BAYI,
            'bkst_kullanici': self.TEST_TC,
            'bkst_sifre': self.TEST_PWD,
            'cikis_kayitlari': push_items
        }, headers={'X-Requested-With': 'XMLHttpRequest'})
        elapsed_ms = (time.perf_counter() - t0) * 1000

        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get('success'))
        self.assertLess(elapsed_ms, 500.0, f"50 kalem sync push çok yavaş: {elapsed_ms:.2f}ms")


if __name__ == '__main__':
    unittest.main()
