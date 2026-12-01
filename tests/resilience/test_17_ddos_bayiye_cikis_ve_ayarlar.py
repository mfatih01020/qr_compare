import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# -*- coding: utf-8 -*-
"""
Test Paketi 17: DDoS Savunma Kalkanı, Otomatik Paket Algılayıcı, Bayiye Çıkış ve Ayarlar
Bu modül aşağıdaki sistemleri kapsamlı ve dinamik olarak test eder:
1. core.security_shield (Ultra-hızlı DDoS Token-Bucket Limiter, Auth Jail, Whitelist)
2. services.carrier_detector (Palet / Koli / Kutu akıllı otomatik algılama ve açma)
3. /api/bkst/bayiye_cikis/* API uç noktaları
4. /api/system/settings API uç noktası (GET / POST)
5. /bayiye-cikis ve /ayarlar sayfa rotaları
"""
import unittest
import time
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from app import app
from core.security_shield import SecurityShield, get_security_shield
from services.carrier_detector import SmartCarrierDetector
from core.database import DatabaseManager


class TestDDoSProtectionShield(unittest.TestCase):
    """Ultra-hızlı DDoS Savunma Kalkanı Testleri"""

    def setUp(self):
        self.shield = SecurityShield()
        self.shield.set_config(enabled=True, per_minute=20, burst=10, auth_limit=5, block_duration=5)
        self.shield.clear_all_bans()

    def test_01_whitelist_ip_always_allowed(self):
        """Yerel ve dahili ağ IP'leri DDoS kalkanından sınırsız geçebilmelidir"""
        for ip in ["127.0.0.1", "::1", "192.168.1.X", "10.0.0.5"]:
            for _ in range(50):
                allowed, reason, retry_after = self.shield.inspect_request(ip, "/stok-esitleme")
                self.assertTrue(allowed, f"Whitelist IP {ip} engellenmemelidir")
                self.assertIsNone(reason)

    def test_02_external_ip_burst_rate_limiting(self):
        """Harici IP burst limitini aştığında engellenmelidir"""
        ext_ip = "85.105.44.12"
        # İlk 10 istek geçmeli (burst = 10)
        for i in range(10):
            allowed, _, _ = self.shield.inspect_request(ext_ip, "/api/cikis/okut")
            self.assertTrue(allowed, f"{i+1}. istek başarılı olmalıdır")

        # 11. istek engellenmeli
        allowed, reason, retry_after = self.shield.inspect_request(ext_ip, "/api/cikis/okut")
        self.assertFalse(allowed, "Burst limiti aşıldığında istek engellenmelidir")
        self.assertIsNotNone(reason)
        self.assertGreater(retry_after, 0)

    def test_03_auth_endpoint_strict_jail(self):
        """Login rotasında kaba kuvvet denemesi yapan harici IP hapse (jail) atılmalıdır"""
        attacker_ip = "185.220.101.5"
        for _ in range(5):
            self.shield.inspect_request(attacker_ip, "/login")

        # 6. istekte auth jail uygulanmalı
        allowed, reason, retry_after = self.shield.inspect_request(attacker_ip, "/login")
        self.assertFalse(allowed)
        self.assertIsNotNone(reason)
        self.assertTrue("Giris" in reason or "Giriş" in reason)

    def test_04_microsecond_benchmark(self):
        """Kalkan, mikro-saniye seviyesinde çalışmalı ve CPU'ya sıfır ek yük getirmelidir"""
        t0 = time.perf_counter()
        ip = "192.168.1.50"
        iterations = 5000
        for _ in range(iterations):
            self.shield.inspect_request(ip, "/stok-esitleme")
        elapsed = time.perf_counter() - t0
        avg_ms = (elapsed / iterations) * 1000.0

        # İstek başına gecikme 0.05 ms'den (50 mikro-saniye) küçük olmalıdır
        self.assertLess(avg_ms, 0.05, f"Kalkan aşırı yavaş: {avg_ms:.4f} ms/istek")


