from core.database import get_sqlite_connection
# ==============================================================================
# QR COMPARE & AKILLI STOK SISTEMI - KIMLIK DOGRULAMA SERVISI (AUTH SERVICE)
# PBKDF2 hashleme, AES-256 dinamik sifreleme ve HMAC imzali token yonetimi
# ==============================================================================

import os
import time
import base64
import hmac
import hashlib
import secrets
import logging
from typing import Tuple, Optional, Set
from datetime import datetime, timedelta

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives import padding

from core.constants import (
    PBKDF2_ITERATIONS, AES_IV_SIZE_BYTES, ALLOWED_MOBILE_SESSION_HOURS,
    DEFAULT_MOBILE_SESSION_HOURS
)
from core.config import AppConfig
from core.exceptions import AuthenticationError, ValidationError

logger = logging.getLogger("qr_compare.auth")

import threading

class AuthService:
    _instance: Optional['AuthService'] = None
    _lock = threading.Lock()
    _revoked_tokens: Set[str] = set()
    _revoked_dealers: Set[str] = set()
    _revoked_device_ids: Set[str] = set()
    _unrevoked_devices_cache: dict = {}

    def __init__(self):
        self._config = AppConfig.get_instance()
        from core.crypto import get_or_create_master_key
        self._master_key = get_or_create_master_key()
        from core.crypto import eski_anahtarlar
        self._eski_anahtarlar = eski_anahtarlar()
        self._mobile_salt = self._config.mobile_qr_salt.encode()

    @classmethod
    def get_instance(cls) -> 'AuthService':
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    # ── 1. Parola Guvenligi (PBKDF2-HMAC-SHA256) ─────────────────────────────

    def hash_password(self, plain_password: str) -> str:
        """Parolayi 100.000 iterasyonlu PBKDF2-HMAC-SHA256 ile tuzlayip hashler."""
        if not plain_password:
            return ""
        salt = secrets.token_hex(16)
        dk = hashlib.pbkdf2_hmac('sha256', plain_password.encode('utf-8'), salt.encode('utf-8'), PBKDF2_ITERATIONS)
        return f"PBKDF2${salt}${dk.hex()}"

    def verify_password(self, plain_password: str, stored_hash_or_plain: str) -> bool:
        """Timing-safe (zaman sabiti) karsilastirma ile parolayi dogrular."""
        if not plain_password or not stored_hash_or_plain:
            return False
        if stored_hash_or_plain.startswith("PBKDF2$"):
            try:
                parts = stored_hash_or_plain.split("$")
                if len(parts) == 3:
                    salt, expected_hex = parts[1], parts[2]
                    dk = hashlib.pbkdf2_hmac('sha256', plain_password.encode('utf-8'), salt.encode('utf-8'), PBKDF2_ITERATIONS)
                    return hmac.compare_digest(dk.hex(), expected_hex)
            except Exception as e:
                logger.error(f"Password verify error: {e}")
                return False
        return hmac.compare_digest(str(plain_password), str(stored_hash_or_plain))

    # ── 2. Uctan Uca AES-256 Sifreleme ───────────────────────────────────────

    def encrypt_credential(self, plain_text: str) -> str:
        """
        Dinamik master key ile AES-256-GCM (kimlik doğrulamalı AEAD) şifreler.
        NEDEN: Sabit anahtar kullanılmaz; boş veri veya şifreleme hatasında istisna fırlatılır.
        """
        if plain_text is None or str(plain_text).strip() == "":
            raise ValueError("Şifrelenecek metin boş olamaz.")
        plain_text = str(plain_text).strip()
        if plain_text.startswith("ENC:"):
            return plain_text
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            nonce = os.urandom(12)
            aesgcm = AESGCM(self._master_key)
            ct_and_tag = aesgcm.encrypt(nonce, plain_text.encode('utf-8'), None)
            token = base64.urlsafe_b64encode(nonce + ct_and_tag).decode('utf-8')
            return f"ENC:GCM:{token}"
        except Exception as e:
            logger.error(f"encrypt_credential failure: {e}")
            raise RuntimeError(f"Şifreleme başarısız: {e}")

    def decrypt_credential(self, cipher_text: str) -> str:
        """
        Şifreli metni çözer.
        1. 'ENC:GCM:' verilerini AES-256-GCM ile çözer.
        2. Eski 'ENC:' verilerini geriye dönük uyumluluk için AES-CBC ile kademeli dener.
        """
        if not cipher_text:
            return ""
        cipher_text = str(cipher_text).strip()
        if not cipher_text.startswith("ENC:"):
            return cipher_text

        # 1. AES-256-GCM
        if cipher_text.startswith("ENC:GCM:"):
            try:
                from cryptography.hazmat.primitives.ciphers.aead import AESGCM
                raw = base64.urlsafe_b64decode(cipher_text[8:].encode('utf-8'))
                nonce = raw[:12]
                ct_and_tag = raw[12:]
                aesgcm = AESGCM(self._master_key)
                plain_bytes = aesgcm.decrypt(nonce, ct_and_tag, None)
                return plain_bytes.decode('utf-8')
            except Exception as e_gcm:
                logger.debug(f"AES-GCM decrypt notice: {e_gcm}")
                return ""

        # 2. Eski AES-256-CBC geriye dönük uyumluluk
        try:
            raw = base64.urlsafe_b64decode(cipher_text[4:].encode('utf-8'))
            iv = raw[:AES_IV_SIZE_BYTES]
            ct = raw[AES_IV_SIZE_BYTES:]
            for k in [self._master_key] + self._eski_anahtarlar:
                try:
                    cipher = Cipher(algorithms.AES(k), modes.CBC(iv))
                    decryptor = cipher.decryptor()
                    padded = decryptor.update(ct) + decryptor.finalize()
                    unpadder = padding.PKCS7(128).unpadder()
                    return (unpadder.update(padded) + unpadder.finalize()).decode('utf-8')
                except Exception:
                    continue
            return ""
        except Exception as e:
            logger.warning(f"decrypt_credential failure: {e}")
            return ""

    # ── 3. HMAC-SHA256 Imzali Mobil Token Yonetimi ───────────────────────────

    def generate_mobile_token(self, bayi_kodu: str, duration_hours: int = DEFAULT_MOBILE_SESSION_HOURS) -> Tuple[str, str, str]:
        """Kriptografik imzali hizli mobil oturum tokeni uretir."""
        if duration_hours not in ALLOWED_MOBILE_SESSION_HOURS:
            duration_hours = DEFAULT_MOBILE_SESSION_HOURS
        now_dt = datetime.now()
        exp_dt = now_dt + timedelta(hours=duration_hours)
        exp_ts = int(exp_dt.timestamp())
        nonce = secrets.token_hex(8)
        msg = f"{bayi_kodu}:{exp_ts}:{nonce}"
        sig = hmac.new(self._mobile_salt, msg.encode(), hashlib.sha256).hexdigest()[:16]
        token = f"qrm.{bayi_kodu}.{exp_ts}.{nonce}.{sig}"
        return token, now_dt.strftime('%Y-%m-%d %H:%M:%S'), exp_dt.strftime('%Y-%m-%d %H:%M:%S')

    def verify_mobile_token(self, token: str) -> Tuple[bool, Optional[str], int]:
        """
        Tokenin HMAC imzasını, süresini, is_session_revoked ve DB is_active durumunu doğrular.
        İptal edilmiş tokenleri kesin olarak reddeder.
        """
        try:
            parts = token.split('.')
            if len(parts) == 5 and parts[0] == "qrm":
                bayi_kodu, exp_ts, nonce, sig = parts[1], int(parts[2]), parts[3], parts[4]
                msg = f"{bayi_kodu}:{exp_ts}:{nonce}"
                expected = hmac.new(self._mobile_salt, msg.encode(), hashlib.sha256).hexdigest()[:16]
                if hmac.compare_digest(sig, expected) and exp_ts > int(time.time()):
                    # NEDEN: İptal kontrolü (Madde 12) - Bellek ve DB seviyesinde kontrol edilir
                    if self.is_session_revoked(token, bayi_kodu):
                        return False, None, 0
                    return True, bayi_kodu, exp_ts
        except Exception as e:
            logger.warning(f"verify_mobile_token parse warning: {e}")
        return False, None, 0

    # ── 4. Canlı İptal & Kalıcı Oturum Sonlandırma (Madde 5 & 12) ─────────────

    def _ensure_revocation_table(self):
        try:
            from core.constants import DB_PATH
            import sqlite3
            with get_sqlite_connection() as conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS revoked_tokens (
                        token_or_dealer TEXT PRIMARY KEY,
                        revoked_at TEXT,
                        type TEXT
                    )
                """)
                conn.commit()
        except Exception as e:
            logger.debug(f"_ensure_revocation_table error: {e}")

    def revoke_mobile_token(self, token: str):
        if not token:
            return
        tok_clean = str(token).strip()
        with self._lock:
            self._revoked_tokens.add(tok_clean)
        # NEDEN: Kalıcı iptal (Madde 5) - Hem mobile_quick_tokens hem revoked_tokens güncellenir
        try:
            self._ensure_revocation_table()
            from core.constants import DB_PATH
            import sqlite3
            now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            with get_sqlite_connection() as conn:
                conn.execute("UPDATE mobile_quick_tokens SET is_active = 0 WHERE token = ?", (tok_clean,))
                conn.execute("INSERT OR REPLACE INTO revoked_tokens (token_or_dealer, revoked_at, type) VALUES (?, ?, 'token')", (tok_clean, now_str))
                conn.commit()
        except Exception as e:
            logger.error("Failed to persist token revocation to database: %s", e, exc_info=True)

    def revoke_dealer_staff(self, bayi_kodu: str):
        if not bayi_kodu:
            return
        bk_clean = str(bayi_kodu).strip()
        with self._lock:
            self._revoked_dealers.add(bk_clean)
        # NEDEN: Kalıcı bayi personeli iptali (Madde 5)
        try:
            self._ensure_revocation_table()
            from core.constants import DB_PATH
            import sqlite3
            now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            with get_sqlite_connection() as conn:
                conn.execute("UPDATE mobile_quick_tokens SET is_active = 0 WHERE bayi_kodu = ?", (bk_clean,))
                conn.execute("INSERT OR REPLACE INTO revoked_tokens (token_or_dealer, revoked_at, type) VALUES (?, ?, 'dealer')", (bk_clean, now_str))
                conn.commit()
        except Exception as e:
            logger.error("Failed to persist token revocation to database: %s", e, exc_info=True)

    def unrevoke_dealer_staff(self, bayi_kodu: str):
        if not bayi_kodu:
            return
        bk_clean = str(bayi_kodu).strip()
        with self._lock:
            self._revoked_dealers.discard(bk_clean)
        try:
            from core.constants import DB_PATH
            import sqlite3
            with get_sqlite_connection() as conn:
                conn.execute("DELETE FROM revoked_tokens WHERE token_or_dealer = ?", (bk_clean,))
                conn.commit()
        except Exception as e:
            logger.error("Failed to persist token revocation to database: %s", e, exc_info=True)

    def is_dealer_revoked(self, bayi_kodu: str) -> bool:
        """Bayinin erişim yetkisinin iptal edilip edilmediğini hızlı bellek önbelleğiyle kontrol eder."""
        if not bayi_kodu:
            return False
        bk_clean = str(bayi_kodu).strip()
        now = time.time()
        cache_key = f"dlr_{bk_clean}"
        with self._lock:
            if bk_clean in self._revoked_dealers:
                return True
            if cache_key in self._unrevoked_devices_cache and (now - self._unrevoked_devices_cache[cache_key]) < 10.0:
                return False
        conn = None
        try:
            conn = get_sqlite_connection()
            c = conn.cursor()
            r_b = c.execute("SELECT durum FROM bayiler WHERE bayi_kodu = ? LIMIT 1", (bk_clean,)).fetchone()
            if r_b and str(r_b[0] or "").upper().strip() in ("PASIF", "ASKIYA_ALINDI"):
                with self._lock:
                    self._revoked_dealers.add(bk_clean)
                return True
            with self._lock:
                self._unrevoked_devices_cache[cache_key] = now
        except Exception as e:
            logger.debug(f"is_dealer_revoked DB check notice: {e}")
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception as _e_c:
                    logger.debug(f"conn close notice: {_e_c}")
        return False

    def is_session_revoked(self, token: str, bayi_kodu: str = "") -> bool:
        tok_clean = str(token or "").strip()
        bk_clean = str(bayi_kodu or "").strip()
        with self._lock:
            if tok_clean and tok_clean in self._revoked_tokens:
                return True
            if bk_clean and bk_clean in self._revoked_dealers:
                return True

        # NEDEN: Kalıcı DB iptal kontrolü (Madde 5 & 12) - Sunucu yeniden başlasa bile kaybolmaz
        try:
            from core.constants import DB_PATH
            import sqlite3
            with get_sqlite_connection() as conn:
                c = conn.cursor()
                if tok_clean:
                    r1 = c.execute("SELECT 1 FROM revoked_tokens WHERE token_or_dealer = ? LIMIT 1", (tok_clean,)).fetchone()
                    if r1:
                        with self._lock:
                            self._revoked_tokens.add(tok_clean)
                        return True
                    r_tok = c.execute("SELECT is_active FROM mobile_quick_tokens WHERE token = ? LIMIT 1", (tok_clean,)).fetchone()
                    if r_tok and r_tok[0] == 0:
                        with self._lock:
                            self._revoked_tokens.add(tok_clean)
                        return True
                if bk_clean:
                    r2 = c.execute("SELECT 1 FROM revoked_tokens WHERE token_or_dealer = ? LIMIT 1", (bk_clean,)).fetchone()
                    if r2:
                        with self._lock:
                            self._revoked_dealers.add(bk_clean)
                        return True
        except Exception as e:
            logger.debug(f"is_session_revoked DB check notice: {e}")
        return False

    def revoke_device_session(self, cihaz_id: str):
        """Belirtilen cihaz kimliğine (cihaz_id) ait aktif oturumu iptal eder."""
        if not cihaz_id:
            return
        cid = str(cihaz_id).strip()
        with self._lock:
            self._revoked_device_ids.add(cid)
            self._unrevoked_devices_cache.pop(cid, None)
        try:
            from core.constants import DB_PATH
            import sqlite3
            now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            with get_sqlite_connection() as conn:
                conn.execute("INSERT OR REPLACE INTO sistem_ayarlari (anahtar, deger) VALUES (?, ?)", (f"revoked_device_{cid}", now_str))
                conn.commit()
        except Exception as e:
            logger.debug(f"Device revoke DB persist notice: {e}")

    def unrevoke_device_session(self, cihaz_id: str):
        """Kullanıcı geçerli kimlik bilgileriyle yeniden login olduğunda cihaz üzerindeki iptal bayrağını kaldırır."""
        if not cihaz_id:
            return
        cid = str(cihaz_id).strip()
        alt_cid = ""
        if cid.startswith("dsk_"):
            alt_cid = f"pc_{cid[4:]}"
        elif cid.startswith("pc_"):
            alt_cid = f"dsk_{cid[3:]}"

        with self._lock:
            self._revoked_device_ids.discard(cid)
            self._unrevoked_devices_cache.pop(cid, None)
            if alt_cid:
                self._revoked_device_ids.discard(alt_cid)
                self._unrevoked_devices_cache.pop(alt_cid, None)
        try:
            from core.constants import DB_PATH
            import sqlite3
            with get_sqlite_connection() as conn:
                conn.execute("DELETE FROM sistem_ayarlari WHERE anahtar = ?", (f"revoked_device_{cid}",))
                if alt_cid:
                    conn.execute("DELETE FROM sistem_ayarlari WHERE anahtar = ?", (f"revoked_device_{alt_cid}",))
                raw_tail = cid.replace("dsk_", "").replace("pc_", "").strip()
                if raw_tail and len(raw_tail) >= 6:
                    conn.execute("DELETE FROM sistem_ayarlari WHERE anahtar LIKE ?", (f"revoked_device_%{raw_tail}%",))
                conn.commit()
        except Exception as e:
            logger.debug(f"Device unrevoke DB notice: {e}")

    def is_device_revoked(self, cihaz_id: str) -> bool:
        """Cihazın oturumunun yönetici tarafından sonlandırılıp sonlandırılmadığını denetler."""
        if not cihaz_id:
            return False
        cid = str(cihaz_id).strip()
        now = time.time()
        with self._lock:
            if cid in self._revoked_device_ids:
                return True
            # Son 5 saniye içinde DB'de olmadığı teyit edilmişse DB'yi tekrar meşgul etme
            if cid in self._unrevoked_devices_cache and (now - self._unrevoked_devices_cache[cid]) < 5.0:
                return False
        try:
            from core.constants import DB_PATH
            import sqlite3
            with get_sqlite_connection() as conn:
                row = conn.execute("SELECT deger FROM sistem_ayarlari WHERE anahtar = ?", (f"revoked_device_{cid}",)).fetchone()
                if row and row[0]:
                    with self._lock:
                        self._revoked_device_ids.add(cid)
                    return True
                else:
                    with self._lock:
                        self._unrevoked_devices_cache[cid] = now
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
        return False

_LOOPBACK_ADDRS = ('127.0.0.1', '::1', 'localhost')

def get_client_ip(req=None) -> str:
    """
    Güvenilir istemci IP'si.
    NEDEN: CF-Connecting-IP / X-Forwarded-For başlıkları istemci tarafından serbestçe yazılabilir.
    Yalnızca istek yerel cloudflared tünelinden (loopback) geliyorsa bu başlıklara güvenilir.
    """
    try:
        from flask import request as flask_req
        r = req or flask_req
        remote = str(r.remote_addr or '').strip()
        if remote in _LOOPBACK_ADDRS:
            fwd = r.headers.get('CF-Connecting-IP') or r.headers.get('X-Forwarded-For') or ''
            fwd = str(fwd).split(',')[0].strip()
            return fwd or remote
        return remote or 'unknown'
    except Exception:
        return 'unknown'

def is_local_console_request(req=None) -> bool:
    """İstek gerçekten bu makinenin konsolundan mı geliyor? (tünel trafiği hariç)"""
    try:
        from flask import request as flask_req
        r = req or flask_req
        if str(r.remote_addr or '').strip() not in _LOOPBACK_ADDRS:
            return False
        return not (r.headers.get('CF-Connecting-IP') or r.headers.get('X-Forwarded-For') or r.headers.get('CF-Ray'))
    except Exception:
        return False

def is_admin_authenticated(req=None) -> bool:
    """İsteğin Süper Admin yetkisine sahip olup olmadığını doğrular."""
    try:
        from flask import session as flask_session, request as flask_req
        from core.crypto import verify_admin_token
        r = req or flask_req
        if flask_session.get('is_admin'):
            return True
        adm_c = (
            r.cookies.get('bkst_admin_token')
            or r.cookies.get('admin_token')
            or r.headers.get('X-Admin-Token')
        )
        if adm_c and verify_admin_token(str(adm_c).strip()):
            return True
        auth_hdr = str(r.headers.get('Authorization') or '').strip()
        if auth_hdr.startswith('Bearer '):
            tok = auth_hdr[7:].strip()
            if verify_admin_token(tok):
                return True
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    return False

def clear_dealer_session(session_obj):
    """Bayi oturumuna ait oturum anahtarlarını temizler."""
    if not session_obj:
        return
    session_obj.pop('dealer_logged_in', None)
    session_obj.pop('dealer_username', None)
    session_obj.pop('active_bayi_kodu', None)
    session_obj.pop('mobile_quick_login', None)
    session_obj.pop('is_staff', None)
    session_obj.pop('staff_username', None)


# ── Ag ve Baglanti Kontrolu ──────────────────────────────────────────────────

def is_internet_available(timeout: float = 3.0, ttl: Optional[float] = None, *args, **kwargs) -> bool:
    """Internet baglantisinin varligini kontrol eder."""
    import socket
    try:
        with socket.create_connection(("1.1.1.1", 53), timeout=timeout):
            return True
    except Exception:
        return False

# Geriye dönük uyumluluk ve modüller arası thread-safe oturum iptal referansları
_revoked_dealers_lock = AuthService._lock
_revoked_mobile_tokens = AuthService._revoked_tokens
_revoked_staff_dealers: Set[str] = set()
_revoked_dealers = AuthService._revoked_dealers

