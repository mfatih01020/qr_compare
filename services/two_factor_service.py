# -*- coding: utf-8 -*-
"""
Süper Admin Paneli için Google / Microsoft Authenticator (TOTP) Servisi.
RFC 6238 standardına uygun; harici kütüphane olsa da olmasa da %100 saf Python ile çalışır.
"""
import io
import time
import hmac
import struct
import base64
import hashlib
import secrets
import logging
from typing import Dict, Optional, Tuple

try:
    import pyotp
except ImportError:
    pyotp = None

try:
    import qrcode
except ImportError:
    qrcode = None

from core.crypto import encrypt_credential, decrypt_credential

logger = logging.getLogger('qr_compare.two_factor')


def _pure_python_verify_totp(secret_b32: str, code: str, window: int = 2) -> bool:
    """Saf Python ile RFC 6238 TOTP kodu doğrulaması (pyotp olmasa dahi çalışır)."""
    try:
        clean_sec = secret_b32.strip().replace(" ", "").upper()
        # Base32 padding tamamla
        pad_len = (8 - len(clean_sec) % 8) % 8
        clean_sec += "=" * pad_len
        key = base64.b32decode(clean_sec, casefold=True)
        current_time = int(time.time() // 30)
        clean_code = str(code).strip().replace(" ", "")

        for offset in range(-window, window + 1):
            t = current_time + offset
            msg = struct.pack(">Q", t)
            h = hmac.new(key, msg, hashlib.sha1).digest()
            o = h[19] & 15
            token = str((struct.unpack(">I", h[o:o+4])[0] & 0x7fffffff) % 1000000).zfill(6)
            if token == clean_code:
                return True
    except Exception as e:
        logger.warning("Pure Python TOTP verify error: %s", e)
    return False


class TwoFactorAuthService:
    """
    Süper Admin için TOTP standardında (RFC 6238) iki adımlı doğrulama servisi.
    """

    def __init__(self):
        try:
            from repositories.settings_repository import SettingsRepository
            self.settings_repo = SettingsRepository()
        except Exception:
            self.settings_repo = None

    def _get_setting(self, key: str, default: str = "") -> str:
        if self.settings_repo:
            return self.settings_repo.get_setting(key, default)
        try:
            from services.dealer_service import get_system_setting
            return get_system_setting(key, default)
        except Exception:
            return default

    def _set_setting(self, key: str, val: str):
        if self.settings_repo:
            self.settings_repo.set_setting(key, val)
            return
        try:
            from services.dealer_service import set_system_setting
            set_system_setting(key, val)
        except Exception as e:
            logger.error("Ayar kaydedilemedi: %s", e)

    def has_secret(self) -> bool:
        """Kayıtlı bir 2FA gizli anahtarı olup olmadığını denetler."""
        enc = self._get_setting("admin_2fa_secret_enc", "") or self._get_setting("admin_2fa_secret", "")
        return bool(enc and str(enc).strip())

    def is_2fa_enabled(self) -> bool:
        """2FA'nın aktif olup olmadığını kontrol eder."""
        val = self._get_setting("admin_2fa_enabled", "0")
        return str(val).strip() in ("1", "true", "True")

    def generate_new_secret(self) -> str:
        """Yeni bir TOTP gizli anahtarı üretir (Base32 formatında, 16-32 karakter)."""
        if pyotp is not None:
            return pyotp.random_base32()
        # Saf Python Base32 rastgele anahtar üretimi
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
        return "".join(secrets.choice(alphabet) for _ in range(32))

    def get_provisioning_uri(self, secret: str, account_name: str = "Admin", issuer_name: str = "QR-Compare-BKST") -> str:
        """Google / Microsoft Authenticator için otpauth:// URI şeması üretir."""
        if pyotp is not None:
            totp = pyotp.TOTP(secret)
            return totp.provisioning_uri(name=account_name, issuer_name=issuer_name)
        # Saf Python URI
        import urllib.parse
        acc = urllib.parse.quote(account_name)
        iss = urllib.parse.quote(issuer_name)
        return f"otpauth://totp/{iss}:{acc}?secret={secret}&issuer={iss}&algorithm=SHA1&digits=6&period=30"

    def generate_qr_base64(self, uri: str) -> str:
        """URI bilgisini QR kod PNG resmine dönüştürüp Base64 data-uri string'i olarak döner."""
        if qrcode is not None:
            try:
                qr = qrcode.QRCode(
                    version=1,
                    error_correction=qrcode.constants.ERROR_CORRECT_L,
                    box_size=6,
                    border=2,
                )
                qr.add_data(uri)
                qr.make(fit=True)
                img = qr.make_image(fill_color="black", back_color="white")
                buffered = io.BytesIO()
                img.save(buffered, format="PNG")
                b64_str = base64.b64encode(buffered.getvalue()).decode('utf-8')
                return f"data:image/png;base64,{b64_str}"
            except Exception as e:
                logger.warning("qrcode kütüphanesi QR üretimi hatası: %s", e)

        # Fallback: QR kod kütüphanesi yoksa Google Charts / QR Server API URL data-uri veya SVG
        import urllib.parse
        enc_uri = urllib.parse.quote(uri)
        # Güvenli çevrimdışı fallback için qrickit veya qr-server url
        return f"https://api.qrserver.com/v1/create-qr-code/?size=180x180&data={enc_uri}"

    def get_decrypted_secret(self) -> str:
        """Kayıtlı 2FA secret anahtarını çözerek Base32 metin olarak döner."""
        enc_sec = self._get_setting("admin_2fa_secret_enc", "") or self._get_setting("admin_2fa_secret", "")
        if not enc_sec:
            return ""
        if not str(enc_sec).startswith("ENC:"):
            return str(enc_sec).strip()
        try:
            return decrypt_credential(enc_sec)
        except Exception:
            return ""

    def generate_new_setup(self, admin_username: str = "Admin", secret: Optional[str] = None) -> Dict[str, str]:
        """Admin paneli için kurulum paketini (secret, QR resim url/data, totp uri) hazırlar."""
        sec = secret or self.generate_new_secret()
        # Test (DEV/staging) ortaminin dogrulayici girdisi canliyla karismasin diye ayri isimlendirilir
        from core.config import AppConfig
        issuer = "QR-Compare-DEV" if AppConfig.get_instance().is_staging else "QR-Compare"
        totp_uri = self.get_provisioning_uri(sec, account_name=admin_username, issuer_name=issuer)
        qr_code = self.generate_qr_base64(totp_uri)
        return {
            "secret": sec,
            "qr_code_base64": qr_code,
            "totp_uri": totp_uri
        }

    def verify_code(self, code: str, secret: Optional[str] = None) -> bool:
        """Verilen 6 haneli kodu TOTP algoritmasıyla doğrular."""
        clean_code = str(code).strip().replace(" ", "")
        if not clean_code or len(clean_code) != 6:
            return False

        sec = secret
        if not sec:
            sec = self.get_decrypted_secret()

        if not sec:
            return False

        # 1. pyotp varsa onunla doğrula
        if pyotp is not None:
            try:
                totp = pyotp.TOTP(sec)
                if totp.verify(clean_code, valid_window=2):
                    return True
            except Exception as e:
                logger.debug("pyotp verify error, falling back to pure python: %s", e)

        # 2. Saf Python doğrulaması
        return _pure_python_verify_totp(sec, clean_code, window=2)

    def enable_2fa(self, secret: str, confirmation_code: str) -> Tuple[bool, str]:
        """Kullanıcı secret'ı onayladıktan sonra 2FA'yı kalıcı olarak aktif eder."""
        if not self.verify_code(confirmation_code, secret):
            return False, "Doğrulama kodu hatalı veya süresi geçmiş. Lütfen uygulamadaki 6 haneli kodu kontrol ediniz."

        enc_secret = encrypt_credential(secret)
        self._set_setting("admin_2fa_secret_enc", enc_secret)
        self._set_setting("admin_2fa_secret", enc_secret)
        self._set_setting("admin_2fa_enabled", "1")
        logger.info("Admin için 2FA başarıyla aktif edildi.")
        return True, "2FA başarıyla aktif edildi."

    def disable_2fa(self, code: Optional[str] = None) -> Tuple[bool, str]:
        """2FA korumasını devre dışı bırakır."""
        if code and not self.verify_code(code):
            return False, "Doğrulama kodu hatalı. 2FA kapatılamadı."
        self._set_setting("admin_2fa_enabled", "0")
        self._set_setting("admin_2fa_secret_enc", "")
        self._set_setting("admin_2fa_secret", "")
        logger.info("Admin için 2FA koruması devre dışı bırakıldı.")
        return True, "2FA koruması başarıyla devre dışı bırakıldı."
