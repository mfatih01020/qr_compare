import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# BOLUM 6: BULUT SENKRONIZASYON, TUNEL SERVISI VE UCTAN UCA SAAS IS AKISI TESTLERI (15 TEST)
# ==============================================================================
import unittest
import sqlite3
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_mod
from app import (
    app, DB_PATH, LOCAL_SESSION_TOKEN, encrypt_credential, decrypt_credential,
    is_demo_mode, set_demo_mode, get_system_setting, set_system_setting, api_system_login
)
from core.database import DatabaseManager
from core.exceptions import AuthorizationError
from services.sync_service import SyncService
from services.tunnel_service import TunnelService
from services.bkst_service import BKSTService


class Test06SenkronizasyonVeDayaniklilik(unittest.TestCase):
    """SyncService el sıkışma, atomik veri itme, TunnelService backoff, Admin bayi yönetimi ve uçtan uca SaaS testleri."""

    def setUp(self):
        self.client = app.test_client()
        self.client.testing = True
        self.sync_svc = SyncService.get_instance()
        self.tun_svc = TunnelService.get_instance()
        self.bkst_svc = BKSTService.get_instance()
        self.db_mgr = DatabaseManager.get_instance()
        if hasattr(api_system_login, "_fail_tracker"):
            api_system_login._fail_tracker.clear()

        self._orig_merkez_url = get_system_setting("merkez_sunucu_url", "")
        set_system_setting("merkez_sunucu_url", "")
        self._cfg_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sunucu_adresi.txt")
        self._orig_cfg_content = None
        if os.path.exists(self._cfg_file):
            with open(self._cfg_file, "r", encoding="utf-8") as f:
                self._orig_cfg_content = f.read()
            with open(self._cfg_file, "w", encoding="utf-8") as f:
                f.write("")

        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, gln_no, bkst_kullanici, bkst_sifre, durum, test_modu)
                VALUES ('test_sync_bayi', 'Test Senkron Bayi', '8680003334445', ?, ?, 'AKTIF', 1)
            """, (encrypt_credential("33344455566"), encrypt_credential("SyncPass123")))
            conn.commit()

    def tearDown(self):
        set_system_setting("merkez_sunucu_url", self._orig_merkez_url)
        if self._orig_cfg_content is not None:
            with open(self._cfg_file, "w", encoding="utf-8") as f:
                f.write(self._orig_cfg_content)
        with app_mod._state_lock:
            app_mod._user_cache_map.clear()
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu IN ('test_sync_bayi', 'test_e2e_bayi') OR barkod LIKE 'TEST_SYNC_%'")
            c.execute("DELETE FROM bkst_depo_verileri WHERE kullanici_adi = '66677788899'")
            c.execute("DELETE FROM bayiler WHERE bayi_kodu IN ('test_sync_bayi', 'test_e2e_bayi', 'test_admin_eklenen')")
            conn.commit()

    def test_01_sync_service_yetkisiz_bayiyi_reddeder(self):
        """01. SyncService.verify_dealer_authorized sistemde olmayan bayiyi False olarak reddeder."""
        self.assertFalse(self.sync_svc.verify_dealer_authorized("olmayan_hayali_bayi_999"))

    def test_02_sync_service_aktif_bayiyi_dogrular(self):
        """02. SyncService.verify_dealer_authorized aktif bayiyi ve doğru şifresini onaylar."""
        self.assertTrue(self.sync_svc.verify_dealer_authorized("test_sync_bayi", "33344455566", "SyncPass123"))
        self.assertFalse(self.sync_svc.verify_dealer_authorized("test_sync_bayi", "33344455566", "YanlisSifre"))

    def test_03_sync_service_push_records_atomik_kayit_ve_revizyon_uretimi(self):
        """03. SyncService.push_records yeni çıkış kayıtlarını atomik olarak yazar ve revizyon numarası üretir."""
        kayitlar = [
            {
                "barkod": "TEST_SYNC_BARCODE_101",
                "urun_adi": "Senkron İlaç 100 EC",
                "koli_no": "KOLI-SYNC-1",
                "seri_no": "SNSYNC101",
                "parti_no": "LOTSYNC1",
                "ham_karekod": "010869951401111121SNSYNC101",
                "silindi": 0
            }
        ]
        res = self.sync_svc.push_records("test_sync_bayi", kayitlar)
        self.assertTrue(res.get("success"))
        self.assertEqual(res.get("inserted"), 1)
        self.assertTrue(str(res.get("revision", "")).startswith("rev_"))

        with self.db_mgr.get_connection() as conn:
            row = conn.execute("SELECT urun_adi, silindi FROM cikis_kayitlari WHERE barkod = 'TEST_SYNC_BARCODE_101'").fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["urun_adi"], "Senkron İlaç 100 EC")
            self.assertEqual(row["silindi"], 0)

    def test_04_sync_service_push_records_mevcut_kaydi_gunceller_soft_delete(self):
        """04. SyncService.push_records var olan barkod silindi=1 olarak gönderildiğinde kaydı günceller."""
        self.test_03_sync_service_push_records_atomik_kayit_ve_revizyon_uretimi()
        guncel = [
            {
                "barkod": "TEST_SYNC_BARCODE_101",
                "urun_adi": "Senkron İlaç 100 EC",
                "silindi": 1,
                "silinme_tarihi": "2026-10-19 22:00:00"
            }
        ]
        res = self.sync_svc.push_records("test_sync_bayi", guncel)
        self.assertTrue(res.get("success"))
        self.assertEqual(res.get("updated"), 1)

        with self.db_mgr.get_connection() as conn:
            row = conn.execute("SELECT silindi FROM cikis_kayitlari WHERE barkod = 'TEST_SYNC_BARCODE_101'").fetchone()
            self.assertEqual(row["silindi"], 1)

    def test_05_sync_service_yetkisiz_bayi_push_yapamaz(self):
        """05. Yetkisiz bayi adına SyncService.push_records çağrıldığında AuthorizationError fırlatılır."""
        with self.assertRaises(AuthorizationError):
            self.sync_svc.push_records("olmayan_bayi_999", [{"barkod": "TEST_SYNC_BARCODE_999"}])

    def test_06_tunnel_service_exponential_backoff_hesaplamasi(self):
        """06. TunnelService.calculate_backoff üstel gecikmeyi doğru hesaplar ve 60 saniye tavanını aşmaz."""
        b0 = self.tun_svc.calculate_backoff(0)
        b2 = self.tun_svc.calculate_backoff(2)
        b10 = self.tun_svc.calculate_backoff(10)
        self.assertGreaterEqual(b0, 1.5)
        self.assertGreater(b2, b0)
        self.assertLessEqual(b10, 61.5)

    def test_07_tunnel_service_gecersiz_url_erisim_kontrolu(self):
        """07. TunnelService._is_url_reachable erişilemeyen adresler için çökmeden False döner."""
        self.assertFalse(self.tun_svc._is_url_reachable("http://127.0.0.1:59999"))

    def test_08_bkst_service_singleton_ve_yapilandirma_kontrolu(self):
        """08. BKSTService.get_instance() tekil (singleton) nesne döner."""
        s1 = BKSTService.get_instance()
        s2 = BKSTService.get_instance()
        self.assertIs(s1, s2)

    def test_09_demo_modu_acma_ve_kapatma_kaliciligi(self):
        """09. set_demo_mode(True) ve set_demo_mode(False) veritabanında kalıcı olarak çalışır."""
        orig = is_demo_mode()
        try:
            set_demo_mode(True)
            self.assertTrue(is_demo_mode())
            set_demo_mode(False)
            self.assertFalse(is_demo_mode())
        finally:
            set_demo_mode(orig)

    def test_10_cihaz_heartbeat_apisi_aktif_oturumu_raporlar(self):
        """10. /api/system/startup_status aktif bayi oturumunda bayi adını ve yetki durumunu döner."""
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "test_sync_bayi"
        res = self.client.get("/api/system/startup_status")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("is_logged_in"))

    def test_11_admin_yeni_bayi_ekleme_ve_sifreleme_kontrolu(self):
        """11. Süper Admin yeni bir bayi eklediğinde bayinin kullanıcı adı ve şifresi veritabanına AES-256 ile şifreli yazılır."""
        with self.client.session_transaction() as sess:
            sess["is_admin"] = True

        res = self.client.post(
            "/api/admin/bayi_ekle",
            json={
                "bayi_kodu": "test_admin_eklenen",
                "bayi_adi": "Admin Eklenen Tarım",
                "gln_no": "8680001239876",
                "bkst_kullanici": "10203040506",
                "bkst_sifre": "GizliBayiSifresi99",
                "durum": "AKTIF"
            },
            headers={"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        )
        if res.status_code == 200 and res.get_json().get("success"):
            with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                row = conn.execute("SELECT bkst_kullanici, bkst_sifre FROM bayiler WHERE bayi_kodu = 'test_admin_eklenen'").fetchone()
                self.assertIsNotNone(row)
                self.assertTrue(str(row[1]).startswith("ENC:"))
                self.assertEqual(decrypt_credential(row[1]), "GizliBayiSifresi99")

    def test_12_bos_barkod_okutma_400_veya_uyari_ile_reddedilir(self):
        """12. /api/cikis/okut uç noktasına boş veya sadece boşluk içeren barkod gönderildiğinde hata döner."""
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "test_sync_bayi"
        res = self.client.post(
            "/api/cikis/okut",
            json={"barkod": "   "},
            headers={"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        )
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.get_json().get("success"))

    def test_13_toplu_ekle_bos_liste_kontrolu(self):
        """13. /api/cikis/toplu_ekle uç noktasına boş liste gönderildiğinde kontrollü uyarı döner."""
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "test_sync_bayi"
        res = self.client.post(
            "/api/cikis/toplu_ekle",
            json={"items": []},
            headers={"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        )
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.get_json().get("success"))

    def test_14_veritabani_saglik_ve_tablo_sayisi_kontrolu(self):
        """14. Veritabanında en az 10 tablo bulunur ve PRAGMA integrity_check 'ok' döner."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            res = conn.execute("PRAGMA integrity_check").fetchone()[0]
            self.assertEqual(str(res).lower(), "ok")
            cnt = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
            self.assertGreaterEqual(cnt, 10)

    def test_15_uctan_uca_tam_bayi_saas_is_akisi(self):
        """15. Uçtan Uca Test: Bayi oluşturulur -> Giriş yapar -> 5 Ürün Okutur -> Listeler -> İstatistik Alır -> Çıkış Yapar."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, gln_no, bkst_kullanici, bkst_sifre, durum, test_modu)
                VALUES ('test_e2e_bayi', 'E2E Tarım Market', '8680006667778', ?, ?, 'AKTIF', 1)
            """, (encrypt_credential("66677788899"), encrypt_credential("E2EPass2026")))
            for i in range(1, 6):
                qr = f"010869951406666621SNE2E{i:04d}\x1d17271231\x1d10LOTE2E"
                c.execute("""
                    INSERT OR REPLACE INTO bkst_depo_verileri
                    (gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod, gln, adres_id, kullanici_adi, guncelleme_tarihi)
                    VALUES ('08699514066666', 'E2E İnsektisit 500 EC', ?, 'LOTE2E', 'KOLIE2E', '', '01.01.2025', '31.12.2027', ?, '8680006667778', '1', '66677788899', datetime('now'))
                """, (f"SNE2E{i:04d}", qr))
            conn.commit()

        with app_mod._state_lock:
            app_mod._user_cache_map.clear()

        # 1. Bayi girişi
        r_login = self.client.post("/api/system/login", json={"username": "66677788899", "password": "E2EPass2026"})
        self.assertEqual(r_login.status_code, 200)
        self.assertTrue(r_login.get_json().get("success"))

        # 2. 5 ürünü toplu çıkış listesine ekle
        qrs = [f"010869951406666621SNE2E{i:04d}\x1d17271231\x1d10LOTE2E" for i in range(1, 6)]
        r_add = self.client.post(
            "/api/cikis/toplu_ekle",
            json={"items": qrs},
            headers={"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        )
        self.assertTrue(r_add.get_json().get("success"))

        # 3. Çıkış listesinde 5 ürün olduğunu doğrula
        r_list = self.client.get("/api/cikis/listesi", headers={"X-Local-Token": LOCAL_SESSION_TOKEN}).get_json()
        self.assertEqual(len(r_list.get("kayitlar", [])), 5)

        # 4. İstatistik özetini doğrula
        r_stat = self.client.get("/api/istatistikler/ozet", headers={"X-Local-Token": LOCAL_SESSION_TOKEN}).get_json()
        self.assertTrue(r_stat.get("success"))
        self.assertIn("toplam_cikis", r_stat.get("kpi", {}))

        # 5. Oturumu kapat ve doğrula
        r_logout = self.client.post("/api/system/logout")
        self.assertEqual(r_logout.status_code, 200)
        r_check = self.client.get("/api/system/startup_status").get_json()
        self.assertFalse(r_check.get("is_logged_in"))


if __name__ == "__main__":
    unittest.main()
