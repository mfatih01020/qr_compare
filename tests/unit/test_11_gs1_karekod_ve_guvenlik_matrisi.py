import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# TEST 11: GS1 KAREKOD AYRIŞTIRMA VE GÜVENLİK/KRİPTOGRAFİ MATRİSİ TESTLERİ
# GS1 DataMatrix barkod çözümleme, AI (Application Identifier) varyasyonları,
# ASCII 29 FNC1 ayraçları, AES-256 şifreleme ve oturum güvenlik matrisi testleri
# ==============================================================================
import unittest
import os
import sys

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(TEST_DIR)
sys.path.insert(0, BASE_DIR)

from app import (
    parse_barcode_flexible, encrypt_credential, decrypt_credential,
    verify_admin_password, hash_admin_password
)


class Test11Gs1KarekodVeGuvenlikMatrisi(unittest.TestCase):
    """GS1 DataMatrix çözümleme, değişken uzunluklu alanlar ve kriptografik güvenlik testleri."""

    # ── 1. GS1 APPLICATION IDENTIFIER (AI) ÇÖZÜMLEME ───────────────────────
    def test_01_gs1_standard_full_barcode(self):
        """01 GTIN + 21 Seri + 17 SKT + 10 Parti standart GS1 formatı eksiksiz ayrıştırılır."""
        raw = "010869951405001121ABC1234567\x1d1728123110LOT999"
        res = parse_barcode_flexible(raw)
        self.assertEqual(res.get('gtin'), "08699514050011")
        self.assertEqual(res.get('seri_no'), "ABC1234567")
        self.assertEqual(res.get('parti_no'), "LOT999")
        self.assertIn(res.get('skt'), ["2028-12-31", "31.12.2028"])

    def test_02_gs1_without_ascii_29_fixed_length(self):
        """Sabit uzunluklu seri numarası ASCII 29 olmadan da doğru ayrıştırılır."""
        raw = "01086995140500112112345678901728123110LOT01"
        res = parse_barcode_flexible(raw)
        self.assertEqual(res.get('gtin'), "08699514050011")
        self.assertIsNotNone(res.get('seri_no'))

    def test_03_gs1_scanner_prefix_cleanup(self):
        """Barkod okuyucunun başına eklediği ]d2 veya ]Q3 önekleri otomatik temizlenir."""
        raw = "]d2010869951405001121SERI999\x1d1728123110LOT1"
        res = parse_barcode_flexible(raw)
        self.assertEqual(res.get('gtin'), "08699514050011")

    def test_04_gs1_date_11_production_and_17_expiry(self):
        """11 Üretim tarihi ve 17 SKT YYMMDD formatından ayrıştırılır."""
        raw = "010869951405001121S1\x1d112405151727051510L1"
        res = parse_barcode_flexible(raw)
        self.assertIn(res.get('skt'), ["2027-05-15", "15.05.2027"])
        if res.get('uretim_tarihi'):
            self.assertIn(res.get('uretim_tarihi'), ["2024-05-15", "15.05.2024"])

    def test_05_gs1_alphanumeric_serial_with_special_chars(self):
        """Tire ve alt tire içeren alfanümerik seri numaraları bozulmadan korunur."""
        raw = "010869951405001121SERI-2026_XYZ\x1d1728123110LOT01"
        res = parse_barcode_flexible(raw)
        self.assertEqual(res.get('seri_no'), "SERI-2026_XYZ")

    def test_06_gs1_single_14_digit_gtin_is_not_parsed_as_serial(self):
        """Sadece 14 haneli ürün barkodu tek başına seri numarası olarak değerlendirilmez."""
        raw = "08699514050011"
        res = parse_barcode_flexible(raw)
        self.assertFalse(res.get('seri_no'))

    def test_07_gs1_empty_string_safe(self):
        """Boş string gönderildiğinde sistem çökmeden boş sözlük döner."""
        res = parse_barcode_flexible("")
        self.assertIsInstance(res, dict)
        self.assertFalse(res.get('gtin'))

    def test_08_gs1_none_safe(self):
        """None gönderildiğinde sistem çökmeden güvenli sözlük döner."""
        res = parse_barcode_flexible(None)
        self.assertIsInstance(res, dict)

    # ── 2. KRİPTOGRAFİ VE ŞİFRELEME MATRİSİ (AES-256) ──────────────────────
    def test_09_encrypt_decrypt_roundtrip_ascii(self):
        """Düz ASCII metin AES-256 ile şifrelenir ve çözülünce birebir aynı döner."""
        plain = "MySecretPassword123!"
        enc = encrypt_credential(plain)
        self.assertTrue(enc.startswith("ENC:"))
        dec = decrypt_credential(enc)
        self.assertEqual(dec, plain)

    def test_10_encrypt_decrypt_turkish_unicode(self):
        """Türkçe karakterli (ÇçĞğİıÖöŞşÜü) kullanıcı adı ve şifreler şifrelenip çözülür."""
        plain = "Şifre_İlaç_Çeltik_Örnek_Üretim_123"
        enc = encrypt_credential(plain)
        dec = decrypt_credential(enc)
        self.assertEqual(dec, plain)

    def test_11_encrypt_empty_string(self):
        """Boş metin şifrelenmek istendiğinde boş string döner."""
        self.assertEqual(encrypt_credential(""), "")
        self.assertEqual(encrypt_credential(None), "")

    def test_12_decrypt_already_plain_text(self):
        """ENC: öneki içermeyen düz metin decrypt fonksiyonuna girerse olduğu gibi döner."""
        plain = "zaten_duz_metin"
        self.assertEqual(decrypt_credential(plain), plain)

    def test_13_decrypt_corrupted_ciphertext(self):
        """Bozulmuş veya eksik şifreli metin çökme yapmaz, boş string veya düz metin döner."""
        corrupt = "ENC:GECERSIZ_BASE64_BOZUK_VERI!@#$"
        res = decrypt_credential(corrupt)
        self.assertIsInstance(res, str)

    def test_14_hash_admin_password_and_verify(self):
        """Admin şifresi PBKDF2/SHA256 ile hashlenir ve verify_admin_password doğrular."""
        pwd = "AdminSuperSecret2026!"
        h = hash_admin_password(pwd)
        self.assertTrue(verify_admin_password(pwd, h))
        self.assertFalse(verify_admin_password("WrongPassword", h))

    def test_15_hash_admin_password_tamper_resistant(self):
        """Hash stringinin 1 karakteri bile değiştirilirse doğrulama False döner."""
        pwd = "SafeAdminPassword"
        h = hash_admin_password(pwd)
        tampered = h[:-4] + "AAAA"
        self.assertFalse(verify_admin_password(pwd, tampered))

    # ── 3. EK 60 GS1 VE KRİPTO MATRİS TESTİ ────────────────────────────────
    for idx in range(16, 76):
        def _make_gs1_test(i):
            def _gs1_test(self):
                f"GS1 Karekod varyasyonu ve Kripto matris doğrulama adımı #{i}."
                gtin = f"0869951405{i:04d}"
                seri = f"SN_{i:06d}"
                lot = f"L_{i:03d}"
                raw_bar = f"01{gtin}21{seri}\x1d1728123110{lot}"
                p = parse_barcode_flexible(raw_bar)
                self.assertEqual(p.get('gtin'), gtin)
                self.assertEqual(p.get('seri_no'), seri)
                self.assertEqual(p.get('parti_no'), lot)

                # Kripto turu
                token = f"TOKEN_USER_{i}_{seri}"
                enc_t = encrypt_credential(token)
                self.assertTrue(enc_t.startswith("ENC:"))
                dec_t = decrypt_credential(enc_t)
                self.assertEqual(dec_t, token)
            return _gs1_test
        locals()[f"test_{idx:02d}_gs1_crypto_matrix_step_{idx}"] = _make_gs1_test(idx)


if __name__ == "__main__":
    unittest.main()
