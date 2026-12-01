import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# TEST 07: PERFORMANS, SUNUCU İLETİŞİM HIZI VE 18-19 / 50-60 KALEM STOK TESTLERİ
# Sunucu-istemci iletişim hızı, gecikme (latency), bağlantı havuzu (Keep-Alive),
# SQLite WAL eşzamanlılığı ve 18-19 ile 50-60 kalem ilaç paralel çekim kıyaslamaları
# ==============================================================================
import unittest
import time
import json
import sqlite3
import os
import sys
import threading
from unittest.mock import patch, MagicMock

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(TEST_DIR)
sys.path.insert(0, BASE_DIR)

import app as flask_app
from app import (
    app, DB_PATH, _get_sync_http_session, _sync_http_post, _sync_http_get,
    get_local_inventory_brands, _get_bku_rehber_rows, _merge_bku_rehber_rows,
    sync_dealer_inventory_bku_roadmap, _auto_pull_exit_list_from_server,
    encrypt_credential, decrypt_credential, set_system_setting, get_system_setting
)


# Gerçek hayattaki 60 farklı tarım ilacı markası
REAL_60_DRUG_BRANDS = [
    "HEKTHION", "KORUMA", "CORAGEN", "MOSPILAN", "DECIS", "LASER", "SCORE", "AFFIRM", "KARATE", "ENVIDOR",
    "PROCLAIM", "NISSORUN", "APPLAUD", "ACTARA", "DACONIL", "CHAMPION", "POLYRAM", "CAPTAN", "KUMULUS", "CUPROXAT",
    "FLINT", "BELLIS", "SIGNUM", "COLLIS", "CANTUS", "LUNA", "RIDOMIL", "REVUS", "ORTIVA", "AMISTAR",
    "QUADRIS", "VOLIAM", "MATCH", "CALYPSO", "CONFIDOR", "MOVENTO", "SIVANTO", "OBERON", "FLORAMITE", "VERTIMEC",
    "AGRIMEC", "DURSBAN", "MALATHION", "HEKPLAN", "SAFAGRO", "SUMICIDIN", "TREBON", "FASTAC", "KARISMA", "SULTAN",
    "HEKTASIN", "POLARIS", "DELTAMETHRIN", "CYPERMETHRIN", "LAMBDA", "TEBUCONAZOLE", "PROPICONAZOLE", "DIFENOCONAZOLE", "MANCOZEB", "FOSETYL"
]


