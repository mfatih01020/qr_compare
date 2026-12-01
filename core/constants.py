# ==============================================================================
# QR COMPARE & AKILLI STOK SISTEMI - MERKEZI SABITLER (CONSTANTS)
# Magic number ve sihirli string'lerin tek merkezden yonetimi
# ==============================================================================

import os

ADMIN_BAYI_KODU: str = "bayi_00000"
LOG_CATEGORIES: tuple = ("GÜVENLİK", "OTURUM", "SENKRONİZASYON", "KAREKOD_STOK", "BAKANLIK_API", "SİSTEM")

# --- Windows Islem ve Process Yonetimi ---
CREATE_NO_WINDOW: int = 0x08000000
DETACHED_PROCESS: int = 0x00000008
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE: int = 0x00002000

# --- Kriptografi ve Guvenlik Parametreleri ---
PBKDF2_ITERATIONS: int = 100_000
AES_KEY_SIZE_BYTES: int = 32
AES_IV_SIZE_BYTES: int = 16
SALT_SIZE_BYTES: int = 16
# NEDEN: Salt yalnizca MOBILE_QR_SALT ortam degiskeninden veya dinamik kasadan uretilir.

# --- Veritabani (SQLite & PostgreSQL) Parametreleri ---
DEFAULT_BUSY_TIMEOUT_MS: int = 5000
DEFAULT_CACHE_SIZE_KB: int = -2000  # -8000 KiB = 7.8 MB (hafif ve guvenli tavan)
DEFAULT_TEMP_STORE: str = "MEMORY"
MAX_DEBUG_LOG_DAYS: int = 7
MAX_DEBUG_LOG_ROWS: int = 5000
SCHEMA_VERSION: int = 4  # PRAGMA user_version ile takip edilir

# --- Sunucu & Ag Parametreleri ---
DEFAULT_PORT: int = 5050  # eski surum (stok_fatih) 5000 kullanir; ikisi ayni anda calisabilsin diye farkli
DEFAULT_WAITRESS_THREADS: int = 64
DEFAULT_CONNECTION_LIMIT: int = 1000
HTTP_REQUEST_TIMEOUT_SEC: int = 15
MAX_EXPONENTIAL_BACKOFF_SEC: int = 60
BASE_BACKOFF_SEC: float = 1.5

# --- Mobil Oturum Sureleri (Saat Cinsinden) ---
ALLOWED_MOBILE_SESSION_HOURS: tuple = (1, 3, 12, 24, 168)
DEFAULT_MOBILE_SESSION_HOURS: int = 12

# --- Dosya Yollari ---
BASE_DIR: str = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR: str = os.path.join(BASE_DIR, "data")
STATIC_DIR: str = os.path.join(BASE_DIR, "static")
TEMPLATES_DIR: str = os.path.join(BASE_DIR, "templates")
def _resolve_writable_dir():
    # 1. Once data/ altindaki cikis_kayitlari.db kontrol et (kanonik konum)
    cand_data = os.path.join(DATA_DIR, "cikis_kayitlari.db")
    if os.path.exists(cand_data) and os.access(DATA_DIR, os.W_OK):
        return DATA_DIR
    # 2. Kok dizinde cikis_kayitlari.db varsa ve data yoksa koru
    cand_base = os.path.join(BASE_DIR, "cikis_kayitlari.db")
    if os.path.exists(cand_base) and os.access(BASE_DIR, os.W_OK):
        return BASE_DIR
    # 3. data dizini yazilabilirse data'yi tercih et
    if os.access(DATA_DIR, os.W_OK):
        return DATA_DIR
    for cand in [os.environ.get("PROGRAMDATA"), os.environ.get("LOCALAPPDATA"), BASE_DIR]:
        if cand:
            p = os.path.join(cand, "QRCompare")
            try:
                os.makedirs(p, exist_ok=True)
                test_f = os.path.join(p, ".perm_test")
                with open(test_f, "w") as tf: tf.write("1")
                os.remove(test_f)
                return p
            except Exception:
                continue
    return DATA_DIR

DB_DIR: str = _resolve_writable_dir()
DEFAULT_DB_PATH: str = os.path.join(DB_DIR, "cikis_kayitlari.db")
DEV_DB_PATH: str = os.path.join(DB_DIR, "cikis_kayitlari_dev.db")

DB_PATH: str = DEFAULT_DB_PATH
DATABASE_PATH: str = DB_PATH
MASTER_KEY_FILE: str = os.path.join(DATA_DIR, ".master_key")
FLASK_SECRET_KEY_FILE: str = os.path.join(DATA_DIR, ".flask_secret")
SERVER_ROLE_ENV: str = "QR_ROLE"
LOGS_DIR: str = os.path.join(BASE_DIR, "logs")
LOG_FILE_PATH: str = os.path.join(LOGS_DIR, "app.log")
MAX_LOG_FILE_BYTES: int = 1_048_576
BACKUP_LOG_COUNT: int = 5
DEFAULT_MMAP_SIZE_BYTES: int = 64 * 1024 * 1024
