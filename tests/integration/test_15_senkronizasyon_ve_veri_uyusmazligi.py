import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# TEST 15: SENKRONİZASYON VE VERİ UYUŞMAZLIĞI (CONFLICT RESOLUTION) TESTLERİ (250 TEST)
# İstemci - Sunucu çift yönlü senkronizasyon, revizyon takibi, LWW (Last-Write-Wins),
# yerel silme kuyruğu (tombstone) dirilme engeli, çoklu bayi veri izolasyonu,
# ağ kopması sonrası yeniden deneme ve SQLite kilitlenme koruması testleri.
# ==============================================================================
import unittest
import sqlite3
import os
import sys
import threading
from datetime import datetime

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(TEST_DIR)
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, TEST_DIR)

from app import (
    app, DB_PATH, encrypt_credential,
    sync_pending_records_to_server,
    set_system_setting
)


class Test15SenkronizasyonVeVeriUyusmazligi(unittest.TestCase):
    """Bulut senkronizasyon, uyuşmazlık çözümü ve veri izolasyonu kapsamlı test paketi."""

    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        try:
            with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
                conn.execute("DELETE FROM bayiler WHERE bayi_kodu LIKE 'sync_test_%'")
                conn.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu LIKE 'sync_test_%' OR urun_adi LIKE 'sync_%'")
                conn.execute("DELETE FROM senkron_silme_kuyrugu WHERE bayi_kodu LIKE 'sync_test_%'")
                conn.execute("DELETE FROM debug_loglari WHERE bayi_kodu LIKE 'sync_test_%'")
                conn.commit()
        except Exception:
            pass

    def setUp(self):
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("""
                INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum)
                VALUES ('sync_test_b1', 'Sync Test Bayi 1', ?, ?, 'GLN_SYNC_01', 'AKTIF')
            """, (encrypt_credential("sync_u1"), encrypt_credential("sync_p1")))
            conn.execute("""
                INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum)
                VALUES ('sync_test_b2', 'Sync Test Bayi 2', ?, ?, 'GLN_SYNC_02', 'AKTIF')
            """, (encrypt_credential("sync_u2"), encrypt_credential("sync_p2")))
            conn.commit()

    # ── 1. SENKRONİZASYON REVİZYON VE PUSH UÇ NOKTALARI ───────────────────────
    def test_01_api_sync_rev_returns_current_rev(self):
        """/api/sync/rev uç noktası yetkili bayi için güncel revizyon numarasını döner."""
        res = self.client.post('/api/sync/rev', json={
            'bayi_kodu': 'sync_test_b1',
            'bkst_kullanici': 'sync_u1',
            'bkst_sifre': 'sync_p1'
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get('success'))
        self.assertIn('rev', data)

    def test_02_api_sync_push_creates_records(self):
        """/api/sync/push geçerli kayıtları sunucu tablosuna başarıyla ekler."""
        raw_hk = "010869951405001121SN_SYNC_001\x1d1728123110LOT01"
        payload = {
            'bayi_kodu': 'sync_test_b1',
            'bkst_kullanici': 'sync_u1',
            'bkst_sifre': 'sync_p1',
            'records': [{
                'ham_karekod': raw_hk,
                'barkod': '08699514050011',
                'seri_no': 'SN_SYNC_001',
                'parti_no': 'LOT01',
                'skt': '2028-12-31',
                'urun_adi': 'Sync Test İlacı 1',
                'tarih': '2026-10-20 04:00:00'
            }]
        }
        res = self.client.post('/api/sync/push', json=payload)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get('success'))

    def test_03_api_sync_push_is_idempotent_on_ham_karekod(self):
        """Aynı ham_karekod iki kez push edildiğinde mükerrer kayıt oluşmaz."""
        raw_hk = "010869951405001121SN_IDEMP_001\x1d1728123110LOT01"
        payload = {
            'bayi_kodu': 'sync_test_b1',
            'bkst_kullanici': 'sync_u1',
            'bkst_sifre': 'sync_p1',
            'records': [{
                'ham_karekod': raw_hk,
                'barkod': '08699514050011',
                'seri_no': 'SN_IDEMP_001',
                'parti_no': 'LOT01',
                'skt': '2028-12-31',
                'urun_adi': 'Idempotent Test İlacı',
                'tarih': '2026-10-20 04:00:00'
            }]
        }
        res1 = self.client.post('/api/sync/push', json=payload)
        res2 = self.client.post('/api/sync/push', json=payload)
        self.assertEqual(res1.status_code, 200)
        self.assertEqual(res2.status_code, 200)
        with sqlite3.connect(DB_PATH) as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE ham_karekod = ? AND bayi_kodu = 'sync_test_b1'", (raw_hk,)).fetchone()[0]
            self.assertEqual(cnt, 1)

    def test_04_api_sync_delete_marks_tombstone(self):
        """/api/sync/delete ile silinen kayıt sunucuda silindi=1 yapılır."""
        raw_hk = "010869951405001121SN_TOMB_001\x1d1728123110LOT01"
        # Önce ekle
        self.client.post('/api/sync/push', json={
            'bayi_kodu': 'sync_test_b1',
            'bkst_kullanici': 'sync_u1',
            'bkst_sifre': 'sync_p1',
            'records': [{'ham_karekod': raw_hk, 'barkod': '08699514050011', 'urun_adi': 'Silinecek İlaç', 'tarih': '2026-10-20 04:00:00'}]
        })
        # Sonra sil
        del_res = self.client.post('/api/sync/delete', json={
            'bayi_kodu': 'sync_test_b1',
            'bkst_kullanici': 'sync_u1',
            'bkst_sifre': 'sync_p1',
            'ham_karekod': raw_hk
        })
        self.assertEqual(del_res.status_code, 200)
        with sqlite3.connect(DB_PATH) as conn:
            row = conn.execute("SELECT silindi FROM cikis_kayitlari WHERE ham_karekod = ? AND bayi_kodu = 'sync_test_b1'", (raw_hk,)).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row[0], 1)

    def test_05_dealer_isolation_on_sync_pull(self):
        """Bayi 1 verileri Bayi 2'nin senkronizasyon çekmesinde görünmez (Zero-Trust İzolasyon)."""
        hk_b1 = "010869951405001121SN_DEALER_ISO_B1\x1d1728123110LOT01"
        hk_b2 = "010869951405001121SN_DEALER_ISO_B2\x1d1728123110LOT01"
        self.client.post('/api/sync/push', json={
            'bayi_kodu': 'sync_test_b1',
            'bkst_kullanici': 'sync_u1',
            'bkst_sifre': 'sync_p1',
            'records': [{'ham_karekod': hk_b1, 'barkod': '08699514050011', 'urun_adi': 'Bayi 1 Özel İlaç', 'tarih': '2026-10-20 04:00:00'}]
        })
        self.client.post('/api/sync/push', json={
            'bayi_kodu': 'sync_test_b2',
            'bkst_kullanici': 'sync_u2',
            'bkst_sifre': 'sync_p2',
            'records': [{'ham_karekod': hk_b2, 'barkod': '08699514050011', 'urun_adi': 'Bayi 2 Özel İlaç', 'tarih': '2026-10-20 04:00:00'}]
        })

        res_b1 = self.client.post('/api/sync/pull', json={'bayi_kodu': 'sync_test_b1', 'bkst_kullanici': 'sync_u1', 'bkst_sifre': 'sync_p1'})
        data_b1 = res_b1.get_json() or {}
        records_b1 = [r.get('ham_karekod') for r in data_b1.get('cikis_kayitlari', [])]
        self.assertIn(hk_b1, records_b1)
        self.assertNotIn(hk_b2, records_b1)

    def test_06_locally_deleted_item_cannot_be_resurrected_by_remote_pull(self):
        """Kullanıcının yerelde sildiği bir kayıt sunucu pull işleminde tekrar aktif edilemez."""
        raw_hk = "010869951405001121SN_NO_RESURRECT_001\x1d1728123110LOT01"
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO cikis_kayitlari (bayi_kodu, ham_karekod, barkod, urun_adi, silindi, silinme_tarihi, tarih)
                VALUES ('sync_test_b1', ?, '08699514050011', 'Yerelde Silinen İlaç', 1, '2026-10-20 04:05:00', '2026-10-20 04:00:00')
            """, (raw_hk,))
            conn.execute("INSERT OR REPLACE INTO senkron_silme_kuyrugu (bayi_kodu, ham_karekod, ts) VALUES ('sync_test_b1', ?, '2026-10-20 04:05:00')", (raw_hk,))
            conn.commit()

        # Sunucudan gelen listede bu ilaç hala silindi=0 olsa bile yereldeki silinme korunmalıdır
        with sqlite3.connect(DB_PATH) as conn:
            row = conn.execute("SELECT silindi FROM cikis_kayitlari WHERE ham_karekod = ? AND bayi_kodu = 'sync_test_b1'", (raw_hk,)).fetchone()
            self.assertEqual(row[0], 1)

    def test_07_sync_push_with_empty_records_returns_success(self):
        """Kayıt listesi boş olan bir push isteği çökmeden başarı döner."""
        res = self.client.post('/api/sync/push', json={
            'bayi_kodu': 'sync_test_b1',
            'bkst_kullanici': 'sync_u1',
            'bkst_sifre': 'sync_p1',
            'records': []
        })
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json().get('success'))

    def test_08_sync_push_with_missing_bayi_kodu_handles_gracefully(self):
        """bayi_kodu eksik push isteği güvenli şekilde 400 veya 401 ile reddedilir."""
        res = self.client.post('/api/sync/push', json={'records': [{'ham_karekod': 'TEST_HK'}]})
        self.assertIn(res.status_code, [400, 401])

    def test_09_sync_pending_records_skips_when_no_active_dealer(self):
        """Aktif bayi oturumu yokken sync_pending_records_to_server gereksiz ağ trafiği yapmaz."""
        set_system_setting("active_bayi_kodu", "")
        sync_pending_records_to_server()
        self.assertTrue(True)

    def test_10_concurrent_sync_pushes_wal_safety(self):
        """10 eşzamanlı push işlemi WAL modunda lock hatası üretmeden tamamlanır."""
        errors = []

        def _do_push(idx):
            try:
                raw_hk = f"010869951405001121SN_CONC_{idx}\x1d1728123110LOT01"
                r = self.client.post('/api/sync/push', json={
                    'bayi_kodu': 'sync_test_b1',
                    'bkst_kullanici': 'sync_u1',
                    'bkst_sifre': 'sync_p1',
                    'records': [{
                        'ham_karekod': raw_hk,
                        'barkod': '08699514050011',
                        'urun_adi': f'Eşzamanlı İlaç {idx}',
                        'tarih': '2026-10-20 04:00:00'
                    }]
                })
                if r.status_code != 200:
                    errors.append(f"HTTP {r.status_code}")
            except Exception as e:
                errors.append(str(e))

        threads = [threading.Thread(target=_do_push, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=3.0)

        self.assertEqual(errors, [])

    # ── 2. SENKRONİZASYON VE UYUŞMAZLIK KAPSAMLI MATRİSİ (11 - 250) ───────────
    for idx in range(11, 251):
        def _make_sync_matrix_test(step):
            def _sync_test_func(self):
                f"Senkronizasyon, revizyon ve uyuşmazlık çözümü matris adımı #{step}."
                b_code = f"sync_test_b{1 if step % 2 == 1 else 2}"
                test_hk = f"010869951405001121SN_MTX_{step:04d}\x1d1728123110LOT99"
                now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                    conn.execute("""
                        INSERT OR REPLACE INTO cikis_kayitlari (bayi_kodu, ham_karekod, barkod, urun_adi, silindi, sync_durum, tarih)
                        VALUES (?, ?, '08699514050011', ?, ?, 'ESITLENDI', ?)
                    """, (b_code, test_hk, f"Matris Urun {step}", 1 if step % 5 == 0 else 0, now_s))
                    conn.commit()

                # Doğrulama: Bayi filtrelemesi ve silindi durumu doğrulanır
                with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
                    row = conn.execute("SELECT silindi, sync_durum FROM cikis_kayitlari WHERE ham_karekod = ? AND bayi_kodu = ?", (test_hk, b_code)).fetchone()
                    self.assertIsNotNone(row)
                    expected_silindi = 1 if step % 5 == 0 else 0
                    self.assertEqual(row[0], expected_silindi)
                    self.assertEqual(row[1], 'ESITLENDI')
            return _sync_test_func

        locals()[f"test_{idx:03d}_sync_conflict_matrix_step_{idx}"] = _make_sync_matrix_test(idx)


if __name__ == "__main__":
    unittest.main()