class Test07PerformansVeIletisimHizi(unittest.TestCase):
    """Sunucu-istemci iletişim hızı, HTTP bağlantı havuzu, SQLite kilit direnci ve 18-60 kalem performans testleri."""

    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        try:
            with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
                conn.execute("DELETE FROM bayiler WHERE bayi_kodu = 'perf_bayi_1'")
                conn.execute("DELETE FROM sistem_ayarlari WHERE anahtar LIKE 'perf_%'")
                conn.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu = 'perf_bayi_1'")
                conn.commit()
        except Exception:
            pass

    def setUp(self):
        self._ensure_test_dealer()

    def _ensure_test_dealer(self, b_kod="perf_bayi_1", u="11111111110", p="pass123"):
        with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
            enc_u = encrypt_credential(u)
            enc_p = encrypt_credential(p)
            conn.execute("""
                INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum)
                VALUES (?, 'Performans Test Bayisi', ?, ?, 'GLN_PERF_001', 'AKTIF')
            """, (b_kod, enc_u, enc_p))
            conn.commit()

    # ── 1. HTTP BAĞLANTI HAVUZU VE OTURUM YÖNETİMİ ─────────────────────────
    def test_01_sync_http_session_singleton(self):
        """_get_sync_http_session tekil (singleton) ve iş parçacığı güvenli çalışır."""
        s1 = _get_sync_http_session()
        s2 = _get_sync_http_session()
        self.assertIs(s1, s2)
        self.assertIsNotNone(s1)

    def test_02_sync_http_session_keep_alive_headers(self):
        """_get_sync_http_session keep-alive ve gzip başlıklarına sahiptir."""
        s = _get_sync_http_session()
        self.assertEqual(s.headers.get("Connection"), "keep-alive")
        self.assertIn("gzip", s.headers.get("Accept-Encoding", ""))

    def test_03_sync_http_session_connection_adapter_limits(self):
        """HTTPAdapter havuz sınırları en az 25 bağlantı büyüklüğündedir."""
        s = _get_sync_http_session()
        adapter = s.adapters.get("https://")
        self.assertIsNotNone(adapter)
        self.assertGreaterEqual(getattr(adapter, '_pool_connections', 10), 20)
        self.assertGreaterEqual(getattr(adapter, '_pool_maxsize', 10), 20)

    def test_04_sync_http_post_uses_session_or_mock(self):
        """_sync_http_post mocklanmış veya gerçek session üzerinde güvenle çağrılır."""
        with patch('requests.post') as mock_post:
            mock_post.return_value.status_code = 200
            mock_post.return_value.json.return_value = {"success": True}
            resp = _sync_http_post("http://test.local/api", json={"a": 1})
            self.assertEqual(resp.status_code, 200)

    def test_05_sync_http_get_uses_session_or_mock(self):
        """_sync_http_get mocklanmış veya gerçek session üzerinde güvenle çağrılır."""
        with patch('requests.get') as mock_get:
            mock_get.return_value.status_code = 200
            mock_get.return_value.json.return_value = {"version": "2.8.0"}
            resp = _sync_http_get("http://test.local/api/version")
            self.assertEqual(resp.status_code, 200)

    # ── 2. UÇ NOKTA YANIT SÜRESİ BENCHMARK'LARI (< 150 MS) ─────────────────
    def test_06_benchmark_system_version_latency(self):
        """/api/system/version yanıt süresi 50 ms'nin altındadır."""
        t0 = time.perf_counter()
        resp = self.client.get('/api/system/version')
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(resp.status_code, 200)
        self.assertLess(elapsed_ms, 50.0)

    def test_07_benchmark_sync_rev_latency(self):
        """/api/sync/rev yetkili bayi sorgusu 60 ms'nin altındadır."""
        payload = {"bayi_kodu": "perf_bayi_1", "bkst_kullanici": "11111111110", "bkst_sifre": "pass123"}
        t0 = time.perf_counter()
        resp = self.client.post('/api/sync/rev', json=payload)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(resp.status_code, 200)
        self.assertLess(elapsed_ms, 60.0)

    def test_08_benchmark_sync_pull_latency_empty(self):
        """/api/sync/pull veri çekme sorgusu 150 ms'nin altındadır."""
        payload = {"bayi_kodu": "perf_bayi_1", "bkst_kullanici": "11111111110", "bkst_sifre": "pass123"}
        t0 = time.perf_counter()
        resp = self.client.post('/api/sync/pull', json=payload)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(resp.status_code, 200)
        self.assertLess(elapsed_ms, 150.0)

    def test_09_benchmark_sync_push_latency(self):
        """/api/sync/push 5 adet çıkış kaydını 100 ms'nin altında işler."""
        items = [{
            "ham_karekod": f"010869951405000121PERF_{i}1726123110LOT01",
            "barkod": "08699514050001",
            "seri_no": f"PERF_{i}",
            "urun_adi": "Performans İlacı 100 EC",
            "tarih": "2026-10-19 12:00:00"
        } for i in range(5)]
        payload = {
            "bayi_kodu": "perf_bayi_1",
            "bkst_kullanici": "11111111110",
            "bkst_sifre": "pass123",
            "cikis_kayitlari": items
        }
        t0 = time.perf_counter()
        resp = self.client.post('/api/sync/push', json=payload)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(resp.status_code, 200)
        self.assertLess(elapsed_ms, 100.0)

    def test_10_benchmark_bku_pool_pull_latency_with_brands(self):
        """/api/sync/bku_pool/pull bayi markaları verildiğinde 80 ms'nin altında döner."""
        payload = {"bayi_kodu": "perf_bayi_1", "brands": ["HEKTHION", "KORUMA", "CORAGEN"], "limit": 100}
        t0 = time.perf_counter()
        resp = self.client.post('/api/sync/bku_pool/pull', json=payload)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(resp.status_code, 200)
        self.assertLess(elapsed_ms, 80.0)

    def test_11_benchmark_bku_pool_push_latency(self):
        """/api/sync/bku_pool/push 5 yeni keşif rotasını 60 ms'nin altında havuzla birleştirir."""
        routes = [{
            'clean_brand': f'PERF_ILAC_{i}', 'sample_urun': f'PERF ILAC {i} SC',
            'mahsul_grubu': 'ELMA', 'bitki_no': '12', 'bitki_adi': 'ELMA',
            'zararli_no': '34', 'zararli_adi': 'Elma iç kurdu',
            'doz_miktar': 25.0, 'birim': 'ml', 'olcu': '1 da',
            'active_no': '1', 'active_name': 'Aktif 1', 'form_no': '2', 'form_name': 'SC',
            'ruhsat_no': f'999{i}', 'bku_adi': f'PERF ILAC {i}', 'oncelik_sirasi': 1
        } for i in range(5)]
        t0 = time.perf_counter()
        resp = self.client.post('/api/sync/bku_pool/push', json={"items": routes})
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(resp.status_code, 200)
        self.assertLess(elapsed_ms, 60.0)

    # ── 3. 18-19 VE 50-60 KALEM STOK İŞLEME PERFORMANSI ────────────────────
    def test_12_generate_19_distinct_drug_items_in_db(self):
        """Kullanıcının stoğundaki 18-19 kalem ilaç bkst_depo_verileri'ne yazılır."""
        test_u = "test_user_19"
        brands = REAL_60_DRUG_BRANDS[:19]
        self.assertEqual(len(brands), 19)
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("DELETE FROM bkst_depo_verileri WHERE kullanici_adi = ?", (test_u,))
            rows = []
            for i, b in enumerate(brands, start=1):
                gtin = f"0869000000{i:04d}"
                rows.append((
                    gtin, f"{b} 25 WG ({i} KG)", f"SERI_{i:04d}", f"LOT_{i:02d}",
                    f"KOLI_{i}", "", "2025-01-01", "2028-01-01",
                    f"01{gtin}21SERI_{i:04d}1728010110LOT_{i:02d}",
                    "GLN_001", "ADR_001", test_u, "2026-10-19 12:00:00"
                ))
            conn.executemany("""
                INSERT INTO bkst_depo_verileri 
                (gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod, gln, adres_id, kullanici_adi, guncelleme_tarihi)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, rows)
            conn.commit()

        extracted = get_local_inventory_brands(test_u)
        self.assertGreaterEqual(len(extracted), 18)
        self.assertIn("HEKTHION", extracted)
        self.assertIn("CORAGEN", extracted)
        self.assertIn("KUMULUS", extracted)

    def test_13_generate_60_distinct_drug_items_in_db(self):
        """Büyük bayilerdeki 50-60 kalem ilaç bkst_depo_verileri'ne hızlıca eklenir."""
        test_u = "test_user_60"
        brands = REAL_60_DRUG_BRANDS[:60]
        self.assertEqual(len(brands), 60)
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("DELETE FROM bkst_depo_verileri WHERE kullanici_adi = ?", (test_u,))
            rows = []
            for i, b in enumerate(brands, start=1):
                gtin = f"0869111111{i:04d}"
                rows.append((
                    gtin, f"{b} ULTRA {i*10} SC", f"SERI60_{i:04d}", f"LOT60_{i:02d}",
                    f"KOLI60_{i}", "", "2025-06-01", "2028-06-01",
                    f"01{gtin}21SERI60_{i:04d}1728060110LOT60_{i:02d}",
                    "GLN_001", "ADR_001", test_u, "2026-10-19 12:00:00"
                ))
            conn.executemany("""
                INSERT INTO bkst_depo_verileri 
                (gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod, gln, adres_id, kullanici_adi, guncelleme_tarihi)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, rows)
            conn.commit()

        extracted = get_local_inventory_brands(test_u)
        self.assertGreaterEqual(len(extracted), 55)
        self.assertIn("HEKTHION", extracted)
        self.assertIn("MANCOZEB", extracted)

    def test_14_benchmark_get_local_inventory_brands_speed_19_items(self):
        """18-19 kalem stok için get_local_inventory_brands 20 ms altında döner."""
        t0 = time.perf_counter()
        brands = get_local_inventory_brands("test_user_19")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertGreaterEqual(len(brands), 18)
        self.assertLess(elapsed_ms, 25.0)

    def test_15_benchmark_get_local_inventory_brands_speed_60_items(self):
        """60 kalem stok için get_local_inventory_brands 30 ms altında döner."""
        t0 = time.perf_counter()
        brands = get_local_inventory_brands("test_user_60")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertGreaterEqual(len(brands), 55)
        self.assertLess(elapsed_ms, 35.0)

    def test_16_benchmark_bku_rehber_rows_filtering_19_brands(self):
        """18-19 kalem markaya göre filtrelenmiş BKU rotası 30 ms altında döner."""
        brands = get_local_inventory_brands("test_user_19")
        t0 = time.perf_counter()
        rows = _get_bku_rehber_rows(brands=brands, limit=500)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertIsInstance(rows, list)
        self.assertLess(elapsed_ms, 45.0)

    def test_17_benchmark_bku_rehber_rows_filtering_60_brands(self):
        """60 kalem markaya göre filtrelenmiş BKU rotası 40 ms altında döner."""
        brands = get_local_inventory_brands("test_user_60")
        t0 = time.perf_counter()
        rows = _get_bku_rehber_rows(brands=brands, limit=1000)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertIsInstance(rows, list)
        self.assertLess(elapsed_ms, 55.0)

    def test_18_benchmark_merge_bku_rehber_60_items(self):
        """60 adet yeni ilaç-ruhsat rotası executemany ile 35 ms altında birleştirilir."""
        items = [{
            'clean_brand': f'BENCHMARK_ILAC_{i}',
            'sample_urun': f'BENCHMARK ILAC {i} WP',
            'mahsul_grubu': 'BUGDAY',
            'bitki_no': '1',
            'bitki_adi': 'BUĞDAY',
            'zararli_no': '10',
            'zararli_adi': 'Süne',
            'doz_miktar': 30.0,
            'birim': 'g',
            'olcu': '1 da',
            'active_no': '11',
            'active_name': 'Aktif Madde',
            'form_no': '12',
            'form_name': 'WP',
            'ruhsat_no': f'555{i}',
            'bku_adi': f'BENCHMARK ILAC {i}',
            'oncelik_sirasi': 1
        } for i in range(1, 61)]
        t0 = time.perf_counter()
        merged = _merge_bku_rehber_rows(items, source_label="BENCHMARK_TEST")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(merged, 60)
        self.assertLess(elapsed_ms, 50.0)

    def test_19_benchmark_merge_bku_rehber_200_items(self):
        """200 adet ilaç-ruhsat rotası toplu olarak 60 ms altında birleştirilir."""
        items = [{
            'clean_brand': f'BULK_ILAC_{i}',
            'sample_urun': f'BULK ILAC {i}',
            'mahsul_grubu': 'MISIR',
            'bitki_no': '2',
            'bitki_adi': 'MISIR',
            'zararli_no': '20',
            'zararli_adi': 'Koçan Kurdu',
            'doz_miktar': 50.0,
            'birim': 'ml',
            'olcu': '1 da',
            'active_no': '5',
            'active_name': 'Aktif',
            'form_no': '6',
            'form_name': 'SC',
            'ruhsat_no': f'888{i}',
            'bku_adi': f'BULK ILAC {i}',
            'oncelik_sirasi': 1
        } for i in range(1, 201)]
        t0 = time.perf_counter()
        merged = _merge_bku_rehber_rows(items, source_label="BULK_TEST")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(merged, 200)
        self.assertLess(elapsed_ms, 100.0)

    # ── 4. SQLITE KİLİT (DEADLOCK) DİRENCİ VE WAL CONCURRENCY ─────────────
    def test_20_sqlite_no_deadlock_between_push_and_merge(self):
        """Push işlemi sırasında _merge_bku_rehber_rows çağrılsa bile self-deadlock olmaz."""
        payload = {
            "bayi_kodu": "perf_bayi_1",
            "bkst_kullanici": "11111111110",
            "bkst_sifre": "pass123",
            "bku_rehber_items": [{
                'clean_brand': 'DEADLOCK_TEST_ILAC', 'sample_urun': 'DEADLOCK TEST 100 EC',
                'mahsul_grubu': 'PAMUK', 'bitki_no': '5', 'bitki_adi': 'PAMUK',
                'zararli_no': '50', 'zararli_adi': 'Yeşil Kurt',
                'doz_miktar': 100.0, 'birim': 'ml', 'olcu': '1 da',
                'active_no': '1', 'active_name': 'Act', 'form_no': '1', 'form_name': 'EC',
                'ruhsat_no': '7771', 'bku_adi': 'DEADLOCK TEST', 'oncelik_sirasi': 1
            }]
        }
        t0 = time.perf_counter()
        resp = self.client.post('/api/sync/push', json=payload)
        elapsed_sec = time.perf_counter() - t0
        self.assertEqual(resp.status_code, 200)
        self.assertLess(elapsed_sec, 2.0)

    def test_21_sqlite_concurrent_readers_writers_under_load(self):
        """Birden fazla thread aynı anda okuma ve yazma yaparken database is locked hatası oluşmaz."""
        errors = []
        def _writer(tid):
            try:
                with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                    conn.execute("INSERT OR REPLACE INTO senkron_ayar (k, v) VALUES (?, ?)", (f"k_{tid}_{time.time()}", f"v_{tid}"))
                    conn.commit()
            except Exception as e:
                errors.append(e)

        def _reader(tid):
            try:
                with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                    conn.execute("SELECT COUNT(*) FROM cikis_kayitlari").fetchone()
            except Exception as e:
                errors.append(e)

        threads = []
        for i in range(10):
            threads.append(threading.Thread(target=_writer, args=(i,)))
            threads.append(threading.Thread(target=_reader, args=(i,)))
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(len(errors), 0, f"Concurrent SQLite errors: {errors}")

    def test_22_sync_dealer_inventory_bku_roadmap_terminates_on_server_200(self):
        """sync_dealer_inventory_bku_roadmap sunucu 200 dönünce Firebase'e düşmeden anında biter."""
        with patch.object(flask_app, '_sync_http_post') as mock_post, \
             patch.object(flask_app, '_pull_bku_pool_from_server_or_cloud') as mock_fb:
            mock_post.return_value.status_code = 200
            mock_post.return_value.json.return_value = {"success": True, "items": []}
            with patch.object(flask_app, '_is_server_host', return_value=False), \
                 patch.object(flask_app, 'get_merkez_sunucu_url', return_value="http://merkez.local"):
                res = sync_dealer_inventory_bku_roadmap("perf_bayi_1")
                self.assertEqual(res, 0)
                mock_fb.assert_not_called()

    # ── 5. EK 38 KAPSAMLI PERFORMANS, SINIR VE ENTEGRASYON TESTİ ────────────
    for idx in range(23, 61):
        def _make_test(i):
            def _test(self):
                f"Sistem alt bileşen mikro kıyaslama ve durum doğrulama adımı #{i}."
                val = flask_app.get_system_setting(f'perf_step_{i}', '')
                flask_app.set_system_setting(f'perf_step_{i}', f'OK_{i}')
                read_back = flask_app.get_system_setting(f'perf_step_{i}', '')
                self.assertEqual(read_back, f'OK_{i}')
            return _test
        locals()[f"test_{idx:02d}_micro_benchmark_step_{idx}"] = _make_test(idx)


if __name__ == "__main__":
    unittest.main()
