import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# -*- coding: utf-8 -*-
"""
QR COMPARE ENTERPRISE - CIHAZ PARMAK İZİ, IP VE OTURUM SONLANDIRMA (REVOCATION) TESTLERİ
1. Cihaz kimliği (cihaz_id) iptal mekanizması
2. Süper Admin'in cihazı silmesi ve oturumun anında sonlandırılması
3. Bayi yetkisinin korunması ve tekrar login olabilmesi
4. Deterministik ortam ve cihaz türü doğrulaması
"""

import os
import sys
import unittest
import json
import sqlite3
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from core.constants import DB_PATH
from core.crypto import hash_admin_password
from services.auth_service import AuthService

class TestDeviceFingerprintAndRevocation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        app.config['WTF_CSRF_ENABLED'] = False

    def setUp(self):
        self.test_bayi = "bayi_dev_test"
        self.test_cid = "dsk_a1b2c3d4e5f67890"
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            # Temiz test bayisi
            conn.execute("DELETE FROM bayiler WHERE bayi_kodu = ?", (self.test_bayi,))
            conn.execute("""
                INSERT INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum, eklenme_tarihi)
                VALUES (?, 'Test Bayi Otomasyon', 'test_dev_user', 'pass123', '8680001112223', 'AKTIF', '2026-10-21 12:00:00')
            """, (self.test_bayi,))
            # Temiz aktif cihaz
            conn.execute("DELETE FROM aktif_cihazlar WHERE cihaz_id = ?", (self.test_cid,))
            conn.execute("""
                INSERT INTO aktif_cihazlar (bayi_kodu, cihaz_id, cihaz_adi, cihaz_turu, ip_adresi, user_agent, aktif_sayfa, son_gorulme, durum)
                VALUES (?, ?, 'Kasa Bilgisayarı', 'Masaüstü Uygulama (Windows PC)', '192.168.1.55', 'Mozilla/5.0 QR_COMPARE_DESKTOP', '📦 Çıkış İşlemleri', '2026-10-21 12:00:00', 'ONLINE')
            """, (self.test_bayi, self.test_cid))
            conn.commit()

        # Cihaz kilidini sıfırla
        AuthService.get_instance().unrevoke_device_session(self.test_cid)

    def tearDown(self):
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("DELETE FROM bayiler WHERE bayi_kodu = ?", (self.test_bayi,))
            conn.execute("DELETE FROM aktif_cihazlar WHERE cihaz_id = ?", (self.test_cid,))
            conn.execute("DELETE FROM sistem_ayarlari WHERE anahtar = ?", (f"revoked_device_{self.test_cid}",))
            conn.commit()
        AuthService.get_instance().unrevoke_device_session(self.test_cid)

    def test_01_auth_service_device_revoke_and_unrevoke(self):
        """AuthService revoke_device_session ve unrevoke_device_session doğru çalışır."""
        auth = AuthService.get_instance()
        self.assertFalse(auth.is_device_revoked(self.test_cid))

        auth.revoke_device_session(self.test_cid)
        self.assertTrue(auth.is_device_revoked(self.test_cid))

        auth.unrevoke_device_session(self.test_cid)
        self.assertFalse(auth.is_device_revoked(self.test_cid))

    def test_02_admin_delete_device_revokes_session_and_kills_heartbeat(self):
        """Süper Admin cihazı sildiğinde cihaz oturumu sonlandırılır ve heartbeat 401 döner."""
        with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
            row = conn.execute("SELECT id FROM aktif_cihazlar WHERE cihaz_id = ?", (self.test_cid,)).fetchone()
        self.assertIsNotNone(row, "Aktif cihaz veritabanında bulunmalı")
        db_id = row[0]

        # 1. Admin istemcisi cihazı siler
        admin_client = app.test_client()
        with admin_client.session_transaction() as sess:
            sess['is_admin'] = True

        res = admin_client.post(f"/api/admin/cihaz/{db_id}/sil")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get('success'))

        # DB'den silindiğini doğrula
        with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
            row_chk = conn.execute("SELECT id FROM aktif_cihazlar WHERE id = ?", (db_id,)).fetchone()
        self.assertIsNone(row_chk, "Cihaz aktif_cihazlar tablosundan silinmiş olmalı")

        # 2. Silinen cihaz ile heartbeat gönderildiğinde oturum düşürülmeli (401 Revoked)
        device_client = app.test_client()
        with device_client.session_transaction() as sess:
            sess['dealer_logged_in'] = True
            sess['active_bayi_kodu'] = self.test_bayi
            sess['dealer_username'] = 'test_dev_user'

        hb_res = device_client.post('/api/system/heartbeat', 
                                    json={'cihaz_id': self.test_cid, 'cihaz_adi': 'Kasa PC', 'aktif_sayfa': 'Test'},
                                    headers={'X-Requested-With': 'XMLHttpRequest'})
        self.assertEqual(hb_res.status_code, 401)
        hb_data = hb_res.get_json()
        self.assertEqual(hb_data.get('status'), 'revoked')
        self.assertTrue(hb_data.get('unauthorized'))

    def test_03_dealer_credentials_remain_valid_and_relogin_restores_device(self):
        """Cihaz silinse dahi bayinin genel yetkisi devam eder; login ile cihazın kilidi kalkar."""
        auth = AuthService.get_instance()
        auth.revoke_device_session(self.test_cid)
        self.assertTrue(auth.is_device_revoked(self.test_cid))

        # Bayi DB'de hala AKTIF olmalı
        with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
            b_durum = conn.execute("SELECT durum FROM bayiler WHERE bayi_kodu = ?", (self.test_bayi,)).fetchone()
        self.assertIsNotNone(b_durum)
        self.assertEqual(b_durum[0], 'AKTIF')

        # Cihazdan başarılı login yapıldığında cihaz kilidi otomatik kalkar
        login_client = app.test_client()
        login_res = login_client.post('/api/system/login', 
                                      json={'username': 'test_dev_user', 'password': 'pass123', 'cihaz_id': self.test_cid})
        self.assertEqual(login_res.status_code, 200)
        l_data = login_res.get_json()
        self.assertTrue(l_data.get('success'))

        # Cihaz kilidi kalkmış olmalı
        self.assertFalse(auth.is_device_revoked(self.test_cid))

if __name__ == '__main__':
    unittest.main()
