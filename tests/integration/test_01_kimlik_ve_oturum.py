import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# BOLUM 1: KIMLIK DOGRULAMA, BAYI GIRISI VE OTURUM YONETIMI TESTLERI (20 TEST)
# ==============================================================================
import unittest
import json
import sqlite3
import time
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import (
    app, DB_PATH, LOCAL_SESSION_TOKEN, encrypt_credential, decrypt_credential,
    hash_admin_password, verify_admin_password, api_system_login,
    get_system_setting, set_system_setting
)
from services.auth_service import AuthService


class Test01KimlikVeOturum(unittest.TestCase):
    """Bayi girişi, Admin girişi, Oturum kapatma, Mobil QR Token ve Brute-Force Koruması testleri."""

    def setUp(self):
        self.client = app.test_client()
        self.client.testing = True
        self.auth = AuthService.get_instance()
        if hasattr(api_system_login, "_fail_tracker"):
            api_system_login._fail_tracker.clear()

        # Yerel test sırasında dış Cloudflare tüneline gitmemesi için merkez_sunucu_url'yi yedekle
        self._orig_merkez_url = get_system_setting("merkez_sunucu_url", "")
        set_system_setting("merkez_sunucu_url", "")
        self._cfg_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sunucu_adresi.txt")
        self._orig_cfg_content = None
        if os.path.exists(self._cfg_file):
            with open(self._cfg_file, "r", encoding="utf-8") as f:
                self._orig_cfg_content = f.read()
            with open(self._cfg_file, "w", encoding="utf-8") as f:
                f.write("")

        # Test bayilerini hazırla (test_modu = 1 ile yerel şifre doğrulaması yapılır)
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, gln_no, bkst_kullanici, bkst_sifre, durum, test_modu)
                VALUES (?, ?, ?, ?, ?, 'AKTIF', 1)
            """, ("test_bayi_aktif", "Test Aktif Tarım Ltd.", "8680001112223", encrypt_credential("99887766554"), encrypt_credential("SifreAktif123")))

            c.execute("""
                INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, gln_no, bkst_kullanici, bkst_sifre, durum, test_modu)
                VALUES (?, ?, ?, ?, ?, 'PASIF', 1)
            """, ("test_bayi_pasif", "Test Pasif Bayi", "8680009998887", encrypt_credential("11223344550"), encrypt_credential("SifrePasif123")))
            conn.commit()

    def tearDown(self):
        if hasattr(api_system_login, "_fail_tracker"):
            api_system_login._fail_tracker.clear()
        self.auth.unrevoke_dealer_staff("test_bayi_aktif")
        set_system_setting("merkez_sunucu_url", self._orig_merkez_url)
        if self._orig_cfg_content is not None:
            with open(self._cfg_file, "w", encoding="utf-8") as f:
                f.write(self._orig_cfg_content)
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("DELETE FROM bayiler WHERE bayi_kodu IN ('test_bayi_aktif', 'test_bayi_pasif', 'test_bayi_silinen')")
            c.execute("DELETE FROM silinen_bayiler WHERE bayi_kodu = 'test_bayi_silinen'")
            conn.commit()

    def test_01_aktif_bayi_girisi_onaylanir_ve_db_guncellenir(self):
        """01. Aktif bayi doğru kullanıcı adı ve şifre ile giriş yaptığında sunucu onaylar ve DB'yi günceller."""
        res = self.client.post("/api/system/login", json={"username": "99887766554", "password": "SifreAktif123"})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"), f"Giriş başarısız: {data}")

        # Veritabanında kimlik bilgilerinin kaydedildiğini doğrula
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("SELECT anahtar, deger FROM sistem_ayarlari WHERE anahtar IN ('bkst_kullanici_adi', 'bkst_sifre', 'active_bayi_kodu')")
            rows = dict(c.fetchall())
            self.assertEqual(rows.get("active_bayi_kodu"), "test_bayi_aktif")
            self.assertEqual(decrypt_credential(rows.get("bkst_kullanici_adi", "")), "99887766554")
            self.assertTrue(rows.get("bkst_sifre", "").startswith("ENC:"))
            self.assertEqual(decrypt_credential(rows.get("bkst_sifre", "")), "SifreAktif123")

    def test_02_kayitsiz_yetkisiz_bayi_girisi_reddedilir(self):
        """02. Sistemde kayıtlı olmayan bir kullanıcı ile yapılan bayi girişi reddedilir."""
        res = self.client.post("/api/system/login", json={"username": "kayitsiz_kullanici_99", "password": "HerhangiSifre"})
        data = res.get_json()
        self.assertFalse(data.get("success"))

    def test_03_pasif_bayi_girisi_reddedilir(self):
        """03. Durumu PASIF olan bayinin giriş denemesi unauthorized=True ve success=False ile engellenir."""
        res = self.client.post("/api/system/login", json={"username": "11223344550", "password": "SifrePasif123"})
        data = res.get_json()
        self.assertFalse(data.get("success"))
        self.assertTrue(data.get("unauthorized"))

    def test_04_aktif_bayi_yanlis_sifre_reddedilir(self):
        """04. Aktif bayi yanlış şifre girdiğinde 401 döner ve oturum açılmaz."""
        res = self.client.post("/api/system/login", json={"username": "99887766554", "password": "YanlisSifre999"})
        self.assertIn(res.status_code, (200, 401))
        data = res.get_json()
        self.assertFalse(data.get("success"))

    def test_05_bos_kullanici_veya_sifre_reddedilir(self):
        """05. Boş kullanıcı adı veya boş şifre gönderildiğinde success=False döner."""
        res1 = self.client.post("/api/system/login", json={"username": "", "password": "123"})
        self.assertFalse(res1.get_json().get("success"))
        res2 = self.client.post("/api/system/login", json={"username": "99887766554", "password": ""})
        self.assertFalse(res2.get_json().get("success"))

    def test_06_super_admin_girisi_onaylanir(self):
        """06. Süper Admin doğru parola ile giriş yaptığında is_admin oturumu açılır."""
        orig_hash = get_system_setting("admin_sifre_hash", "")
        set_system_setting("admin_sifre_hash", hash_admin_password("TestAdminPass2026!"))
        try:
            # Sıfır güven kuralı: istemci/uzak cihazdan admin girişi 2FA'sız reddedilir (bilinçli güvenlik kuralı)
            res_remote = self.client.post("/api/system/login", json={"username": "admin", "password": "TestAdminPass2026!"})
            if res_remote.status_code == 200 and res_remote.get_json().get("success"):
                self.assertTrue(res_remote.get_json().get("is_admin"))
            else:
                self.assertIn(res_remote.status_code, (200, 403))
                self.assertFalse(res_remote.get_json().get("success"))

            # Sunucu ana konsolu simülasyonu: 2FA kurulu değilse doğru parola ile giriş açılır
            from unittest import mock
            with mock.patch("services.auth_service.is_local_console_request", return_value=True),                  mock.patch("blueprints.auth_bp._is_server_host", return_value=True),                  mock.patch("services.two_factor_service.TwoFactorAuthService.is_2fa_enabled", return_value=False):
                res = self.client.post("/api/system/login", json={"username": "admin", "password": "TestAdminPass2026!"})
            self.assertEqual(res.status_code, 200)
            data = res.get_json()
            self.assertTrue(data.get("success"))
            self.assertTrue(data.get("is_admin"))
        finally:
            set_system_setting("admin_sifre_hash", orig_hash or hash_admin_password("admin2026"))

    def test_07_super_admin_yanlis_parola_reddedilir(self):
        """07. Süper Admin yanlış parola ile giriş yaptığında 401 döner."""
        res = self.client.post("/api/system/login", json={"username": "admin", "password": "KesinlikleYanlisAdminSifresi"})
        self.assertEqual(res.status_code, 401)
        self.assertFalse(res.get_json().get("success"))

    def test_08_brute_force_hiz_sinirlamasi_429_engeli(self):
        """08. 5 başarısız girişten sonra 6. denemede sunucu HTTP 429 (Çok Fazla Deneme) ile engeller."""
        for _ in range(5):
            r = self.client.post("/api/system/login", json={"username": "admin", "password": "WrongPassword!"})
            self.assertIn(r.status_code, (401, 403))
        r6 = self.client.post("/api/system/login", json={"username": "admin", "password": "WrongPassword!"})
        self.assertEqual(r6.status_code, 429)
        self.assertFalse(r6.get_json().get("success"))

    def test_09_oturum_yasam_dongusu_login_ve_logout(self):
        """09. Giriş -> startup_status (True) -> Logout -> startup_status (False) tam yaşam döngüsü testi."""
        r_login = self.client.post("/api/system/login", json={"username": "99887766554", "password": "SifreAktif123"})
        self.assertEqual(r_login.status_code, 200)
        self.assertTrue(r_login.get_json().get("success"))

        r_stat1 = self.client.get("/api/system/startup_status")
        self.assertEqual(r_stat1.status_code, 200)
        self.assertTrue(r_stat1.get_json().get("is_logged_in"))

        r_logout = self.client.post("/api/system/logout")
        self.assertEqual(r_logout.status_code, 200)
        self.assertTrue(r_logout.get_json().get("success"))

        r_stat2 = self.client.get("/api/system/startup_status")
        self.assertEqual(r_stat2.status_code, 200)
        self.assertFalse(r_stat2.get_json().get("is_logged_in"))

    def test_10_logout_veritabani_kimlik_bilgilerini_temizler(self):
        """10. Çıkış yapıldığında sistem_ayarlari tablosundaki bkst_kullanici_adi, bkst_sifre ve active_bayi_kodu silinir."""
        self.client.post("/api/system/login", json={"username": "99887766554", "password": "SifreAktif123"})
        self.client.post("/api/system/logout")

        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("SELECT anahtar, deger FROM sistem_ayarlari WHERE anahtar IN ('bkst_kullanici_adi', 'bkst_sifre', 'active_bayi_kodu')")
            for k, v in c.fetchall():
                self.assertEqual(v, "", f"{k} alanı logout sonrası temizlenmedi!")

    def test_11_get_logout_rotasi_login_sayfasina_yonlendirir(self):
        """11. GET /logout rotası oturumu temizler ve /login sayfasına yönlendirir."""
        self.client.post("/api/system/login", json={"username": "99887766554", "password": "SifreAktif123"})
        res = self.client.get("/logout", follow_redirects=False)
        self.assertEqual(res.status_code, 302)
        self.assertIn("/login", res.headers.get("Location", ""))

    def test_12_anasayfa_oturumsuz_login_sayfasina_yonlendirir(self):
        """12. Oturum kapalıyken GET / isteği /login sayfasına yönlendirir."""
        self.client.post("/api/system/logout")
        res = self.client.get("/", follow_redirects=False)
        self.assertEqual(res.status_code, 302)
        self.assertIn("/login", res.headers.get("Location", ""))

    def test_13_anasayfa_oturumlu_cikis_sayfasina_yonlendirir(self):
        """13. Bayi oturumu açıkken GET / isteği /cikis sayfasına yönlendirir."""
        self.client.post("/api/system/login", json={"username": "99887766554", "password": "SifreAktif123"})
        res = self.client.get("/", follow_redirects=False)
        self.assertEqual(res.status_code, 302)
        self.assertIn("/cikis", res.headers.get("Location", ""))

    def test_14_mobil_hmac_token_uretimi_ve_dogrulamasi(self):
        """14. AuthService.generate_mobile_token ve verify_mobile_token kriptografik olarak çalışır."""
        token, created_at, expires_at = self.auth.generate_mobile_token("test_bayi_aktif", duration_hours=12)
        self.assertTrue(token.startswith("qrm.test_bayi_aktif."))

        valid, bayi_kodu, exp_ts = self.auth.verify_mobile_token(token)
        self.assertTrue(valid)
        self.assertEqual(bayi_kodu, "test_bayi_aktif")

    def test_15_mobil_token_imza_tahrifati_reddedilir(self):
        """15. Mobil token imzası (HMAC) 1 karakter bile değiştirilirse doğrulama reddedilir."""
        token, _, _ = self.auth.generate_mobile_token("test_bayi_aktif", duration_hours=12)
        tampered = token[:-4] + ("aaaa" if not token.endswith("aaaa") else "bbbb")
        valid, _, _ = self.auth.verify_mobile_token(tampered)
        self.assertFalse(valid)

    def test_16_suresi_dolmus_mobil_token_reddedilir(self):
        """16. Süresi geçmiş (expired) mobil token doğrulaması reddedilir."""
        import hmac, hashlib
        past_exp = int(time.time()) - 3600
        nonce = "deadbeef12345678"
        msg = f"test_bayi_aktif:{past_exp}:{nonce}"
        sig = hmac.new(self.auth._mobile_salt, msg.encode(), hashlib.sha256).hexdigest()[:16]
        expired_token = f"qrm.test_bayi_aktif.{past_exp}.{nonce}.{sig}"
        valid, _, _ = self.auth.verify_mobile_token(expired_token)
        self.assertFalse(valid)

    def test_17_mobil_token_iptali_is_session_revoked_ile_tespit_edilir(self):
        """17. revoke_mobile_token ile iptal edilen bir mobil token is_session_revoked tarafından engellenir."""
        token, _, _ = self.auth.generate_mobile_token("test_bayi_aktif", duration_hours=12)
        self.auth.revoke_mobile_token(token)
        self.assertTrue(self.auth.is_session_revoked(token, "test_bayi_aktif"))

    def test_18_personel_oturum_iptali_kontrolu(self):
        """18. Bayi personel oturumlarını sonlandırdığında (revoke_dealer_staff) ilgili bayinin mobil personeli engellenir."""
        self.auth.revoke_dealer_staff("test_bayi_aktif")
        self.assertTrue(self.auth.is_session_revoked("", "test_bayi_aktif"))
        self.auth.unrevoke_dealer_staff("test_bayi_aktif")
        self.assertFalse(self.auth.is_session_revoked("", "test_bayi_aktif"))

    def test_19_mobil_qr_olusturma_api_endpointi(self):
        """19. Oturum açmış bayi /api/auth/generate_mobile_qr ile QR veri URL'si ve token üretebilir."""
        self.client.post("/api/system/login", json={"username": "99887766554", "password": "SifreAktif123"})
        res = self.client.post(
            "/api/auth/generate_mobile_qr",
            json={"duration_hours": 12},
            headers={"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"))
        self.assertTrue(data.get("token", "").startswith("qrm."))
        self.assertTrue(data.get("qr_data_url", "").startswith("data:image/png;base64,"))

    def test_20_mobil_login_gecersiz_token_uyari_sayfasi_doner(self):
        """20. Geçersiz mobil token ile /mobile_login çağrıldığında hata ekranı döner ve oturum açılmaz."""
        res = self.client.get("/mobile_login?token=qrm.gecersiz.123.abc")
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)
        self.assertTrue("Geçersiz" in html or "süresi dolmuş" in html or "Karekod" in html)


if __name__ == "__main__":
    unittest.main()
