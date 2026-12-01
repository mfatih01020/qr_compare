# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - ENTERPRISE SAAS UYGULAMA GİRİŞ NOKTASI (BOOTSTRAP)
Sadece uygulama başlatma ve sunucu dinleme (Waitress Multi-Thread) içerir.
Tüm uygulama yapılandırması ve yaşam döngüsü 'core/app_factory.py' içindedir.
GEMINI.md Anayasası Kural 2.4 (Bootstrap Ayrımı) ve Kural 3.1 ile tam uyumlu.
"""

import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
try:
    os.chdir(BASE_DIR)
except Exception as _e_cd:
    if sys.stderr and hasattr(sys.stderr, 'write'):
        sys.stderr.write(f"Dizin degistirme uyarisi: {_e_cd}\n")

# pythonw ve gömülü GUI koruması: sys.stdout / sys.stderr None ise çökmesini önle
if sys.stdout is None:
    try:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    except OSError as _e_so:
        sys.__stderr__ and sys.__stderr__.write(f"stdout yonlendirilemedi: {_e_so}\n")
if sys.stderr is None:
    try:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    except OSError as _e_se:
        sys.__stdout__ and sys.__stdout__.write(f"stderr yonlendirilemedi: {_e_se}\n")

# Modül döngüsünü (circular import) ve yeniden yüklemeyi önlemek için sys.modules kaydı
if 'app' not in sys.modules:
    sys.modules['app'] = sys.modules.get('__main__') or sys.modules[__name__]

import logging
from typing import Optional

# ── 1. BAĞIMLILIK KONTROLÜ VE LOGGING KURULUMU ─────────────────────────────────
def _ensure_dependencies():
    deps_ok_file = os.path.join(BASE_DIR, "data", ".deps_ok")
    if os.path.exists(deps_ok_file):
        try:
            import time
            if (time.time() - os.path.getmtime(deps_ok_file)) < 86400 * 7:
                return
        except Exception as _e_mtime:
            if sys.stderr and hasattr(sys.stderr, 'write'):
                sys.stderr.write(f"Bagimlilik onbellek kontrol uyarisi: {_e_mtime}\n")

    required = ["flask", "requests", "pandas", "openpyxl", "waitress"]
    missing = []
    for pkg in required:
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)
    if missing:
        import subprocess
        try:
            subprocess.run([sys.executable, "-m", "pip", "install", "-q"] + missing, check=True)
        except Exception as e:
            if sys.stderr and hasattr(sys.stderr, 'write'):
                try: sys.stderr.write(f"Kritik paket kurulum hatası: {e}\n")
                except Exception: pass
    else:
        try:
            os.makedirs(os.path.join(BASE_DIR, "data"), exist_ok=True)
            with open(deps_ok_file, "w", encoding="utf-8") as f_ok:
                f_ok.write("OK")
        except Exception as _e_wok:
            if sys.stderr and hasattr(sys.stderr, 'write'):
                sys.stderr.write(f"deps_ok dosyasi yazilamadi: {_e_wok}\n")

_ensure_dependencies()

from core.logging_setup import setup_logging, SafeRotatingFileHandler, SecurityLogFilter
setup_logging()
logger = logging.getLogger("qr_compare.app")

# ── 2. SABİTLER, KRİPTO VE VERİTABANI YÖNETİMİ (RE-EXPORT) ──────────────────────
from core.constants import (
    BASE_DIR, DB_PATH, DEFAULT_DB_PATH, MASTER_KEY_FILE,
    FLASK_SECRET_KEY_FILE, SERVER_ROLE_ENV
)
from core.crypto import (
    encrypt_credential, decrypt_credential, hash_admin_password,
    verify_admin_password, generate_admin_token, verify_admin_token,
    LOCAL_SESSION_TOKEN, get_or_create_session_token,
    get_or_create_flask_secret, get_or_create_master_key
)
from core.database import (
    DatabaseManager, ensure_db_schema, _optimized_sqlite_connect,
    get_sqlite_connection
)
from core.state import (
    AppState, _global_state, db_write_lock as _db_write_lock,
    user_cache_map as _user_cache_map,
    state_lock as _state_lock, settings_mem_lock as _settings_mem_lock,
    settings_mem_cache as _settings_mem_cache, compare_cache_lock as _compare_cache_lock,
    compare_cache_map as _compare_cache_map, login_attempts as _login_attempts,
    login_attempts_lock as _login_attempts_lock, server_online_lock as _server_online_lock,
    server_online_cache as _server_online_cache
)

# ── 3. SERVİSLER VE İŞÇİLER (RE-EXPORT - KURAL 3.1 İSİM SABİTLİĞİ) ──────────────
from services.auth_service import (
    AuthService, is_admin_authenticated, clear_dealer_session,
    is_internet_available, get_client_ip, is_local_console_request
)
from services.dealer_service import (
    get_merkez_sunucu_url, resolve_dealer_code,
    get_system_setting, set_system_setting, delete_system_setting,
    read_bkst_credentials, save_bkst_credentials, find_dealer_by_credential,
    get_current_active_bayi, get_dealer_bkst_context, clean_dealer_name,
    clean_user_name, is_demo_mode, set_demo_mode, get_bayi_by_code
)
from services.stock_service import save_bkst_data_to_db, get_bkst_cache
from services.exit_service import (
    mark_locally_deleted, is_recently_deleted,
    _local_item_count, _local_item_count_cached
)
from services.gs1_parser import (
    resolve_product_from_cache, check_is_parti_no, check_is_gtin_no,
    clean_qr_str, clean_qr_str as normalize_qr, parse_gs1_qr,
    extract_gtin, extract_sn, extract_lot, extract_skt, extract_uretim_tarihi,
    find_koli_column, parse_barcode_flexible, build_gtin_name_map,
    parse_system_file, parse_sales_file
)
from services.bku_engine import (
    seed_bku_knowledge_base, _pull_bku_pool_from_server_or_cloud,
    classify_pesticide_type, _tr_norm, _get_bku_roadmap_stats,
    _get_bku_rehber_rows, _merge_bku_rehber_rows, get_known_bku_route_from_db,
    get_known_pests_from_db, get_local_inventory_brands, get_sub_plants_for_crop,
    sync_dealer_inventory_bku_roadmap, _extract_brands_from_product_names,
    _PLANT_BKU_RUHSAT_CACHE, _SMART_ROUTING_RAM_CACHE
)
from services.log_service import (
    log_debug, _read_log_file_lines, get_recent_app_log_errors,
    import_app_log_to_debug_logs, _start_async_debug_log_worker
)
from services.bkst_service import BKSTService, get_bkst_authenticated_session
from services.bkst_fetcher import _set_bkst_state, _mark_offline

from workers.tunnel_worker import (
    get_current_tunnel_url, _start_cloudflare_tunnel, _start_tunnel_heartbeat,
    _setup_windows_job, _cleanup_all_child_processes, _is_server_host,
    publish_tunnel_to_firebase, _write_tunnel_status_file, PUBLIC_TUNNEL_URL
)
from workers.sync_worker import (
    sync_pending_records_to_server, _start_sync_scheduler,
    _auto_pull_exit_list_from_server, _flush_pending_deletes,
    _set_sync_flag, _sync_http_get, _sync_http_post, _get_sync_http_session
)
from workers.server_pull_worker import _start_server_pull_worker
from workers.memory_guardian import _start_memory_guardian_worker
from workers.bku_crawler_worker import start_bku_ministry_crawler_worker

# ── 4. İZOLE BAYİ KİLİT YÖNETİCİSİ (GEMINI.md Madde 1.2 & 2) ───────────────────
_dealer_locks = {}
_dealer_locks_lock = __import__('threading').Lock()

def get_dealer_write_lock(bayi_kodu: Optional[str] = None):
    """Her bayi için izole kilit üretir; tek bir bayinin yükü diğer bayileri bloklamaz."""
    bk = str(bayi_kodu or '').strip()
    if not bk or bk in ('__GLOBAL__', 'None', '__NONE__'):
        return _db_write_lock
    with _dealer_locks_lock:
        if bk not in _dealer_locks:
            _dealer_locks[bk] = __import__('threading').Lock()
        return _dealer_locks[bk]

_sync_lock = _db_write_lock
def acquire_sync_lock(bayi_kodu=None):
    return get_dealer_write_lock(bayi_kodu).acquire(timeout=10.0)

def release_sync_lock(bayi_kodu=None):
    try:
        get_dealer_write_lock(bayi_kodu).release()
    except RuntimeError as _e_lck:
        import logging
        logging.getLogger("SYNC").warning(f"Kilit serbest birakilamadi veya zaten birakilmis: {_e_lck}")

_bkst_session_lock = __import__('threading').Lock()
_bkst_session_cache = {'session': None, 'gln': None, 'token2': None, 'ts': 0}
SSL_VERIFY = True

# ── 5. FLASK APPLICATION FACTORY BAŞLATICI ─────────────────────────────────────
from core.app_factory import create_app, start_background_workers, init_application
from blueprints.auth_bp import api_system_login

app = create_app()

def get_local_ip() -> str:
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return '127.0.0.1'

# ── 6. ANA ÇALIŞTIRMA (WAITRESS 64 THREADS) ────────────────────────────────────
if __name__ == '__main__':
    _setup_windows_job()
    init_application()

    is_server = (
        '--server' in sys.argv or 
        os.environ.get(SERVER_ROLE_ENV) == 'server' or 
        _is_server_host()
    )
    if is_server:
        os.environ[SERVER_ROLE_ENV] = 'server'
        logger.info("QR COMPARE MERKEZ SUNUCU (SaaS Core) devrede.")
    else:
        logger.info("QR COMPARE İSTEMCİ / İSTASYON modu devrede.")

    port = int(os.environ.get("PORT", 5000))
    local_ip = get_local_ip()

    from waitress import serve
    print(f"\n=======================================================")
    print(f"  * * *   Q R   C O M P A R E   S A A S   * * *        ")
    print(f"=======================================================")
    print(f"  [+] Dinleme Modu : 0.0.0.0:{port} (Tüm Ağ Kartları Aktif)")
    print(f"  [+] Bu Cihazdan  : http://localhost:{port}")
    print(f"  [+] Yerel Ağdan  : http://{local_ip}:{port}")
    print(f"  [+] Mimari       : Waitress Multi-Thread (64 Workers)")
    print(f"=======================================================\n")
    serve(app, host='0.0.0.0', port=port, threads=64, channel_timeout=120)
