import logging
logger = logging.getLogger('qr_compare')
# ==============================================================================
# QR COMPARE & AKILLI STOK SISTEMI - YAPILANDIRMA YONETICISI (CONFIG)
# Ortam degiskenlerini guvenle okuyan ve dogrulayan merkezi sinif
# ==============================================================================

import os
import sys
import secrets
import hashlib
from typing import Optional
from core.constants import (
    BASE_DIR, DATA_DIR, DEFAULT_DB_PATH, DEV_DB_PATH,
    DEFAULT_PORT, DEFAULT_WAITRESS_THREADS, DEFAULT_CONNECTION_LIMIT,
    AES_KEY_SIZE_BYTES
)

def _auto_heal_server_scripts():
    """Geriye dönük uyumluluk: Sunucu ve istemci tek kaynak kodu paylaşır, kopyalama yapılmaz."""
    return None


class AppConfig:
    _instance: Optional['AppConfig'] = None

    def __init__(self):
        self._load_env_file()

    @classmethod
    def get_instance(cls) -> 'AppConfig':
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _load_env_file(self):
        """Varsa .env dosyasindaki key=value ciftlerini os.environ'a aktarir."""
        env_path = os.path.join(BASE_DIR, ".env")
        if os.path.exists(env_path):
            try:
                with open(env_path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            k, v = line.split("=", 1)
                            k, v = k.strip(), v.strip()
                            if k not in os.environ:
                                os.environ[k] = v
            except Exception as e:
                import logging
                logging.getLogger("qr_compare.config").warning(".env yapılandırma dosyası okunurken hata: %s", e)

    @property
    def app_env(self) -> str:
        """Ortam bilgisi: 'production' veya 'staging'."""
        env = os.environ.get("APP_ENV", "production").strip().lower()
        return "staging" if env in ("staging", "test", "stage") else "production"

    @property
    def is_staging(self) -> bool:
        return self.app_env == "staging"

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_dev_mode(self) -> bool:
        dev_val = os.environ.get("DEV_MODE", "0").strip() == "1"
        if self.is_production and dev_val:
            logger.critical("GÜVENLİK ENGELİ: PRODUCTION ortamında DEV_MODE=1 açılamaz!")
            return False
        return dev_val

    def validate_environment(self) -> None:
        """Üretim ortamı güvenlik denetimlerini yürütür."""
        if self.is_production and os.environ.get("DEV_MODE", "0").strip() == "1":
            raise RuntimeError("KRİTİK GÜVENLİK ENGELİ: PRODUCTION ortamında DEV_MODE=1 ile sunucu başlatılamaz!")

    @property
    def version_info(self) -> dict:
        """Uygulama sürüm bilgisini tek merkezden (version.json) dinamik olarak okur."""
        import json
        v_path = os.path.join(BASE_DIR, "version.json")
        info = {
            "version": "v3.9.0",
            "short_version": "v3.9",
            "assembly_version": "3.9.0.0",
            "commit": "",
            "date": "",
            "message": "Sistem Güncel"
        }
        if os.path.exists(v_path):
            try:
                with open(v_path, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
                    ver = str(data.get("version", "v3.9.0")).strip()
                    if not ver.startswith("v"):
                        ver = f"v{ver}"
                    clean_nums = [p for p in ver.lstrip("vV").split(".") if p.isdigit()]
                    while len(clean_nums) < 4:
                        clean_nums.append("0")
                    info["version"] = ver
                    info["short_version"] = f"v{clean_nums[0]}.{clean_nums[1]}"
                    info["assembly_version"] = ".".join(clean_nums[:4])
                    info["commit"] = str(data.get("commit", "")).strip()
                    info["date"] = str(data.get("date", "")).strip()
                    info["message"] = str(data.get("message", "Sistem Güncel")).strip()
            except Exception as _e_ign:
                logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
        return info

    @property
    def app_version(self) -> str:
        return self.version_info["version"]

    @property
    def app_short_version(self) -> str:
        return self.version_info["short_version"]

    @property
    def port(self) -> int:
        try:
            return int(os.environ.get("PORT", str(DEFAULT_PORT)))
        except ValueError:
            return DEFAULT_PORT

    @property
    def waitress_threads(self) -> int:
        try:
            return int(os.environ.get("WAITRESS_THREADS", str(DEFAULT_WAITRESS_THREADS)))
        except ValueError:
            return DEFAULT_WAITRESS_THREADS

    @property
    def waitress_connection_limit(self) -> int:
        try:
            return int(os.environ.get("WAITRESS_CONNECTION_LIMIT", str(DEFAULT_CONNECTION_LIMIT)))
        except ValueError:
            return DEFAULT_CONNECTION_LIMIT

    @property
    def ssl_verify(self) -> bool:
        return os.environ.get("QR_SSL_VERIFY", "1").strip() == "1"

    @property
    def firebase_relay_url(self) -> str:
        default_url = (
            "https://qr-stok-64d79-default-rtdb.europe-west1.firebasedatabase.app/server_info_staging.json"
            if self.is_staging
            else "https://qr-stok-64d79-default-rtdb.europe-west1.firebasedatabase.app/server_info.json"
        )
        return os.environ.get("FIREBASE_RELAY_URL", default_url).strip()

    @property
    def firebase_write_url(self) -> str:
        """Yazma adresi: FIREBASE_AUTH (veritabani gizli anahtari/token) varsa ?auth= olarak eklenir."""
        from urllib.parse import quote
        url = self.firebase_relay_url
        auth = os.environ.get("FIREBASE_AUTH", "").strip()
        if not auth:
            return url
        return url + ("&" if "?" in url else "?") + "auth=" + quote(auth, safe="")

    @property
    def db_path(self) -> str:
        if self.is_dev_mode:
            return DEV_DB_PATH
        return os.environ.get("DATABASE_PATH", DEFAULT_DB_PATH).strip()

    @property
    def mobile_qr_salt(self) -> str:
        # NEDEN: DEFAULT_MOBILE_SALT kaldirildi. Yalnizca ortam degiskeninden veya guvenli dosyadan dinamik salt okunur.
        env_salt = os.environ.get("MOBILE_QR_SALT")
        if env_salt and env_salt.strip():
            return env_salt.strip()
        salt_file = os.path.join(DATA_DIR, ".mobile_qr_salt")
        try:
            if os.path.exists(salt_file):
                with open(salt_file, "r", encoding="utf-8") as f:
                    s = f.read().strip()
                    if s:
                        return s
            os.makedirs(DATA_DIR, exist_ok=True)
            new_salt = secrets.token_hex(32)
            with open(salt_file, "w", encoding="utf-8") as f:
                f.write(new_salt)
            return new_salt
        except Exception as e:
            raise RuntimeError(f"Mobil QR salt degeri kalici olarak saklanamadi: {e}")

    def get_or_create_master_key(self) -> bytes:
        """
        Dinamik AES-256 Anahtarını tek merkezden (core.crypto) döndürür.
        """
        from core.crypto import get_or_create_master_key
        return get_or_create_master_key()

    def get_or_create_flask_secret(self) -> str:
        """Flask oturum gizli anahtarını (secret_key) dinamik ve güvenli olarak üretir."""
        secret_env = os.environ.get("FLASK_SECRET_KEY")
        if secret_env:
            return secret_env
        secret_file = os.path.join(DATA_DIR, ".flask_secret")
        try:
            if os.path.exists(secret_file):
                with open(secret_file, "r", encoding="utf-8") as f:
                    s = f.read().strip()
                    if s:
                        return s
            os.makedirs(DATA_DIR, exist_ok=True)
            new_secret = secrets.token_hex(32)
            with open(secret_file, "w", encoding="utf-8") as f:
                f.write(new_secret)
            return new_secret
        except Exception as e:
            import logging
            logging.getLogger("qr_compare.config").warning(
                "Flask gizli anahtar dosyası yazılamadı, oturuma özel rastgele anahtar kullanılıyor: %s", e
            )
            return secrets.token_hex(32)


def is_allowed_server_url(url: str) -> bool:
    """
    Merkez sunucu ve senkronizasyon adreslerinin izin verilen domain/IP listesinde 
    olup olmadığını doğrular (SSRF Koruması).
    """
    import urllib.parse
    try:
        raw_url = str(url or "").strip()
        if not raw_url:
            return False
        if not (raw_url.startswith("http://") or raw_url.startswith("https://")):
            raw_url = f"https://{raw_url}"
        parsed = urllib.parse.urlparse(raw_url)
        host = (parsed.hostname or "").lower()
        if not host:
            return False
        # Yerel loopback adresleri
        if host in ("localhost", "127.0.0.1", "::1"):
            return True
        # Cloudflare Zero-Trust tünel domainleri
        if host.endswith(".trycloudflare.com") or host == "trycloudflare.com":
            return True
        # Kurumsal yerel intranet domainleri
        if host.endswith(".local") or host.endswith(".lan") or host.endswith(".corp"):
            return True
        # Özel IPv4 adres aralıkları (10.x.x.x, 172.16-31.x.x, 192.168.x.x)
        parts = host.split(".")
        if len(parts) == 4 and all(p.isdigit() for p in parts):
            ip_nums = [int(p) for p in parts]
            if ip_nums[0] == 10:
                return True
            if ip_nums[0] == 172 and 16 <= ip_nums[1] <= 31:
                return True
            if ip_nums[0] == 192 and ip_nums[1] == 168:
                return True
        return False
    except Exception:
        return False



def _is_server_host():
    """
    Bu makinenin Merkez Sunucu olup olmadığını KESİN OLARAK belirler.
    Sunucu Cihazı hiçbir koşulda istemci olarak çalışamaz.
    """
    try:
        real_dir = os.path.dirname(os.path.abspath(__file__))
        base_dir_lower = real_dir.lower()
        # 1. Klasördeki kesin sunucu işaretçileri
        if os.path.exists(os.path.join(real_dir, "SUNUCU_CIHAZ.txt")) or os.path.exists(os.path.join(real_dir, "SERVER_MODE")):
            return True
        parent_dir = os.path.dirname(real_dir)
        if os.path.exists(os.path.join(parent_dir, "SUNUCU_CIHAZ.txt")) or os.path.exists(os.path.join(parent_dir, "SERVER_MODE")):
            return True
        # 2. Ortam değişkenleri
        if os.environ.get("SUPERVISOR_MANAGED_TUNNEL") == "1" or os.environ.get("IS_SERVER") == "1" or os.environ.get("QR_ROLE") == "SERVER":
            return True
        # 3. Dizin yolu kontrolü (büyük/küçük harf duyarsız)
        if "bkstsunucu" in base_dir_lower or "sunucu" in base_dir_lower:
            return True
        # 4. Script adı
        script_name = os.path.basename(sys.argv[0] if sys.argv else '').lower()
        if "sunucu" in script_name or script_name == "sunucu_app.py":
            return True
        # 5. Komut satırı argümanı
        if any(arg in ('--server', '--sunucu', '-s') for arg in (sys.argv or [])):
            return True
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    return False

