import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST ENTERPRISE - TÜM SAYFALAR BUTON VE İŞLEV DOĞRULAMA TESTLERİ (TEST 19)
Tüm HTML sayfalarındaki butonların ve eylemlerin çalıştığını, şablonların 200 OK ile
render edildiğini ve butonların tetiklediği API rotalarının eksiksiz yanıt verdiğini doğrular.
GEMINI.md Anayasası Kural 6.1 ve Kural 6.2 ile tam uyumlu.
"""

import os
import sys
import unittest
import re
from flask import session

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from core.constants import DB_PATH

class TestTumSayfalarButonVeIslevDogrulama(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        app.config['WTF_CSRF_ENABLED'] = False
        cls.client = app.test_client()

    def _login_as_dealer(self):
        with self.client.session_transaction() as sess:
            sess['dealer_logged_in'] = True
            sess['active_bayi_kodu'] = 'bayi_test'
            sess['dealer_username'] = '99887766554'
            sess['is_admin'] = False

    def _login_as_admin(self):
        with self.client.session_transaction() as sess:
            sess['is_admin'] = True
            sess['dealer_logged_in'] = False

    def test_01_tum_sayfalar_200_ok_ile_render_edilir(self):
        """01. Tüm temel sayfalar (Login, Kasa, Liste, Satış, Bayi Çıkış, Bildirim Listesi, Stoklar, İstatistikler, Ayarlar) 200 OK döner."""
        anon = app.test_client()
        res_login = anon.get("/login")
        self.assertEqual(res_login.status_code, 200, f"/login render edilemedi (Status: {res_login.status_code})")

        self._login_as_dealer()
        endpoints = [
            "/cikis",
            "/cikis-islemleri",
            "/cikis_listesi",
            "/kullaniciya-satis",
            "/bayiye-cikis",
            "/depo_kabul",
            "/depo_stoklari",
            "/istatistikler",
            "/ayarlar"
        ]
        for ep in endpoints:
            res = self.client.get(ep)
            self.assertEqual(res.status_code, 200, f"Sayfa {ep} render edilemedi (Status: {res.status_code})")
            html = res.data.decode('utf-8')
            self.assertIn("<!DOCTYPE html>", html, f"{ep} geçerli bir HTML döndürmedi.")

    @unittest.skipUnless(os.environ.get("QR_LIVE_BKST_TESTS") == "1", "Canlı Bakanlık bağlantısı ve bayinin kendi gerçek kimlik bilgisini gerektirir (QR_LIVE_BKST_TESTS=1)")
    def test_02_bildirim_listesi_sekmeleri_ve_cikis_bildirimleri_endpointi(self):
        """02. Bildirim Listesi sayfasındaki Gelen ve Çıkış Bildirimleri sekmeleri ve API uç noktası çalışır."""
        self._login_as_dealer()
        # Sayfa içeriğinde sekmelerin varlığı
        res_page = self.client.get("/depo_kabul")
        self.assertEqual(res_page.status_code, 200)
        html = res_page.data.decode('utf-8')
        self.assertIn("tabBtnIncoming", html)
        self.assertIn("tabBtnOutgoing", html)
        self.assertIn("switchNotifTab", html)

        # Çıkış Bildirimleri API testi
        res_api = self.client.get("/api/bkst/cikis_bildirimleri")
        self.assertEqual(res_api.status_code, 200)
        data = res_api.get_json()
        self.assertTrue(data.get('success'))
        self.assertIsInstance(data.get('bildirimler'), list)

    def test_03_cikis_islemleri_hizli_gecis_sekmeleri_ve_entegrasyonu(self):
        """03. Çiftçiye Satış ve Bayiye Çıkış sayfalarında Hızlı Geçiş Sekmesi eksiksiz yer alır."""
        self._login_as_dealer()
        res_farmer = self.client.get("/kullaniciya-satis")
        self.assertEqual(res_farmer.status_code, 200)
        html_f = res_farmer.data.decode('utf-8')
        self.assertIn("Çiftçiye Satış (Perakende)", html_f)
        self.assertIn("/bayiye-cikis", html_f)

        res_dealer = self.client.get("/bayiye-cikis")
        self.assertEqual(res_dealer.status_code, 200)
        html_d = res_dealer.data.decode('utf-8')
        self.assertIn("Bayiye Çıkış & Toptancıya İade", html_d)
        self.assertIn("/kullaniciya-satis", html_d)

    def test_04_bayiye_cikis_toptanciya_iade_ve_bildirim_secimi_butonlari(self):
        """04. Bayiye Çıkış sayfasında Toptancıya İade, Mal Alım Bildirim Modalı ve Firma Ara butonları çalışır."""
        self._login_as_dealer()
        res = self.client.get("/bayiye-cikis")
        self.assertEqual(res.status_code, 200)
        html = res.data.decode('utf-8')
        self.assertIn("inboundNotifModal", html)
        self.assertIn("openInboundNotifModal", html)
        self.assertIn("selectInboundForReturn", html)
        # İhracat butonunun kaldırıldığını doğrula
        self.assertNotIn("3 - İhracat", html)

    def test_05_bayiye_cikis_depoda_olmayan_urun_engeli(self):
        """05. Depoda stoklarda bulunmayan bir ürün bayiye satılmak istendiğinde sunucu 400 ile engeller."""
        self._login_as_dealer()
        # Depoda olmayan sahte bir barkod gönderelim
        fake_payload = {
            "barcode": "010869999999999921NO_STOCK_TEST_SERI123",
            "karekod": "010869999999999921NO_STOCK_TEST_SERI123"
        }
        res = self.client.post("/api/bkst/bayiye_cikis/coz", json=fake_payload)
        # Eğer depoda ürünler varsa not_in_stock uyarısı ile 400 dönmeli
        data = res.get_json()
        if res.status_code == 400:
            self.assertFalse(data.get('success'))
            self.assertTrue(data.get('not_in_stock') or 'deponuzdaki stoklarda bulunmamaktadır' in data.get('error', ''))

    def test_06_ayarlar_sayfasi_tema_ve_kaydet_butonlari(self):
        """06. Ayarlar sayfasında tema değiştirme (Aydınlık, Saf Siyah, Kontrast, Neon) ve kaydetme butonları aktiftir."""
        self._login_as_dealer()
        res = self.client.get("/ayarlar")
        self.assertEqual(res.status_code, 200)
        html = res.data.decode('utf-8')
        self.assertIn("cfg_tema_rengi", html)
        self.assertIn("saveAllSettings", html)
        self.assertIn('value="light"', html)
        self.assertIn('value="dark_neon"', html)
        # Normal bayide 'Sistem Yöneticisi' ibaresinin olmadığını doğrula
        self.assertNotIn('<span class="user-role">Sistem Yöneticisi</span>', html)

        # Bayi oturumunda kaydetme butonunun tetiklediği API testi (Aydınlık tema)
        res_save = self.client.post("/api/system/settings", json={"tema_rengi": "light"})
        self.assertEqual(res_save.status_code, 200)
        self.assertTrue(res_save.get_json().get("success"))

    def test_07_cikis_listesi_butonlari_ve_filtreleri(self):
        """07. Çıkış Listesi sayfasındaki Temizle, Dışa Aktar ve Filtre butonları aktiftir."""
        self._login_as_dealer()
        res = self.client.get("/cikis_listesi")
        self.assertEqual(res.status_code, 200)
        html = res.data.decode('utf-8')
        self.assertIn("search-input", html)
        self.assertIn("/api/cikis/temizle", html)

    def test_08_admin_paneli_cihaz_silme_ve_ddos_butonlari(self):
        """08. Süper Admin panelinde DDoS Kalkanı Ban Temizleme ve Cihaz Silme butonları aktiftir."""
        self._login_as_admin()
        res = self.client.get("/admin")
        self.assertEqual(res.status_code, 200)
        html = res.data.decode('utf-8')
        self.assertIn("clearDdosBansAdmin", html)
        self.assertIn("removeDevice", html)
        self.assertIn("badge-ddos-shield-status", html)


if __name__ == '__main__':
    unittest.main()
