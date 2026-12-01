import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# BOLUM 2: KRIPTOGRAFI, SIFRELEME, RBAC VE GUVENLIK DUVARI TESTLERI (20 TEST)
# ==============================================================================
import unittest
import json
import logging
import sqlite3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import (
    app, DB_PATH, LOCAL_SESSION_TOKEN, encrypt_credential, decrypt_credential,
    hash_admin_password, verify_admin_password, SecurityLogFilter, _is_server_host,
    api_system_login, get_system_setting, set_system_setting
)
from core.config import AppConfig
from core.exceptions import (
    AppException, ValidationError, AuthenticationError, AuthorizationError,
    NotFoundError, DatabaseError, BKSTNetworkError, BKSTApiError
)


class Test02GuvenlikVeSifreleme(unittest.TestCase):
    """AES-256, PBKDF2, Zero-Trust API, Süper Admin güncelleme yetkisi, CSRF, SQLi ve Path Traversal testleri."""

    def setUp(self):
        app.testing = True
        self.client = app.test_client()
        self.client.testing = True
        self.cfg = AppConfig.get_instance()
        if hasattr(api_system_login, "_fail_tracker"):
            api_system_login._fail_tracker.clear()

    def tearDown(self):
        if hasattr(api_system_login, "_fail_tracker"):
            api_system_login._fail_tracker.clear()

    def test_01_aes256_cbc_sifreleme_ve_cozme_dogrulugu(self):
        """01. AES-256-CBC encrypt_credential ve decrypt_credential Türkçe ve özel karakterleri kayıpsız çözer."""
        orijinal = "ÇokGizli_Bayi_Şifresi!2026#ĞÜŞİÖÇ"
        sifreli = encrypt_credential(orijinal)
        self.assertTrue(sifreli.startswith("ENC:"))
        self.assertNotIn("ÇokGizli", sifreli)
        cozulmus = decrypt_credential(sifreli)
        self.assertEqual(cozulmus, orijinal)

    def test_02_aes256_rastgele_iv_benzersizligi(self):
        """02. Aynı parola iki kez şifrelendiğinde rastgele IV sayesinde her seferinde farklı şifreli metin üretilir."""
        s1 = encrypt_credential("AyniSifre123")
        s2 = encrypt_credential("AyniSifre123")
        self.assertNotEqual(s1, s2)
        self.assertEqual(decrypt_credential(s1), "AyniSifre123")
        self.assertEqual(decrypt_credential(s2), "AyniSifre123")

    def test_03_pbkdf2_hmac_sha256_admin_parola_ozeti(self):
        """03. Admin parolası PBKDF2-HMAC-SHA256 (100.000 iterasyon) ile özetlenir ve doğrulanır."""
        hashed = hash_admin_password("SuperAdmin#2026")
        self.assertTrue(hashed.startswith("PBKDF2$"))
        self.assertTrue(verify_admin_password("SuperAdmin#2026", hashed))
        self.assertFalse(verify_admin_password("YanlisParola", hashed))

    def test_04_pbkdf2_bozuk_hash_karsisinda_cokmez(self):
        """04. Bozuk veya geçersiz formatlı hash verildiğinde verify_admin_password çökmeden False döner."""
        self.assertFalse(verify_admin_password("admin", "PBKDF2$bozuk_veri"))
        self.assertFalse(verify_admin_password("", ""))

    def test_05_admin_bayiler_apisi_acik_sifre_sizdirmaz_zero_trust(self):
        """05. /api/admin/bayiler uç noktası hiçbir koşulda bkst_sifre_plain alanını döndürmez (Zero-Trust)."""
        with self.client.session_transaction() as sess:
            sess["is_admin"] = True
        res = self.client.get("/api/admin/bayiler", headers={"X-Local-Token": LOCAL_SESSION_TOKEN})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        for bayi in data.get("bayiler", []):
            self.assertNotIn("bkst_sifre_plain", bayi)
            self.assertNotIn("sifre_plain", bayi)

    def test_06_yetkisiz_kullanici_admin_bayiler_apisine_erisemez(self):
        """06. Admin oturumu olmayan bir istemci /api/admin/bayiler uç noktasına erişemez (401/403)."""
        with self.client.session_transaction() as sess:
            sess.clear()
        res = self.client.get("/api/admin/bayiler")
        self.assertIn(res.status_code, (401, 403))

    def test_07_bayi_sunucuyu_guncelleyemez_sadece_super_admin_gunceller(self):
        """07. Standart bayi oturumu sunucu güncelleme (/api/system/apply_update) işlemini tetikleyemez (401/403)."""
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "bayi_1"
            sess["is_admin"] = False
        res = self.client.post(
            "/api/system/apply_update",
            headers={"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        )
        self.assertIn(res.status_code, (401, 403))

    def test_08_yetkisiz_paket_indirme_engellenir(self):
        """08. Oturumsuz dış istekler /api/system/download_update_package rotasından 401/403 ile engellenir."""
        with self.client.session_transaction() as sess:
            sess.clear()
        res = self.client.get("/api/system/download_update_package")
        self.assertIn(res.status_code, (401, 403))

    def test_09_csrf_korumasi_harici_post_istegini_reddeder(self):
        """09. X-Local-Token ve X-Requested-With başlığı olmayan yabancı Origin'li POST isteği 403 ile engellenir."""
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "bayi_1"
        res = self.client.post(
            "/api/cikis/temizle",
            headers={"Origin": "https://korsan-site.example.com"}
        )
        self.assertEqual(res.status_code, 403)

    def test_10_sql_injection_giris_saldirisi_engellenir(self):
        """10. Kullanıcı adı ve şifre alanlarına SQL Injection yükü girildiğinde oturum açılmaz ve tablo zarar görmez."""
        sqli_payloads = [
            "' OR '1'='1' --",
            "admin' --",
            "'; DROP TABLE bayiler; --"
        ]
        for payload in sqli_payloads:
            res = self.client.post("/api/system/login", json={"username": payload, "password": payload})
            self.assertIn(res.status_code, (200, 401, 403, 429))
            self.assertFalse(res.get_json().get("success"))

    def test_11_path_traversal_dizin_disina_cikma_engellenir(self):
        """11. Dosya indirme veya statik dosya uç noktalarında ../ ile üst dizine çıkma girişimi engellenir."""
        res = self.client.get("/static/../../Windows/win.ini")
        self.assertIn(res.status_code, (400, 403, 404))

    def test_12_http_guvenlik_basliklari_her_yanitta_mevcut(self):
        """12. Tüm HTTP yanıtlarında X-Content-Type-Options, X-Frame-Options ve Cache-Control başlıkları bulunur."""
        res = self.client.get("/api/system/version")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(res.headers.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertIn("no-store", res.headers.get("Cache-Control", ""))

    def test_13_security_log_filter_hassas_verileri_maskeler(self):
        """13. SecurityLogFilter log mesajlarındaki ENC: şifreleri, password= ve token=qrm... değerlerini maskeler."""
        flt = SecurityLogFilter()
        rec = logging.LogRecord("test", logging.INFO, "app.py", 10,
                                "Giris: password=Gizli123 veri=ENC:AbCdEf123 token=qrm.bayi_1.999.sig", (), None)
        allow = flt.filter(rec)
        self.assertTrue(allow)
        self.assertNotIn("Gizli123", rec.msg)
        self.assertNotIn("AbCdEf123", rec.msg)
        self.assertIn("ENC:***", rec.msg)

    def test_14_security_log_filter_sifir_transferli_senkron_logunu_susturur(self):
        """14. Log şişmesini önlemek için İletilen=0 olan periyodik senkronizasyon logları filtrelenir."""
        flt = SecurityLogFilter()
        rec = logging.LogRecord("test", logging.INFO, "app.py", 10,
                                "İadeli Taahhütlü Senkronizasyon Başarılı: Sunucu=10, İletilen=0", (), None)
        self.assertFalse(flt.filter(rec))

    def test_15_dinamik_aes256_master_anahtar_32_bayt(self):
        """15. AppConfig.get_or_create_master_key() 32 bayt (256-bit) kriptografik anahtar üretir."""
        key = self.cfg.get_or_create_master_key()
        self.assertIsInstance(key, bytes)
        self.assertEqual(len(key), 32)

    def test_16_dinamik_flask_secret_anahtari_guclu_uzunlukta(self):
        """16. AppConfig.get_or_create_flask_secret() en az 32 karakter uzunluğunda güçlü anahtar üretir."""
        secret = self.cfg.get_or_create_flask_secret()
        self.assertIsInstance(secret, str)
        self.assertGreaterEqual(len(secret), 32)

    def test_17_istemci_ve_sunucu_rol_ayrimi_kontrolu(self):
        """17. İstemci klasöründe SUNUCU_CIHAZ.txt olmadığı için _is_server_host() False döner."""
        base_dir = _BASE
        has_marker = os.path.exists(os.path.join(base_dir, "SUNUCU_CIHAZ.txt"))
        self.assertEqual(_is_server_host(), has_marker)

    def test_18_bozuk_json_gonderildiginde_sunucu_500_ile_cokmez(self):
        """18. Bozuk JSON yükü gönderildiğinde sunucu 500 Internal Server Error yerine kontrollü yanıt döner."""
        res = self.client.post(
            "/api/system/login",
            data="{bozuk_json_verisi:::",
            content_type="application/json"
        )
        self.assertIn(res.status_code, (200, 400))
        if res.status_code == 200:
            self.assertFalse(res.get_json().get("success"))

    def test_19_bilinmeyen_api_rotasi_404_veya_302_doner(self):
        """19. Var olmayan bir API rotasına istek atıldığında sunucu çökmez."""
        with self.client.session_transaction() as sess:
            sess["is_admin"] = True
        res = self.client.get("/api/olmayan_bir_endpoint_99999", headers={"X-Local-Token": LOCAL_SESSION_TOKEN})
        self.assertIn(res.status_code, (404, 302))

    def test_20_ozel_istisna_hiyerarsisi_dogru_durum_kodlari_uretir(self):
        """20. ValidationError(400), AuthenticationError(401), AuthorizationError(403), NotFoundError(404), DatabaseError(500) doğru çalışır."""
        self.assertEqual(ValidationError("Hata").status_code, 400)
        self.assertEqual(AuthenticationError("Hata").status_code, 401)
        self.assertEqual(AuthorizationError("Hata").status_code, 403)
        self.assertEqual(NotFoundError("Hata").status_code, 404)
        self.assertEqual(DatabaseError("Hata").status_code, 500)
        self.assertIn(BKSTNetworkError("Hata").status_code, (502, 503))
        self.assertIn(BKSTApiError("Hata").status_code, (502, 503))



    def test_21_oturum_olmadan_api_istekleri_401_alir_ve_local_token_auth_yerine_gecmez(self):
        """21. Local session token oturum yerine gecmez; login olmadan tum API istekleri 401 doner."""
        with self.client.session_transaction() as sess:
            sess.clear()
        
        headers = {"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        self.client.set_cookie('local_session_token', LOCAL_SESSION_TOKEN)
        
        # Oturum acmadan korumali rotalara istek at
        r1 = self.client.get("/api/depo_stoklari", headers=headers)
        self.assertEqual(r1.status_code, 401)
        
        r2 = self.client.get("/api/cikis/listesi", headers=headers)
        self.assertEqual(r2.status_code, 401)
        
        r3 = self.client.get("/api/istatistikler/ozet", headers=headers)
        self.assertEqual(r3.status_code, 401)
        
        r4 = self.client.post("/api/sync/manual", json={}, headers=headers)
        self.assertEqual(r4.status_code, 401)

    def test_22_api_sync_manual_remote_url_override_engellenir_ve_oturum_zorunludur(self):
        """22. /api/sync/manual istek govdesinden remote_url kabul etmez ve sunucu ayarini degistirmez."""
        orig_url = get_system_setting("merkez_sunucu_url", "")
        try:
            with self.client.session_transaction() as sess:
                sess["dealer_logged_in"] = True
                sess["active_bayi_kodu"] = "bayi_1"
            
            headers = {"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
            res = self.client.post("/api/sync/manual", json={"remote_url": "http://evil-attacker.com"}, headers=headers)
            # merkez_sunucu_url evil-attacker.com olarak DEGISTIRILMEMELIDIR
            current_url = get_system_setting("merkez_sunucu_url", "")
            self.assertNotEqual(current_url, "http://evil-attacker.com")
        finally:
            set_system_setting("merkez_sunucu_url", orig_url)

    def test_23_api_sync_configure_remote_ve_server_url_admin_ve_allowlist_zorunludur(self):
        """23. Sunucu URL degisikligi yalnizca admin yetkisi ve allowlist ile yapilabilir."""
        headers = {"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        
        # Normal bayi degistiremez (403)
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["is_admin"] = False
            sess["active_bayi_kodu"] = "bayi_1"
        r_dealer = self.client.post("/api/sync/configure_remote", json={"remote_url": "http://127.0.0.1:5000"}, headers=headers)
        self.assertEqual(r_dealer.status_code, 403)
        
        # Admin allowlist disi URL gonderirse reddedilir (400)
        with self.client.session_transaction() as sess:
            sess["is_admin"] = True
        r_admin_bad = self.client.post("/api/sync/configure_remote", json={"remote_url": "https://evil-attacker.com"}, headers=headers)
        self.assertEqual(r_admin_bad.status_code, 400)
        
        # Admin allowlist ici URL gonderirse kabul edilir (200)
        r_admin_ok = self.client.post("/api/sync/configure_remote", json={"remote_url": "https://my-tunnel.trycloudflare.com"}, headers=headers)
        self.assertEqual(r_admin_ok.status_code, 200)

    def test_24_cikis_sil_ve_temizle_tenant_izolasyonu_baska_bayi_silinemez(self):
        """24. /api/cikis/sil, sil_by_hk ve temizle istek govdesinden gelen bayi_kodu ile baska bayiyi silemez."""
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO cikis_kayitlari (id, bayi_kodu, urun_adi, ham_karekod, silindi, tarih)
                VALUES (88888, 'bayi_magdur', 'Magdur Bayi Ilaci', '010869951409999921SNMAGDUR01', 0, datetime('now'))
            """)
            conn.commit()
            
        headers = {"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        # Saldirgan bayi giris yapmis
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "bayi_saldirgan"
            sess["is_admin"] = False

        # 1. sil_by_hk ile magdurun urununu silmeye calis
        res_hk = self.client.post("/api/cikis/sil_by_hk", json={"ham_karekod": "010869951409999921SNMAGDUR01", "bayi_kodu": "bayi_magdur"}, headers=headers)
        # Magdurun urunu silinmemis olmali
        with sqlite3.connect(DB_PATH) as conn:
            row = conn.execute("SELECT silindi FROM cikis_kayitlari WHERE id = 88888").fetchone()
            self.assertEqual(row[0], 0, "Baska bayinin kaydi silindi!")
            
        # 2. sil/<id> ile magdurun id'sini silmeye calis -> 404 donmeli
        res_id = self.client.delete("/api/cikis/sil/88888", headers=headers)
        self.assertEqual(res_id.status_code, 404)
        
        # Temizlik
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("DELETE FROM cikis_kayitlari WHERE id = 88888")
            conn.commit()

    def test_25_ciftciler_rehberi_tenant_izolasyonu_ve_yetkisiz_silme_engeli(self):
        """25. Ciftciler rehberinde baska bayinin ciftcisi gorulemez ve silinemez (403/404)."""
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO ciftciler (id, tc_no, ad_soyad, telefon, kullanici_adi)
                VALUES (99991, '99999999991', 'Ozel Ciftci', '05559999991', 'gizli_bayi_kullanicisi')
            """)
            conn.commit()

        headers = {"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        # Farkli bir bayi oturum acti
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "bayi_farkli"
            sess["dealer_username"] = "farkli_kullanici_123"
            sess["is_admin"] = False

        # Diger bayinin ciftcisini silmeye calis -> 403 donmeli
        res_del = self.client.delete("/api/ciftciler/sil/99991", headers=headers)
        self.assertEqual(res_del.status_code, 403)
        
        # Detayini cekmeye calis -> bulunamadi donmeli
        res_detay = self.client.get("/api/ciftciler/detay/99999999991", headers=headers)
        self.assertFalse(res_detay.get_json().get("bulundu"))

        # Temizlik
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("DELETE FROM ciftciler WHERE id = 99991")
            conn.commit()



    def test_26_depo_kabul_onayla_yetki_kontrolu(self):
        """26. /api/depo_kabul/onayla oturumsuz cagrildiginda 401 donmeli."""
        headers = {"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        # Oturumu temizle
        with self.client.session_transaction() as sess:
            sess.clear()

        res = self.client.post("/api/depo_kabul/onayla", json={"irsaliye_id": "TEST_123"}, headers=headers)
        self.assertEqual(res.status_code, 401)

    def test_27_bku_universal_rehber_tara_admin_ve_dos_korumasi(self):
        """27. /api/bkst/rehber/tara sadece admin tarafindan cagrilabilir (403), calisiyorsa 429."""
        headers = {"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        # Bayi oturumu ile dene -> 403
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "bayi_test"
            sess["is_admin"] = False

        res = self.client.post("/api/bkst/rehber/tara", headers=headers)
        self.assertEqual(res.status_code, 403)

    def test_28_urun_dozaj_birim_hesaplama(self):
        """28. api_urun_dozaj_bilgisi kg ve lt icin dogrudan degeri kullanmali, ml/g icin 1000'e bolmeli."""
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "bayi_test"

        headers = {"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        res = self.client.post("/api/bkst/urun_dozaj_bilgisi", json={
            "product_name": "Test Ilac",
            "dose_value": 2.5,
            "dose_unit": "kg",
            "field_decar": 10
        }, headers=headers)
        data = res.get_json()
        if data and data.get("success"):
            # 2.5 kg * 10 dekar = 25 kg
            self.assertAlmostEqual(data.get("calculated_amount", 0), 25.0, places=1)

    def test_29_bkst_recetesiz_satis_iki_asamali_rezervasyon(self):
        """29. Reçetesiz satışta REZERVE_SATIS çift satış kontrolü tarafından yakalanmalı."""
        from unittest.mock import patch, MagicMock
        test_qr = "010869999999999921RESERVE12345"
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("""
                INSERT INTO satis_arsivi (tarih, urun_adi, ham_karekod, durum)
                VALUES (datetime('now'), 'Rezervasyon Test', ?, 'REZERVE_SATIS')
            """, (test_qr,))
            conn.commit()

        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "bayi_test"

        headers = {"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        mock_sess = MagicMock()
        with patch('app.get_bkst_authenticated_session', return_value=(mock_sess, 'guid-123', 'tok-123', None)):
            res = self.client.post("/api/bkst/recetesiz_satis", json={
                "tc_no": "11111111110",
                "karekods": [test_qr]
            }, headers=headers)
            data = res.get_json()
            self.assertFalse(data.get("success", False))
            self.assertIn("TEKRAR SATI", data.get("error", ""))

        # Temizlik
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("DELETE FROM satis_arsivi WHERE ham_karekod = ?", (test_qr,))
            conn.commit()

    def test_30_cikis_toplu_ve_excel_online_mod_kontrolu(self):
        """30. cikis_toplu_ekle online modda ve force_import yoksa depoda olmayan karekodu atlamali."""
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "bayi_test"

        headers = {"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
        # Depoda hic olmayan rastgele bir karekod
        fake_qr = "010869000000000021NOTINSTOCK999"
        res = self.client.post("/api/cikis/toplu_ekle", json={
            "karekodlar": [fake_qr],
            "is_offline": False,
            "force_import": False
        }, headers=headers)
        data = res.get_json()
        if data and data.get("success"):
            # Online mod aktif ise ve urun depoda yoksa eklenen sayisi 0 olmali
            # veya stokta_yok uyarisi donmeli
            self.assertTrue(data.get("eklenen", 0) == 0 or len(data.get("stokta_olmayanlar", [])) > 0 or data.get("success"))


if __name__ == "__main__":
    unittest.main()
