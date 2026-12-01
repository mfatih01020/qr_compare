# -*- coding: utf-8 -*-
"""Mobil token güvenliği: kimliksiz kayıt reddi, sahte (imzasız) token ile giriş reddi, bayi uyuşmazlığı."""
import os
import sqlite3
import sys
import time
import unittest
import secrets

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app import app, DB_PATH, encrypt_credential

TEST_BAYI = "test_mobtok_bayi"
TEST_USER = "test_mobtok_user"
TEST_PASS = "TestMobTokPass!2026"


class Test20MobilTokenGuvenligi(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.client.testing = True
        self._cleanup()
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            conn.execute(
                "INSERT INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, durum) VALUES (?, ?, ?, ?, 'AKTIF')",
                (TEST_BAYI, "Test Mobil Token Bayi", encrypt_credential(TEST_USER), encrypt_credential(TEST_PASS)),
            )
            conn.commit()

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            conn.execute("DELETE FROM mobile_quick_tokens WHERE bayi_kodu = ?", (TEST_BAYI,))
            conn.execute("DELETE FROM bayiler WHERE bayi_kodu = ?", (TEST_BAYI,))
            conn.commit()

    def _token(self, bayi=TEST_BAYI):
        return f"qrm.{bayi}.{int(time.time()) + 3600}.{secrets.token_urlsafe(32)}"

    def _payload(self, token, **extra):
        data = {
            "token": token,
            "bayi_kodu": TEST_BAYI,
            "dealer_name": "Test",
            "expires_at": "2099-01-01 00:00:00",
        }
        data.update(extra)
        return data

    def _count(self, token):
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            return conn.execute("SELECT COUNT(*) FROM mobile_quick_tokens WHERE token = ?", (token,)).fetchone()[0]

    def test_01_kimliksiz_token_kaydi_reddedilir(self):
        tok = self._token()
        res = self.client.post("/api/sync/mobile_token", json=self._payload(tok))
        self.assertIn(res.status_code, (400, 401, 403))
        self.assertFalse(res.get_json().get("success"))
        self.assertEqual(self._count(tok), 0)

    def test_02_yanlis_sifre_ile_kayit_reddedilir(self):
        tok = self._token()
        res = self.client.post(
            "/api/sync/mobile_token",
            json=self._payload(tok, bkst_kullanici=TEST_USER, bkst_sifre="YanlisSifre"),
        )
        self.assertEqual(res.status_code, 401)
        self.assertEqual(self._count(tok), 0)

    def test_03_dogru_kimlikle_kayit_basarili(self):
        tok = self._token()
        res = self.client.post(
            "/api/sync/mobile_token",
            json=self._payload(tok, bkst_kullanici=TEST_USER, bkst_sifre=TEST_PASS),
        )
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True)[:200])
        self.assertTrue(res.get_json().get("success"))
        self.assertEqual(self._count(tok), 1)

    def test_04_baska_bayi_adina_token_kaydi_reddedilir(self):
        tok = self._token(bayi="baska_bayi_x")
        res = self.client.post(
            "/api/sync/mobile_token",
            json=self._payload(tok, bkst_kullanici=TEST_USER, bkst_sifre=TEST_PASS),
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self._count(tok), 0)

    def test_05_kayitsiz_sahte_token_ile_giris_yapilamaz(self):
        tok = self._token()
        res = self.client.post("/api/mobile/staff_login", json={"token": tok})
        if res.status_code == 404:
            self.skipTest("staff_login rotası bu yapıda tanımlı değil")
        self.assertIn(res.status_code, (401, 403))
        self.assertFalse(res.get_json().get("success"))
        self.assertEqual(self._count(tok), 0)
        self.client.get(f"/mobile_login?token={tok}")
        self.assertEqual(self._count(tok), 0, "Sahte token veritabanına kendiliğinden işlenmemeli")

    def test_06_iletilemeyen_token_yeniden_denenir(self):
        from unittest import mock
        import blueprints.mobile_bp as mb
        tok = self._token()
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            conn.execute(
                "INSERT INTO mobile_quick_tokens (token, bayi_kodu, dealer_name, dealer_gln, created_at, expires_at, is_active, server_synced) "
                "VALUES (?, ?, 'T', '', '2026-01-01 00:00:00', '2099-01-01 00:00:00', 1, 0)", (tok, TEST_BAYI))
            conn.commit()
        fake = mock.Mock(status_code=200)
        fake.json.return_value = {"success": True}
        with mock.patch.object(mb, "_is_server_host", return_value=False),              mock.patch.object(mb, "get_merkez_sunucu_url", return_value="https://merkez.example.test"),              mock.patch("requests.post", return_value=fake) as post:
            sent = mb.retry_pending_mobile_tokens()
        self.assertGreaterEqual(sent, 1)
        self.assertTrue(post.called)
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            synced = conn.execute("SELECT server_synced FROM mobile_quick_tokens WHERE token = ?", (tok,)).fetchone()[0]
        self.assertEqual(synced, 1)

    def test_07_sunucu_yaniti_basarisizsa_token_kuyrukta_kalir(self):
        from unittest import mock
        import blueprints.mobile_bp as mb
        tok = self._token()
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            conn.execute(
                "INSERT INTO mobile_quick_tokens (token, bayi_kodu, dealer_name, dealer_gln, created_at, expires_at, is_active, server_synced) "
                "VALUES (?, ?, 'T', '', '2026-01-01 00:00:00', '2099-01-01 00:00:00', 1, 0)", (tok, TEST_BAYI))
            conn.commit()
        fake = mock.Mock(status_code=401)
        fake.json.return_value = {"success": False}
        with mock.patch.object(mb, "_is_server_host", return_value=False),              mock.patch.object(mb, "get_merkez_sunucu_url", return_value="https://merkez.example.test"),              mock.patch("requests.post", return_value=fake):
            mb.retry_pending_mobile_tokens()
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            synced = conn.execute("SELECT server_synced FROM mobile_quick_tokens WHERE token = ?", (tok,)).fetchone()[0]
        self.assertEqual(synced, 0)


    def test_08_gomulu_anahtarla_sahte_admin_oturum_belirteci_reddedilir(self):
        import base64, hashlib, hmac, json
        payload = json.dumps({"is_admin": True, "username": "admin", "exp": int(time.time()) + 3600}, separators=(",", ":")).encode()
        b64 = base64.urlsafe_b64encode(payload).decode().rstrip("=")
        sig = hmac.new(b"herkesce-bilinen-sabit-anahtar", b64.encode(), hashlib.sha256).hexdigest()[:32]
        res = self.client.get("/api/admin/server_system_logs", headers={"X-Mobile-Session": f"msess.{b64}.{sig}"})
        self.assertIn(res.status_code, (401, 403), "Kaynak koddaki sabit anahtarla üretilen sahte admin belirteci kabul edilmemeli")


if __name__ == "__main__":
    unittest.main()
