import hashlib
import socket
from flask import current_app, send_from_directory
from services.auth_service import (
    _revoked_dealers_lock, _revoked_mobile_tokens, _revoked_staff_dealers, _revoked_dealers,
    is_admin_authenticated
)
from core.config import AppConfig, is_allowed_server_url
from services.dealer_service import resolve_dealer_code, clean_user_name
try:
    from workers.sync_worker import sync_pending_records_to_server, _auto_pull_exit_list_from_server
except Exception:
    sync_pending_records_to_server = lambda *a, **kw: None
    _auto_pull_exit_list_from_server = lambda *a, **kw: None

# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - SISTEM VE GUNCELLEME BLUEPRINT (SYSTEM BP)
Sistem kullanici bilgisi, senkron durumu, guncelleme kontrol/uygulama ve sistem yeniden baslatma.
GEMINI.md Anayasasi Kural 3.1 ve Kural 9.2 ile tam uyumlu.
"""
import os
import re
import sys
import io
import json
import sqlite3
import logging
import threading
import time
import requests
import subprocess
from datetime import datetime
from typing import Dict, Any, List, Optional
from flask import Blueprint, request, jsonify, render_template, redirect, make_response, send_file, session as flask_session, Response, stream_with_context

from core.constants import DB_PATH, BASE_DIR
from core.crypto import decrypt_credential, encrypt_credential
from services.auth_service import clear_dealer_session, AuthService

logger = logging.getLogger("qr_compare.system_bp")
system_bp = Blueprint('system_bp', __name__)
SSL_VERIFY = True
_app_bkst_synced = False
bkst_status = 'idle'
bkst_message = ''
bkst_online = None
bkst_fetched_count = 0
_hb_fwd_running = False
_hb_fwd_lock = threading.Lock()
_last_hb_fwd_time = 0.0


def _get_app_symbol(name, fallback=None):
    app_m = sys.modules.get('app') or sys.modules.get('sunucu_app') or sys.modules.get('__main__')
    if app_m and hasattr(app_m, name):
        return getattr(app_m, name)
    try:
        from core.state import AppState
        st = AppState.get_instance()
        if hasattr(st, name):
            return getattr(st, name)
        clean_name = name.lstrip('_')
        if hasattr(st, clean_name):
            return getattr(st, clean_name)
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    return fallback

class _LockProxy:
    def __init__(self, name):
        self.name = name
    def __enter__(self):
        lock = _get_app_symbol(self.name)
        if lock and hasattr(lock, '__enter__'):
            return lock.__enter__()
        return self
    def __exit__(self, *args):
        lock = _get_app_symbol(self.name)
        if lock and hasattr(lock, '__exit__'):
            return lock.__exit__(*args)

_state_lock = _LockProxy('_state_lock')
_db_write_lock = _LockProxy('_db_write_lock')
get_dealer_write_lock = lambda *a, **kw: _get_app_symbol('get_dealer_write_lock', lambda b=None: _db_write_lock)(*a, **kw)
log_debug = lambda *a, **kw: _get_app_symbol('log_debug', lambda *args, **kwargs: None)(*a, **kw)
get_current_active_bayi = lambda *a, **kw: _get_app_symbol('get_current_active_bayi', lambda: ('', ''))(*a, **kw)
get_bayi_by_code = lambda *a, **kw: _get_app_symbol('get_bayi_by_code', lambda *args: None)(*a, **kw)
read_bkst_credentials = lambda *a, **kw: _get_app_symbol('read_bkst_credentials', lambda: ('', '', '', ''))(*a, **kw)
get_merkez_sunucu_url = lambda *a, **kw: _get_app_symbol('get_merkez_sunucu_url', lambda *args, **kwargs: '')(*a, **kw)
_is_server_host = lambda *a, **kw: _get_app_symbol('_is_server_host', lambda: False)(*a, **kw)
get_system_setting = lambda *a, **kw: _get_app_symbol('get_system_setting', lambda *args, **kwargs: '')(*a, **kw)
set_system_setting = lambda *a, **kw: _get_app_symbol('set_system_setting', lambda *args, **kwargs: None)(*a, **kw)
ensure_db_schema = lambda *a, **kw: _get_app_symbol('ensure_db_schema', lambda: None)(*a, **kw)
is_internet_available = lambda *a, **kw: _get_app_symbol('is_internet_available', lambda: True)(*a, **kw)
def _bkst_state_payload(*a, **kw):
    fn = _get_app_symbol('_bkst_state_payload')
    if fn:
        return fn(*a, **kw)
    try:
        from blueprints.bkst_bp import _bkst_state_payload as bkst_fn
        return bkst_fn(*a, **kw)
    except Exception:
        return {"running": False, "status": "closed", "message": "", "synced": False}

def _local_item_count_cached(*a, **kw):
    fn = _get_app_symbol('_local_item_count_cached')
    if fn:
        return fn(*a, **kw)
    try:
        from blueprints.bkst_bp import _local_item_count_cached as bkst_fn
        return bkst_fn(*a, **kw)
    except Exception:
        return 0

def get_local_ip() -> str:
    fn = _get_app_symbol('get_local_ip')
    if fn:
        return fn()
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1" 
_do_fetch_api_worker = lambda *a, **kw: _get_app_symbol('_do_fetch_api_worker')(*a, **kw)

def get_current_tunnel_url() -> str:
    fn = _get_app_symbol('get_current_tunnel_url')
    if fn:
        try:
            return fn() or ""
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    try:
        from workers.tunnel_worker import get_current_tunnel_url as _gt
        return _gt() or ""
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    try:
        from services.tunnel_service import TunnelService
        return TunnelService.get_instance().get_public_url() or ""
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    return ""


@system_bp.route('/api/system/user_info', methods=['GET'])
def api_system_user_info():
    from flask import session as flask_session
    if flask_session.get('is_admin'):
        return jsonify({
            'success': True,
            'is_admin': True,
            'role': 'admin',
            'username': flask_session.get('admin_user', 'admin'),
            'user_name': '👑 Süper Yönetici (Admin)'
        })
    if not flask_session.get('dealer_logged_in'):
        return jsonify({
            'success': False,
            'unauthenticated': True,
            'username': '',
            'user_name': 'Giriş Yapılmadı'
        })
    is_staff = bool(flask_session.get('is_staff') or flask_session.get('mobile_quick_login'))
    return jsonify({
        'success': True,
        'is_admin': False,
        'is_staff': is_staff,
        'role': 'personel' if is_staff else 'bayi',
        'bayi_kodu': flask_session.get('active_bayi_kodu', 'bayi_1'),
        'gln': flask_session.get('dealer_gln', ''),
        'username': flask_session.get('dealer_username', ''),
        'user_name': flask_session.get('dealer_name', '')
    })

@system_bp.route('/api/system/sync_status', methods=['GET'])
def api_system_sync_status():
    payload = _bkst_state_payload()
    with _state_lock:
        payload["synced"] = _app_bkst_synced
    return jsonify(payload)

@system_bp.route('/api/system/startup_status', methods=['GET', 'POST'])
def api_system_startup_status():
    """
    Uygulama açılışında C# Native SplashForm tarafından çağrılır.
    Oturumun açık olup olmadığını ve Bakanlık senkronizasyonunu yönetir.
    """
    from flask import session as flask_session
    saved_u = get_system_setting("bkst_kullanici_adi", "").strip()
    saved_code = get_system_setting("active_bayi_kodu", "").strip()
    is_admin = bool(flask_session.get('is_admin'))
    is_dealer = bool(flask_session.get('dealer_logged_in') and saved_u)
    is_logged_in = bool(is_admin or is_dealer or (saved_u and saved_code))

    u, p, addr, _ = read_bkst_credentials() if is_logged_in else ("", "", "", "")
    dealer_name = flask_session.get('dealer_name') or get_system_setting("bkst_kullanici_isim", "") or u or ""
    active_kodu = flask_session.get('active_bayi_kodu') or saved_code or "bayi_1"

    do_sync = bool(request.args.get('sync') in ['1', 'true', 'True'] or (request.is_json and request.json and request.json.get('sync')))

    if not is_logged_in:
        return jsonify({
            'success': True,
            'is_logged_in': False,
            'synced': False,
            'message': 'Giriş yapılmamış'
        })

    if do_sync and u and p:
        try:
            worker_th = threading.Thread(target=_do_fetch_api_worker, kwargs={'user': u, 'pwd': p, 'addr': addr}, daemon=True)
            worker_th.start()
            worker_th.join(timeout=25.0)
        except Exception as e_s:
            logger.warning(f"Startup sync worker notice: {e_s}")

    with _state_lock:
        is_synced = _app_bkst_synced

    return jsonify({
        'success': True,
        'is_logged_in': True,
        'synced': is_synced,
        'dealer_name': dealer_name,
        'bayi_kodu': active_kodu
    })

_last_update_check_time = 0
_cached_update_response = {'has_update': False}

@system_bp.route('/api/system/check_update', methods=['GET'])
def api_system_check_update():
    global _last_update_check_time, _cached_update_response

    # Sunucu kendi kendini otomatik GitHub güncellemesi ile asla ezmemelidir
    if _is_server_host():
        return jsonify({'has_update': False, 'is_server': True})

    now = time.time()
    if now - _last_update_check_time < 180 and _cached_update_response is not None:
        return jsonify(_cached_update_response)

    try:
        import requests
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

        from core.constants import BASE_DIR
        local_vpath = os.path.join(BASE_DIR, "version.json")
        cur_code = "v3.9.0"
        if os.path.exists(local_vpath):
            with open(local_vpath, "r", encoding="utf-8-sig") as f:
                v_data = json.load(f)
                cur_code = str(v_data.get("version", "v3.9.0")).strip()

        headers = {"User-Agent": "Mozilla/5.0", "Cache-Control": "no-cache, no-store, must-revalidate"}
        try:
            from otomatik_guncelleme import VERSION_URL as _GH_VERSION_URL
        except Exception:
            _GH_VERSION_URL = "https://raw.githubusercontent.com/mfatih01020/qr_compare/main/version.json"
        remote_vurl = f"{_GH_VERSION_URL}?t={time.time_ns()}"
        resp = requests.get(remote_vurl, verify=SSL_VERIFY, timeout=(1.5, 3.0), headers=headers)
        if resp.status_code == 200:
            rdata = resp.json()
            remote_commit = str(rdata.get("commit", "")).strip()
            remote_version = str(rdata.get("version", "v1.0")).strip()
            _last_update_check_time = now

            def _parse_version_tuple(v_str):
                try:
                    clean = re.sub(r'[^0-9.]', '', str(v_str))
                    parts = [int(p) for p in clean.split('.') if p.isdigit()]
                    return tuple(parts)
                except Exception:
                    return (0, 0, 0)

            remote_tup = _parse_version_tuple(remote_version)
            local_tup = _parse_version_tuple(cur_code)

            if remote_tup > local_tup:
                _cached_update_response = {
                    'has_update': True,
                    'current_version': cur_code,
                    'remote_version': remote_version,
                    'remote_commit': remote_commit,
                    'message': rdata.get("message", "Yeni sistem güncellemesi mevcut.")
                }
                return jsonify(_cached_update_response)
            else:
                _cached_update_response = {'has_update': False}
                return jsonify(_cached_update_response)
    except Exception as e:
        logger.error(f"Check update error: {e}")

    return jsonify({'has_update': False})

@system_bp.route('/api/system/apply_update', methods=['POST'])
def api_system_apply_update():
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Sistem güncellemesi yalnızca Süper Admin tarafından başlatılabilir.'}), 403
    try:
        try:
            from otomatik_guncelleme import guncelleme_uygun_mu, guncelleme_var_mi, guncelle
            _uygun, _ = guncelleme_uygun_mu()
        except Exception:
            _uygun = False
        if _uygun:
            _var, _uzak = guncelleme_var_mi(zorla=True)
            if not _var:
                return jsonify({'success': True, 'updated': False, 'message': 'Sistem zaten güncel.'})
            _ok, _msg, _yedek = guncelle(_uzak)
            if not _ok:
                return jsonify({'success': False, 'error': _msg})
            updated = True
        else:
            from guncelleme_kontrol import force_update
            updated = force_update()
        if updated:
            def _restart_process():
                time.sleep(1.2)
                try:
                    logger.info("Restarting QR-Compare server process after update...")
                    from core.constants import BASE_DIR
                    py_dir = os.path.dirname(sys.executable)
                    pythonw_cand = os.path.join(py_dir, "pythonw.exe")
                    target_py = pythonw_cand if os.path.exists(pythonw_cand) else sys.executable
                    flags = 0x08000000 if os.name == 'nt' else 0
                    if os.name == 'nt':
                        flags |= 0x00000008
                    subprocess.Popen([target_py, "app.py"], cwd=BASE_DIR, creationflags=flags)
                except Exception as ex:
                    logger.error(f"Restart error: {ex}")
                finally:
                    os._exit(0)

            threading.Thread(target=_restart_process, daemon=True).start()
            return jsonify({'success': True, 'updated': True, 'message': 'Güncelleme başarıyla yüklendi! Program yeniden başlatılıyor...'})
        return jsonify({'success': True, 'updated': False, 'message': 'Sistem zaten güncel.'})
    except Exception as e:
        logger.error(f"Apply update error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Güncelleme sırasında hata oluştu.'})

@system_bp.route('/api/admin/system/restart', methods=['POST'])
def api_admin_system_restart():
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    def _restart():
        time.sleep(1.0)
        try:
            py_dir = os.path.dirname(sys.executable)
            pythonw_cand = os.path.join(py_dir, "pythonw.exe")
            target_py = pythonw_cand if os.path.exists(pythonw_cand) else sys.executable
            flags = 0x08000000 if os.name == 'nt' else 0
            flags |= 0x00000008
            subprocess.Popen([target_py, "app.py"], cwd=BASE_DIR, creationflags=flags)
        finally:
            os._exit(0)

    threading.Thread(target=_restart, daemon=True).start()
    return jsonify({'success': True, 'message': 'Sunucu başarıyla yeniden başlatılıyor...'})



@system_bp.route('/api/system/download_update_package')
@system_bp.route('/guncel_admin_paketi.zip')
@system_bp.route('/indir/guncel_admin_paketi.zip')
def download_update_package():
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Güncelleme paketini yalnızca Süper Admin indirebilir.'}), 403
    zip_path = os.path.join(BASE_DIR, "guncel_admin_paketi.zip")
    if os.path.exists(zip_path):
        return send_file(zip_path, as_attachment=True, download_name="guncel_admin_paketi.zip")
    return "Paket dosyası bulunamadı", 404


# ── Sürüm & Güncelleme Bilgisi ────────────────────────────────────────────────
@system_bp.route('/api/system/version', methods=['GET'])
def get_version_info():
    v_path = os.path.join(BASE_DIR, "version.json")
    v_code = "v1.0"
    v_commit = ""
    v_date = datetime.now().strftime("%d.%m.%Y")
    v_msg = "Sistem Güncel"
    if os.path.exists(v_path):
        try:
            with open(v_path, "r", encoding="utf-8-sig") as f:
                v_data = json.load(f)
                v_code = str(v_data.get("version", "v1.0")).strip()
                v_commit = str(v_data.get("commit", "")).strip()
                v_date = str(v_data.get("date", "")).strip()
                v_msg = str(v_data.get("message", "Sistem Güncel")).strip()
        except Exception as e:
            logger.error(f"Error reading version.json: {e}")

    full_hash = f"{v_code} ({v_commit})" if v_commit else v_code
    import hashlib as _hl
    return jsonify({
        "success": True,
        "klasor_kimligi": _hl.sha256(os.path.abspath(BASE_DIR).lower().encode("utf-8")).hexdigest()[:16],
        "version": v_code,
        "commit_hash": full_hash,
        "commit_date": v_date,
        "commit_msg": v_msg
    })

_net_check_cache = {"has_internet": True, "ts": 0.0}
_net_check_lock = threading.Lock()
_counts_cache = {}
_counts_lock = threading.Lock()

@system_bp.route('/api/system/network_status', methods=['GET', 'POST'])
def api_system_network_status():
    """
    Canlı Ağ, İnternet ve Senkronizasyon Durum Endpoint'i
    - Hızlı ve önbellekli (15 sn) internet kontrolü
    - Merkez sunucu bağlantısı
    - Yerel veritabanındaki BKST depo stok sayısı (bkst_depo_verileri)
    - Sunucuya aktarılmayı bekleyen çıkış sayısı (sync_durum = 'BEKLIYOR')
    """
    import socket
    server_connected = False

    # 1. Sıfır gecikmeli önbellekli internet kontrolü (15 sn TTL)
    now_mono = time.monotonic()
    with _net_check_lock:
        if now_mono - _net_check_cache["ts"] < 15.0:
            has_internet = _net_check_cache["has_internet"]
        else:
            has_internet = False
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.settimeout(0.15)
                s.connect(("8.8.8.8", 53))
                s.close()
                has_internet = True
            except Exception as e_sock:
                logger.debug("DNS socket check failed: %s", e_sock)
                has_internet = False
            _net_check_cache["has_internet"] = has_internet
            _net_check_cache["ts"] = now_mono

    # 2. Merkez Sunucu Bağlantı Testi
    merkez_url = get_merkez_sunucu_url()
    tunnel_active = False
    tunnel_url = ""
    req_host = (request.host or "").lower()
    if _is_server_host():
        server_connected = True
        active_tun = get_current_tunnel_url()
        if not active_tun:
            try:
                from workers.tunnel_worker import PUBLIC_TUNNEL_URL, _tunnel_proc
                if PUBLIC_TUNNEL_URL and (_tunnel_proc is None or _tunnel_proc.poll() is None):
                    active_tun = PUBLIC_TUNNEL_URL
            except Exception:
                active_tun = ''
        if active_tun:
            tunnel_active = True
            tunnel_url = active_tun
        elif "trycloudflare.com" in req_host:
            tunnel_active = True
            tunnel_url = f"https://{req_host}"
    elif merkez_url:
        # Gercek canlilik kontrolu (6 sn TTL onbellekli hizli ping)
        from core.state import AppState
        st = AppState.get_instance()
        now_ts = time.time()
        with st.server_online_lock:
            cache_entry = st.server_online_cache
            if now_ts - cache_entry.get("ts", 0.0) < 20.0:
                is_live = cache_entry.get("online", False)
            else:
                is_live = False
                try:
                    import urllib.request
                    ping_req = urllib.request.Request(
                        f"{merkez_url.rstrip('/')}/api/system/version",
                        headers={"User-Agent": "QRCompareNetCheck/1.0"}
                    )
                    with urllib.request.urlopen(ping_req, timeout=3.5) as ping_res:
                        if ping_res.status in (200, 302, 401, 403):
                            is_live = True
                except Exception:
                    prev_online = cache_entry.get("online", False)
                    fail_count = cache_entry.get("fail_count", 0) + 1
                    if prev_online and fail_count < 2 and (now_ts - cache_entry.get("last_success", 0.0) < 40.0):
                        is_live = True
                        cache_entry["fail_count"] = fail_count
                    else:
                        is_live = False
                if is_live:
                    cache_entry["fail_count"] = 0
                    cache_entry["last_success"] = now_ts
                st.server_online_cache["online"] = is_live
                st.server_online_cache["ts"] = now_ts

        server_connected = is_live
        tunnel_active = is_live
        tunnel_url = merkez_url if is_live else ""
    elif "trycloudflare.com" in req_host:
        server_connected = True
        tunnel_active = True
        tunnel_url = f"https://{req_host}"

    # 3. Yerel depo stok sayısı ve bekleyen senkron kayıtları (5 sn TTL önbellekli)
    depo_sayisi = 0
    pending_sync_count = 0
    try:
        from flask import session as flask_session
        u_depo = flask_session.get('dealer_username') or ''
        active_b = flask_session.get('active_bayi_kodu') or ''
        if not u_depo and not flask_session.get('is_admin'):
            u_depo, _, _, _ = read_bkst_credentials()

        c_key = f"{u_depo}_{active_b}"
        now_ts = time.monotonic()
        with _counts_lock:
            c_entry = _counts_cache.get(c_key)
            if c_entry and (now_ts - c_entry["ts"] < 5.0):
                depo_sayisi, pending_sync_count = c_entry["counts"]
            else:
                conn = sqlite3.connect(DB_PATH, timeout=2.0)
                c = conn.cursor()
                if u_depo:
                    c.execute("SELECT COUNT(1) FROM bkst_depo_verileri WHERE kullanici_adi = ?", (u_depo,))
                    r_depo = c.fetchone()
                    depo_sayisi = r_depo[0] if r_depo else 0
                else:
                    depo_sayisi = 0

                if _is_server_host():
                    pending_sync_count = 0
                else:
                    if active_b:
                        c.execute("SELECT COUNT(1) FROM cikis_kayitlari WHERE bayi_kodu = ? AND COALESCE(silindi, 0) = 0 AND COALESCE(sync_durum, '') = 'BEKLIYOR'", (active_b,))
                    else:
                        c.execute("SELECT COUNT(1) FROM cikis_kayitlari WHERE COALESCE(silindi, 0) = 0 AND COALESCE(sync_durum, '') = 'BEKLIYOR'")
                    r_pending = c.fetchone()
                    pending_sync_count = r_pending[0] if r_pending else 0
                conn.close()
                _counts_cache[c_key] = {"counts": (depo_sayisi, pending_sync_count), "ts": now_ts}
    except Exception as _ignored_err:
        logger.debug(f"Suppressed notice: {_ignored_err}")
    from flask import session as flask_session
    is_offline = bool(flask_session.get('offline_mode'))

    # İnternet veya merkez sunucu erişimi varsa ve bekleyen kayıtlar varsa arka planda senkronizasyonu tetikle
    if (has_internet or server_connected) and pending_sync_count > 0:
        try:
            threading.Thread(target=sync_pending_records_to_server, daemon=True).start()
        except Exception as _ignored_err:
            logger.debug(f"Suppressed notice: {_ignored_err}")
    return jsonify({
        'success': True,
        'has_internet': has_internet,
        'server_connected': server_connected,
        'is_main_server': _is_server_host(),
        'tunnel_active': tunnel_active,
        'tunnel_url': tunnel_url,
        'merkez_url': merkez_url or '',
        'depo_sayisi': depo_sayisi,
        'pending_sync_count': pending_sync_count,
        'offline_mode': is_offline,
        'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    })

@system_bp.route('/api/system/heartbeat', methods=['POST', 'GET'])
def system_heartbeat():
    bk_code = ""
    merkez_url = ""
    try:
        data = request.get_json(silent=True) or {}
        cihaz_id = str(data.get('cihaz_id') or request.cookies.get('bkst_device_id') or request.headers.get('X-Device-Id') or '').strip()
        cihaz_adi = str(data.get('cihaz_adi') or '').strip()
        aktif_sayfa = str(data.get('aktif_sayfa') or '').strip()

        ua = request.headers.get('User-Agent', '')
        ip = str(
            data.get('ip_adresi')
            or request.headers.get('CF-Connecting-IP')
            or request.headers.get('X-Forwarded-For')
            or request.headers.get('X-Real-IP')
            or request.remote_addr
            or ''
        ).split(',')[0].strip()
        if ip in ('127.0.0.1', 'localhost', '::1', ''):
            ip = get_local_ip()

        # Cihaz Türü Tespiti
        cihaz_turu = str(data.get('cihaz_turu') or '').strip()
        if not cihaz_turu:
            cihaz_turu = "Masaüstü PC"
            if any(m in ua for m in ['Android', 'iPhone', 'Mobile']):
                cihaz_turu = "Akıllı Telefon"
            elif any(m in ua for m in ['iPad', 'Tablet']):
                cihaz_turu = "Tablet"
            elif 'Macintosh' in ua:
                cihaz_turu = "Mac Bilgisayar"
            elif 'Windows' in ua:
                cihaz_turu = "Windows PC"
            elif 'Linux' in ua:
                cihaz_turu = "Linux PC"

        if not cihaz_adi or '(127.0.0.1)' in cihaz_adi:
            if 'Windows' in ua:
                cihaz_adi = f"Windows PC ({ip})"
            elif 'iPhone' in ua:
                cihaz_adi = f"iPhone ({ip})"
            elif 'Android' in ua:
                cihaz_adi = f"Android Cihaz ({ip})"
            elif 'iPad' in ua:
                cihaz_adi = f"iPad ({ip})"
            else:
                cihaz_adi = f"Terminal ({ip})"

        # 1. Admin oturumunu veya arka plan python isteklerini ASLA bayi cihazı olarak kaydetme
        from flask import session as flask_session
        ua = request.headers.get('User-Agent', '')
        fwd_bk = str(data.get('bayi_kodu') or '').strip()
        fwd_verified = False
        _is_admin_claim = bool(flask_session.get('is_admin') or is_admin_authenticated())
        if not _is_admin_claim and not flask_session.get('dealer_logged_in') and not flask_session.get('is_staff') and not flask_session.get('mobile_quick_login'):
            # Oturumsuz isteklerde gövdedeki bayi/kullanıcı iddiasına GÜVENİLMEZ; yalnızca bayi şifresini kanıtlayan istemci kabul edilir
            fwd_bk = ''
            if request.headers.get('X-Forwarded-From-Client') == 'true' and data.get('bayi_kodu') and data.get('bayi_kodu') != 'ADMIN':
                from blueprints.sync_bp import _authenticate_dealer_request
                f_ok, f_err, f_status, f_code, _f_row = _authenticate_dealer_request(data)
                if f_ok:
                    fwd_verified = True
                    fwd_bk = f_code
                elif f_status == 403:
                    # Bayilik durdurulmuş: istemcinin yerel yetkiyi kapatabilmesi için iptal yanıtı verilir
                    return jsonify({
                        'success': False, 'unauthorized': True, 'status': 'revoked',
                        'error': '⛔ Bayilik erişim yetkiniz onaylanmamıştır veya sonlandırılmıştır! Lütfen sistem yöneticisiyle iletişime geçiniz.',
                        'redirect': '/login?error=yetkisiz'
                    }), 403
        if fwd_bk and data.get('bkst_kullanici') and (fwd_verified or flask_session.get('dealer_logged_in')):
            fwd_bk = resolve_dealer_code(fwd_bk, data.get('bkst_kullanici'))
        bk_code = fwd_bk or flask_session.get('active_bayi_kodu') or ''
        # Tenant izolasyonu: bayi oturumu açıksa bayi kodu istemci gövdesinden değil oturumdan alınır
        if flask_session.get('dealer_logged_in') and not flask_session.get('is_admin') and flask_session.get('active_bayi_kodu'):
            fwd_bk = str(flask_session.get('active_bayi_kodu'))
            bk_code = fwd_bk
            data['bayi_kodu'] = fwd_bk

        # 🛡️ Cihaz Bazlı Canlı Yetki Denetimi: Süper admin tarafından cihaz silinmişse oturumu anında düşür
        if not flask_session.get('is_admin') and cihaz_id:
            if AuthService.get_instance().is_device_revoked(cihaz_id):
                clear_dealer_session(flask_session)
                try:
                    flask_session.clear()
                except Exception as _e_ign:
                    logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
                resp_rv = make_response(jsonify({
                    'success': False,
                    'unauthorized': True,
                    'status': 'revoked',
                    'error': '⛔ Bu cihaz oturumu sistem yöneticisi tarafından sonlandırılmıştır.',
                    'redirect': '/login?error=cihaz_oturum_kapatildi'
                }), 401)
                resp_rv.set_cookie('bkst_dealer_remember', '', max_age=0, path='/')
                resp_rv.set_cookie('session', '', max_age=0, path='/')
                return resp_rv

        # 🛡️ Canlı Yetki Denetimi: Bayi tarafından personelin oturumu sonlandırılmışsa anında kapat
        if not flask_session.get('is_admin'):
            is_mobile_req = cihaz_id.startswith('mob_') or any(m in ua for m in ['Android', 'iPhone', 'Mobile'])
            if flask_session.get('mobile_quick_login') or flask_session.get('is_staff'):
                mob_tok = str(flask_session.get('mobile_token') or '').strip()
                should_terminate = False
                terminate_reason = ""

                token_bayi = ""
                if mob_tok and mob_tok.startswith("qrm."):
                    parts = mob_tok.split('.')
                    if len(parts) >= 2:
                        token_bayi = parts[1]

                # 1. Token Odaklı Kesin Kontrol
                token_found_in_db = False
                if mob_tok:
                    with _revoked_dealers_lock:
                        if mob_tok in _revoked_mobile_tokens:
                            should_terminate = True
                            terminate_reason = "Personel mobil oturumu bayi tarafından sonlandırıldı."
                    if not should_terminate and AuthService.get_instance().is_session_revoked(mob_tok):
                        should_terminate = True
                        terminate_reason = "Personel mobil oturumu bayi tarafından sonlandırıldı."

                    if not should_terminate:
                        try:
                            c_mob = sqlite3.connect(DB_PATH, timeout=30.0)
                            c_mob.execute("PRAGMA busy_timeout=30000")
                            now_s = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                            r_mob = c_mob.execute("SELECT is_active, expires_at FROM mobile_quick_tokens WHERE token = ?", (mob_tok,)).fetchone()
                            c_mob.close()
                            if r_mob:
                                token_found_in_db = True
                                is_act, exp_time = r_mob[0], r_mob[1]
                                if is_act == 0:
                                    should_terminate = True
                                    terminate_reason = "Personel mobil oturumu bayi tarafından kapatıldı."
                                elif exp_time and exp_time < now_s:
                                    should_terminate = True
                                    terminate_reason = "Personel mobil oturumunun süresi doldu."
                                else:
                                    should_terminate = False
                        except Exception as _ignored_err:
                            logger.debug(f"Suppressed notice: {_ignored_err}")

                # 2. Bayi seviyesi iptal zaman damgası (staff_revoked_at) kontrolü (Token oluşturulma zamanından yeni ise sonlandır)
                if not should_terminate:
                    if not token_found_in_db:
                        with _revoked_dealers_lock:
                            if bk_code and bk_code in _revoked_staff_dealers:
                                should_terminate = True
                                terminate_reason = "Personel mobil oturumu bayi tarafından sonlandırıldı."
                            elif token_bayi and token_bayi in _revoked_staff_dealers:
                                should_terminate = True
                                terminate_reason = "Personel mobil oturumu bayi tarafından sonlandırıldı."
                            elif 'bayi_1' in _revoked_staff_dealers and (bk_code == 'bayi_1' or not bk_code):
                                should_terminate = True
                                terminate_reason = "Personel mobil oturumu bayi tarafından sonlandırıldı."

                    if not should_terminate:
                        try:
                            c_mob = sqlite3.connect(DB_PATH, timeout=3.0)
                            check_keys = [f"staff_revoked_at_{bk_code}"]
                            if token_bayi and token_bayi != bk_code:
                                check_keys.append(f"staff_revoked_at_{token_bayi}")
                            if bk_code != 'bayi_1':
                                check_keys.append("staff_revoked_at_bayi_1")

                            for ck in check_keys:
                                r_rev = c_mob.execute("SELECT deger FROM sistem_ayarlari WHERE anahtar = ?", (ck,)).fetchone()
                                if r_rev and r_rev[0]:
                                    m_created = flask_session.get('token_created_at') or ''
                                    if not m_created or m_created <= r_rev[0]:
                                        should_terminate = True
                                        terminate_reason = "Personel mobil oturumu bayi tarafından kapatıldı."
                                        break
                            c_mob.close()
                        except Exception as _ignored_err:
                            logger.debug(f"Suppressed notice: {_ignored_err}")
                if should_terminate:
                    try:
                        with sqlite3.connect(DB_PATH, timeout=3.0) as conn_off:
                            if cihaz_id:
                                conn_off.execute("UPDATE aktif_cihazlar SET durum = 'OFFLINE', son_gorulme = '2000-01-01 00:00:00' WHERE cihaz_id = ?", (cihaz_id,))
                            if mob_tok:
                                conn_off.execute("UPDATE aktif_cihazlar SET durum = 'OFFLINE', son_gorulme = '2000-01-01 00:00:00' WHERE cihaz_id IN (?, ?)", (f"mob_{mob_tok[:8]}", f"mob_{hashlib.md5(mob_tok.encode('utf-8')).hexdigest()[:10]}"))
                            conn_off.commit()
                    except Exception as e_dev_off:
                        logger.debug(f"Oturum sonlandırma sırasında cihaz durumu güncellenemedi ({cihaz_id}): {e_dev_off}")
                    clear_dealer_session(flask_session)
                    return jsonify({
                        'success': False,
                        'unauthorized': True,
                        'status': 'revoked',
                        'error': f'⛔ {terminate_reason}',
                        'redirect': '/login?error=oturum_sonlandi'
                    }), 403
            elif is_mobile_req and not flask_session.get('dealer_logged_in'):
                # Oturumu kapatılmış mobil cihaz
                if cihaz_id:
                    try:
                        with sqlite3.connect(DB_PATH, timeout=3.0) as conn_off:
                            conn_off.execute("UPDATE aktif_cihazlar SET durum = 'OFFLINE', son_gorulme = '2000-01-01 00:00:00' WHERE cihaz_id = ?", (cihaz_id,))
                            conn_off.commit()
                    except Exception as e_dev_off:
                        logger.debug(f"Mobil oturum kapama cihaz güncelleme hatası ({cihaz_id}): {e_dev_off}")
                return jsonify({
                    'success': False,
                    'unauthorized': True,
                    'status': 'revoked',
                    'error': '⛔ Personel mobil oturumu kapatılmıştır.',
                    'redirect': '/login?error=oturum_sonlandi'
                }), 403

            chk_u = str(data.get('bkst_kullanici') or flask_session.get('dealer_username') or '').strip()
            enc_chk_u = encrypt_credential(chk_u) if chk_u else ''
            dec_chk_u = decrypt_credential(chk_u) if chk_u else ''

            is_admin_hb = bool(flask_session.get('is_admin') or is_admin_authenticated())
            if not is_admin_hb and (flask_session.get('dealer_logged_in') or fwd_bk or chk_u):
                try:
                    is_fwd_chk = fwd_verified
                    c_chk = sqlite3.connect(DB_PATH, timeout=5.0)
                    rows_chk = c_chk.execute("""
                        SELECT durum, id, bayi_kodu FROM bayiler 
                        WHERE bayi_kodu = ? 
                           OR (bkst_kullanici IS NOT NULL AND bkst_kullanici != '' AND (bkst_kullanici = ? OR bkst_kullanici = ? OR bkst_kullanici = ?))
                        ORDER BY (CASE WHEN UPPER(COALESCE(durum, '')) = 'AKTIF' THEN 0 ELSE 1 END) ASC
                    """, (bk_code, enc_chk_u, dec_chk_u, chk_u)).fetchall()

                    has_active_dealer = any(str(r[0] or '').upper().strip() == 'AKTIF' for r in rows_chk)
                    has_blocked_status = any(str(r[0] or '').upper().strip() in ('PASIF', 'ASKIYA_ALINDI', 'REVOKED', 'ONAY_BEKLIYOR') for r in rows_chk)

                    # Eğer istemciden (veya sunucu üzerinde) gelen bayi sunucuda hiç kayıtlı değilse veya ONAY_BEKLIYOR / PASIF ise:
                    if (rows_chk and not has_active_dealer and (has_blocked_status or is_fwd_chk)) or (is_fwd_chk and not rows_chk):
                        # Sunucuda hiç kaydı yoksa ve istemciden (ör. çevrimdışı ilk giriş sonrası internet gelince) geldiyse bildirim oluştur!
                        if is_fwd_chk and not rows_chk and (dec_chk_u or bk_code):
                            try:
                                now_hb_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                                disp_tc = dec_chk_u or bk_code
                                c_chk.execute("""
                                    INSERT INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum, son_senkronizasyon, eklenme_tarihi, notlar)
                                    VALUES (?, ?, ?, '', '', 'ONAY_BEKLIYOR', ?, ?, 'Çevrimdışı giriş sonrası sunucuya bağlandı - Onay Bekliyor')
                                """, (bk_code, disp_tc, enc_chk_u or disp_tc, now_hb_str, now_hb_str))
                                ex_notif = c_chk.execute(
                                    "SELECT id FROM sistem_bildirimleri WHERE (bayi_kodu = ? OR tc_no = ?) AND okundu = 0 AND tur = 'UYE_TALEBI'",
                                    (bk_code, disp_tc)
                                ).fetchone()
                                if not ex_notif:
                                    notif_m = f"TC: {disp_tc} bilgisiyle çevrimdışı giriş yapan bayi internete bağlandı ve yetki onayı bekliyor."
                                    c_chk.execute("""
                                        INSERT INTO sistem_bildirimleri (tarih, baslik, mesaj, tur, bayi_kodu, tc_no, sirket_adi, gln, okundu)
                                        VALUES (?, '🔔 Yeni Bayi Üyelik Talebi', ?, 'UYE_TALEBI', ?, ?, ?, '', 0)
                                    """, (now_hb_str, notif_m, bk_code, disp_tc, disp_tc))
                                c_chk.commit()
                            except Exception as _ignored_err:
                                logger.debug(f"Suppressed notice: {_ignored_err}")
                        c_chk.close()
                        clear_dealer_session(flask_session)
                        with _revoked_dealers_lock:
                            _revoked_dealers.add(bk_code)
                            if chk_u:
                                _revoked_dealers.add(chk_u)
                            if dec_chk_u:
                                _revoked_dealers.add(dec_chk_u)
                        return jsonify({
                            'success': False,
                            'unauthorized': True,
                            'status': 'revoked',
                            'error': '⛔ Bayilik erişim yetkiniz onaylanmamıştır veya sonlandırılmıştır! Lütfen sistem yöneticisiyle iletişime geçiniz.',
                            'redirect': '/login?error=yetkisiz'
                        }), 403
                    else:
                        c_chk.close()
                        if has_active_dealer:
                            with _revoked_dealers_lock:
                                _revoked_dealers.discard(bk_code)
                                if chk_u:
                                    _revoked_dealers.discard(chk_u)
                                if dec_chk_u:
                                    _revoked_dealers.discard(dec_chk_u)
                except Exception as _ignored_err:
                    logger.debug(f"Suppressed notice: {_ignored_err}")
        merkez_url = get_merkez_sunucu_url()
        is_main_srv = _is_server_host()
        if is_main_srv:
            srv_conn_hb = True
            tun_url_hb = get_current_tunnel_url()
            tun_act_hb = bool(tun_url_hb or ("trycloudflare.com" in (request.host or "").lower()))
        elif merkez_url:
            from core.state import AppState
            st = AppState.get_instance()
            with st.server_online_lock:
                srv_conn_hb = bool(st.server_online_cache.get("online", False))
            tun_url_hb = merkez_url if srv_conn_hb else ""
            tun_act_hb = bool(srv_conn_hb or ("trycloudflare.com" in (request.host or "").lower()))
        else:
            srv_conn_hb = False
            tun_url_hb = ""
            tun_act_hb = bool("trycloudflare.com" in (request.host or "").lower())
        is_forwarded_hdr = (request.headers.get('X-Forwarded-From-Client') == 'true')
        is_forwarded = is_forwarded_hdr and (fwd_verified or bool(flask_session.get('is_admin')) or is_admin_authenticated())

        from core.crypto import verify_admin_token, generate_admin_token, get_admin_bridge_secret
        req_adm_tok = str(
            data.get('admin_token')
            or request.headers.get('X-Admin-Token')
            or request.cookies.get('bkst_admin_token')
            or request.cookies.get('admin_token')
            or ''
        ).strip()
        is_admin_hb = bool(
            flask_session.get('is_admin')
            or (req_adm_tok and verify_admin_token(req_adm_tok))
        )

        if is_admin_hb and not flask_session.get('impersonating_dealer'):
            if not is_forwarded and (not cihaz_id or cihaz_id.startswith(('pc_', 'dsk_'))):
                try:
                    from services.dealer_service import get_canonical_desktop_device_id
                    canon_adm_cid = get_canonical_desktop_device_id()
                    if canon_adm_cid:
                        cihaz_id = canon_adm_cid
                except Exception as _e_ign:
                    logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
            if not cihaz_id:
                cihaz_id = f"pc_{socket.gethostname() or 'PC'}"
            adm_dev_name = cihaz_adi if (cihaz_adi and not cihaz_adi.startswith('Terminal')) else (
                f"Masaüstü Uygulama ({ip})" if cihaz_id.startswith(('dsk_', 'pc_')) else f"Web Yönetim ({ip})"
            )
            adm_dev_type = cihaz_turu or ("Masaüstü Uygulama (Windows PC)" if cihaz_id.startswith(('dsk_', 'pc_')) else "Web Tarayıcı")
            now_adm_hb = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            try:
                from core.security_shield import SecurityShield
                shield_hb = SecurityShield.get_instance()
                shield_hb.record_device_activity(cihaz_id, ip, is_write=False, payload_bytes=64, latency_ms=1.0, device_name=adm_dev_name)
                shield_hb.set_admin_device(cihaz_id, True)
            except Exception as _e_sh_hb:
                logger.debug(f"Admin heartbeat SecurityShield notice: {_e_sh_hb}")
            try:
                with sqlite3.connect(DB_PATH, timeout=5.0) as conn_adm_hb:
                    conn_adm_hb.execute("""
                        INSERT INTO aktif_cihazlar (bayi_kodu, cihaz_id, cihaz_adi, cihaz_turu, ip_adresi, user_agent, aktif_sayfa, son_gorulme, durum)
                        VALUES ('ADMIN', ?, ?, ?, ?, ?, '👑 Yönetim Paneli', ?, 'ONLINE')
                        ON CONFLICT(cihaz_id) DO UPDATE SET
                            bayi_kodu = 'ADMIN',
                            cihaz_adi = excluded.cihaz_adi,
                            cihaz_turu = excluded.cihaz_turu,
                            ip_adresi = excluded.ip_adresi,
                            user_agent = excluded.user_agent,
                            aktif_sayfa = '👑 Yönetim Paneli',
                            son_gorulme = excluded.son_gorulme,
                            durum = 'ONLINE'
                    """, (cihaz_id, adm_dev_name, adm_dev_type, ip, ua, now_adm_hb))
                    conn_adm_hb.commit()
            except Exception as e_adm_off:
                logger.debug(f"Yönetici cihaz güncelleme bildirimi: {e_adm_off}")
            if merkez_url and not is_forwarded and not is_main_srv:
                def _fwd_adm_hb(cid_v, cname_v, ctype_v, ip_v):
                    try:
                        import requests
                        sh_tok = generate_admin_token("admin", secret=(get_admin_bridge_secret() or None))
                        requests.post(
                            f"{merkez_url.rstrip('/')}/api/system/heartbeat",
                            json={
                                "bayi_kodu": "ADMIN",
                                "is_admin": True,
                                "admin_token": sh_tok,
                                "cihaz_id": cid_v,
                                "cihaz_adi": cname_v,
                                "cihaz_turu": ctype_v,
                                "aktif_sayfa": "👑 Yönetim Paneli",
                                "ip_adresi": ip_v
                            },
                            headers={
                                "X-Admin-Token": sh_tok,
                                "X-Device-Id": cid_v,
                                "X-Device-Name": cname_v,
                                "X-Forwarded-From-Client": "true",
                                "X-Requested-With": "XMLHttpRequest"
                            },
                            timeout=3.0
                        )
                    except Exception as _e_f_adm:
                        logger.debug(f"Forward admin hb notice: {_e_f_adm}")
                threading.Thread(target=_fwd_adm_hb, args=(cihaz_id, adm_dev_name, adm_dev_type, ip), daemon=True).start()
            payload = _bkst_state_payload()
            payload["local_count"] = _local_item_count_cached()
            payload["exit_list_rev"] = get_system_setting(f"exit_list_rev_{bk_code}", "") if bk_code else ""
            payload["online"] = True
            payload["is_main_server"] = is_main_srv
            payload["tunnel_active"] = tun_act_hb
            payload["server_connected"] = srv_conn_hb
            return jsonify(payload)

        if aktif_sayfa in ['🔒 Giriş Ekranı', 'Giriş Ekranı'] or '/login' in str(request.referrer or ''):
            if cihaz_id:
                try:
                    from core.security_shield import SecurityShield
                    SecurityShield.get_instance().set_device_offline(cihaz_id, ip=ip, clear_admin=True)
                except Exception as _e_ign:
                    logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
                try:
                    with sqlite3.connect(DB_PATH, timeout=3.0) as conn_off:
                        conn_off.execute("UPDATE aktif_cihazlar SET durum = 'OFFLINE', aktif_sayfa = 'Çıkış Yapıldı', son_gorulme = '2000-01-01 00:00:00' WHERE cihaz_id = ?", (cihaz_id,))
                        conn_off.commit()
                except Exception as e_login_off:
                    logger.debug(f"Giriş ekranı cihaz temizleme bildirimi: {e_login_off}")
            payload = _bkst_state_payload()
            payload["local_count"] = _local_item_count_cached()
            payload["exit_list_rev"] = get_system_setting(f"exit_list_rev_{bk_code}", "") if bk_code else ""
            payload["online"] = True
            payload["is_main_server"] = is_main_srv
            payload["tunnel_active"] = tun_act_hb
            payload["server_connected"] = srv_conn_hb
            return jsonify(payload)

        is_staff_user = bool(flask_session.get('is_staff') or flask_session.get('mobile_quick_login') or flask_session.get('mobile_token'))

        # SADECE bu oturumda aktif olarak giriş yapmış bayi/personel veya istemciden iletilmiş bayileri cihaz olarak kaydet
        if not is_forwarded and not flask_session.get('dealer_logged_in') and not is_staff_user:
            # Kimliği doğrulanmamış istek hiçbir cihaz kaydını silemez/değiştiremez; yalnızca durum bilgisi döner
            payload = _bkst_state_payload()
            payload["local_count"] = _local_item_count_cached()
            payload["exit_list_rev"] = get_system_setting(f"exit_list_rev_{bk_code}", "") if bk_code else ""
            payload["online"] = True
            payload["is_main_server"] = is_main_srv
            payload["tunnel_active"] = tun_act_hb
            payload["server_connected"] = srv_conn_hb
            return jsonify(payload)

        # Bayi Kodu Belirleme
        username = flask_session.get('dealer_username', '')
        bayi_kodu = fwd_bk or flask_session.get('active_bayi_kodu') or ''
        if not bayi_kodu and username:
            try:
                bayi_kodu = resolve_dealer_code('', username) or ''
            except Exception as _e_rbk:
                logger.debug(f"Heartbeat dealer lookup notice: {_e_rbk}")

        if not bayi_kodu:
            payload = _bkst_state_payload()
            payload["local_count"] = _local_item_count_cached()
            payload["online"] = True
            payload["is_main_server"] = is_main_srv
            payload["tunnel_active"] = tun_act_hb
            payload["server_connected"] = srv_conn_hb
            return jsonify(payload)

        if is_staff_user and not cihaz_id:
            mob_tok_val = str(flask_session.get('mobile_token') or '')
            cihaz_id = f"mob_{mob_tok_val[:8]}" if mob_tok_val else f"mob_{hashlib.md5(f'{ip}_{ua}'.encode('utf-8')).hexdigest()[:10]}"
        elif not cihaz_id:
            cihaz_id = f"dev_{hashlib.md5(f'{ip}_{ua}'.encode('utf-8')).hexdigest()[:12]}"

        clean_device_name = cihaz_adi
        if "Windows" in ua and not cihaz_id.startswith('mob_') and (not clean_device_name or clean_device_name.startswith("Terminal") or "(127.0.0.1)" in clean_device_name):
            clean_device_name = f"Windows PC ({ip})"
        elif not clean_device_name:
            clean_device_name = f"Terminal ({ip})"

        if is_staff_user:
            cihaz_turu = "📱 Mobil Personel (Sayım)"
            if "Personel" not in clean_device_name:
                clean_device_name = f"📱 Personel ({clean_device_name})"
            if not aktif_sayfa or aktif_sayfa in ('/cikis', 'cikis', 'Depo Çıkış Ekranı'):
                aktif_sayfa = "📱 Mobil Depo Sayımı"
        elif cihaz_id.startswith('mob_'):
            cihaz_turu = "📱 Mobil Uygulama (Android)"
            if not clean_device_name or clean_device_name.startswith("Terminal"):
                clean_device_name = f"📱 Mobil Uygulama ({ip})"
            elif "📱" not in clean_device_name and "Mobil" not in clean_device_name:
                clean_device_name = f"📱 {clean_device_name}"
            if not aktif_sayfa or aktif_sayfa == 'Uygulama Açık':
                aktif_sayfa = "📱 Mobil Kokpit"

        now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        # Bayi oturumu aktifken bu cihazın admin tacı olmamalıdır
        try:
            from core.security_shield import SecurityShield
            SecurityShield.get_instance().set_admin_device(cihaz_id, False)
            if ip and ip not in ('127.0.0.1', 'localhost', '::1'):
                SecurityShield.get_instance().set_admin_device(f"ip_{ip}", False)
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
        # 🛡️ Cihaz & IP Bazlı Akıllı Tekilleştirme:
        # Mobil cihazlar (mob_...) masaüstü cihazlarla (dsk_/pc_) aynı Wi-Fi IP'sinde olsa bile asla birbirini ezmez.
        is_mobile_entry = cihaz_id.startswith('mob_') or 'Personel' in clean_device_name or 'Mobil' in clean_device_name
        try:
            with _db_write_lock:
                with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
                    conn.execute("PRAGMA journal_mode=WAL")
                    conn.execute("PRAGMA busy_timeout=30000")
                    c = conn.cursor()
                    if is_mobile_entry:
                        c.execute("""
                            SELECT id FROM aktif_cihazlar 
                            WHERE bayi_kodu = ? AND cihaz_id = ?
                            ORDER BY son_gorulme DESC LIMIT 1
                        """, (bayi_kodu, cihaz_id))
                    else:
                        c.execute("""
                            SELECT id FROM aktif_cihazlar 
                            WHERE bayi_kodu = ? AND cihaz_id NOT LIKE 'mob_%'
                              AND (cihaz_id = ? OR (cihaz_id LIKE 'pc_%' AND ? LIKE 'dsk_%') OR (ip_adresi = ? AND ip_adresi NOT IN ('127.0.0.1', 'localhost', '::1', '')))
                            ORDER BY (CASE WHEN cihaz_id = ? THEN 0 ELSE 1 END), son_gorulme DESC LIMIT 1
                        """, (bayi_kodu, cihaz_id, cihaz_id, ip, cihaz_id))
                    row = c.fetchone()
                    if row:
                        c.execute("""
                            UPDATE aktif_cihazlar
                            SET cihaz_id = ?, cihaz_adi = ?, cihaz_turu = ?, ip_adresi = ?, user_agent = ?, aktif_sayfa = ?, son_gorulme = ?, durum = 'ONLINE'
                            WHERE id = ?
                        """, (cihaz_id, clean_device_name, cihaz_turu, ip, ua, aktif_sayfa, now_dt, row[0]))
                        if is_mobile_entry:
                            c.execute("""
                                DELETE FROM aktif_cihazlar
                                WHERE bayi_kodu = ? AND id != ? AND cihaz_id = ?
                            """, (bayi_kodu, row[0], cihaz_id))
                        else:
                            # Aynı IP, aynı cihaz_id veya eski pc_ hostname kalıntılarını temizle (mobil cihazlara dokunma)
                            c.execute("""
                                DELETE FROM aktif_cihazlar 
                                WHERE bayi_kodu = ? AND id != ? AND cihaz_id NOT LIKE 'mob_%'
                                  AND (cihaz_id = ? OR (cihaz_id LIKE 'pc_%' AND ? LIKE 'dsk_%') OR (ip_adresi = ? AND ip_adresi NOT IN ('127.0.0.1', 'localhost', '::1', '')))
                            """, (bayi_kodu, row[0], cihaz_id, cihaz_id, ip))
                    else:
                        c.execute("""
                            INSERT INTO aktif_cihazlar (bayi_kodu, cihaz_id, cihaz_adi, cihaz_turu, ip_adresi, user_agent, aktif_sayfa, son_gorulme, durum)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ONLINE')
                        """, (bayi_kodu, cihaz_id, clean_device_name, cihaz_turu, ip, ua, aktif_sayfa, now_dt))
                    conn.commit()
        except Exception as _e_act:
            logger.debug(f"Heartbeat aktif_cihazlar update notice: {_e_act}")

        if merkez_url and not request.headers.get('X-Forwarded-From-Client') and not _is_server_host():
            now_hb_m = time.monotonic()
            if not _hb_fwd_running and (now_hb_m - _last_hb_fwd_time >= 15.0):
                def _forward_hb(target_bayi, target_user):
                    global _hb_fwd_running, _last_hb_fwd_time
                    with _hb_fwd_lock:
                        _hb_fwd_running = True
                    try:
                        import requests
                        _b_info_own = get_bayi_by_code(target_bayi)
                        c_p_hb = (decrypt_credential(_b_info_own[4]) if _b_info_own and _b_info_own[4] else "") or ""
                        c_u_hb = (decrypt_credential(_b_info_own[3]) if _b_info_own and _b_info_own[3] else "") or ""
                        hb_plain_u = target_user or c_u_hb or ""
                        _hb_enc_u = encrypt_credential(hb_plain_u) if hb_plain_u else ""
                        fwd_payload = {
                            "bkst_sifre": encrypt_credential(c_p_hb) if c_p_hb else "",
                            "cihaz_id": cihaz_id,
                            "cihaz_adi": clean_device_name,
                            "cihaz_turu": cihaz_turu,
                            "ip_adresi": ip,
                            "aktif_sayfa": aktif_sayfa,
                            "bayi_kodu": target_bayi,
                            "bkst_kullanici": hb_plain_u
                        }
                        resp_fwd = requests.post(
                            f"{merkez_url.rstrip('/')}/api/system/heartbeat",
                            json=fwd_payload,
                            headers={"X-Forwarded-From-Client": "true", "X-Requested-With": "XMLHttpRequest", "User-Agent": ua or "Mozilla/5.0"},
                            timeout=4.0
                        )
    
                        # 🛡️ Sunucudan Yetki Sonlandırma Yanıtı Geldi mi?
                        is_server_revoked = False
                        if resp_fwd.status_code in (401, 403):
                            is_server_revoked = True
                        elif resp_fwd.status_code == 200:
                            try:
                                s_chk = resp_fwd.json()
                                if s_chk.get('unauthorized') or s_chk.get('status') == 'revoked':
                                    is_server_revoked = True
                            except Exception as _ignored_err:
                                logger.debug(f"Suppressed notice: {_ignored_err}")
                        if is_server_revoked:
                            from services.auth_service import AuthService
                            if cihaz_id:
                                AuthService.get_instance().revoke_device_session(cihaz_id)
                            set_system_setting("active_bayi_kodu", "")
                            try:
                                with _db_write_lock:
                                    with sqlite3.connect(DB_PATH, timeout=30.0) as c_rev:
                                        c_rev.execute("DELETE FROM aktif_cihazlar WHERE cihaz_id = ?", (cihaz_id,))
                                        c_rev.commit()
                            except Exception as e_del_rev:
                                logger.error("Failed to delete revoked device %s from aktif_cihazlar: %s", cihaz_id, e_del_rev, exc_info=True)
                            # Yerel istemci veritabanında: eğer AKTİF ise PASİF yap, OFFLINE_GIRIS ise ONAY_BEKLIYOR yap!
                            try:
                                with _db_write_lock:
                                    with sqlite3.connect(DB_PATH, timeout=30.0) as c_rev:
                                        c_rev.execute("PRAGMA journal_mode=WAL")
                                        c_rev.execute("PRAGMA busy_timeout=30000")
                                        c_rev.execute("""
                                            UPDATE bayiler 
                                            SET durum = CASE WHEN UPPER(COALESCE(durum, '')) = 'AKTIF' THEN 'PASIF' ELSE 'ONAY_BEKLIYOR' END
                                            WHERE bayi_kodu = ? 
                                               OR (bkst_kullanici IS NOT NULL AND (bkst_kullanici = ? OR bkst_kullanici = ?))
                                        """, (target_bayi, _hb_enc_u, target_user))
                                        c_rev.commit()
                            except Exception as e_rv:
                                logger.error(f"Local dealer revocation update error: {e_rv}")
    
                            with _revoked_dealers_lock:
                                _revoked_dealers.add(target_bayi)
                                if target_user:
                                    _revoked_dealers.add(target_user)
                                if _hb_enc_u:
                                    _revoked_dealers.add(_hb_enc_u)
                            return
    
                        # Sunucunun güncel revizyonunu al; revizyon değişmişse yerel verileri anında ve sorgusuz sualsiz eşitle!
                        if resp_fwd.status_code == 200:
                            try:
                                with _db_write_lock:
                                    with sqlite3.connect(DB_PATH, timeout=30.0) as c_act:
                                        c_act.execute("PRAGMA journal_mode=WAL")
                                        c_act.execute("PRAGMA busy_timeout=30000")
                                        c_act.execute("""
                                            UPDATE bayiler SET durum = 'AKTIF' 
                                            WHERE (bayi_kodu = ? OR (bkst_kullanici IS NOT NULL AND (bkst_kullanici = ? OR bkst_kullanici = ?)))
                                              AND UPPER(COALESCE(durum, '')) NOT IN ('ONAY_BEKLIYOR', 'PASIF', 'ASKIYA_ALINDI')
                                        """, (target_bayi, _hb_enc_u, target_user))
                                        c_act.commit()
                            except Exception as e_act_db:
                                logger.debug(f"Heartbeat act db notice: {e_act_db}")
    
                            with _revoked_dealers_lock:
                                _revoked_dealers.discard(target_bayi)
                                if target_user:
                                    _revoked_dealers.discard(target_user)
                                if hb_plain_u:
                                    _revoked_dealers.discard(hb_plain_u)
    
                            s_data = resp_fwd.json()
                            s_rev = s_data.get('exit_list_rev')
                            b_info = get_bayi_by_code(target_bayi)
                            hb_pass = (decrypt_credential(b_info[4]) if b_info and b_info[4] else "") or c_p_hb or ""
                            if s_rev:
                                loc_rev = get_system_setting(f"exit_list_rev_{target_bayi}", "")
                                if s_rev != loc_rev:
                                    set_system_setting(f"exit_list_rev_{target_bayi}", s_rev)
                                    _auto_pull_exit_list_from_server(merkez_url, target_bayi, hb_plain_u, hb_pass)
    
                            # Eşitlenmemiş yerel kayıtlar varsa arka planda merkeze aktar (SADECE bu bayiye ait olanlar)
                            try:
                                unsynced_rows = []
                                is_sandbox_sync = (target_bayi in ('bayi_test', 'test') or
                                                   bool(b_info and len(b_info) > 7 and b_info[7]))
                                if is_sandbox_sync:
                                    unsynced_rows = []
                                else:
                                    try:
                                        with sqlite3.connect(DB_PATH, timeout=30.0) as conn_fwd:
                                            conn_fwd.execute("PRAGMA busy_timeout=30000")
                                            c_fwd = conn_fwd.cursor()
                                            c_fwd.execute("""
                                                SELECT id, tarih, urun_adi, barkod, koli_no, seri_no, parti_no, uretim_tarihi, skt, ham_karekod,
                                                       COALESCE(silindi, 0), COALESCE(silinme_tarihi, '')
                                                FROM cikis_kayitlari
                                                WHERE (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))
                                                  AND (sync_durum IS NULL OR sync_durum != 'ESITLENDI')
                                                LIMIT 100
                                            """, (target_bayi, target_bayi))
                                            unsynced_rows = c_fwd.fetchall()
                                    except Exception as _e_uf:
                                        logger.debug(f"Heartbeat unsynced fetch notice: {_e_uf}")
    
                                if unsynced_rows:
                                    hb_name = clean_user_name(b_info[2]) if b_info else ""
                                    hb_gln = b_info[5] if b_info else ""
    
                                    unsynced_items = []
                                    for r in unsynced_rows:
                                        unsynced_items.append({
                                            'id': r[0], 'tarih': r[1], 'urun_adi': r[2], 'barkod': r[3],
                                            'koli_no': r[4], 'seri_no': r[5], 'parti_no': r[6],
                                            'uretim_tarihi': r[7], 'skt': r[8], 'ham_karekod': r[9],
                                            'silindi': r[10], 'silinme_tarihi': r[11],
                                            'bayi_kodu': target_bayi
                                        })
    
                                    p_resp = requests.post(
                                        f"{merkez_url.rstrip('/')}/api/sync/push",
                                        json={
                                            "bayi_kodu": target_bayi,
                                            "bkst_kullanici": hb_plain_u,
                                            "bkst_sifre": hb_pass,
                                            "gln_no": hb_gln or "",
                                            "bayi_adi": hb_name or "",
                                            "cikis_kayitlari": unsynced_items
                                        },
                                        timeout=6.0
                                    )
                                    if p_resp.status_code == 200 and p_resp.json().get('success'):
                                        id_list = [str(r[0]) for r in unsynced_rows]
                                        if id_list:
                                            with _db_write_lock:
                                                with sqlite3.connect(DB_PATH, timeout=30.0) as conn_up:
                                                    conn_up.execute("PRAGMA journal_mode=WAL")
                                                    conn_up.execute("PRAGMA busy_timeout=30000")
                                                    c_up = conn_up.cursor()
                                                    placeholders = ','.join(['?'] * len(id_list))
                                                    c_up.execute(f"UPDATE cikis_kayitlari SET sync_durum = 'ESITLENDI' WHERE id IN ({placeholders})", tuple(id_list))
                                                    conn_up.commit()
                            except Exception as _ignored_err:
                                logger.debug(f"Suppressed notice: {_ignored_err}")
                    except Exception as _ignored_err:
                        logger.debug(f"Suppressed notice: {_ignored_err}")
                    finally:
                        _last_hb_fwd_time = time.monotonic()
                        with _hb_fwd_lock:
                            _hb_fwd_running = False
                threading.Thread(target=_forward_hb, args=(bayi_kodu, username), daemon=True).start()

    except Exception as e_hb:
        logger.warning(f"system_heartbeat device tracking notice: {e_hb}")

    payload = _bkst_state_payload()
    payload["local_count"] = _local_item_count_cached()
    # Sunucudaki çıkış listesi revizyonu (admin tarafından gönderilen güncellemeleri anında çekmek için)
    current_rev = get_system_setting(f"exit_list_rev_{bk_code}", "")
    if not current_rev:
        try:
            with sqlite3.connect(DB_PATH, timeout=30.0) as _cn:
                _cn.execute("PRAGMA busy_timeout=30000")
                _cnt = _cn.execute("SELECT COUNT(*), COALESCE(MAX(id),0) FROM cikis_kayitlari WHERE (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1')) AND COALESCE(silindi, 0) = 0", (bk_code, bk_code)).fetchone()
                current_rev = f"auto_{_cnt[0]}_{_cnt[1]}"
        except Exception:
            current_rev = ""
    payload["exit_list_rev"] = current_rev
    payload["bayi_kodu"] = bk_code
    _is_m_srv = _is_server_host()
    # Eğer istemci ise, merkez_url'nin gerçekten canlı olup olmadığını kontrol et (AppState cache üzerinden)
    if _is_m_srv:
        merkez_canli = True
    elif merkez_url:
        from core.state import AppState
        st = AppState.get_instance()
        with st.server_online_lock:
            merkez_canli = bool(st.server_online_cache.get("online", False))
    else:
        merkez_canli = False
    _t_url_hb = get_current_tunnel_url() if _is_m_srv else (merkez_url if merkez_canli else "")
    _t_act_hb = bool(_t_url_hb or ("trycloudflare.com" in (request.host or "").lower()))
    payload["is_main_server"] = _is_m_srv
    payload["tunnel_active"] = bool(_is_m_srv and _t_act_hb)
    payload["server_connected"] = bool(merkez_canli if not _is_m_srv else True)
    payload["online"] = bool(merkez_canli or _is_m_srv)
    return jsonify(payload)

@system_bp.route('/api/heartbeat', methods=['POST', 'GET'])
def api_heartbeat():
    return jsonify({'status': 'ok'})

@system_bp.route('/api/system/cihaz_kapat', methods=['POST', 'GET'])
def api_system_cihaz_kapat():
    """
    Kullanıcı tarayıcı penceresini veya uygulamayı kapattığında ya da oturumu sonlandırdığında anında tetiklenir.
    Cihazın durumunu anında 'OFFLINE' yaparak yönetici panelinde hemen kapalı görünmesini sağlar.
    """
    try:
        data = request.get_json(silent=True) or {}
        cihaz_id = str(data.get('cihaz_id') or request.cookies.get('bkst_device_id') or request.headers.get('X-Device-Id') or '').strip()
        extra_cids = [str(x).strip() for x in (data.get('cihaz_ids') or []) if x and str(x).strip()]
        bayi_kodu = str(data.get('bayi_kodu') or '').strip()
        # Tenant izolasyonu: yönetici olmayan oturum yalnızca kendi bayisinin cihazlarını kapatabilir
        caller_is_admin = bool(flask_session.get('is_admin'))
        sess_bayi = str(flask_session.get('active_bayi_kodu') or '').strip()
        if not caller_is_admin:
            if not sess_bayi:
                return jsonify({'success': False, 'error': 'Yetkisiz erisim.'}), 403
            bayi_kodu = sess_bayi
        clear_admin = bool(data.get('clear_admin', True)) and caller_is_admin
        is_forwarded = (request.headers.get('X-Forwarded-From-Client') == 'true')
        ip = str(
            data.get('ip_adresi')
            or request.headers.get('CF-Connecting-IP')
            or request.headers.get('X-Forwarded-For')
            or request.remote_addr
            or '127.0.0.1'
        ).split(',')[0].strip()

        all_cids = []
        if cihaz_id:
            all_cids.append(cihaz_id)
        for ec in extra_cids:
            if ec not in all_cids:
                all_cids.append(ec)
        if not is_forwarded:
            try:
                from services.dealer_service import get_canonical_desktop_device_id
                canon_cid = get_canonical_desktop_device_id()
                if canon_cid and canon_cid not in all_cids:
                    all_cids.append(canon_cid)
            except Exception as _e_ign:
                logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
            pc_local = f"pc_{socket.gethostname() or 'PC'}"
            if pc_local not in all_cids:
                all_cids.append(pc_local)

        try:
            from core.security_shield import SecurityShield
            shield = SecurityShield.get_instance()
            for cid_item in all_cids:
                shield.set_device_offline(cid_item, ip=ip, clear_admin=clear_admin)
            if ip and ip not in ('127.0.0.1', 'localhost', '::1'):
                shield.set_device_offline("", ip=ip, clear_admin=clear_admin)
        except Exception as _e_sh_kapat:
            logger.debug(f"SecurityShield cihaz_kapat notice: {_e_sh_kapat}")

        conn = sqlite3.connect(DB_PATH, timeout=5.0)
        c = conn.cursor()
        for cid_item in all_cids:
            if caller_is_admin:
                c.execute(
                    "UPDATE aktif_cihazlar SET durum = 'OFFLINE', aktif_sayfa = 'Çıkış Yapıldı', son_gorulme = '2000-01-01 00:00:00' WHERE cihaz_id = ?",
                    (cid_item,)
                )
            else:
                c.execute(
                    "UPDATE aktif_cihazlar SET durum = 'OFFLINE', aktif_sayfa = 'Çıkış Yapıldı', son_gorulme = '2000-01-01 00:00:00' WHERE cihaz_id = ? AND bayi_kodu = ?",
                    (cid_item, bayi_kodu)
                )
        if bayi_kodu:
            c.execute(
                "UPDATE aktif_cihazlar SET durum = 'OFFLINE', aktif_sayfa = 'Çıkış Yapıldı', son_gorulme = '2000-01-01 00:00:00' WHERE bayi_kodu = ?",
                (bayi_kodu,)
            )
        if ip and ip not in ('127.0.0.1', 'localhost', '::1') and (caller_is_admin):
            c.execute(
                "UPDATE aktif_cihazlar SET durum = 'OFFLINE', aktif_sayfa = 'Çıkış Yapıldı', son_gorulme = '2000-01-01 00:00:00' WHERE ip_adresi = ? AND (bayi_kodu = 'ADMIN' OR ? = '')",
                (ip, bayi_kodu)
            )
        conn.commit()
        conn.close()

        # Dükkan istemcisi modundaysa ana sunucuya da ilet
        merkez_url = get_system_setting("merkez_sunucu_url", "")
        cfg_file = os.path.join(BASE_DIR, "sunucu_adresi.txt")
        if not merkez_url and os.path.exists(cfg_file):
            try:
                with open(cfg_file, "r", encoding="utf-8") as f_u:
                    merkez_url = f_u.read().strip()
            except Exception as _ignored_err:
                logger.debug(f"Suppressed notice: {_ignored_err}")
        if merkez_url and not is_forwarded and not _is_server_host():
            try:
                import requests
                requests.post(
                    f"{merkez_url.rstrip('/')}/api/system/cihaz_kapat",
                    json={
                        "cihaz_id": all_cids[0] if all_cids else cihaz_id,
                        "cihaz_ids": all_cids,
                        "bayi_kodu": bayi_kodu,
                        "ip_adresi": get_local_ip(),
                        "clear_admin": clear_admin
                    },
                    headers={"X-Forwarded-From-Client": "true", "X-Requested-With": "XMLHttpRequest"},
                    timeout=3.0
                )
            except Exception as _ignored_err:
                logger.debug(f"Suppressed notice: {_ignored_err}")
        return jsonify({'success': True, 'message': 'Cihaz ve oturum başarıyla kapatıldı.'})
    except Exception as e:
        logger.error(f"cihaz_kapat error: {e}")
        return jsonify({'success': False, 'error': 'Cihaz kapatılamadı.'})




# ── ARAYÜZ TERCİHLERİ (bayiye özel) ────────────────────────────────────────────
THEME_OPTIONS = ("dark_neon", "deep_black", "emerald_nature", "contrast", "light")
DEFAULT_THEME = "dark_neon"
UI_PREF_KEYS = ("ses_efekti_aktif", "titresim_aktif", "tema_rengi", "sayfa_basi_kayit", "tekrar_okutma_uyarisi")


def _normalize_theme(value) -> str:
    """Geçersiz/eski tema adlarını (ör. 'resmi', 'dark') varsayılana çevirir."""
    v = str(value or "").strip()
    return v if v in THEME_OPTIONS else DEFAULT_THEME


def _pref_scope_suffix() -> str:
    """Bayi oturumunda tercihler bayiye özel saklanır; böylece bir bayinin seçimi diğerini etkilemez."""
    if flask_session.get('dealer_logged_in') and not flask_session.get('is_admin'):
        bk = str(flask_session.get('active_bayi_kodu') or '').strip()
        if bk:
            return f"__{bk}"
    return ""


def _pref_get(key: str, default: str) -> str:
    suffix = _pref_scope_suffix()
    if suffix:
        val = get_system_setting(f"{key}{suffix}", "")
        if val != "":
            return val
    return get_system_setting(key, default)


def _pref_set(key: str, value: str) -> None:
    set_system_setting(f"{key}{_pref_scope_suffix()}", value)


@system_bp.route('/api/system/theme', methods=['GET'])
def api_system_theme():
    """Oturumdaki bayinin (yoksa genel) kayıtlı arayüz temasını döner; tüm cihaz ve sayfalar aynı temayı kullanır."""
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': True, 'tema_rengi': DEFAULT_THEME, 'authenticated': False})
    return jsonify({'success': True, 'tema_rengi': _normalize_theme(_pref_get("tema_rengi", DEFAULT_THEME)), 'authenticated': True})


# ── KAPSAMLI SISTEM VE UYGULAMA AYARLARI APISI ──────────────────────────────────
@system_bp.route('/api/system/settings', methods=['GET', 'POST'])
def api_system_settings_endpoint():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erisim.'}), 401

    from core.security_shield import SecurityShield
    shield = SecurityShield.get_instance()

    # Tenant izolasyonu: merkez sunucuda ayarlar tüm bayiler için ortaktır; bayi oturumu yalnızca arayüz tercihlerini değiştirebilir
    tenant_restricted = bool(_is_server_host() and not is_admin_authenticated())
    server_only_keys = (
        'merkez_sunucu_url', 'otomatik_sunucu_kesfi', 'sync_interval_sec', 'bkst_kullanici_adi', 'bkst_sifre',
        'bkst_gln_no', 'bkst_adres_id', 'bkst_otomatik_tarama', 'ddos_kalkan_aktif', 'ddos_limit_dakika',
        'ddos_burst_limit', 'ddos_ceza_suresi', 'clear_ddos_bans'
    )

    if request.method == 'GET':
        raw_u = get_system_setting("bkst_kullanici_adi", "")
        plain_u = decrypt_credential(raw_u) if raw_u.startswith("ENC:") else raw_u
        shield_stats = shield.get_stats()

        settings = {
            # Genel & Arayuz
            'ses_efekti_aktif': _pref_get("ses_efekti_aktif", "1") == "1",
            'titresim_aktif': _pref_get("titresim_aktif", "1") == "1",
            'tema_rengi': _normalize_theme(_pref_get("tema_rengi", DEFAULT_THEME)),
            'sayfa_basi_kayit': int(_pref_get("sayfa_basi_kayit", "25") or 25),
            'tekrar_okutma_uyarisi': _pref_get("tekrar_okutma_uyarisi", "1") == "1",

            # Tarama & Paket Algilama
            'otomatik_paket_algilama': get_system_setting("otomatik_paket_algilama", "1") == "1",
            'barkod_gecikme_ms': int(get_system_setting("barkod_gecikme_ms", "80") or 80),
            'kamera_cozunurluk': get_system_setting("kamera_cozunurluk", "auto"),
            'seri_ekleme_modu': get_system_setting("seri_ekleme_modu", "1") == "1",

            # Merkez Sunucu & Senkronizasyon
            'merkez_sunucu_url': get_system_setting("merkez_sunucu_url", ""),
            'otomatik_sunucu_kesfi': get_system_setting("otomatik_sunucu_kesfi", "1") == "1",
            'sync_interval_sec': int(get_system_setting("sync_interval_sec", "20") or 20),

            # Bakanlik (BKST)
            'bkst_kullanici_adi': plain_u,
            'bkst_has_password': bool(get_system_setting("bkst_sifre", "")),
            'bkst_gln_no': get_system_setting("bkst_gln_no", ""),
            'bkst_adres_id': get_system_setting("bkst_adres_id", ""),
            'bkst_otomatik_tarama': get_system_setting("bkst_otomatik_tarama", "1") == "1",

            # DDoS Guvenlik Kalkani
            'ddos_kalkan_aktif': shield.enabled,
            'ddos_limit_dakika': shield.rate_limit_per_minute,
            'ddos_burst_limit': shield.burst_limit_2s,
            'ddos_ceza_suresi': shield.block_duration_sec,
            'ddos_stats': shield_stats
        }
        if tenant_restricted:
            settings = {k: v for k, v in settings.items() if k not in server_only_keys and k != 'ddos_stats'}
        return jsonify({'success': True, 'settings': settings})

    # POST: Ayarlari kaydet
    data = request.get_json(silent=True) or {}
    if isinstance(data.get('settings'), dict):
        data = {**data, **data['settings']}
    if tenant_restricted:
        data = {k: v for k, v in data.items() if k not in server_only_keys}
    try:
        # Genel
        if 'ses_efekti_aktif' in data:
            _pref_set("ses_efekti_aktif", "1" if data['ses_efekti_aktif'] else "0")
        if 'titresim_aktif' in data:
            _pref_set("titresim_aktif", "1" if data['titresim_aktif'] else "0")
        if 'tema_rengi' in data:
            _pref_set("tema_rengi", _normalize_theme(data['tema_rengi']))
        if 'sayfa_basi_kayit' in data:
            _pref_set("sayfa_basi_kayit", str(int(data['sayfa_basi_kayit'])))
        if 'tekrar_okutma_uyarisi' in data:
            _pref_set("tekrar_okutma_uyarisi", "1" if data['tekrar_okutma_uyarisi'] else "0")

        # Tarama
        if 'otomatik_paket_algilama' in data:
            set_system_setting("otomatik_paket_algilama", "1" if data['otomatik_paket_algilama'] else "0")
        if 'barkod_gecikme_ms' in data:
            set_system_setting("barkod_gecikme_ms", str(int(data['barkod_gecikme_ms'])))
        if 'kamera_cozunurluk' in data:
            set_system_setting("kamera_cozunurluk", str(data['kamera_cozunurluk']))
        if 'seri_ekleme_modu' in data:
            set_system_setting("seri_ekleme_modu", "1" if data['seri_ekleme_modu'] else "0")

        # Sunucu & Senkron
        if 'merkez_sunucu_url' in data:
            m_url = str(data['merkez_sunucu_url']).strip().rstrip('/')
            if m_url and not is_allowed_server_url(m_url):
                return jsonify({'success': False, 'error': 'Geçersiz veya güvensiz sunucu adresi.'}), 400
            set_system_setting("merkez_sunucu_url", m_url)
        if 'otomatik_sunucu_kesfi' in data:
            set_system_setting("otomatik_sunucu_kesfi", "1" if data['otomatik_sunucu_kesfi'] else "0")
        if 'sync_interval_sec' in data:
            set_system_setting("sync_interval_sec", str(int(data['sync_interval_sec'])))

        # Bakanlik
        if 'bkst_gln_no' in data:
            set_system_setting("bkst_gln_no", str(data['bkst_gln_no']).strip())
        if 'bkst_adres_id' in data:
            set_system_setting("bkst_adres_id", str(data['bkst_adres_id']).strip())
        if 'bkst_kullanici_adi' in data and data['bkst_kullanici_adi']:
            set_system_setting("bkst_kullanici_adi", encrypt_credential(str(data['bkst_kullanici_adi']).strip()))
        if 'bkst_sifre' in data and data['bkst_sifre']:
            set_system_setting("bkst_sifre", encrypt_credential(str(data['bkst_sifre']).strip()))
        if 'bkst_otomatik_tarama' in data:
            set_system_setting("bkst_otomatik_tarama", "1" if data['bkst_otomatik_tarama'] else "0")

        # DDoS Kalkani (Yalnızca Süper Admin yetkisiyle değiştirilebilir)
        if is_admin_authenticated():
            ddos_on = bool(data.get('ddos_kalkan_aktif', shield.enabled))
            per_min = int(data.get('ddos_limit_dakika', shield.rate_limit_per_minute))
            burst = int(data.get('ddos_burst_limit', shield.burst_limit_2s))
            block_sec = int(data.get('ddos_ceza_suresi', shield.block_duration_sec))
            shield.set_config(enabled=ddos_on, per_minute=per_min, burst=burst, block_duration=block_sec)
            set_system_setting("ddos_kalkan_aktif", "1" if ddos_on else "0")
            set_system_setting("ddos_limit_dakika", str(per_min))
            set_system_setting("ddos_burst_limit", str(burst))
            set_system_setting("ddos_ceza_suresi", str(block_sec))

            if data.get('clear_ddos_bans'):
                shield.clear_all_bans()

        return jsonify({'success': True, 'message': 'Ayarlar basariyla kaydedildi ve tum sistemde guncellendi.'})
    except Exception as e:
        logger.error(f"Save settings error: {e}")
        return jsonify({'success': False, 'error': "Ayarlar kaydedilemedi."}), 500


# ── 🚀 İSTEMCİ - SUNUCU HIZ & STRES TESTİ (MB/S VE MBIT/S) ───────────────────
@system_bp.route('/api/speedtest/ping', methods=['GET'])
def api_speedtest_ping():
    """Ultra hafif RTT / ping ölçüm rotası."""
    return jsonify({
        'success': True,
        'pong': True,
        'timestamp': time.time(),
        'server_role': 'SERVER' if _is_server_host() else 'CLIENT'
    })


@system_bp.route('/api/speedtest/download', methods=['GET'])
def api_speedtest_download():
    """İstemci-sunucu indirme (download) hızını test etmek için dinamik bellek akışı üretir."""
    try:
        raw_size = int(request.args.get('size_mb', 10))
    except (ValueError, TypeError):
        raw_size = 10
    size_mb = min(max(raw_size, 1), 50)
    chunk_size = 64 * 1024  # 64 KB
    total_bytes = size_mb * 1024 * 1024
    chunk = b'Q' * chunk_size

    def generate():
        sent = 0
        while sent < total_bytes:
            remaining = total_bytes - sent
            if remaining < chunk_size:
                yield chunk[:remaining]
                break
            yield chunk
            sent += chunk_size

    resp = Response(stream_with_context(generate()), mimetype='application/octet-stream')
    resp.headers['Content-Length'] = str(total_bytes)
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    resp.headers['X-SpeedTest-Size-MB'] = str(size_mb)
    return resp


@system_bp.route('/api/speedtest/upload', methods=['POST'])
def api_speedtest_upload():
    """İstemci-sunucu yükleme (upload) hızını ölçmek için gelen veri akışını tüketir."""
    t_start = time.perf_counter()
    total_bytes = 0
    chunk_size = 64 * 1024

    if request.stream:
        while True:
            chunk = request.stream.read(chunk_size)
            if not chunk:
                break
            total_bytes += len(chunk)
    else:
        total_bytes = len(request.get_data() or b'')

    duration = max(time.perf_counter() - t_start, 0.0001)
    mb = total_bytes / (1024 * 1024)
    speed_mb_s = mb / duration
    speed_mbps = speed_mb_s * 8.0

    return jsonify({
        'success': True,
        'bytes_received': total_bytes,
        'mb_received': round(mb, 2),
        'duration_sec': round(duration, 3),
        'speed_mb_s': round(speed_mb_s, 2),
        'speed_mbps': round(speed_mbps, 2)
    })


@system_bp.route('/api/speedtest/run_bench', methods=['POST'])
def api_speedtest_run_bench():
    """
    Sunucu ile istemci (veya Merkez Sunucu) arasında tam kapsamlı hız stres testi koşturur:
    Ping (ms), Download (MB/s), Upload (MB/s) ve Kararlılık Skoru.
    """
    data = request.json or {}
    target_base = data.get('target_url', '').strip()
    try:
        test_size_mb = min(max(int(data.get('size_mb', 10)), 1), 30)
    except (ValueError, TypeError):
        test_size_mb = 10

    if not target_base:
        if _is_server_host():
            target_base = f'http://127.0.0.1:{AppConfig.get_instance().port}'
        else:
            target_base = get_merkez_sunucu_url() or f'http://127.0.0.1:{AppConfig.get_instance().port}'
    elif target_base not in (f'http://127.0.0.1:{AppConfig.get_instance().port}', f'http://localhost:{AppConfig.get_instance().port}') and not is_allowed_server_url(target_base):
        return jsonify({'success': False, 'error': 'Geçersiz veya güvensiz hedef sunucu adresi.'}), 400

    target_base = target_base.rstrip('/')

    result = {
        'success': False,
        'target_url': target_base,
        'size_mb': test_size_mb,
        'ping_ms': 0.0,
        'download_mb_s': 0.0,
        'download_mbps': 0.0,
        'upload_mb_s': 0.0,
        'upload_mbps': 0.0,
        'total_duration_sec': 0.0,
        'error': None
    }

    t_bench_start = time.perf_counter()
    sess = requests.Session()
    try:
        # 1. Ping / Latency Testi (3 deneme ortalaması)
        ping_times = []
        for _ in range(3):
            p_start = time.perf_counter()
            r_ping = sess.get(f"{target_base}/api/speedtest/ping", timeout=5.0)
            if r_ping.status_code == 200:
                ping_times.append((time.perf_counter() - p_start) * 1000.0)
            time.sleep(0.05)

        if ping_times:
            result['ping_ms'] = round(sum(ping_times) / len(ping_times), 1)

        # 2. Download Hız Testi (size_mb)
        d_start = time.perf_counter()
        r_dl = sess.get(f"{target_base}/api/speedtest/download?size_mb={test_size_mb}", stream=True, timeout=30.0)
        dl_bytes = 0
        if r_dl.status_code == 200:
            for chunk in r_dl.iter_content(chunk_size=64 * 1024):
                if chunk:
                    dl_bytes += len(chunk)
            d_dur = max(time.perf_counter() - d_start, 0.001)
            dl_mb = dl_bytes / (1024 * 1024)
            result['download_mb_s'] = round(dl_mb / d_dur, 2)
            result['download_mbps'] = round((dl_mb / d_dur) * 8.0, 2)

        # 3. Upload Hız Testi (size_mb)
        payload = b'U' * (test_size_mb * 1024 * 1024)
        u_start = time.perf_counter()
        r_ul = sess.post(
            f"{target_base}/api/speedtest/upload",
            data=payload,
            headers={'Content-Type': 'application/octet-stream'},
            timeout=30.0
        )
        if r_ul.status_code == 200:
            u_dur = max(time.perf_counter() - u_start, 0.001)
            ul_mb = len(payload) / (1024 * 1024)
            result['upload_mb_s'] = round(ul_mb / u_dur, 2)
            result['upload_mbps'] = round((ul_mb / u_dur) * 8.0, 2)

        result['success'] = True
        result['total_duration_sec'] = round(time.perf_counter() - t_bench_start, 2)
    except Exception as e_bench:
        result['error'] = str(e_bench)
        logger.error(f"api_speedtest_run_bench error: {e_bench}")
    finally:
        sess.close()

    return jsonify(result)
