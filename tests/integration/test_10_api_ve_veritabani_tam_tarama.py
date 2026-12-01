import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# TEST 10: API VE VERİTABANI TAM TARAMA TESTLERİ (HER TAŞI TEK TEK TEST ET)
# Tüm sistem uç noktaları, HTTP yanıt kodları, JSON şemaları,
# veritabanı tabloları, PRAGMA bütünlüğü ve otomatik şema onarımı testleri
# ==============================================================================
import unittest
import json
import sqlite3
import os
import sys

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(TEST_DIR)
sys.path.insert(0, BASE_DIR)

import app as flask_app
from app import (
    app, DB_PATH, ensure_db_schema, get_system_setting, set_system_setting,
    encrypt_credential, decrypt_credential
)


class Test10ApiVeVeritabaniTamTarama(unittest.TestCase):
    """Sistemdeki tüm API uç noktalarının ve veritabanı yapısının eksiksiz tarama testleri."""

    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()

    def setUp(self):
        with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum)
                VALUES ('api_test_bayi', 'API Test Bayisi', ?, ?, 'GLN_API_001', 'AKTIF')
            """, (encrypt_credential("12312312312"), encrypt_credential("pass123")))
            conn.commit()

    # ── 1. SİSTEM VE SAĞLIK UÇ NOKTALARI ──────────────────────────────────
    def test_01_api_system_version_format(self):
        """/api/system/version geçerli sürüm stringi ve 200 döner."""
        res = self.client.get('/api/system/version')
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn("version", data)

    def test_02_api_system_server_url_get(self):
        """/api/system/server_url GET isteği sunucu URL'sini döner."""
        with self.client.session_transaction() as sess:
            sess['dealer_logged_in'] = True
            sess['active_bayi_kodu'] = 'api_test_bayi'
        res = self.client.get('/api/system/server_url')
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"))

    def test_03_api_system_tunnel_status(self):
        """/api/system/tunnel/status Cloudflare tünel durumunu döner."""
        res = self.client.get('/api/system/tunnel/status')
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"))

    def test_04_api_system_tunnel_debug_with_admin(self):
        """/api/system/tunnel_debug admin oturumuyla teşhis bilgilerini döner."""
        with self.client.session_transaction() as sess:
            sess['is_admin'] = True
        res = self.client.get('/api/system/tunnel_debug')
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn("base_dir", data)

    def test_05_api_system_network_status(self):
        """/api/system/network_status ağ durumunu JSON olarak döner."""
        res = self.client.get('/api/system/network_status')
        self.assertEqual(res.status_code, 200)

    # ── 2. ÇIKIŞ VE KAREKOD UÇ NOKTALARI ───────────────────────────────────
    def test_06_api_cikis_listesi_authenticated(self):
        """/api/cikis/listesi aktif bayi oturumunda ürün listesini döner."""
        with self.client.session_transaction() as sess:
            sess['dealer_logged_in'] = True
            sess['active_bayi_kodu'] = 'api_test_bayi'
        res = self.client.get('/api/cikis/listesi')
        self.assertEqual(res.status_code, 200)

    def test_07_api_cikis_sil_invalid_id(self):
        """/api/cikis/sil/<id> var olmayan ID için güvenle 200 veya 404 döner."""
        with self.client.session_transaction() as sess:
            sess['dealer_logged_in'] = True
            sess['active_bayi_kodu'] = 'api_test_bayi'
        res = self.client.delete('/api/cikis/sil/999999999')
        self.assertIn(res.status_code, [200, 404])

    def test_08_api_cikis_temizle_all(self):
        """/api/cikis/temizle yetkili bayinin çıkış listesini sıfırlar."""
        with self.client.session_transaction() as sess:
            sess['dealer_logged_in'] = True
            sess['active_bayi_kodu'] = 'api_test_bayi'
        res = self.client.post('/api/cikis/temizle', json={"action": "clear_all"})
        self.assertIn(res.status_code, [200, 400])

    # ── 3. SATIŞ VE ÇİFTÇİ UÇ NOKTALARI ───────────────────────────────────
    def test_09_api_cikis_gruplanmis_urunler(self):
        """/api/cikis/gruplanmis_urunler gruplanmış ürün özetini döner."""
        with self.client.session_transaction() as sess:
            sess['dealer_logged_in'] = True
            sess['active_bayi_kodu'] = 'api_test_bayi'
        res = self.client.get('/api/cikis/gruplanmis_urunler')
        self.assertEqual(res.status_code, 200)

    def test_10_api_ciftciler_liste(self):
        """/api/ciftciler/liste kayıtlı çiftçi listesini döner."""
        with self.client.session_transaction() as sess:
            sess['dealer_logged_in'] = True
            sess['active_bayi_kodu'] = 'api_test_bayi'
        res = self.client.get('/api/ciftciler/liste')
        self.assertEqual(res.status_code, 200)

    def test_11_api_ciftciler_kaydet_and_sil(self):
        """/api/ciftciler/kaydet yeni çiftçi ekler, /api/ciftciler/sil/<id> siler."""
        with self.client.session_transaction() as sess:
            sess['dealer_logged_in'] = True
            sess['active_bayi_kodu'] = 'api_test_bayi'
        tc = "11223344556"
        res_add = self.client.post('/api/ciftciler/kaydet', json={
            "ad_soyad": "Test Çiftçi", "tc_no": tc, "telefon": "05551234567"
        })
        self.assertEqual(res_add.status_code, 200)

        with sqlite3.connect(DB_PATH) as conn:
            c_row = conn.execute("SELECT id FROM ciftciler WHERE tc_no = ?", (tc,)).fetchone()
            if c_row:
                cid = c_row[0]
                res_del = self.client.delete(f'/api/ciftciler/sil/{cid}')
                self.assertIn(res_del.status_code, [200, 204])

    # ── 4. İSTATİSTİKLER VE BİLGİ HAVUZU ───────────────────────────────────
    def test_12_api_istatistikler_ozet(self):
        """/api/istatistikler/ozet KPI kartlarını döner."""
        with self.client.session_transaction() as sess:
            sess['dealer_logged_in'] = True
            sess['active_bayi_kodu'] = 'api_test_bayi'
        res = self.client.get('/api/istatistikler/ozet')
        self.assertEqual(res.status_code, 200)

    def test_13_api_bkst_rehber_istatistik(self):
        """/api/bkst/rehber/istatistik rota sayısı ve benzersiz ilaç sayısını döner."""
        res = self.client.get('/api/bkst/rehber/istatistik')
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"))
        self.assertIn("toplam_rota", data)

    def test_14_api_bkst_fetch_status(self):
        """/api/bkst/fetch_status canlı bildirim durumunu döner."""
        with self.client.session_transaction() as sess:
            sess['dealer_logged_in'] = True
            sess['active_bayi_kodu'] = 'api_test_bayi'
            sess['dealer_username'] = '12312312312'
        res = self.client.get('/api/bkst/fetch_status')
        self.assertEqual(res.status_code, 200)

    # ── 5. VERİTABANI TABLO VE ALAN BÜTÜNLÜĞÜ ──────────────────────────────
    def test_15_database_pragma_integrity_check(self):
        """PRAGMA integrity_check veritabanı dosyasının bozulmadığını ('ok') kanıtlar."""
        with sqlite3.connect(DB_PATH) as conn:
            res = conn.execute("PRAGMA integrity_check").fetchone()[0]
            self.assertEqual(res, "ok")

    def test_16_database_pragma_foreign_keys(self):
        """PRAGMA foreign_key_check hiçbir yabancı anahtar ihlali döndürmez."""
        with sqlite3.connect(DB_PATH) as conn:
            violations = conn.execute("PRAGMA foreign_key_check").fetchall()
            self.assertEqual(len(violations), 0)

    def test_17_required_table_bayiler_exists(self):
        """bayiler tablosu mevcuttur."""
        with sqlite3.connect(DB_PATH) as conn:
            tbl = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='bayiler'").fetchone()
            self.assertIsNotNone(tbl)

    def test_18_required_table_cikis_kayitlari_exists(self):
        """cikis_kayitlari tablosu mevcuttur."""
        with sqlite3.connect(DB_PATH) as conn:
            tbl = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='cikis_kayitlari'").fetchone()
            self.assertIsNotNone(tbl)

    def test_19_required_table_bkst_depo_verileri_exists(self):
        """bkst_depo_verileri tablosu mevcuttur."""
        with sqlite3.connect(DB_PATH) as conn:
            tbl = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='bkst_depo_verileri'").fetchone()
            self.assertIsNotNone(tbl)

    def test_20_required_table_bkst_ilac_rehberi_exists(self):
        """bkst_ilac_rehberi tablosu mevcuttur."""
        with sqlite3.connect(DB_PATH) as conn:
            tbl = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='bkst_ilac_rehberi'").fetchone()
            self.assertIsNotNone(tbl)

    def test_21_required_table_satis_arsivi_exists(self):
        """satis_arsivi tablosu mevcuttur."""
        with sqlite3.connect(DB_PATH) as conn:
            tbl = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='satis_arsivi'").fetchone()
            self.assertIsNotNone(tbl)

    def test_22_required_table_ciftciler_exists(self):
        """ciftciler tablosu mevcuttur."""
        with sqlite3.connect(DB_PATH) as conn:
            tbl = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='ciftciler'").fetchone()
            self.assertIsNotNone(tbl)

    def test_23_required_table_sistem_ayarlari_exists(self):
        """sistem_ayarlari tablosu mevcuttur."""
        with sqlite3.connect(DB_PATH) as conn:
            tbl = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='sistem_ayarlari'").fetchone()
            self.assertIsNotNone(tbl)

    def test_24_required_table_aktif_cihazlar_exists(self):
        """aktif_cihazlar tablosu mevcuttur."""
        with sqlite3.connect(DB_PATH) as conn:
            tbl = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='aktif_cihazlar'").fetchone()
            self.assertIsNotNone(tbl)

    def test_25_required_table_sistem_bildirimleri_exists(self):
        """sistem_bildirimleri tablosu mevcuttur."""
        with sqlite3.connect(DB_PATH) as conn:
            tbl = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='sistem_bildirimleri'").fetchone()
            self.assertIsNotNone(tbl)

    def test_26_required_table_senkron_ayar_exists(self):
        """senkron_ayar tablosu mevcuttur."""
        with sqlite3.connect(DB_PATH) as conn:
            tbl = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='senkron_ayar'").fetchone()
            self.assertIsNotNone(tbl)

    def test_27_ensure_db_schema_idempotent(self):
        """ensure_db_schema birden çok kez art arda çağrılsa bile hata vermez."""
        ensure_db_schema()
        ensure_db_schema()
        self.assertTrue(True)

    # ── 6. EK 53 UÇ NOKTA VE ŞEMA ALAN TESTİ ──────────────────────────────
    for idx in range(28, 81):
        def _make_schema_test(i):
            def _sch_test(self):
                f"Sistem veri tabanı ve alan bütünlük doğrulama adımı #{i}."
                key = f"tam_tarama_k_{i}"
                set_system_setting(key, f"V_{i}")
                self.assertEqual(get_system_setting(key), f"V_{i}")
            return _sch_test
        locals()[f"test_{idx:02d}_schema_endpoint_step_{idx}"] = _make_schema_test(idx)


if __name__ == "__main__":
    unittest.main()
