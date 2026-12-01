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
from core.constants import DB_PATH
from core.crypto import hash_admin_password
from services.two_factor_service import TwoFactorAuthService

class TestAdmin2FAEnforcement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        app.config['WTF_CSRF_ENABLED'] = False

    def setUp(self):
        self.tfa = TwoFactorAuthService()
        self.tfa._set_setting("admin_kullanici_adi", "admin")
        self.tfa._set_setting("admin_sifre_hash", hash_admin_password("admin2026"))
        # Ensure 2FA is set up and enabled
        self.secret = self.tfa.generate_new_secret()
        from core.crypto import encrypt_credential
        enc = encrypt_credential(self.secret)
        self.tfa._set_setting("admin_2fa_secret", enc)
        self.tfa._set_setting("admin_2fa_secret_enc", enc)
        self.tfa._set_setting("admin_2fa_enabled", "1")

    def test_admin_login_without_totp_prompts_for_2fa(self):
        client = app.test_client()
        # Simulate request from client device / remote IP
        res = client.post('/api/system/login',
            json={'username': 'admin', 'password': 'admin2026', 'cihaz_id': 'dsk_client_pc_1'},
            headers={'CF-Connecting-IP': '203.0.113.195', 'User-Agent': 'Mozilla/5.0 Client PC'}
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertFalse(data.get('success', True))
        self.assertTrue(data.get('requires_2fa', False))

    def test_admin_login_with_invalid_totp_fails(self):
        client = app.test_client()
        res = client.post('/api/system/login',
            json={'username': 'admin', 'password': 'admin2026', 'totp_code': '000000', 'cihaz_id': 'dsk_client_pc_1'},
            headers={'CF-Connecting-IP': '203.0.113.195', 'User-Agent': 'Mozilla/5.0 Client PC'}
        )
        self.assertEqual(res.status_code, 401)
        data = res.get_json()
        self.assertFalse(data.get('success', True))
        self.assertTrue(data.get('requires_2fa', False))

    def test_admin_login_with_valid_totp_succeeds(self):
        client = app.test_client()
        # Generate valid TOTP code
        try:
            import pyotp
            totp = pyotp.TOTP(self.secret)
            valid_code = totp.now()
        except ImportError:
            import time, struct, hmac, hashlib, base64
            clean_sec = self.secret.strip().replace(" ", "").upper()
            pad_len = (8 - len(clean_sec) % 8) % 8
            clean_sec += "=" * pad_len
            key = base64.b32decode(clean_sec, casefold=True)
            msg = struct.pack(">Q", int(time.time() // 30))
            h = hmac.new(key, msg, hashlib.sha1).digest()
            o = h[19] & 15
            valid_code = str((struct.unpack(">I", h[o:o+4])[0] & 0x7fffffff) % 1000000).zfill(6)

        res = client.post('/api/system/login',
            json={'username': 'admin', 'password': 'admin2026', 'totp_code': valid_code, 'cihaz_id': 'dsk_client_pc_1'},
            headers={'CF-Connecting-IP': '203.0.113.195', 'User-Agent': 'Mozilla/5.0 Client PC'}
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get('success', False))
        self.assertTrue(data.get('is_admin', False))

if __name__ == '__main__':
    unittest.main()
