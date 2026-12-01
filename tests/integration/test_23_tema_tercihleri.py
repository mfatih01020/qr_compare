# -*- coding: utf-8 -*-
"""Tema/arayüz tercihleri: bayiye özel saklanır, geçersiz tema varsayılana düşer, tüm sayfalar aynı kaynağı kullanır."""
import os
import re
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app import app, DB_PATH, BASE_DIR

A, B = "test_tema_bayi_a", "test_tema_bayi_b"


class Test23TemaTercihleri(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.client.testing = True
        self._cleanup()

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            conn.execute("DELETE FROM sistem_ayarlari WHERE anahtar LIKE 'tema_rengi__test_tema_%'")
            conn.commit()

    def _login(self, bayi):
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = bayi
            sess["dealer_username"] = bayi

    def test_01_oturumsuz_tema_varsayilan_doner(self):
        with self.client.session_transaction() as sess:
            sess.clear()
        d = self.client.get("/api/system/theme").get_json()
        self.assertEqual(d["tema_rengi"], "dark_neon")
        self.assertFalse(d["authenticated"])

    def test_02_bayi_temasi_digerini_etkilemez(self):
        self._login(A)
        r = self.client.post("/api/system/settings", json={"tema_rengi": "light"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:200])
        self.assertEqual(self.client.get("/api/system/theme").get_json()["tema_rengi"], "light")
        self._login(B)
        self.client.post("/api/system/settings", json={"tema_rengi": "deep_black"})
        self.assertEqual(self.client.get("/api/system/theme").get_json()["tema_rengi"], "deep_black")
        self._login(A)
        self.assertEqual(self.client.get("/api/system/theme").get_json()["tema_rengi"], "light")

    def test_03_gecersiz_tema_varsayilana_normalize_edilir(self):
        self._login(A)
        self.client.post("/api/system/settings", json={"tema_rengi": "resmi"})
        self.assertEqual(self.client.get("/api/system/theme").get_json()["tema_rengi"], "dark_neon")

    def test_04_ayarlar_secenekleri_css_temalariyla_eslesir(self):
        html = open(os.path.join(BASE_DIR, "templates", "ayarlar.html"), encoding="utf-8").read()
        css = open(os.path.join(BASE_DIR, "static", "style.css"), encoding="utf-8").read()
        options = re.findall(r'<option value="([a-z_]+)"', html[html.index('id="cfg_tema_rengi"'):][:1500])
        self.assertGreaterEqual(len(options), 5)
        for opt in options:
            self.assertIn(f'[data-theme="{opt}"]', css, f"CSS'te tanımsız tema: {opt}")

    def test_05_sayfalar_temayi_head_icinde_erken_uygular(self):
        import glob
        for f in glob.glob(os.path.join(BASE_DIR, "templates", "*.html")):
            s = open(f, encoding="utf-8").read()
            if "/static/style.css" in s:
                self.assertIn('localStorage.getItem("app_theme")', s, os.path.basename(f))


    def test_06_ayarlar_sayfasi_yukleyicisi_tanimsiz_degisken_kullanmaz(self):
        """Regresyon: ayarlar.html DOMContentLoaded içinde tanımsız 'payload' ReferenceError verip ayarları hiç yüklemiyordu."""
        html = open(os.path.join(BASE_DIR, "templates", "ayarlar.html"), encoding="utf-8").read()
        i = html.index("document.addEventListener('DOMContentLoaded'")
        blok = html[i:i + 400]
        self.assertNotIn("payload.", blok)
        self.assertIn("loadAllSettings()", blok)

    def test_07_bayiye_cikis_tanimsiz_fonksiyon_cagirmaz(self):
        html = open(os.path.join(BASE_DIR, "templates", "bayiye_cikis.html"), encoding="utf-8").read()
        if "loadFirms()" in html:
            self.assertRegex(html, r"function\s+loadFirms\s*\(")

    def test_08_tema_katmani_tum_temalar_icin_css_icerir(self):
        css = open(os.path.join(BASE_DIR, "static", "style.css"), encoding="utf-8").read()
        self.assertIn("TEMA UYUM KATMANI", css)
        for kural in ('[data-theme="light"] .modal-box', '[data-theme="light"] .stats-kpi-card', ".btn-success"):
            self.assertIn(kural, css)


if __name__ == "__main__":
    unittest.main()
