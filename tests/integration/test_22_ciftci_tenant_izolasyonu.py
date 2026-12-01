# -*- coding: utf-8 -*-
"""Çiftçi rehberi: iki bayi aynı T.C. ile ayrı kayıt tutabilir, birbirinin kaydını göremez/ezemez."""
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app import app, DB_PATH

TC = "99900000001"
A, B = "test_cf_bayi_a", "test_cf_bayi_b"


class Test22CiftciTenantIzolasyonu(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.client.testing = True
        self._cleanup()

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            conn.execute("DELETE FROM ciftciler WHERE tc_no = ?", (TC,))
            conn.commit()

    def _login(self, bayi):
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = bayi
            sess["dealer_username"] = bayi

    def _kaydet(self, bayi, ad):
        self._login(bayi)
        return self.client.post("/api/ciftciler/kaydet", json={"tc_no": TC, "ad_soyad": ad})

    def test_01_iki_bayi_ayni_tc_ile_ayri_kayit_tutar(self):
        ra = self._kaydet(A, "Ahmet A")
        rb = self._kaydet(B, "Ahmet B")
        self.assertTrue(ra.get_json().get("success"), ra.get_data(as_text=True)[:200])
        self.assertTrue(rb.get_json().get("success"), rb.get_data(as_text=True)[:200])
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            rows = conn.execute("SELECT kullanici_adi, ad_soyad FROM ciftciler WHERE tc_no = ? ORDER BY kullanici_adi", (TC,)).fetchall()
        self.assertEqual(rows, [(A, "AHMET A"), (B, "AHMET B")])

    def test_02_bayi_baskasinin_kaydini_ezemez_ve_goremez(self):
        self._kaydet(A, "Ahmet A")
        self._kaydet(B, "Ahmet B")
        self._kaydet(A, "Ahmet A Yeni")
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            ad_b = conn.execute("SELECT ad_soyad FROM ciftciler WHERE tc_no = ? AND kullanici_adi = ?", (TC, B)).fetchone()[0]
        self.assertEqual(ad_b, "AHMET B")
        self._login(B)
        det = self.client.get(f"/api/ciftciler/detay/{TC}").get_json()
        self.assertEqual(det["ciftci"]["ad_soyad"], "AHMET B")


if __name__ == "__main__":
    unittest.main()
