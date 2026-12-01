# -*- coding: utf-8 -*-
"""Heartbeat güvenliği: oturumsuz istek cihaz silemez, sahte forward bayi oluşturamaz/cihaz kaydedemez."""
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app import app, DB_PATH, encrypt_credential

BAYI = "test_hb_bayi"
USER = "test_hb_user"
PASS = "TestHbPass!2026"
DEV = "test_hb_device_001"


class Test21HeartbeatGuvenligi(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.client.testing = True
        self._cleanup()
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            conn.execute(
                "INSERT INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, durum) VALUES (?, 'HB Test', ?, ?, 'AKTIF')",
                (BAYI, encrypt_credential(USER), encrypt_credential(PASS)),
            )
            conn.execute(
                "INSERT INTO aktif_cihazlar (bayi_kodu, cihaz_id, cihaz_adi, cihaz_turu, ip_adresi, user_agent, aktif_sayfa, son_gorulme, durum) "
                "VALUES (?, ?, 'Test', 'PC', '10.0.0.5', 'ua', '/', datetime('now','localtime'), 'ONLINE')",
                (BAYI, DEV),
            )
            conn.commit()

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            conn.execute("DELETE FROM aktif_cihazlar WHERE cihaz_id LIKE 'test_hb_%' OR bayi_kodu IN (?, 'test_hb_sahte')", (BAYI,))
            conn.execute("DELETE FROM bayiler WHERE bayi_kodu IN (?, 'test_hb_sahte')", (BAYI,))
            conn.execute("DELETE FROM sistem_bildirimleri WHERE bayi_kodu = 'test_hb_sahte'")
            conn.commit()

    def _device(self, cid=DEV):
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            return conn.execute("SELECT durum, bayi_kodu FROM aktif_cihazlar WHERE cihaz_id = ?", (cid,)).fetchone()

    def test_01_oturumsuz_heartbeat_cihaz_silemez(self):
        self.client.post("/api/system/heartbeat", json={"cihaz_id": DEV})
        row = self._device()
        self.assertIsNotNone(row, "Oturumsuz istek tahmin edilen cihaz kaydını silememeli")
        self.assertEqual(row[0], "ONLINE")

    def test_02_sahte_forward_basligi_ile_cihaz_kaydedilemez(self):
        res = self.client.post(
            "/api/system/heartbeat",
            json={"cihaz_id": "test_hb_sahte_dev", "bayi_kodu": BAYI, "bkst_kullanici": USER},
            headers={"X-Forwarded-From-Client": "true"},
        )
        self.assertNotEqual(res.status_code, 500)
        self.assertIsNone(self._device("test_hb_sahte_dev"), "Şifresiz forward ile cihaz kaydı oluşmamalı")

    def test_03_sahte_forward_ile_yeni_bayi_olusturulamaz(self):
        self.client.post(
            "/api/system/heartbeat",
            json={"cihaz_id": "test_hb_sahte_dev2", "bayi_kodu": "test_hb_sahte", "bkst_kullanici": "99999999999"},
            headers={"X-Forwarded-From-Client": "true"},
        )
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            n = conn.execute("SELECT COUNT(*) FROM bayiler WHERE bayi_kodu = 'test_hb_sahte'").fetchone()[0]
        self.assertEqual(n, 0)

    def test_04_dogru_sifreli_forward_cihaz_kaydeder(self):
        res = self.client.post(
            "/api/system/heartbeat",
            json={"cihaz_id": "test_hb_dev_ok", "bayi_kodu": BAYI, "bkst_kullanici": USER,
                  "bkst_sifre": encrypt_credential(PASS), "cihaz_adi": "Test PC"},
            headers={"X-Forwarded-From-Client": "true"},
        )
        self.assertEqual(res.status_code, 200)
        row = self._device("test_hb_dev_ok")
        self.assertIsNotNone(row)
        self.assertEqual(row[1], BAYI)

    def test_05_yanlis_sifreli_forward_reddedilir(self):
        self.client.post(
            "/api/system/heartbeat",
            json={"cihaz_id": "test_hb_dev_bad", "bayi_kodu": BAYI, "bkst_kullanici": USER, "bkst_sifre": "yanlis"},
            headers={"X-Forwarded-From-Client": "true"},
        )
        self.assertIsNone(self._device("test_hb_dev_bad"))


if __name__ == "__main__":
    unittest.main()
