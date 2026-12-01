import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# -*- coding: utf-8 -*-
"""
Test 20: Süper Admin Veritabanı Tam Hakimiyeti ve Kalıcı Bayi Silme (Purge) Testleri
GEMINI.md Anayasası Kural 4, Kural 5 ve Kural 8 ile tam uyumlu.
"""
import unittest
import sqlite3
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from app import app
from core.constants import DB_PATH
from core.crypto import encrypt_credential


class TestAdminDatabaseTamHakimiyetVeBayiPurge(unittest.TestCase):
    """Admin Veritabanı Yönetimi, SQL Konsolu ve Bayi Purge Testleri"""

    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()

    def setUp(self):
        # Admin oturumu aç
        with self.client.session_transaction() as sess:
            sess['is_admin'] = True
            sess['admin_username'] = 'superadmin'

    def tearDown(self):
        # Temizlik
        try:
            with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
                conn.execute("DELETE FROM bayiler WHERE bayi_kodu LIKE 'test_purge_%'")
                conn.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu LIKE 'test_purge_%'")
                conn.execute("DELETE FROM bkst_depo_verileri WHERE kullanici_adi LIKE 'test_purge_%'")
                conn.execute("DELETE FROM satis_arsivi WHERE bayi_kodu LIKE 'test_purge_%'")
                conn.execute("DELETE FROM aktif_cihazlar WHERE bayi_kodu LIKE 'test_purge_%'")
                conn.commit()
        except Exception:
            pass

    def test_01_unauthenticated_requests_rejected(self):
        """Yetkisiz kullanıcılar DB ve purge uç noktalarına erişemez (401/403)."""
        with self.client.session_transaction() as sess:
            sess.clear()

        r1 = self.client.post('/api/admin/bayi/test_bayi/purge')
        self.assertIn(r1.status_code, [401, 403])

        r2 = self.client.post('/api/admin/database/execute_sql', json={'sql': 'SELECT 1'})
        self.assertIn(r2.status_code, [401, 403])

        r3 = self.client.get('/api/admin/database/tables')
        self.assertIn(r3.status_code, [401, 403])

    def test_02_admin_purge_dealer_completely_removes_all_records(self):
        """Bayi purge isteği o bayinin TÜM kayıtlarını (bayiler, stoklar, çıkışlar, arşiv) DB'den kalıcı siler."""
        b_kod = "test_purge_01"
        with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
            conn.execute("INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, durum) VALUES (?, ?, ?, 'AKTIF')",
                         (b_kod, "Purge Test Bayi", encrypt_credential("99887766551")))
            conn.execute("INSERT INTO bkst_depo_verileri (gtin, urun_adi, seri_no, parti_no, koli_no, kullanici_adi) VALUES ('0869111', 'Test Ürün', 'SERI1', 'LOT1', 'K1', ?)",
                         (b_kod,))
            conn.execute("INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu) VALUES ('2026-10-26 10:00:00', 'Test Çıkış', '0869111', 'SERI1', 'QR1', ?)",
                         (b_kod,))
            conn.execute("INSERT INTO satis_arsivi (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu) VALUES ('2026-10-26 10:00:00', 'Test Satış', '0869111', 'SERI1', 'QR1', ?)",
                         (b_kod,))
            conn.execute("INSERT INTO aktif_cihazlar (cihaz_id, cihaz_adi, bayi_kodu, durum, son_gorulme) VALUES ('dev_p1', 'PC 1', ?, 'ONLINE', datetime('now'))",
                         (b_kod,))
            conn.commit()

        # Purge endpoint'ini çağır
        resp = self.client.post(f'/api/admin/bayi/{b_kod}/purge')
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get('success'))
        self.assertIn('deleted_counts', data)

        # DB'de kayıt kalmadığını doğrula
        with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
            self.assertIsNone(conn.execute("SELECT id FROM bayiler WHERE bayi_kodu = ?", (b_kod,)).fetchone())
            self.assertIsNone(conn.execute("SELECT id FROM bkst_depo_verileri WHERE kullanici_adi = ?", (b_kod,)).fetchone())
            self.assertIsNone(conn.execute("SELECT id FROM cikis_kayitlari WHERE bayi_kodu = ?", (b_kod,)).fetchone())
            self.assertIsNone(conn.execute("SELECT id FROM satis_arsivi WHERE bayi_kodu = ?", (b_kod,)).fetchone())
            self.assertIsNone(conn.execute("SELECT id FROM aktif_cihazlar WHERE bayi_kodu = ?", (b_kod,)).fetchone())

    def test_03_admin_execute_sql_select(self):
        """SQL Konsolu SELECT sorgularını başarıyla çalıştırıp kolon ve satırları döner."""
        resp = self.client.post('/api/admin/database/execute_sql', json={'sql': 'SELECT 1 as num, "test" as txt;'})
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get('success'))
        self.assertTrue(data.get('is_select'))
        self.assertEqual(data.get('columns'), ['num', 'txt'])
        self.assertEqual(len(data.get('rows')), 1)
        self.assertEqual(data.get('rows')[0]['num'], 1)

    def test_04_admin_execute_sql_dml(self):
        """SQL Konsolu UPDATE ve INSERT sorgularında etkilenen satır sayısını döner."""
        resp = self.client.post('/api/admin/database/execute_sql', json={'sql': 'UPDATE sistem_ayarlari SET deger = deger WHERE 1=0;'})
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get('success'))
        self.assertFalse(data.get('is_select'))
        self.assertEqual(data.get('rows_affected'), 0)

    def test_05_admin_database_tables_and_vacuum(self):
        """Tüm tablolar listesi ve VACUUM & WAL Checkpoint başarılı çalışır."""
        r_tables = self.client.get('/api/admin/database/tables')
        self.assertEqual(r_tables.status_code, 200)
        d_tables = r_tables.get_json()
        self.assertTrue(d_tables.get('success'))
        self.assertTrue(len(d_tables.get('tables')) > 0)

        r_vac = self.client.post('/api/admin/database/vacuum')
        self.assertEqual(r_vac.status_code, 200)
        self.assertTrue(r_vac.get_json().get('success'))

        r_chk = self.client.post('/api/admin/database/checkpoint')
        self.assertEqual(r_chk.status_code, 200)
        self.assertTrue(r_chk.get_json().get('success'))


if __name__ == '__main__':
    unittest.main()
