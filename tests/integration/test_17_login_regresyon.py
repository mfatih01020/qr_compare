import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# -*- coding: utf-8 -*-
# ==============================================================================
# BÖLÜM 17: LOGIN VE OTURUM REGRESYON TESTLERİ (13 HATA DÜZELTME DOĞRULAMASI)
# ==============================================================================
import unittest
import json
import sqlite3
import os
import sys
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import (
    app, DB_PATH, LOCAL_SESSION_TOKEN, encrypt_credential, decrypt_credential,
    api_system_login, get_system_setting, set_system_setting,
    _bkst_session_cache, _bkst_session_lock
)
from services.dealer_service import resolve_dealer_code, find_dealer_by_credential


class Test17LoginRegresyon(unittest.TestCase):
    """
    Login akışındaki 13 kritik/yüksek/orta/küçük hatanın regresyon testleri.
    (a) is_test_dealer yalnızca test_modu=1 iken True döner
    (b) Gerçek bayi (test_modu=0) Bakanlık API'sine gider (mock ile teyit)
    (c) Boş şifreli test bayisi ilk girişte şifreyi kaydeder; gerçek bayide boş şifre reddedilir
    (d) Fast-path sonrası _bkst_session_cache sıfırlanır (çapraz session sızıntısı önlenir)
    (e) OFFLINE_GIRIS statüsündeki bayi internet varken login olabilir
    (f) resolve_dealer_code gerçek kullanıcı adıyla doğru bayi_kodu döndürür
    """

    def setUp(self):
        self.client = app.test_client()
        self.client.testing = True

        # Dış merkez sunucu yönlendirmelerini test süresince temizle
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
            # Test için temiz tablolar
            c.execute("DELETE FROM bayiler WHERE bayi_kodu LIKE 'reg_test_%'")
            c.execute("""
                INSERT INTO bayiler (bayi_kodu, bayi_adi, gln_no, bkst_kullanici, bkst_sifre, durum, test_modu)
                VALUES (?, ?, ?, ?, ?, 'AKTIF', 1)
            """, ("reg_test_bayi_testmod", "Test Modu Bayisi", "8680009990001", encrypt_credential("11111111110"), encrypt_credential("TestSifre123")))

            c.execute("""
                INSERT INTO bayiler (bayi_kodu, bayi_adi, gln_no, bkst_kullanici, bkst_sifre, durum, test_modu)
                VALUES (?, ?, ?, ?, ?, 'AKTIF', 0)
            """, ("reg_test_bayi_gercek", "Gercek Tarım Ltd.", "8680009990002", encrypt_credential("11111111112"), encrypt_credential("GercekSifre123")))

            conn.commit()

    def tearDown(self):
        if self._orig_merkez_url:
            set_system_setting("merkez_sunucu_url", self._orig_merkez_url)
        if self._orig_cfg_content is not None and os.path.exists(self._cfg_file):
            with open(self._cfg_file, "w", encoding="utf-8") as f:
                f.write(self._orig_cfg_content)

        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("DELETE FROM bayiler WHERE bayi_kodu LIKE 'reg_test_%'")
            conn.commit()

    def test_a_is_test_dealer_yalnizca_test_modu_1_iken_true(self):
        """(a) is_test_dealer indeks kontrolü: b_row[6] ciphertext olmasına rağmen test_modu=0 iken False dönmeli."""
        # 1. test_modu = 1 olan bayi
        row_test = find_dealer_by_credential("11111111110", "8680009990001")
        self.assertIsNotNone(row_test)
        # Tuple şeması: 7. indeks test_modu olmalı
        self.assertEqual(row_test[7], 1)

        # 2. test_modu = 0 olan gerçek bayi
        row_real = find_dealer_by_credential("11111111112", "8680009990002")
        self.assertIsNotNone(row_real)
        self.assertEqual(row_real[7], 0)
        # b_row[6] ciphertext stringidir (truthy), ancak test_modu False olmalıdır
        self.assertTrue(bool(row_real[6]))
        is_test_dealer_real = bool(row_real[7] if len(row_real) > 7 else 0) or (row_real[1] == 'bayi_test')
        self.assertFalse(is_test_dealer_real)

    @patch("requests.Session")
    def test_b_gercek_bayi_bakanlik_apisine_gider(self, mock_session_cls):
        """(b) Gerçek bayi (test_modu=0) fast-path dışı login denemesinde Bakanlık API'sine gitmeli."""
        mock_session = MagicMock()
        mock_session_cls.return_value = mock_session

        # Bakanlık login cevabı taklidi
        mock_home_resp = MagicMock()
        mock_home_resp.text = '<input name="__RequestVerificationToken" type="hidden" value="mock_token_1" />'
        mock_session.get.return_value = mock_home_resp

        mock_login_resp = MagicMock()
        mock_login_resp.status_code = 200
        mock_login_resp.text = json.dumps({"Success": True, "NameSurname": "Gercek Tarım Ltd."})
        mock_login_resp.json.return_value = {"Success": True, "NameSurname": "Gercek Tarım Ltd."}
        mock_session.post.return_value = mock_login_resp

        # Farklı şifreyle istek atılarak fast-path bypass edilir ve Bakanlık yolu tetiklenir
        resp = self.client.post("/api/system/login", json={
            "username": "11111111112",
            "password": "YeniBakanlikSifresi456",
            "address_id": "8680009990002"
        })
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get("success"))
        # Bakanlık çağrısı yapılmış olmalı
        self.assertTrue(mock_session.post.called)
        called_urls = [args[0] for args, _ in mock_session.post.call_args_list]
        self.assertTrue(any("UserOperation/GetUserInf" in u for u in called_urls))

    def test_c_bos_sifre_ve_test_bayisi_ilkgiris(self):
        """(c) Boş şifreli test bayisi şifre kaydeder; gerçek bayide boş şifre reddedilir."""
        # 1. Boş şifre parametresi doğrudan 400 Bad Request dönmelidir (Bug 9)
        resp_empty = self.client.post("/api/system/login", json={
            "username": "11111111112",
            "password": ""
        })
        self.assertEqual(resp_empty.status_code, 400)
        self.assertFalse(resp_empty.get_json().get("success"))

        # 2. DB'de şifresi henüz kayıtlı olmayan test bayisi ilk girişte şifresini set edip onaylanmalıdır
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT INTO bayiler (bayi_kodu, bayi_adi, gln_no, bkst_kullanici, bkst_sifre, durum, test_modu)
                VALUES ('reg_test_bos_sifre', 'Boş Şifreli Test Bayi', '8680009990003', ?, '', 'AKTIF', 1)
            """, (encrypt_credential("11111111113"),))
            conn.commit()

        resp_first = self.client.post("/api/system/login", json={
            "username": "11111111113",
            "password": "YeniBelirlenenSifre123"
        })
        self.assertEqual(resp_first.status_code, 200)
        data_first = resp_first.get_json()
        self.assertTrue(data_first.get("success"))

        # DB'de şifrenin kaydedildiğini doğrula
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            row = c.execute("SELECT bkst_sifre FROM bayiler WHERE bayi_kodu = 'reg_test_bos_sifre'").fetchone()
            self.assertIsNotNone(row)
            dec_p = decrypt_credential(row[0])
            self.assertEqual(dec_p, "YeniBelirlenenSifre123")

    def test_d_fast_path_sonrasi_bkst_session_cache_bos_kalir(self):
        """(d) Fast-path ile giriş yapıldığında _bkst_session_cache sıfırlanmalı (cross-tenant leak önlenmeli)."""
        # Önce cache'e sahte bir eski oturum yerleştir
        with _bkst_session_lock:
            _bkst_session_cache.update({
                "session": MagicMock(),
                "gln": "8680009990001",
                "token2": "eski_token_123",
                "ts": 9999999999
            })

        # Fast-path login (kayıtlı şifreyle)
        resp = self.client.post("/api/system/login", json={
            "username": "11111111110",
            "password": "TestSifre123",
            "address_id": "8680009990001"
        })
        self.assertEqual(resp.status_code, 200)

        # Cache temizlenmiş olmalıdır
        with _bkst_session_lock:
            self.assertIsNone(_bkst_session_cache.get("session"))
            self.assertIsNone(_bkst_session_cache.get("gln"))
            self.assertIsNone(_bkst_session_cache.get("token2"))
            self.assertEqual(_bkst_session_cache.get("ts"), 0)

    @patch("requests.Session")
    def test_e_offline_giris_statusundeki_bayi_login_olabilir(self, mock_session_cls):
        """(e) OFFLINE_GIRIS statüsündeki bayi internet varken login olabilmeli ve AKTIF'e geçmelidir."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT INTO bayiler (bayi_kodu, bayi_adi, gln_no, bkst_kullanici, bkst_sifre, durum, test_modu)
                VALUES ('reg_test_offline_bayi', 'Offline Giren Bayi', '8680009990004', ?, ?, 'OFFLINE_GIRIS', 0)
            """, (encrypt_credential("11111111114"), encrypt_credential("OfflineSifre123")))
            conn.commit()

        # Mock Bakanlık yanıtı
        mock_session = MagicMock()
        mock_session_cls.return_value = mock_session
        mock_home = MagicMock()
        mock_home.text = '<input name="__RequestVerificationToken" type="hidden" value="mock_tok" />'
        mock_session.get.return_value = mock_home

        mock_login = MagicMock()
        mock_login.status_code = 200
        mock_login.text = json.dumps({"Success": True, "NameSurname": "Offline Giren Bayi"})
        mock_login.json.return_value = {"Success": True, "NameSurname": "Offline Giren Bayi"}
        mock_session.post.return_value = mock_login

        resp = self.client.post("/api/system/login", json={
            "username": "11111111114",
            "password": "OfflineSifre123",
            "address_id": "8680009990004"
        })
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get("success"))

        # DB'de durumunun AKTIF olarak güncellendiğini doğrula
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            row = c.execute("SELECT durum FROM bayiler WHERE bayi_kodu = 'reg_test_offline_bayi'").fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row[0].upper(), "AKTIF")

    def test_f_resolve_dealer_code_gercek_kullanici_adiyla_dogru_bayi_kodu_dondurur(self):
        """(f) resolve_dealer_code rastgele IV şifreli kullanıcılarda doğru bayi_kodu'nu bulmalı."""
        # 1. reg_test_bayi_gercek için kullanıcı adı: '11111111112'
        code1 = resolve_dealer_code(username="11111111112")
        self.assertEqual(code1, "reg_test_bayi_gercek")

        # 2. reg_test_bayi_testmod için kullanıcı adı: '11111111110'
        code2 = resolve_dealer_code(username="11111111110")
        self.assertEqual(code2, "reg_test_bayi_testmod")

        # 3. Var olmayan kullanıcı adı verildiğinde ilk aktif bayiye düşmemeli (fallback sadece un boşsa çalışır)
        code_nonexistent = resolve_dealer_code(username="99999999999")
        self.assertEqual(code_nonexistent, "bayi_1")


if __name__ == "__main__":
    unittest.main()