class TestSmartCarrierDetector(unittest.TestCase):
    """Otomatik Paket ve Taşıyıcı Algılayıcı Testleri (Koli / Palet / Kutu)"""

    def setUp(self):
        self.detector = SmartCarrierDetector()
        self.db = DatabaseManager.get_instance()

    def test_01_detect_pallet_auto_expand(self):
        """Palet barkodu okutulduğunda kullanıcıya sormadan tüm kutular otomatik patlatılmalıdır"""
        with self.db.get_connection() as conn:
            c = conn.cursor()
            c.execute("SELECT palet_no, COUNT(*) as cnt FROM bkst_depo_verileri WHERE palet_no IS NOT NULL AND palet_no != '' GROUP BY palet_no LIMIT 1")
            row = c.fetchone()

        if row and row[0]:
            pallet_code = row[0]
            expected_count = row[1]

            res = self.detector.detect_and_expand(pallet_code)
            self.assertTrue(res["success"])
            self.assertEqual(res["package_type"], "palet")
            self.assertEqual(len(res["items"]), expected_count)
            self.assertGreater(res["count"], 0)

    def test_02_detect_box_koli_auto_expand(self):
        """Koli barkodu okutulduğunda kullanıcıya sormadan koli içindeki kutular otomatik patlatılmalıdır"""
        with self.db.get_connection() as conn:
            c = conn.cursor()
            c.execute("SELECT koli_no, COUNT(*) as cnt FROM bkst_depo_verileri WHERE koli_no IS NOT NULL AND koli_no != '' GROUP BY koli_no LIMIT 1")
            row = c.fetchone()

        if row and row[0]:
            koli_code = row[0]
            expected_count = row[1]

            res = self.detector.detect_and_expand(koli_code)
            self.assertTrue(res["success"])
            self.assertEqual(res["package_type"], "koli")
            self.assertEqual(len(res["items"]), expected_count)

    def test_03_detect_single_unit_qr(self):
        """Tekil kutu veya GS1 karekod okutulduğunda tekil kutu olarak tanınmalıdır"""
        with self.db.get_connection() as conn:
            c = conn.cursor()
            c.execute("SELECT tam_karekod FROM bkst_depo_verileri WHERE tam_karekod IS NOT NULL AND tam_karekod != '' LIMIT 1")
            row = c.fetchone()

        qr_code = row[0] if (row and row[0]) else "010869925824001921TEST999"
        res = self.detector.detect_and_expand(qr_code)
        self.assertTrue(res["success"])
        self.assertIn(res["package_type"], ["kutu", "tekil"])
        self.assertEqual(len(res["items"]), 1)


class TestBayiyeCikisEndpoints(unittest.TestCase):
    """Bayiye Çıkış API Uç Noktaları Testleri"""

    def setUp(self):
        self.client = app.test_client()
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "bayi_1"
            sess["user_name"] = "Yetkili Test Kullanıcı"
            sess["is_admin"] = True

    def test_01_coz_endpoint_with_smart_detector(self):
        """POST /api/bkst/bayiye_cikis/coz uç noktası palet/koli/kutuyu soru sormadan çözmelidir"""
        db = DatabaseManager.get_instance()
        with db.get_connection() as conn:
            c = conn.cursor()
            c.execute("SELECT koli_no FROM bkst_depo_verileri WHERE koli_no IS NOT NULL AND koli_no != '' LIMIT 1")
            row = c.fetchone()
        code = row[0] if row else "00486992582403019536"

        resp = self.client.post("/api/bkst/bayiye_cikis/coz", json={"barcode": code})
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get("success"))
        self.assertIn("items", data)
        self.assertIn("carrier_type", data)

    def test_02_firmalar_list_and_add(self):
        """GET /api/bkst/bayiye_cikis/firmalar bayi listesini getirmeli, POST yeni bayi eklemelidir"""
        # GET testi
        resp = self.client.get("/api/bkst/bayiye_cikis/firmalar?q=tarim")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get("success"))
        self.assertIsInstance(data.get("firmalar"), list)

        # POST testi (Yeni alıcı bayi)
        test_bayi = {
            "gln": "8690001234567",
            "unvan": "TEST ANADOLU TARIM BAYISI",
            "il": "Antalya",
            "ilce": "Serik"
        }
        post_resp = self.client.post("/api/bkst/bayiye_cikis/firmalar", json=test_bayi)
        self.assertEqual(post_resp.status_code, 200)
        post_data = post_resp.get_json()
        self.assertTrue(post_data.get("success"))

    def test_03_gonder_validation(self):
        """POST /api/bkst/bayiye_cikis/gonder zorunlu alanları doğrulamalıdır"""
        # Eksik alan testi
        resp = self.client.post("/api/bkst/bayiye_cikis/gonder", json={})
        self.assertEqual(resp.status_code, 400)
        data = resp.get_json()
        self.assertFalse(data.get("success"))

        # Geçerli alan testi
        valid_payload = {
            "islem_tipi": "satis",
            "alici_gln": "8680001002003",
            "alici_unvan": "Örnek Tarım Kredi Kooperatifi",
            "belge_no": "IRS-2026-0099",
            "belge_tarihi": "2026-10-22",
            "gerekce_kodu": "1",
            "items": [
                {
                    "karekod": "010869925824001921TEST001",
                    "gtin": "08699258240019",
                    "seri_no": "TEST001",
                    "urun_adi": "Test İlaç 500 EC"
                }
            ]
        }
        resp_ok = self.client.post("/api/bkst/bayiye_cikis/gonder", json=valid_payload)
        self.assertEqual(resp_ok.status_code, 200)
        data_ok = resp_ok.get_json()
        self.assertTrue(data_ok.get("success"))
        self.assertEqual(data_ok.get("count"), 1)


