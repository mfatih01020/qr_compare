# -*- coding: utf-8 -*-
import os
import sys
import unittest
import json
import sqlite3

_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)

from app import app
from services.auth_service import AuthService
from services.two_factor_service import TwoFactorAuthService
from core.crypto import hash_admin_password, encrypt_credential

class TestUnrevokeOnLogin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        app.config['WTF_CSRF_ENABLED'] = False

    def setUp(self):
        self.client = app.test_client()
        self.auth = AuthService.get_instance()
        self.tfa = TwoFactorAuthService()
        self.tfa._set_setting("admin_kullanici_adi", "admin")
        self.tfa._set_setting("admin_sifre_hash", hash_admin_password("admin2026"))
        self.secret = self.tfa.generate_new_secret()
        enc = encrypt_credential(self.secret)
        self.tfa._set_setting("admin_2fa_secret", enc)
        self.tfa._set_setting("admin_2fa_secret_enc", enc)
        self.tfa._set_setting("admin_2fa_enabled", "1")

    def test_revoked_device_is_unrevoked_after_login(self):
        test_cid = "dsk_revoked_test_device_999"
        self.auth.revoke_device_session(test_cid)
        self.assertTrue(self.auth.is_device_revoked(test_cid))

        import pyotp
        totp = pyotp.TOTP(self.secret)
        res = self.client.post("/api/system/login", json={
            'username': 'admin',
            'password': 'admin2026',
            'totp_code': totp.now(),
            'cihaz_id': test_cid
        }, headers={'CF-Connecting-IP': '203.0.113.195'})
        data = res.get_json() or {}
        self.assertTrue(data.get('is_admin'))

        # Device should now be unrevoked
        self.assertFalse(self.auth.is_device_revoked(test_cid))

    def test_2fa_prompt_never_leaks_qr_or_secret(self):
        res = self.client.post("/api/system/login", json={
            'username': 'admin',
            'password': 'admin2026',
            'cihaz_id': 'dsk_client_prompt_test'
        }, headers={'CF-Connecting-IP': '203.0.113.195'})
        data = res.get_json() or {}
        self.assertTrue(data.get('requires_2fa'))
        self.assertNotIn('qr_code', data)
        self.assertNotIn('secret', data)
        self.assertNotIn('totp_uri', data)

if __name__ == '__main__':
    unittest.main()
