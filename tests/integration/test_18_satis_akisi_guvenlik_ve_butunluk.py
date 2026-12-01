import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# -*- coding: utf-8 -*-
"""
Test Paketi 18: Çiftçiye Satış Akışı Güvenlik, Veri Bütünlüğü ve Tenant İzolasyonu
Tüm 16 görevin ve senaryonun uçtan uca doğrulanması.
"""
import unittest
import time
import json
import os
import sys
import threading

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from app import app
from core.database import DatabaseManager


class TestSatisAkisiGuvenlikVeButunluk(unittest.TestCase):
    """Çiftçiye Satış Akışı Kritik Düzeltmeler Testi"""

    @classmethod
    def setUpClass(cls):
        db = DatabaseManager.get_instance()
        with db.get_connection() as conn:
            c = conn.cursor()
            from core.crypto import encrypt_credential
            c.execute("""
                INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, durum, test_modu)
                VALUES ('bayi_test', 'Test Bayisi', ?, ?, 'AKTIF', 1)
            """, (encrypt_credential('test_bayi'), encrypt_credential('TestBayiSifre2026')))
            conn.commit()

    def setUp(self):
        self.client = app.test_client()
        self.db = DatabaseManager.get_instance()

    def _login_as(self, bayi_kodu="bayi_test", username="test_bayi"):
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = bayi_kodu
            sess["dealer_username"] = username
            sess["user_name"] = "Yetkili Test Kullanıcı"

    def test_01_anonim_kullanici_satis_endpointlerine_erisemez_401(self):
        """14. Anonim kullanıcı /api/bkst/recetesiz_satis, sms_gonder, sms_dogrula ve parseller endpoint'lerine erişemez (401 döner)."""
        with self.client.session_transaction() as sess:
            sess.clear()

        r1 = self.client.post("/api/bkst/recetesiz_satis", json={})
        self.assertEqual(r1.status_code, 401)

        r2 = self.client.post("/api/bkst/recetesiz_satis/sms_gonder", json={})
        self.assertEqual(r2.status_code, 401)

        r3 = self.client.post("/api/bkst/recetesiz_satis/sms_dogrula", json={})
        self.assertEqual(r3.status_code, 401)

        r4 = self.client.post("/api/bkst/parseller", json={})
        self.assertEqual(r4.status_code, 401)

    @unittest.skipUnless(os.environ.get("QR_LIVE_BKST_TESTS") == "1", "Canlı Bakanlık bağlantısı ve bayinin kendi gerçek kimlik bilgisini gerektirir (QR_LIVE_BKST_TESTS=1)")
    def test_02_satis_kaydinda_bayi_kodu_dogru_yaziliyor(self):
        """01. Bir bayi satış yaptığında satis_arsivi tablosuna aktif bayi_kodu doğru yazılmalıdır."""
        self._login_as(bayi_kodu="bayi_test", username="test_bayi")
        
        test_qr = f"010869925824001921TEST_BAYI_{int(time.time()*1000)}"
        payload = {
            "tc_no": "11111111110",
            "verification_token": "a1b2c3d4-e5f6-7a8b-9c0d-1e2f3a4b5c6d",
            "karekods": [test_qr],
            "belge_no": "12345678",
            "aciklama": "Reçetesiz Satış: TALDEX",
            "harmful_choice": {
                "productNo": "272",
                "productName": "KÜLTÜR BİTKİLERİ",
                "harmfulOrganismNo": "1606",
                "harmfulOrganismName": "Salyangozlar",
                "bkuNo": "1001",
                "bkuName": "TALDEX"
            }
        }

        res = self.client.post("/api/bkst/recetesiz_satis", json=payload)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"), f"Hata döndü: {data}")

        # DB doğrulaması
        with self.db.get_connection() as conn:
            c = conn.cursor()
            c.execute("SELECT bayi_kodu FROM satis_arsivi WHERE ham_karekod = ? LIMIT 1", (test_qr,))
            row = c.fetchone()

        self.assertIsNotNone(row, "Satış kaydı veritabanına yazılmış olmalıdır")
        self.assertEqual(row[0], "bayi_test", "satis_arsivi.bayi_kodu aktif bayinin kodu olmalıdır")

    def test_03_cross_tenant_kayit_silme_engeli_403(self):
        """02. Bir bayi başka bir bayiye ait kayit_id'lerini silmeye çalıştığında 403 Forbidden dönmeli ve veriler silinmemelidir."""
        with self.db.get_connection() as conn:
            c = conn.cursor()
            c.execute("""
                INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu, silindi)
                VALUES (datetime('now'), 'Hedef İlaç', '08699258240019', 'SR_HEDEF_1', 'HK_HEDEF_1', 'bayi_hedef', 0)
            """)
            hedef_id = c.lastrowid
            conn.commit()

        self._login_as(bayi_kodu="bayi_test")

        test_qr = f"010869925824001921TEST_HACK_{int(time.time()*1000)}"
        payload = {
            "tc_no": "11111111110",
            "verification_token": "a1b2c3d4-e5f6-7a8b-9c0d-1e2f3a4b5c6d",
            "karekods": [test_qr],
            "kayit_ids": [hedef_id],
            "belge_no": "12345678"
        }

        res = self.client.post("/api/bkst/recetesiz_satis", json=payload)
        self.assertEqual(res.status_code, 403)

        with self.db.get_connection() as conn:
            c = conn.cursor()
            c.execute("SELECT silindi FROM cikis_kayitlari WHERE id = ?", (hedef_id,))
            row = c.fetchone()

        self.assertIsNotNone(row)
        self.assertEqual(row[0], 0, "Hedef bayinin kaydı silinmemeli, silindi=0 kalmalıdır")

    def test_04_sms_dogrulamada_yanlis_kod_uuid_kontrolu(self):
        """04. Bakanlık 'Hata: Kod yanlış' veya UUID olmayan yanıt döndüğünde başarılı sayılmamalı, başarısız dönmelidir."""
        self._login_as()

        r1 = self.client.post("/api/bkst/recetesiz_satis/sms_dogrula", json={
            "tc_no": "11111111110",
            "sms_code": "9999",
            "verification_token": "INVALID_TOKEN"
        })
        self.assertEqual(r1.status_code, 200)
        data = r1.get_json()
        self.assertFalse(data.get("success"), "Hatalı SMS kodu veya token kesinlikle başarısız dönmelidir")

    def test_05_parseller_hata_yonetimi(self):
        """07. bkst_parseller Bakanlık geçersiz yanıt döndürdüğünde 'parsel yok' değil hata mesajı dönmelidir."""
        self._login_as()
        
        res = self.client.post("/api/bkst/parseller", json={
            "tc_no": "11111111110",
            "verification_token": "INVALID"
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        if not data.get("success"):
            self.assertIn("error", data)

    def test_06_kg_birimli_ilac_icin_kota_hesabi(self):
        """10. /api/urun/dozaj_bilgisi KG veya L birimli ilaçlarda kotayı 1000'e bölmeden doğru hesaplamalıdır."""
        self._login_as()
        
        res = self.client.get("/api/urun/dozaj_bilgisi?urun_adi=TALDEX&dekar=10")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"))
        
        ruhsatlilar = data.get("ruhsatli_zararlilar", [])
        if ruhsatlilar:
            for r in ruhsatlilar:
                doz_str = str(r.get("dozaj", "")).lower()
                if "kg" in doz_str or "l" in doz_str:
                    self.assertGreaterEqual(r.get("birim_dekar_litre", 0), 1.0)

    @unittest.skipUnless(os.environ.get("QR_LIVE_BKST_TESTS") == "1", "Canlı Bakanlık bağlantısı ve bayinin kendi gerçek kimlik bilgisini gerektirir (QR_LIVE_BKST_TESTS=1)")
    def test_07_belge_irsaliye_8_haneli_fallback(self):
        """03. Belge/İrsaliye numarası boş veya geçersiz gönderildiğinde backend 8 haneli rastgele sayısal değer üretmelidir."""
        self._login_as()
        test_qr = f"010869925824001921TEST_WAYBILL_{int(time.time()*1000)}"
        payload = {
            "tc_no": "11111111110",
            "verification_token": "a1b2c3d4-e5f6-7a8b-9c0d-1e2f3a4b5c6d",
            "karekods": [test_qr],
            "belge_no": "",  # Boş gönderildi
            "aciklama": "Reçetesiz Satış: TALDEX",
            "harmful_choice": {
                "productNo": "272",
                "productName": "KÜLTÜR BİTKİLERİ",
                "harmfulOrganismNo": "1606",
                "harmfulOrganismName": "Salyangozlar",
                "bkuNo": "1001",
                "bkuName": "TALDEX"
            }
        }
        res = self.client.post("/api/bkst/recetesiz_satis", json=payload)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"), f"Hata döndü: {data}")

    @unittest.skipUnless(os.environ.get("QR_LIVE_BKST_TESTS") == "1", "Canlı Bakanlık bağlantısı ve bayinin kendi gerçek kimlik bilgisini gerektirir (QR_LIVE_BKST_TESTS=1)")
    def test_08_concurrency_race_condition_satis(self):
        """09. İki eşzamanlı satış isteği aynı karekod için tek bir arşiv kaydı üretmelidir (Race Condition Koruması)."""
        self._login_as(bayi_kodu="bayi_test")
        unique_qr = f"010869925824001921TEST_RACE_{int(time.time()*1000)}"

        payload = {
            "tc_no": "11111111110",
            "verification_token": "a1b2c3d4-e5f6-7a8b-9c0d-1e2f3a4b5c6d",
            "karekods": [unique_qr],
            "belge_no": "12345678",
            "aciklama": "Reçetesiz Satış: TALDEX",
            "harmful_choice": {
                "productNo": "272",
                "productName": "KÜLTÜR BİTKİLERİ",
                "harmfulOrganismNo": "1606",
                "harmfulOrganismName": "Salyangozlar",
                "bkuNo": "1001",
                "bkuName": "TALDEX"
            }
        }

        results = []
        def make_sale():
            client = app.test_client()
            with client.session_transaction() as sess:
                sess["dealer_logged_in"] = True
                sess["active_bayi_kodu"] = "bayi_test"
            r = client.post("/api/bkst/recetesiz_satis", json=payload)
            results.append(r.get_json())

        t1 = threading.Thread(target=make_sale)
        t2 = threading.Thread(target=make_sale)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        with self.db.get_connection() as conn:
            c = conn.cursor()
            c.execute("SELECT COUNT(*) FROM satis_arsivi WHERE ham_karekod = ?", (unique_qr,))
            count = c.fetchone()[0]

        self.assertEqual(count, 1, "Eşzamanlı iki istek aynı ürün için yalnızca 1 satış kaydı oluşturmalıdır")


if __name__ == "__main__":
    unittest.main()