class TestSystemSettingsEndpoints(unittest.TestCase):
    """Sistem Ayarları API Uç Noktaları Testleri"""

    def setUp(self):
        self.client = app.test_client()
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "bayi_1"
            sess["user_name"] = "Yetkili Test Kullanıcı"
            sess["is_admin"] = True

    def test_01_get_settings_schema(self):
        """GET /api/system/settings tüm ayar yapılandırmasını eksiksiz döndürmelidir"""
        resp = self.client.get("/api/system/settings")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get("success"))
        settings = data.get("settings", {})
        self.assertIn("ddos_kalkan_aktif", settings)
        self.assertIn("ddos_burst_limit", settings)
        self.assertIn("otomatik_paket_algilama", settings)
        self.assertIn("ses_efekti_aktif", settings)

    def test_02_post_settings_update(self):
        """POST /api/system/settings ayarları güncellemeli ve anında döndürmelidir"""
        new_settings = {
            "ses_efekti_aktif": True,
            "otomatik_paket_algilama": True,
            "ddos_burst_limit": 55,
            "tema_rengi": "dark_neon"
        }
        resp = self.client.post("/api/system/settings", json={"settings": new_settings})
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get("success"))

        # Tekrar oku ve doğrula
        resp2 = self.client.get("/api/system/settings")
        updated = resp2.get_json().get("settings", {})
        self.assertEqual(updated.get("ddos_burst_limit"), 55)


class TestPagesAvailability(unittest.TestCase):
    """Yeni Eklenen Sayfa Rotalarının Erişilebilirlik Testleri"""

    def setUp(self):
        self.client = app.test_client()
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "bayi_1"
            sess["user_name"] = "Yetkili Test Kullanıcı"
            sess["is_admin"] = True

    def test_01_bayiye_cikis_page_renders(self):
        """GET /bayiye-cikis 200 OK ve şablon içeriğini döndürmelidir"""
        resp = self.client.get("/bayiye-cikis")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Bayiye Çıkış", html)
        self.assertIn("fa-truck-ramp-box", html)

    def test_02_ayarlar_page_renders(self):
        """GET /ayarlar 200 OK ve şablon içeriğini döndürmelidir"""
        resp = self.client.get("/ayarlar")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Ayarlar", html)
        self.assertIn("fa-gear", html)

    def test_03_cikis_islemleri_page_renders(self):
        """GET /cikis-islemleri 200 OK ve seçim kartlarını döndürmelidir"""
        resp = self.client.get("/cikis-islemleri")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Çıkış İşlemleri", html)
        self.assertIn("kullaniciya-satis", html)
        self.assertIn("bayiye-cikis", html)


if __name__ == "__main__":
    unittest.main()
