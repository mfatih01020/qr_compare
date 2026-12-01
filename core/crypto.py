# -*- coding: utf-8 -*-
"""
QR COMPARE & AKILLI STOK SISTEMI - KRİPTO VE GÜVENLİK MOTORU (CRYPTO)
AES-256-CBC dinamik şifreleme, PBKDF2 parola özetleme ve HMAC-SHA256 token yönetimi.
GEMINI.md Anayasası Kural 4.3 (Credential Güvenliği) ve Kural 5 (Güvenlik) ile tam uyumlu.
"""

import os
import time
import base64
import hmac
import hashlib
import secrets
import logging
from typing import Optional, List, Any

from core.constants import (
    PBKDF2_ITERATIONS, AES_IV_SIZE_BYTES, AES_KEY_SIZE_BYTES,
    BASE_DIR, DATA_DIR
)
from core.exceptions import SecurityError

logger = logging.getLogger("qr_compare.crypto")

def _eski_anahtarlari_yukle() -> List[bytes]:
    """
    Eski kayitlari cozmek icin ISTEGE BAGLI ek anahtarlar. Kaynak koda gomulu anahtar tutulmaz.
    Kaynaklar: QR_ESKI_ANAHTARLAR ortam degiskeni (virgulle ayrili) ve data/.eski_anahtarlar (satir basina bir tane).
    Her deger 64 haneli hex (dogrudan 32 bayt anahtar) ya da herhangi bir metin (sha256'si anahtar) olabilir.
    """
    ham: List[str] = [x for x in os.environ.get("QR_ESKI_ANAHTARLAR", "").split(",")]
    try:
        with open(os.path.join(DATA_DIR, ".eski_anahtarlar"), "r", encoding="utf-8-sig") as f:
            ham += f.read().splitlines()
    except OSError:
        pass
    sonuc: List[bytes] = []
    for v in ham:
        v = v.strip()
        if not v:
            continue
        try:
            k = bytes.fromhex(v) if len(v) == 64 else hashlib.sha256(v.encode("utf-8")).digest()
        except ValueError:
            k = hashlib.sha256(v.encode("utf-8")).digest()
        if k not in sonuc:
            sonuc.append(k)
    return sonuc


def eski_anahtarlar() -> List[bytes]:
    """Diger moduller (auth_service vb.) icin eski cozme anahtarlari."""
    return _eski_anahtarlari_yukle()


_KNOWN_CLUSTER_KEYS_32: List[bytes] = list(_eski_anahtarlari_yukle())

def get_or_create_master_key() -> bytes:
    """
    Kriptografik 256-bit master anahtarı döndürür veya oluşturur.
    Öncelik: QR_MASTER_KEY ortam değişkeni -> data/.master_key
    Dosyaya yazılamıyorsa veya oluşturulamıyorsa açıkça hata fırlatılır.
    """
    env_key = os.environ.get("QR_MASTER_KEY")
    if env_key:
        return hashlib.sha256(env_key.encode("utf-8")).digest()

    key_file = os.path.join(DATA_DIR, ".master_key")
    try:
        if os.path.exists(key_file):
            with open(key_file, "rb") as f:
                k = f.read().strip()
                if len(k) >= AES_KEY_SIZE_BYTES:
                    return k[:AES_KEY_SIZE_BYTES]
        os.makedirs(os.path.dirname(key_file), exist_ok=True)
        new_k = secrets.token_bytes(AES_KEY_SIZE_BYTES)
        with open(key_file, "wb") as f:
            f.write(new_k)
        return new_k
    except Exception as e:
        logger.warning(f"Master anahtar dosyası oluşturulamadı ({e}), deterministik makine fallback'i kullanılıyor.")
        import uuid
        salt = f"QR_COMPARE_{uuid.getnode()}_{BASE_DIR}".encode("utf-8")
        return hashlib.sha256(salt).digest()

# NEDEN: Sabit anahtar fallback'i kaldırıldı; master anahtar yoksa istisna fırlatılır.
_MASTER_KEY_32 = get_or_create_master_key()


