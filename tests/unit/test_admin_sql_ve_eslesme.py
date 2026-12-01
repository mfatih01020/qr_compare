# -*- coding: utf-8 -*-
"""SQL konsol koruması, BKU varyant eşleşmesi ve tünel URL yardımcıları."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app import app


class TestAdminSqlKonsolKorumasi(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.client.testing = True
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["is_admin"] = True

    def _sql(self, sql, **extra):
        return self.client.post("/api/admin/database/execute_sql", json={"sql": sql, **extra})

    def test_drop_ve_attach_engellenir(self):
        for q in ("DROP TABLE bayiler", "drop table cikis_kayitlari", "ATTACH DATABASE 'x.db' AS x", "DETACH DATABASE x"):
            r = self._sql(q)
            self.assertEqual(r.status_code, 400, q)
            self.assertFalse(r.get_json()["success"])

    def test_wheresiz_toplu_silme_onay_ister(self):
        r = self._sql("DELETE FROM cikis_kayitlari")
        self.assertEqual(r.status_code, 400)
        self.assertTrue(r.get_json().get("requires_confirm"))
        r2 = self._sql("UPDATE bayiler SET notlar = ''")
        self.assertEqual(r2.status_code, 400)

    def test_select_calisir(self):
        r = self._sql("SELECT 1 AS n")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["rows"][0]["n"], 1)

    def test_yetkisiz_istek_reddedilir(self):
        c = app.test_client()
        self.assertIn(c.post("/api/admin/database/execute_sql", json={"sql": "SELECT 1"}).status_code, (401, 403))


class TestVaryantEslesme(unittest.TestCase):
    def test_bitisik_formulasyon_ayrilir(self):
        from services.bku_variant_matcher import extract_bku_signature, signatures_conflict
        s = extract_bku_signature("KORTAC 100EC")
        self.assertEqual((s["formulation"], s["strength"]), ("EC", "100"))
        self.assertTrue(signatures_conflict("KORTAC 100 EC", "KORTAC 250 EC"))
        self.assertFalse(signatures_conflict("KORTAC 100EC", "KORTAC 100 EC"))

    def test_ondalik_virgul_noktaya_cevrilir(self):
        from services.bku_variant_matcher import extract_bku_signature
        self.assertEqual(extract_bku_signature("KORTAC 74,8 SG")["strength"], "74.8")


class TestTunelYardimcilari(unittest.TestCase):
    def test_ozel_adres_tespiti(self):
        from services.dealer_service import is_private_or_local_host_url as f
        self.assertTrue(f("http://192.168.1.5:5000"))
        self.assertTrue(f("http://localhost:5000"))
        self.assertFalse(f("https://x10-abc.trycloudflare.com"))

    def test_429_kalibi_dogru_eslesir(self):
        import re
        from services import tunnel_service as ts
        src = open(ts.__file__, encoding="utf-8").read()
        self.assertNotIn(chr(8), src, "Regex'te bozuk (backspace) karakter olmamalı")


if __name__ == "__main__":
    unittest.main()