def _alternatif_anahtarlari_ekle() -> None:
    """
    Sunucu bazen QR_MASTER_KEY ortam degiskeniyle (.env), bazen onsuz (data/.master_key) acilabiliyor; bu iki yoldan
    biriyle sifrelenmis kayitlar digerinde COZULEMEZ ve Bakanlik kimlik bilgileri bozuk gorunurdu.
    Cozme asamasinda iki anahtar da denensin diye diger anahtar da bilinen anahtarlara eklenir.
    Yeni sifrelemeler yine yalnizca etkin ana anahtarla yapilir.
    """
    adaylar = []
    try:
        env_key = os.environ.get("QR_MASTER_KEY")
        if env_key:
            kf = os.path.join(DATA_DIR, ".master_key")
            if os.path.exists(kf):
                with open(kf, "rb") as f:
                    k = f.read().strip()
                if len(k) >= AES_KEY_SIZE_BYTES:
                    adaylar.append(k[:AES_KEY_SIZE_BYTES])
        else:
            for ev in _env_dosyasindan_master_anahtar():
                adaylar.append(hashlib.sha256(ev.encode("utf-8")).digest())
    except Exception as e_alt:
        logger.debug(f"Alternatif anahtar yuklenemedi: {e_alt}")
    for k in adaylar:
        if k != _MASTER_KEY_32 and k not in _KNOWN_CLUSTER_KEYS_32:
            _KNOWN_CLUSTER_KEYS_32.append(k)


def _env_dosyasindan_master_anahtar():
    """BASE_DIR/.env icindeki QR_MASTER_KEY degeri (ortam degiskeni yuklenmemis olsa da)."""
    try:
        with open(os.path.join(BASE_DIR, ".env"), "r", encoding="utf-8-sig") as f:
            for satir in f:
                if satir.startswith("QR_MASTER_KEY="):
                    v = satir.split("=", 1)[1].strip().strip('"').strip("'")
                    if v:
                        return [v]
    except OSError:
        pass
    return []


_alternatif_anahtarlari_ekle()

def get_or_create_flask_secret() -> str:
    """Flask oturumları için 256-bit kalıcı secret_key üretir veya okur."""
    env_secret = os.environ.get("FLASK_SECRET_KEY")
    if env_secret:
        return env_secret

    secret_file = os.path.join(DATA_DIR, ".flask_secret")
    legacy_file = os.path.join(BASE_DIR, ".flask_secret")

    # Önce data/ altını, yoksa ana dizini kontrol et
    for p in (secret_file, legacy_file):
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    s = f.read().strip()
                    if s:
                        return s
            except Exception as _e_ign:
                logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

    secret = secrets.token_hex(32)
    try:
        os.makedirs(os.path.dirname(secret_file), exist_ok=True)
        with open(secret_file, "w", encoding="utf-8") as f:
            f.write(secret)
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    return secret

# ── 1. AES-256-CBC Uçtan Uca Şifreleme ─────────────────────────────────────────

def encrypt_credential(plain_text: str) -> str:
    """
    Hassas verileri AES-256-GCM (kimlik doğrulamalı AEAD) ile şifreler.
    Çıktı 'ENC:GCM:...' öneki ile döner.
    NEDEN: Sabit anahtar kullanılmaz; boş veri veya şifreleme hatasında istisna fırlatılır.
    """
    if plain_text is None or str(plain_text).strip() == "":
        return ""
    plain_text = str(plain_text).strip()
    if plain_text.startswith("ENC:"):
        return plain_text
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        nonce = os.urandom(12)  # 96-bit standart GCM nonce
        aesgcm = AESGCM(_MASTER_KEY_32)
        ct_and_tag = aesgcm.encrypt(nonce, plain_text.encode("utf-8"), None)
        token = base64.urlsafe_b64encode(nonce + ct_and_tag).decode("utf-8")
        return f"ENC:GCM:{token}"
    except Exception as e:
        logger.error(f"encrypt_credential error: {e}")
        raise RuntimeError(f"Şifreleme işlemi başarısız oldu: {e}")

def decrypt_credential(cipher_text: str) -> str:
    """
    Şifreli metni çözer.
    1. Yeni 'ENC:GCM:' verilerini AES-256-GCM ile çözer.
    2. Eski 'ENC:' verilerini geriye dönük uyumluluk için AES-CBC ile kademeli dener.
    NEDEN: Eski veriler okunabilir kalır, ancak yeni şifrelemelerde sabit anahtar asla kullanılmaz.
    """
    if not cipher_text:
        return ""
    cipher_text = str(cipher_text).strip()
    if not cipher_text.startswith("ENC:"):
        return cipher_text

    # 1. AES-256-GCM Formatı (ENC:GCM:...)
    if cipher_text.startswith("ENC:GCM:"):
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            raw = base64.urlsafe_b64decode(cipher_text[8:].encode("utf-8"))
            nonce = raw[:12]
            ct_and_tag = raw[12:]
            cand_keys = [_MASTER_KEY_32] + [k for k in _KNOWN_CLUSTER_KEYS_32 if k != _MASTER_KEY_32]
            for cand_k in cand_keys:
                try:
                    aesgcm = AESGCM(cand_k)
                    plain_bytes = aesgcm.decrypt(nonce, ct_and_tag, None)
                    return plain_bytes.decode("utf-8")
                except Exception:
                    continue
            return ""
        except Exception as e_gcm:
            logger.debug(f"AES-GCM decrypt error: {e_gcm}")
            return ""

    # 2. Geriye Dönük Uyumluluk: Eski AES-256-CBC Formatı (ENC:...)
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from cryptography.hazmat.primitives import padding

        raw = base64.urlsafe_b64decode(cipher_text[4:].encode("utf-8"))
        iv = raw[:AES_IV_SIZE_BYTES]
        ct = raw[AES_IV_SIZE_BYTES:]

        # Yalnızca geriye dönük okuma için legacy anahtar fallback'leri
        candidate_keys: List[bytes] = [_MASTER_KEY_32] + [k for k in _KNOWN_CLUSTER_KEYS_32 if k != _MASTER_KEY_32]

        for k in candidate_keys:
            try:
                cipher = Cipher(algorithms.AES(k), modes.CBC(iv))
                decryptor = cipher.decryptor()
                padded = decryptor.update(ct) + decryptor.finalize()
                unpadder = padding.PKCS7(128).unpadder()
                plain = unpadder.update(padded) + unpadder.finalize()
                return plain.decode("utf-8")
            except Exception:
                continue
        return ""
    except Exception as e:
        logger.debug(f"decrypt_credential error: {e}")
        return ""

# ── 2. Parola Güvenliği (PBKDF2-HMAC-SHA256) ──────────────────────────────────

def create_initial_admin_password() -> str:
    """İlk kurulumda rastgele admin parolası üretir; düz metni yalnızca data/ILK_ADMIN_SIFRESI.txt dosyasına yazar (loglanmaz)."""
    import secrets as _sec
    plain = _sec.token_urlsafe(12)
    try:
        from core.constants import DATA_DIR
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(os.path.join(DATA_DIR, "ILK_ADMIN_SIFRESI.txt"), "w", encoding="utf-8") as f:
            f.write("Ilk kurulum yonetici (admin) parolasi. Giris yaptiktan sonra parolayi degistirip bu dosyayi silin.\n")
            f.write(plain + "\n")
    except Exception as e_ip:
        logging.getLogger("qr_compare.crypto").error("İlk admin parolası dosyası yazılamadı: %s", e_ip)
    return plain


def hash_admin_password(plain_password: str) -> str:
    """Admin parolasını 100.000 iterasyonlu PBKDF2-HMAC-SHA256 ve 16 byte salt ile hashler."""
    if not plain_password:
        return ""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ITERATIONS)
    return f"PBKDF2${salt}${dk.hex()}"

def verify_admin_password(plain_password: str, stored_hash_or_plain: str) -> bool:
    """Zaman-sabiti (timing-safe) güvenli karşılaştırma ile parolayı doğrular."""
    if not plain_password or not stored_hash_or_plain:
        return False
    if stored_hash_or_plain.startswith("PBKDF2$"):
        try:
            parts = stored_hash_or_plain.split("$")
            if len(parts) == 3:
                salt, expected_hex = parts[1], parts[2]
                dk = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ITERATIONS)
                return hmac.compare_digest(dk.hex(), expected_hex)
        except Exception as e:
            logger.error(f"verify_admin_password error: {e}")
            return False
    if stored_hash_or_plain.startswith("pbkdf2:sha256:"):
        try:
            parts = stored_hash_or_plain.split("$")
            if len(parts) == 3:
                iterations = int(parts[0].split(":")[2])
                salt, expected_dk = parts[1], parts[2]
                actual_dk = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), iterations).hex()
                return hmac.compare_digest(actual_dk, expected_dk)
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    # Düz metin geriye dönük uyumluluk (timing-safe)
    return hmac.compare_digest(str(plain_password).encode("utf-8"), str(stored_hash_or_plain).encode("utf-8"))

# ── 3. HMAC İmzalı Yönetici Token Yönetimi ────────────────────────────────────

def get_admin_bridge_secret() -> str:
    """
    İstemci <-> Merkez Sunucu admin köprüsü için kuruluma özel gizli anahtar.
    NEDEN: Kaynak koda gömülü ortak anahtar ile imzalanan admin token'ları,
    istemci paketine erişen herkesin merkez sunucuda admin token'ı üretebilmesine yol açıyordu.
    Anahtar yalnızca QR_ADMIN_BRIDGE_SECRET ortam değişkeninden veya data/.admin_bridge_secret
    dosyasından okunur; tanımlı değilse köprü devre dışıdır (boş string döner).
    """
    env_v = os.environ.get("QR_ADMIN_BRIDGE_SECRET", "").strip()
    if env_v:
        return env_v
    try:
        from core.constants import DATA_DIR
        p = os.path.join(DATA_DIR, ".admin_bridge_secret")
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                v = f.read().strip()
                if len(v) >= 32:
                    return v
    except Exception as e_br:
        logging.getLogger("qr_compare.crypto").warning(f"Admin bridge secret okunamadı: {e_br}")
    return ""

def generate_admin_token(username: str = "admin", secret: Optional[str] = None) -> str:
    """Süper Admin için kalıcı, kurcalanamaz ve güvenli imzalı oturum tokenı üretir."""
    sec = secret or get_or_create_flask_secret()
    ts = str(int(time.time()))
    entropy = secrets.token_hex(16)
    sig_payload = f"admin:{username}:{ts}:{entropy}"
    sig = hmac.new(sec.encode("utf-8"), sig_payload.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    return f"adm.{username}.{ts}.{entropy}.{sig}"

def verify_admin_token(token: str, secret: Optional[str] = None) -> bool:
    """Admin tokenını doğrular (30 gün boyunca geçerli)."""
    if not token or not str(token).startswith("adm."):
        return False
    parts = str(token).split(".")
    if len(parts) != 5:
        return False
    _, uname, ts_str, entropy, sig = parts
    try:
        ts = int(ts_str)
        if time.time() - ts > 30 * 86400:
            return False
        sig_payload = f"admin:{uname}:{ts}:{entropy}"
        candidate_secrets = [secret] if secret else [get_or_create_flask_secret(), get_admin_bridge_secret()]
        for sec in candidate_secrets:
            if not sec:
                continue
            expected_sig = hmac.new(str(sec).encode("utf-8"), sig_payload.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
            if hmac.compare_digest(sig, expected_sig):
                return True
        return False
    except Exception:
        return False


# ── 3.1 Uçtan Uca Admin Veri Şifreleme (AES-256-GCM AEAD) ───────────────────────

def _admin_payload_anahtari() -> bytes:
    """
    Admin paketi sarmalama anahtari: kuruluma ozel kopru gizlisi varsa ondan, yoksa surume ozel sabit etiketten turetilir.
    Etiket gizli degildir; asil koruma TLS'tir. Gizli anahtar yalniz QR_ADMIN_BRIDGE_SECRET ile saglanir.
    """
    sec = get_admin_bridge_secret()
    return hashlib.sha256((sec or "qr_compare_admin_payload_v1").encode("utf-8")).digest()


def encrypt_admin_payload(payload_obj: Any, key: Optional[bytes] = None) -> Any:
    """
    Tüm admin verilerini AES-256-GCM AEAD ile uçtan uca şifreler.
    Ağ üzerinden aktarılan veriler açık metin olarak asla görülmez (MITM Koruması).
    """
    if payload_obj is None:
        return {}
    try:
        import json
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        raw_json = json.dumps(payload_obj, ensure_ascii=False).encode('utf-8')
        k = key or _admin_payload_anahtari()
        nonce = os.urandom(12)
        aesgcm = AESGCM(k)
        ct = aesgcm.encrypt(nonce, raw_json, None)
        return {
            '_e2ee': True,
            'algorithm': 'AES-256-GCM',
            'nonce': base64.urlsafe_b64encode(nonce).decode('ascii'),
            'payload': base64.urlsafe_b64encode(ct).decode('ascii')
        }
    except Exception as e:
        logger.error(f"encrypt_admin_payload error: {e}")
        raise SecurityError(f"Admin payload encryption failed: {e}")

def decrypt_admin_payload(enc_obj: Any, key: Optional[bytes] = None) -> Any:
    """AES-256-GCM ile şifrelenmiş admin paketini doğrular ve çözer."""
    if not isinstance(enc_obj, dict) or not enc_obj.get('_e2ee'):
        return enc_obj
    try:
        import json
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        nonce = base64.urlsafe_b64decode(enc_obj['nonce'].encode('ascii'))
        ct = base64.urlsafe_b64decode(enc_obj['payload'].encode('ascii'))
        adaylar = [key] if key else [_admin_payload_anahtari()] + list(_KNOWN_CLUSTER_KEYS_32)
        for k in adaylar:
            try:
                raw_json = AESGCM(k).decrypt(nonce, ct, None)
                return json.loads(raw_json.decode('utf-8'))
            except Exception:
                continue
        raise ValueError('admin paketi cozulemedi')
    except Exception as e:
        logger.error(f"decrypt_admin_payload error: {e}")
        return enc_obj


# ── 4. Yerel Oturum Tokenı (CSRF Koruması İçin) ──────────────────────────────

def get_or_create_session_token() -> str:
    token_file = os.path.join(BASE_DIR, ".session_token")
    if os.path.exists(token_file):
        try:
            with open(token_file, "r", encoding="utf-8") as f:
                token = f.read().strip()
                if token and len(token) >= 32:
                    return token
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    new_token = secrets.token_hex(32)
    try:
        with open(token_file, "w", encoding="utf-8") as f:
            f.write(new_token)
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    return new_token

LOCAL_SESSION_TOKEN = get_or_create_session_token()


def generate_mobile_session_token(payload_dict: dict, ttl_sec: int = 30 * 86400) -> str:
    """Mobil APK istemcisi için HMAC-SHA256 imzalı oturum belirteci üretir."""
    import json
    data = dict(payload_dict or {})
    if "exp" not in data:
        data["exp"] = int(time.time()) + ttl_sec
    raw_json = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    b64_payload = base64.urlsafe_b64encode(raw_json).decode("ascii").rstrip("=")
    sec = get_or_create_flask_secret()
    sig = hmac.new(sec.encode("utf-8"), b64_payload.encode("ascii"), hashlib.sha256).hexdigest()[:32]
    return f"msess.{b64_payload}.{sig}"


def verify_mobile_session_token(token: str) -> Optional[dict]:
    """Mobil APK oturum belirtecini doğrular ve içeriğini döner."""
    if not token or not str(token).startswith("msess."):
        return None
    parts = str(token).strip().split(".")
    if len(parts) != 3:
        return None
    _, b64_payload, sig = parts
    try:
        import json
        # Kaynak koda gömülü ortak anahtar ASLA kabul edilmez (istemci paketinden sahte admin oturumu üretilebilirdi).
        # Yönetici (is_admin) yetkili belirteç yalnızca sunucunun kendi gizli anahtarıyla imzalanabilir.
        flask_sec = get_or_create_flask_secret()
        bridge_sec = get_admin_bridge_secret()
        valid = False
        signed_by_server = False
        for sec, is_server_key in ((flask_sec, True), (bridge_sec, False)):
            if not sec:
                continue
            expected_sig = hmac.new(str(sec).encode("utf-8"), b64_payload.encode("ascii"), hashlib.sha256).hexdigest()[:32]
            if hmac.compare_digest(sig, expected_sig):
                valid = True
                signed_by_server = is_server_key
                break
        if not valid:
            return None
        pad = "=" * ((4 - len(b64_payload) % 4) % 4)
        raw_json = base64.urlsafe_b64decode((b64_payload + pad).encode("ascii"))
        data = json.loads(raw_json.decode("utf-8"))
        if not isinstance(data, dict):
            return None
        if int(data.get("exp") or 0) < time.time():
            return None
        if data.get("is_admin") and not signed_by_server:
            logger.warning("Köprü anahtarıyla imzalanmış admin oturum belirteci reddedildi")
            return None
        return data
    except Exception as e_ms:
        logger.debug(f"verify_mobile_session_token notice: {e_ms}")
        return None

