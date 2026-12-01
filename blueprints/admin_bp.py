PUBLIC_TUNNEL_URL = ''
_tunnel_proc = None
# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - ADMIN YONETIM BLUEPRINT (ADMIN BP)
Super Admin paneli, bayiler, cihazlar, bildirimler ve senkronizasyon kontrolleri.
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
import socket
import requests
import subprocess
import hmac
import hashlib
from datetime import datetime
from typing import Dict, Any, List, Optional
from flask import Blueprint, request, jsonify, render_template, redirect, make_response, send_file, current_app, session as flask_session, Response

from core.constants import DB_PATH, BASE_DIR
from core.crypto import decrypt_credential, encrypt_credential, hash_admin_password, verify_admin_password, encrypt_admin_payload, decrypt_admin_payload
from core.state import _global_state
from core.database import get_sqlite_connection, DatabaseManager
from services.auth_service import AuthService, is_admin_authenticated


logger = logging.getLogger("qr_compare.admin_bp")
admin_bp = Blueprint('admin_bp', __name__)
SSL_VERIFY = True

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

class _SetProxy:
    def __init__(self, name):
        self.name = name
    def _s(self):
        s = _get_app_symbol(self.name)
        return s if s is not None else set()
    def __contains__(self, item):
        return item in self._s()
    def add(self, item):
        self._s().add(item)
    def discard(self, item):
        self._s().discard(item)

class _DictProxy:
    def __init__(self, name):
        self.name = name
    def _d(self):
        d = _get_app_symbol(self.name)
        return d if d is not None else {}
    def __getitem__(self, key):
        return self._d()[key]
    def __setitem__(self, key, val):
        d = _get_app_symbol(self.name)
        if d is not None:
            d[key] = val
    def __contains__(self, key):
        return key in self._d()
    def __iter__(self):
        return iter(self._d())
    def __len__(self):
        return len(self._d())
    def get(self, key, default=None):
        return self._d().get(key, default)
    def pop(self, key, default=None):
        return self._d().pop(key, default)
    def update(self, *args, **kwargs):
        d = _get_app_symbol(self.name)
        if d is not None:
            d.update(*args, **kwargs)
    def keys(self):
        return self._d().keys()
    def values(self):
        return self._d().values()
    def items(self):
        return self._d().items()
    def clear(self):
        d = _get_app_symbol(self.name)
        if d is not None:
            d.clear()

_tunnel_proc = lambda: _get_app_symbol('_tunnel_proc')
_user_cache_map = _DictProxy('_user_cache_map')
_cache_access_order = _global_state.cache_access_order
_local_count_lock = _LockProxy('_local_count_lock')
_local_count_cache_by_user = _DictProxy('_local_count_cache_by_user')
_template_vars_lock = _LockProxy('_template_vars_lock')
_template_vars_cache = _DictProxy('_template_vars_cache')
save_bkst_credentials = lambda *a, **kw: _get_app_symbol('save_bkst_credentials')(*a, **kw)

_db_write_lock = _LockProxy('_db_write_lock')
_state_lock = _LockProxy('_state_lock')
_revoked_dealers_lock = _LockProxy('_revoked_dealers_lock')
_settings_mem_lock = _LockProxy('_settings_mem_lock')
_bkst_session_lock = _LockProxy('_bkst_session_lock')

_revoked_dealers = _SetProxy('_revoked_dealers')
_revoked_mobile_tokens = _SetProxy('_revoked_mobile_tokens')
_revoked_staff_dealers = _SetProxy('_revoked_staff_dealers')

_settings_mem_cache = _DictProxy('_settings_mem_cache')
_bkst_session_cache = _DictProxy('_bkst_session_cache')
_bkst_sessions_by_user = _DictProxy('_bkst_sessions_by_user')
_bkst_state_by_user = _DictProxy('_bkst_state_by_user')

get_dealer_write_lock = lambda *a, **kw: _get_app_symbol('get_dealer_write_lock', lambda b=None: _db_write_lock)(*a, **kw)
log_debug = lambda *a, **kw: _get_app_symbol('log_debug', lambda *args, **kwargs: None)(*a, **kw)
get_current_active_bayi = lambda *a, **kw: _get_app_symbol('get_current_active_bayi')(*a, **kw)
get_bayi_by_code = lambda *a, **kw: _get_app_symbol('get_bayi_by_code')(*a, **kw)
read_bkst_credentials = lambda *a, **kw: _get_app_symbol('read_bkst_credentials')(*a, **kw)
get_bkst_authenticated_session = lambda *a, **kw: _get_app_symbol('get_bkst_authenticated_session')(*a, **kw)
get_merkez_sunucu_url = lambda *a, **kw: _get_app_symbol('get_merkez_sunucu_url')(*a, **kw)
_is_server_host = lambda *a, **kw: _get_app_symbol('_is_server_host')(*a, **kw)
get_system_setting = lambda *a, **kw: _get_app_symbol('get_system_setting')(*a, **kw)
set_system_setting = lambda *a, **kw: _get_app_symbol('set_system_setting')(*a, **kw)
ensure_db_schema = lambda *a, **kw: _get_app_symbol('ensure_db_schema')(*a, **kw)
is_internet_available = lambda *a, **kw: _get_app_symbol('is_internet_available')(*a, **kw)
clean_dealer_name = lambda *a, **kw: _get_app_symbol('clean_dealer_name', lambda x: str(x or '').strip())(*a, **kw)
clean_user_name = lambda *a, **kw: _get_app_symbol('clean_user_name', lambda x: str(x or '').strip())(*a, **kw)
find_dealer_by_credential = lambda *a, **kw: _get_app_symbol('find_dealer_by_credential')(*a, **kw)
resolve_dealer_code = lambda *a, **kw: _get_app_symbol('resolve_dealer_code')(*a, **kw)
_sync_http_post = lambda *a, **kw: _get_app_symbol('_sync_http_post')(*a, **kw)
_flush_pending_deletes = lambda *a, **kw: _get_app_symbol('_flush_pending_deletes')(*a, **kw)
mark_locally_deleted = lambda *a, **kw: _get_app_symbol('mark_locally_deleted')(*a, **kw)
_do_api_sync_manual_trigger = lambda *a, **kw: _get_app_symbol('_do_api_sync_manual_trigger')(*a, **kw)

# ==============================================================================

def get_current_tunnel_url():
    global PUBLIC_TUNNEL_URL, _tunnel_proc
    try:
        from workers.tunnel_worker import get_current_tunnel_url as _gt
        u = _gt()
        if u:
            return u
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    try:
        from core.constants import BASE_DIR
        for tf_name in ("TUNEL_BAGLANTI_ADRESI.txt", "sunucu_adresi.txt"):
            tf_path = os.path.join(BASE_DIR, tf_name)
            if os.path.exists(tf_path):
                with open(tf_path, "r", encoding="utf-8") as f_tf:
                    cand = f_tf.read().strip()
                    if cand.startswith("http") and "trycloudflare.com" in cand:
                        PUBLIC_TUNNEL_URL = cand
                        return cand
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    try:
        live_url = get_merkez_sunucu_url()
        if live_url and "trycloudflare.com" in live_url:
            return live_url
    except Exception as _ignored_err:
        logger.debug(f"Suppressed notice: {_ignored_err}")
    return PUBLIC_TUNNEL_URL or ""

_central_admin_session = None
_central_admin_session_lock = threading.Lock()
_central_admin_last_login = 0
_central_admin_token = None

def _get_authenticated_central_session(force_refresh=False):
    """İstemci modunda merkez sunucuya yetkili admin HTTP oturumu döner."""
    global _central_admin_session, _central_admin_last_login, _central_admin_token
    with _central_admin_session_lock:
        try:
            from services.dealer_service import get_merkez_sunucu_url
            merkez_url = get_merkez_sunucu_url()
        except Exception:
            merkez_url = None

        if not merkez_url:
            return None, None

        now = time.time()
        if not force_refresh and _central_admin_session is not None and _central_admin_token and (now - _central_admin_last_login < 900):
            return _central_admin_session, merkez_url

        if _central_admin_session is None:
            _central_admin_session = requests.Session()

        # 1. Merkez sunucuya /api/system/login ile bağlanıp resmi yetki token'ı al
        from flask import session as flask_session, has_request_context
        admin_u = "admin"
        admin_p = None
        if has_request_context():
            admin_u = flask_session.get('admin_user') or "admin"
            admin_p = flask_session.get('admin_pass_plain')

        passwords_to_try = [p for p in [admin_p] if p]
        for p_cand in passwords_to_try:
            try:
                r_lg = _central_admin_session.post(
                    f"{merkez_url.rstrip('/')}/api/system/login",
                    json={'username': admin_u, 'password': p_cand},
                    timeout=8.0
                )
                if r_lg.status_code == 200:
                    lg_data = r_lg.json() if r_lg.text else {}
                    tok = lg_data.get('admin_token') or lg_data.get('token')
                    if tok:
                        _central_admin_token = tok
                        _central_admin_session.headers.update({
                            "X-Admin-Token": tok,
                            "Authorization": f"Bearer {tok}"
                        })
                        _central_admin_last_login = now
                        return _central_admin_session, merkez_url
            except Exception as _e_lg:
                logger.debug(f"Central admin login attempt error: {_e_lg}")

        # 2. Alternatif: Admin bridge secret tanımlıysa onunla token üret
        from core.crypto import generate_admin_token, get_admin_bridge_secret
        br_sec = get_admin_bridge_secret()
        if br_sec:
            shared_tok = generate_admin_token(admin_u, secret=br_sec)
            _central_admin_token = shared_tok
            _central_admin_session.headers.update({
                "X-Admin-Token": shared_tok,
                "Authorization": f"Bearer {shared_tok}"
            })
            _central_admin_last_login = now
            return _central_admin_session, merkez_url

        return _central_admin_session, merkez_url


def _proxy_admin_api_request(req):
    """İstemci makinesindeki tüm /api/admin/* isteklerini AES-256-GCM ile şifreleyerek canlı Merkez Sunucuya aktarır."""
    if not is_admin_authenticated(req):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim. Lütfen yönetici girişi yapınız.'}), 401

    sess, merkez_url = _get_authenticated_central_session()
    if not merkez_url or not sess:
        return jsonify({'success': False, 'error': 'Merkez sunucu bağlantısı kurulamadı. Lütfen internet / tünel bağlantınızı kontrol ediniz.'}), 503

    target_url = f"{merkez_url.rstrip('/')}{req.path}"
    if req.query_string:
        target_url += f"?{req.query_string.decode('utf-8', errors='ignore')}"

    method = req.method
    headers = {k: v for k, v in req.headers if k.lower() not in ('host', 'content-length', 'cookie')}
    admin_tok = sess.headers.get('X-Admin-Token')
    if not admin_tok:
        from core.crypto import generate_admin_token, get_admin_bridge_secret
        admin_tok = generate_admin_token("admin", secret=(get_admin_bridge_secret() or None))
    headers['X-Admin-Token'] = admin_tok
    headers['Authorization'] = f"Bearer {admin_tok}"
    # 🛡️ Uçtan Uca Şifreleme (E2EE) Başlığı ve İstemci Cihaz Kimliği
    headers['X-Admin-E2EE'] = '1'
    try:
        from services.dealer_service import get_canonical_desktop_device_id
        client_cid = str(req.headers.get('X-Device-Id') or req.cookies.get('bkst_device_id') or '').strip()
        canon_cid = get_canonical_desktop_device_id()
        if not client_cid or client_cid.startswith(('pc_', 'dsk_')):
            client_cid = canon_cid or client_cid
        if client_cid:
            headers['X-Device-Id'] = client_cid
        pc_host_p = socket.gethostname() or 'PC'
        if 'X-Device-Name' not in headers:
            headers['X-Device-Name'] = f"Masaüstü Uygulama ({pc_host_p})"
        headers['X-Client-Local-IP'] = get_local_ip()
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

    data = req.get_data()
    # Gönderilen JSON gövdesini AES-256-GCM AEAD ile şifrele
    if data and req.is_json:
        try:
            parsed = req.get_json(silent=True)
            if parsed:
                enc = encrypt_admin_payload(parsed)
                data = json.dumps(enc, ensure_ascii=False).encode('utf-8')
                headers['Content-Type'] = 'application/json'
        except Exception as _e_enc:
            logger.debug(f"Proxy request payload encryption notice: {_e_enc}")

    try:
        resp = sess.request(
            method=method,
            url=target_url,
            headers=headers,
            data=data,
            timeout=35.0,
            allow_redirects=True
        )

        # Eğer token süresi dolmuş veya geçersiz kalmışsa 1 kez oturumu yenileyip tekrar dene
        if resp.status_code in (401, 403):
            global _central_admin_token, _central_admin_last_login
            _central_admin_token = None
            _central_admin_last_login = 0
            sess, _ = _get_authenticated_central_session(force_refresh=True)
            if sess and sess.headers.get('X-Admin-Token'):
                headers['X-Admin-Token'] = sess.headers['X-Admin-Token']
                headers['Authorization'] = f"Bearer {sess.headers['X-Admin-Token']}"
                resp = sess.request(
                    method=method,
                    url=target_url,
                    headers=headers,
                    data=data,
                    timeout=35.0,
                    allow_redirects=True
                )

        excluded_headers = {'content-encoding', 'content-length', 'transfer-encoding', 'connection'}
        resp_headers = [(k, v) for k, v in resp.headers.items() if k.lower() not in excluded_headers]

        resp_content = resp.content
        # Merkez sunucudan şifreli gelen yanıtı AES-256-GCM ile çöz
        try:
            dec_json = resp.json()
            if isinstance(dec_json, dict) and dec_json.get('_e2ee'):
                plain = decrypt_admin_payload(dec_json)
                resp_content = json.dumps(plain, ensure_ascii=False).encode('utf-8')
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

        return Response(resp_content, status=resp.status_code, headers=resp_headers)
    except Exception as e:
        logger.error(f"Admin proxy request failed ({target_url}): {e}")
        return jsonify({'success': False, 'error': f'Merkez sunucuya istek iletilemedi: {e}'}), 502


@admin_bp.before_request
def handle_client_mode_proxy_and_decrypt():
    """İstemci modunda admin API çağrılarını canlı merkez sunucuya yönlendirir; sunucu modunda şifreli paketleri açar."""
    # Test ortamında yerel mock DB ile çalışması için proxy yapılmaz
    if current_app.config.get('TESTING') or current_app.testing:
        return None

    # Derinlemesine savunma: global kimlik kapısı atlatılsa bile admin rotaları yalnızca yönetici oturumuna açıktır
    if not is_admin_authenticated(request):
        if request.path.startswith('/api/'):
            return jsonify({'success': False, 'message': 'Admin yetkisi gerekli'}), 401
        return redirect('/login?admin=1')

    try:
        from core.config import _is_server_host
        is_server = _is_server_host()
    except Exception:
        is_server = False

    # 1. SUNUCU MODU: Gelen E2EE şifreli admin paketini çöz ve bağlı admin cihazını güncelle
    if is_server:
        if request.headers.get('X-Admin-E2EE') == '1' and request.is_json:
            try:
                raw_data = request.get_json(silent=True)
                if raw_data and isinstance(raw_data, dict) and raw_data.get('_e2ee'):
                    dec = decrypt_admin_payload(raw_data)
                    request._cached_json = (dec, dec)
            except Exception as ex:
                logger.debug(f"Request decryption notice: {ex}")
        if is_admin_authenticated(request):
            try:
                from core.security_shield import SecurityShield
                adm_cid = str(request.headers.get('X-Device-Id') or request.cookies.get('bkst_device_id') or '').strip()
                if adm_cid:
                    adm_ip = str(request.headers.get('X-Client-Local-IP') or request.headers.get('CF-Connecting-IP') or request.headers.get('X-Forwarded-For') or request.remote_addr or '127.0.0.1').split(',')[0].strip()
                    adm_name = str(request.headers.get('X-Device-Name') or '').strip() or (f"Masaüstü Uygulama ({adm_ip})" if adm_cid.startswith(('dsk_', 'pc_')) else f"Web Yönetim ({adm_ip})")
                    adm_type = "Masaüstü Uygulama (Windows PC)" if adm_cid.startswith(('dsk_', 'pc_')) else "Web Tarayıcı"
                    shield_s = SecurityShield.get_instance()
                    shield_s.record_device_activity(adm_cid, adm_ip, is_write=(request.method != 'GET'), payload_bytes=128, latency_ms=1.0, device_name=adm_name)
                    shield_s.set_admin_device(adm_cid, True)
                    now_s_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    with get_sqlite_connection() as _c_adm_srv:
                        _c_adm_srv.execute("""
                            INSERT INTO aktif_cihazlar (bayi_kodu, cihaz_id, cihaz_adi, cihaz_turu, ip_adresi, aktif_sayfa, son_gorulme, durum)
                            VALUES ('ADMIN', ?, ?, ?, ?, '👑 Yönetim Paneli', ?, 'ONLINE')
                            ON CONFLICT(cihaz_id) DO UPDATE SET
                                bayi_kodu = 'ADMIN',
                                cihaz_adi = excluded.cihaz_adi,
                                cihaz_turu = excluded.cihaz_turu,
                                ip_adresi = excluded.ip_adresi,
                                aktif_sayfa = '👑 Yönetim Paneli',
                                son_gorulme = excluded.son_gorulme,
                                durum = 'ONLINE'
                        """, (adm_cid, adm_name, adm_type, adm_ip, now_s_str))
                        _c_adm_srv.commit()
            except Exception as _e_srv_adm:
                logger.debug(f"Server admin device register notice: {_e_srv_adm}")
        return None

    # 2. İSTEMCİ MODU: /admin sayfasını yerel merkez URL'si ile render et
    if request.path == '/admin' or request.endpoint == 'admin_bp.admin_panel_page':
        return None

    # 3. İSTEMCİ MODU: Tüm /api/admin/* ve /api/bkst/rehber/* isteklerini canlı merkez sunucuya aktar
    if request.path.startswith('/api/admin/') or request.path.startswith('/api/bkst/rehber/'):
        # Temsil modundan çıkış isteği: yerel istemci oturumunu hemen temizle
        if request.path == '/api/admin/bayi/exit_switch' or request.path.endswith('/exit_switch'):
            from flask import session as flask_session
            flask_session.pop('impersonating_dealer', None)
            flask_session.pop('active_bayi_kodu', None)
            flask_session.pop('active_bayi_adi', None)
            flask_session.pop('dealer_logged_in', None)
            flask_session.pop('dealer_username', None)
            flask_session.pop('dealer_gln', None)
            flask_session['is_admin'] = True
            try:
                _proxy_admin_api_request(request)
            except Exception as _e_ex_pr:
                logger.debug(f"Exit switch proxy notice: {_e_ex_pr}")
            return jsonify({'success': True, 'message': '👑 Bayi temsil modundan çıkıldı, Süper Admin paneline dönüldü.'})

        # Bayi temsil moduna geçiş isteği:
        if request.path.startswith('/api/admin/bayi/') and request.path.endswith('/switch'):
            resp = _proxy_admin_api_request(request)
            try:
                if resp.status_code == 200:
                    raw_txt = resp.get_data(as_text=True)
                    data_sw = json.loads(raw_txt) if raw_txt else {}
                    if data_sw.get('success'):
                        from flask import session as flask_session
                        from services.dealer_service import save_bkst_credentials
                        b_kodu = data_sw.get('active_bayi_kodu') or (request.view_args.get('bayi_kodu') if request.view_args else '')
                        if not b_kodu and '/bayi/' in request.path:
                            parts = request.path.split('/')
                            if len(parts) >= 5:
                                b_kodu = parts[4]
                        b_adi = data_sw.get('bayi_adi', '')
                        bk_u = data_sw.get('bkst_kullanici', '')
                        gln = data_sw.get('gln_no', '')
                        flask_session['impersonating_dealer'] = True
                        flask_session['active_bayi_kodu'] = b_kodu
                        flask_session['active_bayi_adi'] = b_adi
                        flask_session['dealer_logged_in'] = True
                        flask_session['dealer_username'] = bk_u
                        flask_session['dealer_gln'] = gln
                        flask_session['is_admin'] = True

                        set_system_setting("active_bayi_kodu", b_kodu)
                        if bk_u:
                            set_system_setting("bkst_kullanici_adi", encrypt_credential(bk_u))
                        if b_adi:
                            set_system_setting("bkst_kullanici_isim", b_adi)

                        if bk_u:
                            try:
                                conn_l = get_sqlite_connection()
                                cl = conn_l.cursor()
                                cl.execute("SELECT bkst_sifre FROM bayiler WHERE bayi_kodu = ?", (b_kodu,))
                                r_lp = cl.fetchone()
                                conn_l.close()
                                if r_lp and r_lp[0]:
                                    plain_lp = decrypt_credential(r_lp[0])
                                    save_bkst_credentials(bk_u, plain_lp, gln, b_adi)
                            except Exception as _e_lp:
                                logger.debug(f"Save local switch creds notice: {_e_lp}")
            except Exception as _e_sw_pr:
                logger.error(f"Switch proxy local session sync error: {_e_sw_pr}")
            return resp

        # Bayi listesi sorgusu: İstemcinin gerçek temsil durumunu yanıta yansıt (asla takılı kalmaz)
        if request.path == '/api/admin/bayiler':
            resp = _proxy_admin_api_request(request)
            try:
                if resp.status_code == 200:
                    raw_txt = resp.get_data(as_text=True)
                    data_bl = json.loads(raw_txt) if raw_txt else {}
                    if isinstance(data_bl, dict):
                        from flask import session as flask_session
                        data_bl['is_impersonating'] = bool(flask_session.get('impersonating_dealer'))
                        data_bl['impersonated_dealer_name'] = flask_session.get('active_bayi_adi', '')
                        data_bl['impersonated_dealer_kodu'] = flask_session.get('active_bayi_kodu', '')
                        resp.set_data(json.dumps(data_bl, ensure_ascii=False))
            except Exception as _e_bl:
                logger.debug(f"Bayiler proxy state patch notice: {_e_bl}")
            return resp

        return _proxy_admin_api_request(request)

    return None


@admin_bp.after_request
def encrypt_admin_response_if_requested(resp):
    """Merkez sunucu modunda X-Admin-E2EE talep eden istemciye yanıtı AES-256-GCM ile şifreleyerek iletir."""
    if request.headers.get('X-Admin-E2EE') == '1' and resp.is_json:
        try:
            data = resp.get_json(silent=True)
            if data and isinstance(data, dict) and not data.get('_e2ee'):
                enc = encrypt_admin_payload(data)
                resp.set_data(json.dumps(enc, ensure_ascii=False))
                resp.headers['Content-Type'] = 'application/json'
        except Exception as ex:
            logger.debug(f"Response encryption notice: {ex}")
    return resp


@admin_bp.route('/admin')
def admin_panel_page():
    try:
        from flask import session as flask_session
        from services.auth_service import is_local_console_request, get_client_ip
        req_ip = get_client_ip()
        if is_local_console_request() and request.args.get('server_dashboard') == '1':
            flask_session['is_admin'] = True

        if not is_admin_authenticated():
            return redirect('/login')

        flask_session.pop('impersonating_dealer', None)
        flask_session.pop('active_bayi_kodu', None)
        flask_session.pop('active_bayi_adi', None)
        flask_session.pop('dealer_logged_in', None)
        flask_session.pop('dealer_username', None)
        flask_session.pop('dealer_gln', None)
        flask_session['is_admin'] = True

        try:
            from core.config import _is_server_host
            is_server = _is_server_host()
        except Exception:
            is_server = True

        try:
            from services.dealer_service import get_merkez_sunucu_url
            tun_url = get_merkez_sunucu_url() or get_current_tunnel_url()
        except Exception:
            tun_url = get_current_tunnel_url()

        loc_ip = get_local_ip()
        try:
            from core.security_shield import SecurityShield
            from services.dealer_service import get_canonical_desktop_device_id
            req_cid_adm = str(request.cookies.get('bkst_device_id') or '').strip()
            canon_adm = get_canonical_desktop_device_id()
            if not req_cid_adm or req_cid_adm.startswith(('pc_', 'dsk_')):
                req_cid_adm = canon_adm or req_cid_adm or f"pc_{socket.gethostname() or 'PC'}"
            adm_name_pg = f"Masaüstü Uygulama ({socket.gethostname() or 'PC'})" if req_cid_adm.startswith(('dsk_', 'pc_')) else f"Web Yönetim ({req_ip})"
            adm_type_pg = "Masaüstü Uygulama (Windows PC)" if req_cid_adm.startswith(('dsk_', 'pc_')) else "Web Tarayıcı"
            shield_pg = SecurityShield.get_instance()
            shield_pg.record_device_activity(req_cid_adm, req_ip, is_write=False, payload_bytes=64, latency_ms=1.0, device_name=adm_name_pg)
            shield_pg.set_admin_device(req_cid_adm, True)
            now_pg_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            with get_sqlite_connection() as _c_pg:
                _c_pg.execute("""
                    INSERT INTO aktif_cihazlar (bayi_kodu, cihaz_id, cihaz_adi, cihaz_turu, ip_adresi, aktif_sayfa, son_gorulme, durum)
                    VALUES ('ADMIN', ?, ?, ?, ?, '👑 Yönetim Paneli', ?, 'ONLINE')
                    ON CONFLICT(cihaz_id) DO UPDATE SET
                        bayi_kodu = 'ADMIN',
                        cihaz_adi = excluded.cihaz_adi,
                        cihaz_turu = excluded.cihaz_turu,
                        ip_adresi = excluded.ip_adresi,
                        aktif_sayfa = '👑 Yönetim Paneli',
                        son_gorulme = excluded.son_gorulme,
                        durum = 'ONLINE'
                """, (req_cid_adm, adm_name_pg, adm_type_pg, req_ip, now_pg_str))
                _c_pg.commit()
        except Exception as _e_pg_adm:
            logger.debug(f"/admin page device register notice: {_e_pg_adm}")
        return render_template(
            'admin_panel.html',
            public_tunnel_url=tun_url,
            local_url=f"http://{loc_ip}:5000",
            local_ip=loc_ip,
            is_server_host=is_server,
            central_server_url=tun_url
        )
    except Exception:
        import traceback
        err_msg = traceback.format_exc()
        logger.error(f"/admin render hatasi: {err_msg}")
        return f"<pre style='color:#f87171; background:#0f172a; padding:20px; font-family:monospace;'>[Admin Panel Render Hatasi]\n{err_msg}</pre>", 500

def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return '127.0.0.1'

@admin_bp.route('/api/admin/bayiler', methods=['GET'])
def api_admin_get_bayiler():
    from flask import session as flask_session
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    try:
        ensure_db_schema()
        conn = get_sqlite_connection()
        c = conn.cursor()

        # Temsil edilen bayi artık veritabanında yoksa temsil modunu otomatik temizle
        imp_kodu = flask_session.get('active_bayi_kodu', '')
        if imp_kodu:
            c.execute("SELECT id FROM bayiler WHERE bayi_kodu = ?", (imp_kodu,))
            if not c.fetchone():
                flask_session.pop('impersonating_dealer', None)
                flask_session.pop('active_bayi_kodu', None)
                flask_session.pop('active_bayi_adi', None)
                flask_session.pop('dealer_logged_in', None)
                flask_session.pop('dealer_username', None)
                flask_session.pop('dealer_gln', None)

        # Headless test kalıntılarını temizle (aktif admin cihazlarını SİLME!)
        if not flask_session.get('impersonating_dealer'):
            try:
                c.execute("DELETE FROM aktif_cihazlar WHERE user_agent LIKE '%Headless%'")
                conn.commit()
            except Exception as e_adm_dev:
                logger.debug(f"Admin bayiler listesinde cihaz temizleme bildirimi: {e_adm_dev}")

        # Eski / mükerrer / yetkisiz cihaz oturumlarını temizle:
        try:
            c.execute("""
                DELETE FROM aktif_cihazlar 
                WHERE (cihaz_id IS NULL OR cihaz_id = '') 
                   OR bayi_kodu IS NULL OR bayi_kodu = '' OR bayi_kodu = 'bayi_1'
                   OR aktif_sayfa LIKE '%Giriş%'
                   OR user_agent LIKE '%python-requests%'
            """)
            conn.commit()
        except Exception as _e_clean:
            logger.debug(f"Aktif cihazlar temizleme hatası: {_e_clean}")
            c.execute("""
                DELETE FROM aktif_cihazlar 
                WHERE id NOT IN (
                    SELECT id FROM (
                        SELECT id, ROW_NUMBER() OVER (
                            PARTITION BY bayi_kodu, CASE WHEN cihaz_id LIKE 'mob_%' THEN cihaz_id ELSE COALESCE(NULLIF(ip_adresi, '127.0.0.1'), cihaz_id) END
                            ORDER BY son_gorulme DESC, id DESC
                        ) as rn
                        FROM aktif_cihazlar
                    ) WHERE rn = 1
                )
            """)
            conn.commit()
        except Exception:
            try:
                c.execute("""
                    DELETE FROM aktif_cihazlar 
                    WHERE id NOT IN (
                        SELECT MAX(id) FROM aktif_cihazlar 
                        GROUP BY bayi_kodu, CASE WHEN cihaz_id LIKE 'mob_%' THEN cihaz_id ELSE COALESCE(NULLIF(ip_adresi, '127.0.0.1'), cihaz_id) END
                    )
                """)
                conn.commit()
            except Exception as _ignored_err:
                logger.debug(f"Suppressed notice: {_ignored_err}")
        c.execute("""
            SELECT id, bayi_kodu, bayi_adi, il, ilce, gln_no, bkst_kullanici, bkst_sifre, durum, remote_url, son_senkronizasyon, eklenme_tarihi, notlar, COALESCE(test_modu, 0), COALESCE(test_hedef_bayi, ''), COALESCE(lisans_bitis_tarihi, ''), COALESCE(basvuru_firma_adi, '')
            FROM bayiler
            WHERE UPPER(COALESCE(durum, 'AKTIF')) NOT IN ('ONAY_BEKLIYOR', 'OFFLINE_GIRIS')
            ORDER BY id ASC
        """)
        dealer_rows = c.fetchall()
        dealer_name_map = {r[1]: clean_user_name(r[2]) for r in dealer_rows}

        today_str = datetime.now().strftime('%Y-%m-%d')
        now_dt = datetime.now()

        # [PERFORMANS - N+1 Optimizasyonu] Tüm bayilerin sayaçları tek seferde çekilir
        # 1. Bekleyen çıkış sayıları
        c.execute("""
            SELECT COALESCE(bayi_kodu, 'bayi_00000'), COUNT(*)
            FROM cikis_kayitlari
            WHERE COALESCE(admin_gizli, 0) = 0 AND COALESCE(silindi, 0) = 0
            GROUP BY COALESCE(bayi_kodu, 'bayi_00000')
        """)
        agg_pending = dict(c.fetchall())

        # 2. Bugünkü satış sayıları
        c.execute("""
            SELECT COALESCE(bayi_kodu, 'bayi_00000'), COUNT(*)
            FROM satis_arsivi
            WHERE tarih LIKE ?
            GROUP BY COALESCE(bayi_kodu, 'bayi_00000')
        """, (f"{today_str}%",))
        agg_sales = dict(c.fetchall())

        # 3. Son 24 saatteki gerçek kritik hata sayıları (Rutin bildirimler veya başarılı senkronlar sayılmaz)
        c.execute("""
            SELECT COALESCE(bayi_kodu, 'bayi_00000'), COUNT(*)
            FROM debug_loglari
            WHERE seviye IN ('ERROR', 'CRITICAL')
              AND kategori != 'APP_LOG'
              AND datetime(tarih) >= datetime('now', '-24 hours')
            GROUP BY COALESCE(bayi_kodu, 'bayi_00000')
        """)
        agg_errors = dict(c.fetchall())

        # 4. Depo stok sayıları
        c.execute("""
            SELECT kullanici_adi, COUNT(*)
            FROM bkst_depo_verileri
            GROUP BY kullanici_adi
        """)
        agg_stocks = dict(c.fetchall())

        # 5. Tüm aktif cihazlar
        c.execute("""
            SELECT id, cihaz_id, cihaz_adi, cihaz_turu, ip_adresi, user_agent, aktif_sayfa, son_gorulme, durum, bayi_kodu
            FROM aktif_cihazlar
            ORDER BY son_gorulme DESC
        """)
        agg_devices = {}
        for dev in c.fetchall():
            bk = dev[9]
            if bk not in agg_devices:
                agg_devices[bk] = []
            agg_devices[bk].append(dev[:9])

        dealers = []
        total_pending = 0
        total_sales = 0
        total_errors = 0
        total_online_devices = 0
        total_active_dealers = 0

        for r in dealer_rows:
            b_kodu = r[1]

            pending_count = agg_pending.get(b_kodu, 0)
            total_pending += pending_count

            today_sales = agg_sales.get(b_kodu, 0)
            total_sales += today_sales

            err_cnt = agg_errors.get(b_kodu, 0)
            total_errors += err_cnt

            dec_u_stock = (decrypt_credential(r[6]) or r[6] or "").strip()
            dealer_stock_count = agg_stocks.get(dec_u_stock) or agg_stocks.get(b_kodu) or 0

            dev_rows = agg_devices.get(b_kodu, [])

            devices = []
            dealer_online_count = 0
            for d in dev_rows:
                d_id, d_cid, d_name, d_type, d_ip, d_ua, d_page, d_seen, d_durum = d
                is_online = False
                status_text = "Çevrimdışı"
                time_ago_str = "Bilinmiyor"
                try:
                    dt_seen = datetime.strptime(d_seen, '%Y-%m-%d %H:%M:%S')
                    diff_sec = max(0, int((now_dt - dt_seen).total_seconds()))
                    # Uygulama açık olduğu sürece (her 10 sn'de sinyal gelir) Çevrimiçi kalır.
                    # Pencere kapatıldığında veya uygulama sonlandırıldığında anında Çevrimdışı olur.
                    if diff_sec <= 90 and str(d_durum).upper() != 'OFFLINE':
                        is_online = True
                        status_text = "Çevrimiçi"
                        dealer_online_count += 1
                        time_ago_str = f"{diff_sec} sn önce"
                    elif diff_sec < 3600:
                        is_online = False
                        status_text = "Çevrimdışı"
                        time_ago_str = f"{diff_sec // 60} dk önce"
                    elif diff_sec < 86400:
                        is_online = False
                        status_text = "Çevrimdışı"
                        time_ago_str = f"{diff_sec // 3600} saat önce"
                    else:
                        is_online = False
                        status_text = "Çevrimdışı"
                        time_ago_str = dt_seen.strftime('%d.%m %H:%M')
                except Exception:
                    time_ago_str = d_seen

                devices.append({
                    'id': d_id,
                    'cihaz_id': d_cid,
                    'cihaz_adi': d_name or 'Terminal',
                    'cihaz_turu': d_type or 'Masaüstü PC',
                    'ip_adresi': d_ip or '-',
                    'aktif_sayfa': d_page or 'Uygulama Açık',
                    'son_gorulme': d_seen,
                    'gecen_sure': time_ago_str,
                    'is_online': is_online,
                    'durum_metni': status_text
                })

            total_online_devices += dealer_online_count
            # Şu an açık olan en az 1 cihaz varsa bayi aktif sayılır
            is_active_now = (dealer_online_count > 0)
            if is_active_now:
                total_active_dealers += 1

            dealers.append({
                'id': r[0],
                'bayi_kodu': b_kodu,
                'bayi_adi': clean_user_name(r[2]),
                'il': r[3],
                'ilce': r[4],
                'gln_no': r[5],
                'bkst_kullanici': decrypt_credential(r[6]),
                'bkst_sifre': '••••••••' if r[7] else '',
                'test_modu': bool(r[13]) if len(r) > 13 else False,
                'test_hedef_bayi': str(r[14] or '') if len(r) > 14 else '',
                'test_hedef_adi': dealer_name_map.get(str(r[14] or ''), '') if len(r) > 14 else '',
                'lisans_bitis_tarihi': str(r[15] or '') if len(r) > 15 else '',
                'is_test_dealer': bool(r[13] if len(r) > 13 else 0) or (b_kodu == 'bayi_test' or 'Geliştirici' in (r[12] or '') or 'Test' in (r[2] or '')),
                'durum': r[8] or 'AKTIF',
                'remote_url': r[9] or '',
                'son_senkronizasyon': r[10] or 'Henüz yapılmadı',
                'eklenme_tarihi': r[11] or '',
                'notlar': r[12] or '',
                'pending_items_count': pending_count,
                'today_sales_count': today_sales,
                'stock_count': dealer_stock_count,
                'error_count': err_cnt,
                'online_device_count': dealer_online_count,
                'total_device_count': len(devices),
                'is_active_now': is_active_now,
                'basvuru_firma_adi': str(r[16] or '') if len(r) > 16 else '',
                'devices': devices
            })

        # Tüm sistem genelindeki kritik/hata kayıtları (Yetim veya sistem logları dahil)
        try:
            c.execute("SELECT COUNT(*) FROM debug_loglari WHERE seviye IN ('ERROR', 'CRITICAL')")
            row_err = c.fetchone()
            if row_err and row_err[0] is not None:
                total_errors = row_err[0]
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

        conn.close()

        local_ip = get_local_ip()

        return jsonify({
            'success': True,
            'bayiler': dealers,
            'stats': {
                'total_dealers': len(dealers),
                'total_active_dealers': total_active_dealers,
                'total_online_devices': total_online_devices,
                'total_pending_items': total_pending,
                'total_today_sales': total_sales,
                'total_errors': total_errors,
                'local_ip': local_ip,
                'local_port': 5000,
                'local_url': f"http://{local_ip}:5000",
                'public_url': get_current_tunnel_url() or ''
            },
            'is_impersonating': bool(flask_session.get('impersonating_dealer')),
            'impersonated_dealer_name': flask_session.get('active_bayi_adi', ''),
            'impersonated_dealer_kodu': flask_session.get('active_bayi_kodu', '')
        })
    except Exception as e:
        logger.error(f"api_admin_get_bayiler error: {e}")
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/cihaz/<int:cihaz_db_id>/sil', methods=['POST', 'DELETE'])
def api_admin_delete_device(cihaz_db_id):
    from flask import session as flask_session
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403
    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        row_d = c.execute("SELECT bayi_kodu, cihaz_id, cihaz_adi, cihaz_turu, aktif_sayfa FROM aktif_cihazlar WHERE id = ?", (cihaz_db_id,)).fetchone()
        c.execute("DELETE FROM aktif_cihazlar WHERE id = ?", (cihaz_db_id,))
        if row_d:
            d_cid = str(row_d[1] or '').strip()
            if d_cid:
                AuthService.get_instance().revoke_device_session(d_cid)
                if d_cid.startswith('dsk_'):
                    AuthService.get_instance().revoke_device_session('pc_' + d_cid[4:])
                elif d_cid.startswith('pc_'):
                    AuthService.get_instance().revoke_device_session('dsk_' + d_cid[3:])
            if d_cid.startswith('mob_'):
                clean_tok = d_cid[4:]
                c.execute("UPDATE mobile_quick_tokens SET is_active = 0 WHERE token = ? OR token LIKE ?", (clean_tok, f"%{clean_tok}%"))
        conn.commit()
        conn.close()
        with _settings_mem_lock:
            _settings_mem_cache.clear()
        return jsonify({'success': True, 'message': 'Cihaz oturumu sonlandırıldı.'})
    except Exception as e:
        logger.error("api_admin_cihaz_kapat_db error: %s", e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/cihaz/<int:cihaz_db_id>/ad_guncelle', methods=['POST'])
def api_admin_rename_device(cihaz_db_id):
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403
    data = request.json or {}
    yeni_ad = str(data.get('cihaz_adi', '')).strip()
    if not yeni_ad:
        return jsonify({'success': False, 'error': 'Cihaz adı boş olamaz.'})
    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        c.execute("UPDATE aktif_cihazlar SET cihaz_adi = ? WHERE id = ?", (yeni_ad, cihaz_db_id))
        conn.commit()
        conn.close()
        return jsonify({'success': True})
    except Exception as e:
        logger.error("api_admin_rename_device error: %s", e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/bayi/ekle', methods=['POST'])
def api_admin_save_bayi():
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    data = request.json or {}
    dealer_id = data.get('id') or data.get('dealer_id')
    bayi_kodu = str(data.get('bayi_kodu', '')).strip()
    bayi_adi = str(data.get('bayi_adi', '')).strip()
    il = str(data.get('il', '')).strip().upper()
    ilce = str(data.get('ilce', '')).strip().upper()
    gln_no = str(data.get('gln_no', '')).strip()
    bkst_kullanici = str(data.get('bkst_kullanici', '')).strip()
    bkst_sifre = str(data.get('bkst_sifre', '')).strip()
    remote_url = str(data.get('remote_url', '')).strip()
    notlar = str(data.get('notlar', '')).strip()
    test_modu = 1 if data.get('test_modu') in [True, 1, '1', 'true', 'on'] else 0
    test_hedef_bayi = str(data.get('test_hedef_bayi', '')).strip()
    lisans_bitis_tarihi = str(data.get('lisans_bitis_tarihi', '')).strip()

    if not bayi_adi:
        return jsonify({'success': False, 'error': 'Bayi adı boş olamaz.'})

    try:
        ensure_db_schema()
        conn = get_sqlite_connection()
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
        c = conn.cursor()
        now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        enc_user = encrypt_credential(bkst_kullanici) if bkst_kullanici else ''
        enc_pass = encrypt_credential(bkst_sifre) if bkst_sifre else ''

        if dealer_id:
            # Güncelle
            if not bayi_kodu:
                c.execute("SELECT bayi_kodu FROM bayiler WHERE id=?", (dealer_id,))
                r_bk = c.fetchone()
                if r_bk:
                    bayi_kodu = r_bk[0]
            if not bkst_kullanici:
                c.execute("SELECT bkst_kullanici FROM bayiler WHERE id=?", (dealer_id,))
                r_u = c.fetchone()
                if r_u and r_u[0]:
                    enc_user = r_u[0]
            if bkst_sifre and bkst_sifre != '***' and not bkst_sifre.startswith('••••'):
                c.execute("""
                    UPDATE bayiler SET bayi_adi=?, il=?, ilce=?, gln_no=?, bkst_kullanici=?, bkst_sifre=?, remote_url=?, notlar=?, test_modu=?, test_hedef_bayi=?, lisans_bitis_tarihi=?
                    WHERE id=?
                """, (bayi_adi, il, ilce, gln_no, enc_user, enc_pass, remote_url, notlar, test_modu, test_hedef_bayi, lisans_bitis_tarihi, dealer_id))
            else:
                c.execute("""
                    UPDATE bayiler SET bayi_adi=?, il=?, ilce=?, gln_no=?, bkst_kullanici=?, remote_url=?, notlar=?, test_modu=?, test_hedef_bayi=?, lisans_bitis_tarihi=?
                    WHERE id=?
                """, (bayi_adi, il, ilce, gln_no, enc_user, remote_url, notlar, test_modu, test_hedef_bayi, lisans_bitis_tarihi, dealer_id))
        else:
            # Yeni Ekle
            bayi_kodu = f"bayi_{int(time.time())}"
            c.execute("""
                INSERT INTO bayiler (bayi_kodu, bayi_adi, il, ilce, gln_no, bkst_kullanici, bkst_sifre, remote_url, notlar, durum, son_senkronizasyon, eklenme_tarihi, test_modu, test_hedef_bayi, lisans_bitis_tarihi)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'AKTIF', ?, ?, ?, ?, ?)
            """, (bayi_kodu, bayi_adi, il, ilce, gln_no, enc_user, enc_pass, remote_url, notlar, now_dt, now_dt, test_modu, test_hedef_bayi, lisans_bitis_tarihi))

        # Doğrudan mevcut bağlantı ile sistem ayarını kaydet (database is locked kilidini kesinlikle önler)
        c.execute("""
            INSERT INTO sistem_ayarlari (anahtar, deger, guncelleme_tarihi)
            VALUES (?, ?, ?)
            ON CONFLICT(anahtar) DO UPDATE SET
            deger = excluded.deger,
            guncelleme_tarihi = excluded.guncelleme_tarihi
        """, (f"exit_list_rev_{bayi_kodu}", f"init_{int(time.time())}", now_dt))

        # 🛡️ Bayi aktif olarak kaydedildiği/güncellendiği için silinen_bayiler tablosundan temizle
        c.execute("DELETE FROM silinen_bayiler WHERE bayi_kodu = ? OR tc_no = ?", (bayi_kodu, bkst_kullanici))
        if enc_user:
            c.execute("DELETE FROM silinen_bayiler WHERE tc_no = ?", (enc_user,))

        conn.commit()
        conn.close()

        with _revoked_dealers_lock:
            _revoked_dealers.discard(bayi_kodu)
            if bkst_kullanici:
                _revoked_dealers.discard(bkst_kullanici)

        action_title = "Bayi Kaydı Güncellendi" if dealer_id else "Yeni Bayi Eklendi"
        log_debug("ADMIN", f"{action_title}: {bayi_adi}", seviye="INFO", bayi_kodu=bayi_kodu)
        return jsonify({'success': True, 'message': 'Bayi başarıyla kaydedildi.', 'bayi_kodu': bayi_kodu})
    except Exception as e:
        logger.error(f"save_bayi error: {e}")
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/bayi/stok_klonla', methods=['POST'])
def api_admin_stok_klonla():
    """
    Süper Admin Paneli: Seçilen bir gerçek bayinin depo ve stok verilerini
    izole bir test bayisine kopyalar. Gerçek bayinin orijinal verileri ASLA etkilenmez!
    """
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Yönetici yetkisi gereklidir.', 'code': 403}), 403

    data = request.json or {}
    kaynak_bayi_kodu = str(data.get('kaynak_bayi_kodu', '')).strip()
    hedef_bayi_kodu = str(data.get('hedef_bayi_kodu', '')).strip()
    cikis_klonla = bool(data.get('cikis_kayitlarini_klonla', False))

    if not kaynak_bayi_kodu or not hedef_bayi_kodu:
        return jsonify({'success': False, 'error': 'Lütfen hem kaynak bayiyi hem de hedef test bayisini seçiniz.'}), 400

    if kaynak_bayi_kodu == hedef_bayi_kodu:
        return jsonify({'success': False, 'error': 'Kaynak bayi ile hedef test bayisi aynı olamaz.'}), 400

    try:
        conn = get_sqlite_connection()
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
        c = conn.cursor()

        # 1. Hedef bayiyi doğrula - Kesinlikle Test Modu aktif olmalıdır!
        c.execute("SELECT id, bayi_kodu, bayi_adi, bkst_kullanici, COALESCE(test_modu, 0) FROM bayiler WHERE bayi_kodu = ?", (hedef_bayi_kodu,))
        target_row = c.fetchone()
        if not target_row:
            conn.close()
            return jsonify({'success': False, 'error': 'Hedef test bayisi bulunamadı.'}), 404

        t_id, t_bkodu, t_adi, t_bkst_u_raw, t_test = target_row
        t_is_test = bool(t_test or t_bkodu == 'bayi_test' or 'Test' in (t_adi or '') or 'Geliştirici' in (t_adi or ''))
        if not t_is_test:
            conn.close()
            return jsonify({'success': False, 'error': '🛡️ Güvenlik Kilidi: Stok aktarımı yalnızca Test Modu açık olan bayilere yapılabilir! Gerçek bayilerin stokları üzerine yazılamaz.'}), 400

        t_dec_user = (decrypt_credential(t_bkst_u_raw) or t_bkst_u_raw or t_bkodu).strip()

        # 2. Kaynak bayiyi getir
        c.execute("SELECT id, bayi_kodu, bayi_adi, bkst_kullanici FROM bayiler WHERE bayi_kodu = ?", (kaynak_bayi_kodu,))
        src_row = c.fetchone()
        if not src_row:
            conn.close()
            return jsonify({'success': False, 'error': 'Kaynak bayi bulunamadı.'}), 404

        s_id, s_bkodu, s_adi, s_bkst_u_raw = src_row
        s_dec_user = (decrypt_credential(s_bkst_u_raw) or s_bkst_u_raw or s_bkodu).strip()

        # 3. Kaynak bayinin stok verilerini kontrol et
        c.execute("""
            SELECT COUNT(*) FROM bkst_depo_verileri 
            WHERE kullanici_adi = ? OR kullanici_adi = ?
        """, (s_dec_user, s_bkodu))
        src_stock_count = c.fetchone()[0] or 0

        if src_stock_count == 0:
            conn.close()
            return jsonify({'success': False, 'error': f"'{s_adi}' bayisine ait depoda kopyalanacak stok kaydı bulunamadı."}), 400

        # 4. Hedef test bayisinin önceki stoklarını temizle
        c.execute("DELETE FROM bkst_depo_verileri WHERE kullanici_adi = ? OR kullanici_adi = ?", (t_dec_user, t_bkodu))

        # 5. Kaynak bayinin tüm stoklarını hedef test bayisine kopyala
        now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        c.execute("""
            INSERT INTO bkst_depo_verileri (
                kullanici_adi, gtin, urun_adi, seri_no, parti_no, koli_no, palet_no,
                uretim_tarihi, skt, tam_karekod, gln, adres_id, guncelleme_tarihi
            )
            SELECT ?, gtin, urun_adi, seri_no, parti_no, koli_no, palet_no,
                   uretim_tarihi, skt, tam_karekod, gln, adres_id, ?
            FROM bkst_depo_verileri
            WHERE kullanici_adi = ? OR kullanici_adi = ?
        """, (t_dec_user, now_dt, s_dec_user, s_bkodu))
        copied_stock = c.rowcount

        # İsteğe bağlı çıkış kayıtları klonlama
        copied_exits = 0
        if cikis_klonla:
            c.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu = ?", (t_bkodu,))
            c.execute("""
                INSERT INTO cikis_kayitlari (
                    tarih, urun_adi, barkod, koli_no, seri_no, parti_no, palet_no,
                    uretim_tarihi, skt, ham_karekod, tekrar_uyari, kullanici_adi,
                    cihaz_adi, cihaz_id, sync_durum, bayi_kodu, silindi, silinme_tarihi
                )
                SELECT tarih, urun_adi, barkod, koli_no, seri_no, parti_no, palet_no,
                       uretim_tarihi, skt, ham_karekod, COALESCE(tekrar_uyari, 0), kullanici_adi,
                       cihaz_adi, cihaz_id, 'TEST_IZOLE', ?, silindi, silinme_tarihi
                FROM cikis_kayitlari
                WHERE bayi_kodu = ?
            """, (t_bkodu, s_bkodu))
            copied_exits = c.rowcount

        # Test bayisinin revizyon numarasını güncelle
        set_system_setting(f"exit_list_rev_{t_bkodu}", str(int(time.time() * 1000)), conn=conn)
        c.execute("UPDATE bayiler SET test_hedef_bayi = ? WHERE bayi_kodu = ?", (s_bkodu, t_bkodu))

        conn.commit()
        conn.close()

        # In-memory önbellekleri sıfırla
        with _state_lock:
            for k_cache in [t_dec_user, t_bkodu, 'test', 'bayi_test']:
                _user_cache_map.pop(k_cache, None)
                if k_cache in _cache_access_order:
                    _cache_access_order.remove(k_cache)

        log_debug("ADMIN_STOK_KLONLA", f"Stok Klonlandı: {s_adi} -> {t_adi}", detay=f"{copied_stock} stok, {copied_exits} çıkış aktarıldı", seviye="INFO", bayi_kodu=t_bkodu)

        return jsonify({
            'success': True,
            'kopyalanan_stok': copied_stock,
            'kopyalanan_cikis': copied_exits,
            'kaynak_adi': s_adi,
            'hedef_adi': t_adi,
            'message': f"✅ '{s_adi}' bayisine ait {copied_stock} kalem depo stoğu '{t_adi}' test bayisine başarıyla aktarıldı!"
        })
    except Exception as e:
        logger.error(f"stok_klonla error: {e}")
        return jsonify({'success': False, 'error': f'Stok aktarma hatası: {str(e)}'}), 500

@admin_bp.route('/api/admin/bayi/<bayi_kodu>/sil', methods=['DELETE', 'POST'])
def api_admin_delete_bayi(bayi_kodu):
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        c.execute("CREATE TABLE IF NOT EXISTS silinen_bayiler (id INTEGER PRIMARY KEY AUTOINCREMENT, bayi_kodu TEXT, tc_no TEXT, silinme_tarihi TEXT)")
        c.execute("SELECT id, bayi_adi, bkst_kullanici FROM bayiler WHERE bayi_kodu = ?", (bayi_kodu,))
        row = c.fetchone()
        if not row:
            conn.close()
            return jsonify({'success': False, 'error': 'Bayi bulunamadı.'})

        b_adi = row[1]
        raw_u = row[2] or ''
        dec_u = decrypt_credential(raw_u) or raw_u
        del_ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        if dec_u:
            c.execute("INSERT INTO silinen_bayiler (bayi_kodu, tc_no, silinme_tarihi) VALUES (?, ?, ?)", (bayi_kodu, dec_u, del_ts))
        c.execute("DELETE FROM bayiler WHERE bayi_kodu = ?", (bayi_kodu,))
        c.execute("DELETE FROM aktif_cihazlar WHERE bayi_kodu = ?", (bayi_kodu,))
        conn.commit()
        conn.close()

        with _revoked_dealers_lock:
            _revoked_dealers.add(bayi_kodu)
            if dec_u:
                _revoked_dealers.add(dec_u)

        # Güvenlik Denetim Günlüğü
        admin_uname = flask_session.get('admin_username', 'admin')
        ip_addr = request.headers.get('X-Forwarded-For', request.remote_addr or '127.0.0.1')
        log_debug(
            "GUVENLIK_DENETIM",
            f"🗑️ Yönetici '{admin_uname}', '{b_adi}' ({bayi_kodu}) bayisini ve tüm cihaz bağlantılarını sildi. İstemci IP: {ip_addr}",
            seviye="WARNING",
            bayi_kodu=bayi_kodu
        )
        return jsonify({'success': True, 'message': f"'{b_adi}' bayisi başarıyla silindi ve yetkisi kapatıldı."})
    except Exception as e:
        logger.error("api_admin_delete_bayi error for %s: %s", bayi_kodu, e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/bayi/<bayi_kodu>/durum', methods=['POST'])
def api_admin_update_bayi_durum(bayi_kodu):
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    data = request.json or {}
    yeni_durum = str(data.get('durum', '')).strip().upper()
    if yeni_durum not in ('AKTIF', 'PASIF', 'ASKIYA_ALINDI', 'ONAY_BEKLIYOR'):
        return jsonify({'success': False, 'error': 'Geçersiz bayi durumu.'})

    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        c.execute("SELECT id, bayi_adi, durum FROM bayiler WHERE bayi_kodu = ?", (bayi_kodu,))
        row = c.fetchone()
        if not row:
            conn.close()
            return jsonify({'success': False, 'error': 'Bayi bulunamadı.'})

        b_adi = row[1]
        c.execute("SELECT bkst_kullanici, gln_no FROM bayiler WHERE bayi_kodu = ?", (bayi_kodu,))
        r_extra = c.fetchone()
        b_u = r_extra[0] if r_extra else ''
        b_g = r_extra[1] if r_extra else ''

        # Tüm mükerrer ve ilişkili bayi kayıtlarının durumunu aynı anda güncelle
        c.execute("""
            UPDATE bayiler 
            SET durum = ? 
            WHERE bayi_kodu = ? 
               OR (bkst_kullanici IS NOT NULL AND bkst_kullanici != '' AND bkst_kullanici = ?)
               OR (gln_no IS NOT NULL AND gln_no != '' AND gln_no = ?)
        """, (yeni_durum, bayi_kodu, b_u, b_g))

        if yeni_durum == 'AKTIF':
            c.execute("DELETE FROM silinen_bayiler WHERE bayi_kodu = ? OR tc_no = ?", (bayi_kodu, b_u))
            try:
                dec_u_clean = decrypt_credential(b_u)
                if dec_u_clean:
                    c.execute("DELETE FROM silinen_bayiler WHERE tc_no = ?", (dec_u_clean,))
            except Exception as _e_db:
                logger.debug(f"Silinen bayiler record cleanup notice: {_e_db}")
        else:
            c.execute("DELETE FROM aktif_cihazlar WHERE bayi_kodu = ?", (bayi_kodu,))
        conn.commit()
        conn.close()

        # Bellek içi anlık engelleme/izin önbelleğini güncelle
        # NEDEN: DB'deki şifreli değer rastgele IV yüzünden eşleşmeyeceğinden b_u sete eklenmez; sadece plaintext dec_u eklenir.
        with _revoked_dealers_lock:
            if yeni_durum != 'AKTIF':
                _revoked_dealers.add(bayi_kodu)
                if b_u:
                    try:
                        dec_u = decrypt_credential(b_u)
                        if dec_u:
                            _revoked_dealers.add(dec_u)
                    except Exception as _ignored_err:
                        logger.debug(f"Suppressed notice: {_ignored_err}")
            else:
                _revoked_dealers.discard(bayi_kodu)
                if b_u:
                    try:
                        dec_u = decrypt_credential(b_u)
                        if dec_u:
                            _revoked_dealers.discard(dec_u)
                    except Exception as _ignored_err:
                        logger.debug(f"Suppressed notice: {_ignored_err}")
        # İstemcilerin revizyon farkından derhal haberdar olması için revizyonu yenile
        set_system_setting(f"exit_list_rev_{bayi_kodu}", f"rev_{yeni_durum}_{int(time.time())}")

        durum_etiket = "🟢 Yetkilendirildi & Aktif" if yeni_durum == 'AKTIF' else "⛔ Yetki Askıya Alındı / Sonlandırıldı"
        log_debug(
            "GUVENLIK_DENETIM",
            f"👑 Yönetici '{b_adi}' ({bayi_kodu}) bayisinin lisans yetkisini '{yeni_durum}' olarak güncelledi.",
            seviye="WARNING" if yeni_durum != 'AKTIF' else "INFO"
        )
        return jsonify({
            'success': True,
            'message': f"'{b_adi}' bayisi için lisans durumu güncellendi: {durum_etiket}",
            'durum': yeni_durum
        })
    except Exception as e:
        logger.error("api_admin_update_bayi_durum error for %s: %s", bayi_kodu, e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/change_credentials', methods=['POST'])
def api_admin_change_credentials():
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    data = request.json or {}
    current_pass = str(data.get('current_password', '')).strip()
    new_user = str(data.get('new_username', '')).strip()
    new_pass = str(data.get('new_password', '')).strip()
    confirm_pass = str(data.get('confirm_password', '')).strip()

    if not current_pass:
        return jsonify({'success': False, 'error': 'Mevcut admin parolanızı giriniz.'})
    if not new_user:
        return jsonify({'success': False, 'error': 'Yeni yönetici kullanıcı adı boş olamaz.'})
    if len(new_user) < 3:
        return jsonify({'success': False, 'error': 'Kullanıcı adı en az 3 karakter olmalıdır.'})
    if not new_pass:
        return jsonify({'success': False, 'error': 'Yeni parola belirleyiniz.'})
    if len(new_pass) < 6:
        return jsonify({'success': False, 'error': 'Yeni parola güvenliğiniz için en az 6 karakter olmalıdır.'})
    if new_pass != confirm_pass:
        return jsonify({'success': False, 'error': 'Yeni parolalar birbiriyle uyuşmuyor.'})

    # Mevcut şifreyi doğrula
    stored_hash = get_system_setting("admin_sifre_hash", "")
    if not stored_hash:
        stored_hash = get_system_setting("admin_sifre", "")

    if not verify_admin_password(current_pass, stored_hash):
        return jsonify({'success': False, 'error': 'Mevcut admin parolanız hatalı!'})

    try:
        # Yeni şifreyi PBKDF2 ile güvenli hashle
        new_hash = hash_admin_password(new_pass)
        set_system_setting("admin_kullanici_adi", new_user)
        set_system_setting("admin_sifre_hash", new_hash)
        conn_del = get_sqlite_connection()
        conn_del.execute("DELETE FROM sistem_ayarlari WHERE anahtar = 'admin_sifre'")
        conn_del.commit()
        conn_del.close()

        flask_session['admin_user'] = new_user
        log_debug("GUVENLIK_DENETIM", f"👑 Yönetici kimlik bilgileri başarıyla güncellendi (Kullanıcı: {new_user})", seviye="INFO")
        return jsonify({
            'success': True,
            'message': 'Admin kullanıcı adı ve parolası başarıyla güncellendi. Güvenliğiniz için yeni bilgiler kaydedildi.'
        })
    except Exception as e:
        logger.error("api_admin_change_credentials error: %s", e, exc_info=True)
        return jsonify({'success': False, 'error': f'Güncelleme hatası: {str(e)}'})

# ══════════════════════════════════════════════════════════════════════════════
# 🛡️ 2FA (GOOGLE / MICROSOFT AUTHENTICATOR) & SENKRONİZASYON PANELI API'LERİ
# ══════════════════════════════════════════════════════════════════════════════

@admin_bp.route('/api/admin/2fa/status', methods=['GET'])
def api_admin_2fa_status():
    """Admin 2FA durumunu ve ayarlarını döner."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.', 'code': 401}), 401
    from services.two_factor_service import TwoFactorAuthService
    tfa = TwoFactorAuthService()
    is_act = tfa.is_2fa_enabled()
    return jsonify({
        'success': True,
        'enabled': is_act,
        'is_enabled': is_act
    })

@admin_bp.route('/api/admin/2fa/setup', methods=['POST'])
def api_admin_2fa_setup():
    """Yeni 2FA kurulumu başlatır; QR kod ve Secret anahtarı döner."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.', 'code': 401}), 401
    try:
        from services.two_factor_service import TwoFactorAuthService
        from flask import session as flask_session
        admin_u = flask_session.get('admin_user') or 'admin'
        tfa = TwoFactorAuthService()
        setup_data = tfa.generate_new_setup(admin_username=admin_u)
        return jsonify({
            'success': True,
            'secret': setup_data['secret'],
            'qr_code': setup_data['qr_code_base64'],
            'totp_uri': setup_data['totp_uri']
        })
    except Exception as e:
        logger.error(f"2FA setup error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f"2FA kurulum hatası: {str(e)}"}), 500

@admin_bp.route('/api/admin/2fa/enable', methods=['POST'])
def api_admin_2fa_enable():
    """Telefon ile eşleşen 6 haneli kodu test ederek 2FA'yı aktif kılar."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.', 'code': 401}), 401
    from services.two_factor_service import TwoFactorAuthService
    data = request.get_json(silent=True) or {}
    secret = str(data.get('secret') or '').strip()
    code = str(data.get('code') or '').strip()
    if not secret or not code:
        return jsonify({'success': False, 'error': 'Secret anahtarı ve 6 haneli doğrulama kodu zorunludur.'}), 400
    
    tfa = TwoFactorAuthService()
    ok, msg = tfa.enable_2fa(secret, code)
    if ok:
        log_debug("GUVENLIK_DENETIM", "🛡️ Admin 2FA İki Adımlı Doğrulama Başarıyla Etkinleştirildi", seviye="INFO")
        return jsonify({'success': True, 'message': msg})
    return jsonify({'success': False, 'error': msg}), 400

@admin_bp.route('/api/admin/2fa/disable', methods=['POST'])
def api_admin_2fa_disable():
    """Mevcut 2FA'yı geçerli bir onay kodu ile sonlandırır."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.', 'code': 401}), 401
    from services.two_factor_service import TwoFactorAuthService
    data = request.get_json(silent=True) or {}
    code = str(data.get('code') or '').strip()
    if not code:
        return jsonify({'success': False, 'error': '2FA kapatmak için geçerli 6 haneli kod gereklidir.'}), 400
    
    tfa = TwoFactorAuthService()
    ok, msg = tfa.disable_2fa(code)
    if ok:
        log_debug("GUVENLIK_DENETIM", "⚠️ Admin 2FA İki Adımlı Doğrulama Kapatıldı", seviye="WARNING")
        return jsonify({'success': True, 'message': msg})
    return jsonify({'success': False, 'error': msg}), 400

@admin_bp.route('/api/admin/sync/panel_stats', methods=['GET'])
def api_admin_sync_panel_stats():
    """
    Senkronizasyon Durum Paneli & DLQ Verileri:
    Bekleyen kayıt, son başarı, hata sayısı, gecikme (ms) ve Dead-Letter Queue dökümü.
    """
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.', 'code': 401}), 401
    from repositories.sync_repository import SyncRepository
    repo = SyncRepository()
    stats = repo.get_all_bayi_sync_stats()
    dlq = repo.get_dlq_items(limit=30)
    return jsonify({
        'success': True,
        'bayi_stats': stats,
        'dlq_items': dlq
    })

@admin_bp.route('/api/admin/bayi/<bayi_kodu>/switch', methods=['POST'])
def api_admin_switch_bayi(bayi_kodu):
    """
    Yöneticinin seçilen bayinin yetkisi ve veritabanı bağlamıyla işlem yapmasını sağlar.
    Güvenlik: Yalnızca doğrulanmış 'is_admin' oturumları bu geçişi yapabilir.
    Tüm işlem güvenlik denetim günlüğüne (audit log) IP ve zaman damgasıyla kaydedilir.
    """
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        c.execute("SELECT id, bayi_adi, bkst_kullanici, gln_no, bkst_sifre FROM bayiler WHERE bayi_kodu = ?", (bayi_kodu,))
        row = c.fetchone()
        conn.close()

        if not row:
            return jsonify({'success': False, 'error': 'Bayi bulunamadı.'})

        dealer_id, bayi_adi, bk_user, gln_no, bk_sifre = row

        plain_user = decrypt_credential(bk_user)
        plain_pass = decrypt_credential(bk_sifre)

        # Güvenli Temsil Modu (Impersonation Session)
        flask_session['impersonating_dealer'] = True
        flask_session['active_bayi_kodu'] = bayi_kodu
        flask_session['active_bayi_adi'] = bayi_adi
        flask_session['dealer_logged_in'] = True
        flask_session['dealer_username'] = plain_user or ''
        flask_session['dealer_gln'] = gln_no or ''
        flask_session['is_admin'] = True  # Admin yetkisi korunur, tek tıkla geri dönebilir

        with _bkst_session_lock:
            _bkst_session_cache.update({"session": None, "gln": None, "token2": None, "ts": 0, "user": None})
        if not plain_pass:
            return jsonify({'success': False, 'error': 'Bu bayinin Bakanlık şifresi sunucuda kayıtlı değil. Bayi bilgisayarında bir kez Bakanlık girişi yapın.'})
        # Bayi adına Bakanlık bağlantı kimliklerini çalışma ortamına yükle
        if plain_user and plain_pass:
            try:
                save_bkst_credentials(plain_user, plain_pass, gln_no or '', bayi_adi or '')
            except Exception as e_c:
                logger.warning(f"save_bkst_credentials error during switch: {e_c}")

        # Bakanlık bağlantısını hemen sına; başarısızsa nedenini kullanıcıya bildir
        bkst_warning = ''
        try:
            _s, _g, _t, _err = get_bkst_authenticated_session()
            if _err:
                bkst_warning = _err
        except Exception as e_bk:
            bkst_warning = f"Bakanlık sunucusuna bağlanılamadı ({type(e_bk).__name__}). Sunucu bilgisayarının internet bağlantısını kontrol edin."

        # Güvenlik Denetim Günlüğü
        admin_uname = flask_session.get('admin_username', 'admin')
        ip_addr = request.headers.get('X-Forwarded-For', request.remote_addr or '127.0.0.1')
        log_debug(
            "GUVENLIK_DENETIM",
            f"👑 Yönetici '{admin_uname}', '{bayi_adi}' ({bayi_kodu} - GLN: {gln_no or '-'}) bayisi adına işlem moduna geçti. İstemci IP: {ip_addr}",
            seviye="WARNING",
            bayi_kodu=bayi_kodu
        )

        return jsonify({
            'success': True,
            'active_bayi_kodu': bayi_kodu,
            'bayi_adi': bayi_adi,
            'gln_no': gln_no or '',
            'bkst_kullanici': plain_user or '',
            'bkst_warning': bkst_warning,
            'redirect': '/cikis',
            'message': f"'{bayi_adi}' yetkisine başarıyla geçildi."
        })
    except Exception as e:
        logger.error("api_admin_switch_to_dealer error for %s: %s", bayi_kodu, e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})


# ==============================================================================
# 🧪 GELİŞTİRİCİ MODU API (yalnızca Süper Admin, yalnızca sunucuda)
# ==============================================================================
def _dev_is_client_machine():
    """Geliştirici modu ana sunucuda ve admin panelinde her zaman serbestçe açılabilir."""
    return False

def _dev_reset_caches():
    with _bkst_session_lock:
        _bkst_session_cache.update({"session": None, "gln": None, "token2": None, "ts": 0, "user": None})
    with _template_vars_lock:
        _template_vars_cache['expires_at'] = 0
    with _local_count_lock:
        _local_count_cache_by_user.clear()


@admin_bp.route('/api/admin/bayi/exit_switch', methods=['POST', 'GET'])
def api_admin_exit_switch():
    """
    Bayi adına işlem modundan çıkıp tekrar Yönetim Paneline döner.
    """
    from flask import session as flask_session
    b_adi = flask_session.get('active_bayi_adi', 'Bayi')
    flask_session.pop('impersonating_dealer', None)
    flask_session.pop('active_bayi_kodu', None)
    flask_session.pop('active_bayi_adi', None)
    flask_session.pop('dealer_logged_in', None)
    flask_session.pop('dealer_username', None)
    flask_session.pop('dealer_gln', None)
    flask_session['is_admin'] = True

    _adm_cid = str(request.cookies.get('bkst_device_id') or '').strip()
    if _adm_cid:
        try:
            with get_sqlite_connection() as _conn_ex:
                _conn_ex.execute("UPDATE aktif_cihazlar SET durum = 'OFFLINE', son_gorulme = '2000-01-01 00:00:00' WHERE cihaz_id = ?", (_adm_cid,))
                _conn_ex.commit()
        except Exception as e_ex_dev:
            logger.debug(f"Temsil modundan çıkışta cihaz offline güncelleme bildirimi: {e_ex_dev}")

    admin_uname = flask_session.get('admin_username', 'admin')
    log_debug("GUVENLIK_DENETIM", f"👑 Yönetici '{admin_uname}', '{b_adi}' temsil modundan çıkıp Yönetim Paneline döndü.", seviye="INFO")
    return jsonify({'success': True, 'redirect': '/admin'})

@admin_bp.route('/api/admin/bayi/<bayi_kodu>/cikis_listesi', methods=['GET'])
def api_admin_get_exit_list(bayi_kodu):
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Yönetici yetkisi gereklidir.', 'code': 403}), 403

    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        c.execute("""
            SELECT id, tarih, urun_adi, barkod, koli_no, seri_no, parti_no, uretim_tarihi, skt, ham_karekod,
                   COALESCE(cihaz_adi, '') as cihaz_adi, COALESCE(cihaz_id, '') as cihaz_id,
                   CASE WHEN COALESCE(admin_gizli, 0) = 1 OR COALESCE(silindi, 0) = 1 THEN 1 ELSE 0 END as gz
            FROM cikis_kayitlari
            WHERE (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))
            ORDER BY id DESC
        """, (bayi_kodu, bayi_kodu))
        rows = c.fetchall()
        conn.close()

        items = []
        deleted_items = []
        for r in rows:
            (deleted_items if r[12] else items).append({
                'id': r[0],
                'tarih': r[1],
                'urun_adi': r[2],
                'barkod': r[3],
                'koli_no': r[4],
                'seri_no': r[5],
                'parti_no': r[6],
                'uretim_tarihi': r[7],
                'skt': r[8],
                'ham_karekod': r[9],
                'cihaz_adi': r[10] or 'Masaüstü PC',
                'cihaz_id': r[11] or ''
            })

        return jsonify({'success': True, 'items': items, 'deleted_items': deleted_items, 'pending_changes': len(deleted_items)})
    except Exception as e:
        logger.error("api_admin_bayi_cikis_listesi error for %s: %s", bayi_kodu, e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/bayi/<bayi_kodu>/cikis_listesi/toplu', methods=['POST'])
def api_admin_bulk_exit_items(bayi_kodu):
    """Toplu sil / geri al. Silme yalnızca işaretler; bayiye 'Değişiklikleri Bayiye Gönder' ile iletilir."""
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    data = request.json or {}
    action = str(data.get('action') or '')
    ids = [int(i) for i in (data.get('ids') or []) if str(i).lstrip('-').isdigit()]
    if action not in ('sil', 'geri_al') or not ids:
        return jsonify({'success': False, 'error': 'Geçersiz işlem veya seçim boş.'})

    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        changed = 0
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            ph = ','.join('?' * len(chunk))
            if action == 'sil':
                c.execute(
                    f"UPDATE cikis_kayitlari SET admin_gizli = 1, silindi = 1, silinme_tarihi = ?, sync_durum = 'ESITLENDI' "
                    f"WHERE id IN ({ph}) AND (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))",
                    [now_dt] + chunk + [bayi_kodu, bayi_kodu])
            else:
                c.execute(
                    f"UPDATE cikis_kayitlari SET admin_gizli = 0, silindi = 0, silinme_tarihi = NULL, sync_durum = 'ESITLENDI' "
                    f"WHERE id IN ({ph}) AND (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))",
                    chunk + [bayi_kodu, bayi_kodu])
            changed += c.rowcount
        c.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1')) AND COALESCE(admin_gizli, 0) = 1 AND COALESCE(silindi, 0) = 0", (bayi_kodu, bayi_kodu))
        pending_changes = c.fetchone()[0]
        c.execute("UPDATE bayiler SET son_senkronizasyon = ? WHERE bayi_kodu = ?", (now_dt, bayi_kodu))
        conn.commit()
        conn.close()

        rev_id = str(int(time.time() * 1000))
        set_system_setting(f"exit_list_rev_{bayi_kodu}", rev_id)

        log_debug("ADMIN", f"Toplu işlem: {action} ({changed} kutu, Bayi: {bayi_kodu}, Rev: {rev_id})", seviye="INFO", bayi_kodu=bayi_kodu)
        verb = 'kaldırıldı ve silindi' if action == 'sil' else 'geri alındı'
        return jsonify({'success': True, 'changed': changed, 'pending_changes': pending_changes,
                        'message': f'{changed} kutu {verb}.'})
    except Exception as e:
        logger.error("api_admin_bulk_exit_items error for %s: %s", bayi_kodu, e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/bayi/<bayi_kodu>/cikis_listesi/sil', methods=['POST'])
def api_admin_delete_exit_item(bayi_kodu):
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    data = request.json or {}
    item_id = data.get('item_id')
    if not item_id:
        return jsonify({'success': False, 'error': 'Kayıt ID gerekli.'})

    try:
        now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        conn = get_sqlite_connection()
        c = conn.cursor()
        c.execute("UPDATE cikis_kayitlari SET admin_gizli = 1, silindi = 1, silinme_tarihi = ?, sync_durum = 'ESITLENDI' WHERE id = ? AND (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))", (now_dt, item_id, bayi_kodu, bayi_kodu))
        c.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1')) AND COALESCE(admin_gizli, 0) = 1 AND COALESCE(silindi, 0) = 0", (bayi_kodu, bayi_kodu))
        pending_changes = c.fetchone()[0]
        c.execute("UPDATE bayiler SET son_senkronizasyon = ? WHERE bayi_kodu = ?", (now_dt, bayi_kodu))
        conn.commit()
        conn.close()

        rev_id = str(int(time.time() * 1000))
        set_system_setting(f"exit_list_rev_{bayi_kodu}", rev_id)

        log_debug("ADMIN", f"Admin kutuyu sildi (ID: {item_id}, Bayi: {bayi_kodu}, Rev: {rev_id})", seviye="INFO", bayi_kodu=bayi_kodu)
        return jsonify({'success': True, 'pending_changes': pending_changes, 'message': 'Kutu listeden kaldırıldı ve silindi.'})
    except Exception as e:
        logger.error("api_admin_delete_exit_item error for %s: %s", bayi_kodu, e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/bayi/<bayi_kodu>/cikis_listesi/guncelle', methods=['POST'])
def api_admin_push_exit_list(bayi_kodu):
    """
    Admin tarafından yapılan değişiklikleri işaretler ve son senkronizasyon saatini günceller.
    """
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    try:
        now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        conn = get_sqlite_connection()
        c = conn.cursor()
        # Bekleyen admin silmelerini Soft Delete olarak işaretle
        now_push_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        c.execute("UPDATE cikis_kayitlari SET silindi = 1, silinme_tarihi = ?, sync_durum = 'BEKLIYOR', admin_gizli = 0 WHERE COALESCE(admin_gizli, 0) = 1 AND (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))", (now_push_str, bayi_kodu, bayi_kodu))
        c.execute("UPDATE bayiler SET son_senkronizasyon = ? WHERE bayi_kodu = ?", (now_dt, bayi_kodu))
        conn.commit()
        conn.close()
        # Revizyon, açık yazma işlemi KAPANDIKTAN sonra yazılmalı (aksi halde veritabanı kilitli kalır)
        rev_id = str(int(time.time() * 1000))
        set_system_setting(f"exit_list_rev_{bayi_kodu}", rev_id)
        log_debug("SENKRON", f"📤 Admin Çıkış Listesi Değişiklikleri Bayiye İletildi ({bayi_kodu}, Rev: {rev_id})", seviye="INFO", bayi_kodu=bayi_kodu)
        return jsonify({'success': True, 'revision': rev_id, 'message': 'Değişiklikler bayiye başarıyla iletildi.'})
    except Exception as e:
        logger.error("api_admin_push_exit_list error for %s: %s", bayi_kodu, e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/bayi/<bayi_kodu>/push', methods=['POST'])
def api_admin_push_dealer(bayi_kodu):
    """Sunucudaki güncel değişiklikleri bayiye / istemciye iletir."""
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    try:
        now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        rev_id = f"push_{int(time.time())}"
        set_system_setting(f"exit_list_rev_{bayi_kodu}", rev_id)

        conn = get_sqlite_connection()
        c = conn.cursor()
        c.execute("UPDATE bayiler SET son_senkronizasyon = ? WHERE bayi_kodu = ?", (now_dt, bayi_kodu))
        b_adi = c.execute("SELECT bayi_adi, remote_url FROM bayiler WHERE bayi_kodu = ?", (bayi_kodu,)).fetchone()
        conn.commit()
        conn.close()

        bayi_adi = b_adi[0] if b_adi else bayi_kodu
        log_debug("SENKRON", f"📤 Güncel Veriler Bayiye İletildi ({bayi_adi}, Rev: {rev_id})", seviye="INFO", bayi_kodu=bayi_kodu)
        return jsonify({
            'success': True,
            'revision': rev_id,
            'message': f"'{bayi_adi}' için güncelleme sinyali oluşturuldu (Rev: {rev_id}). İstemci ilk bağlantıda güncellemeyi alacaktır."
        })
    except Exception as e:
        logger.error("api_admin_push_dealer error for %s: %s", bayi_kodu, e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/bayi/<bayi_kodu>/pull', methods=['POST'])
def api_admin_pull_dealer(bayi_kodu):
    """Bayideki güncel verileri manuel olarak sunucuya çekmeye çalışır."""
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    conn = None
    try:
        now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        conn = get_sqlite_connection()
        c = conn.cursor()
        row = c.execute("SELECT bayi_adi, remote_url FROM bayiler WHERE bayi_kodu = ?", (bayi_kodu,)).fetchone()
        bayi_adi = row[0] if row else bayi_kodu
        remote_url = row[1] if row else ""

        c_ip = c.execute("SELECT ip_adresi FROM aktif_cihazlar WHERE bayi_kodu = ? ORDER BY son_gorulme DESC LIMIT 1", (bayi_kodu,)).fetchone()
        target_ip = c_ip[0] if c_ip else ""

        target_url = remote_url or (f"http://{target_ip}:5000" if target_ip and target_ip != '127.0.0.1' else "")
        if not target_url:
            conn.close()
            return jsonify({'success': False, 'error': f"Bayiye ulaşılamadı: '{bayi_adi}' için geçerli bir uzak adres veya aktif cihaz bulunamadı."})

        pulled_count = 0
        try:
            import requests
            r_pull = requests.get(f"{target_url.rstrip('/')}/api/sync/pull_dealer_records", timeout=3.5)
            if r_pull.status_code != 200:
                conn.close()
                return jsonify({'success': False, 'error': f"Bayiye ulaşılamadı: Bayi sunucusu HTTP {r_pull.status_code} hatası verdi."})
            js = r_pull.json() or {}
            cikis_list = js.get('cikis_kayitlari', [])
            pulled_count = len(cikis_list)
            for itm in cikis_list:
                hk = itm.get('ham_karekod') or ''
                if hk:
                    c.execute("SELECT id FROM cikis_kayitlari WHERE ham_karekod = ? AND (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))", (hk, bayi_kodu, bayi_kodu))
                    ex_row = c.fetchone()
                    if ex_row:
                        c.execute("""
                            UPDATE cikis_kayitlari SET 
                                tarih = ?, urun_adi = ?, barkod = ?, koli_no = ?, seri_no = ?, parti_no = ?, 
                                uretim_tarihi = ?, skt = ?, sync_durum = 'ESITLENDI', silindi = ?, silinme_tarihi = ?
                            WHERE id = ?
                        """, (itm.get('tarih') or now_dt, itm.get('urun_adi'), itm.get('barkod'), itm.get('koli_no'),
                              itm.get('seri_no'), itm.get('parti_no'), itm.get('uretim_tarihi'), itm.get('skt'),
                              itm.get('silindi', 0), itm.get('silinme_tarihi', ''), ex_row[0]))
                    else:
                        c.execute("""
                            INSERT INTO cikis_kayitlari (
                                tarih, urun_adi, barkod, koli_no, seri_no, parti_no, uretim_tarihi, skt, ham_karekod, 
                                bayi_kodu, sync_durum, cihaz_adi, cihaz_id, silindi, silinme_tarihi
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ESITLENDI', ?, ?, ?, ?)
                        """, (itm.get('tarih') or now_dt, itm.get('urun_adi'), itm.get('barkod'), itm.get('koli_no'),
                              itm.get('seri_no'), itm.get('parti_no'), itm.get('uretim_tarihi'), itm.get('skt'),
                              hk, bayi_kodu, itm.get('cihaz_adi') or '', itm.get('cihaz_id') or '',
                              itm.get('silindi', 0), itm.get('silinme_tarihi', '')))
        except Exception as e_req:
            conn.close()
            logger.warning("Bayi %s (%s) veri çekme isteği başarısız: %s", bayi_kodu, target_url, e_req)
            return jsonify({'success': False, 'error': f'Bayiye ulaşılamadı: {e_req}'})

        c.execute("UPDATE bayiler SET son_senkronizasyon = ? WHERE bayi_kodu = ?", (now_dt, bayi_kodu))
        conn.commit()
        conn.close()

        log_debug("SENKRON", f"📥 Bayiden Güncel Veriler Çekildi ({bayi_adi})", seviye="INFO", bayi_kodu=bayi_kodu)
        return jsonify({
            'success': True,
            'pulled_count': pulled_count,
            'message': f"'{bayi_adi}' bayisindeki güncel veriler kontrol edildi ve senkronize edildi."
        })
    except Exception as e:
        if conn:
            try:
                conn.close()
            except Exception as _e_close:
                logger.debug("Failed closing DB connection in pull_dealer: %s", _e_close)
        logger.error("api_admin_pull_dealer error for %s: %s", bayi_kodu, e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/bayi/<bayi_kodu>/sync', methods=['POST'])
def api_admin_sync_dealer(bayi_kodu):
    return api_admin_push_dealer(bayi_kodu)

@admin_bp.route('/api/admin/bildirimler', methods=['GET'])
def api_admin_bildirimler():
    from flask import session as flask_session
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        c.execute("""
            SELECT id, tarih, baslik, mesaj, tur, bayi_kodu, tc_no, sirket_adi, gln, okundu
            FROM sistem_bildirimleri
            ORDER BY id DESC LIMIT 50
        """)
        rows = c.fetchall()
        unread_count = c.execute("SELECT COUNT(*) FROM sistem_bildirimleri WHERE okundu = 0").fetchone()[0]
        conn.close()

        notifs = []
        for r in rows:
            notifs.append({
                'id': r[0],
                'tarih': r[1],
                'baslik': r[2],
                'mesaj': r[3],
                'tur': r[4],
                'bayi_kodu': r[5],
                'tc_no': r[6],
                'sirket_adi': r[7],
                'gln': r[8],
                'okundu': bool(r[9])
            })
        return jsonify({'success': True, 'bildirimler': notifs, 'unread_count': unread_count})
    except Exception as e:
        logger.error("api_admin_get_notifications error: %s", e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/bildirim/<int:nid>/okundu', methods=['POST'])
def api_admin_bildirim_okundu(nid):
    from flask import session as flask_session
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403
    try:
        conn = get_sqlite_connection()
        conn.execute("UPDATE sistem_bildirimleri SET okundu = 1 WHERE id = ?", (nid,))
        conn.commit()
        conn.close()
        return jsonify({'success': True})
    except Exception as e:
        logger.error("api_admin_bildirim_okundu error for %s: %s", nid, e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/bildirim/<int:nid>/onayla', methods=['POST'])
def api_admin_bildirim_onayla(nid):
    from flask import session as flask_session
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403
    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        data_req = request.get_json(silent=True) or {}
        lisans_bitis_tarihi = str(data_req.get('lisans_bitis_tarihi', '')).strip()

        c.execute("SELECT bayi_kodu, tc_no, sirket_adi, gln FROM sistem_bildirimleri WHERE id = ?", (nid,))
        row = c.fetchone()
        if row and (row[0] or row[1]):
            b_kodu = row[0] or f"bayi_{int(time.time())}"
            tc_val = str(row[1] or '').strip()
            sirket_val = clean_user_name(row[2] or tc_val or b_kodu)
            gln_val = str(row[3] or '').strip()
            enc_tc = encrypt_credential(tc_val) if tc_val else ''
            now_app = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

            c.execute("SELECT id FROM bayiler WHERE bayi_kodu = ? OR (bkst_kullanici != '' AND (bkst_kullanici = ? OR bkst_kullanici = ?))", (b_kodu, enc_tc, tc_val))
            ex_b = c.fetchone()
            if ex_b:
                c.execute("UPDATE bayiler SET durum = 'AKTIF', lisans_bitis_tarihi = ? WHERE id = ? OR bayi_kodu = ?", (lisans_bitis_tarihi, ex_b[0], b_kodu))
            else:
                c.execute("""
                    INSERT INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum, son_senkronizasyon, eklenme_tarihi, notlar, lisans_bitis_tarihi)
                    VALUES (?, ?, ?, '', ?, 'AKTIF', ?, ?, 'Bildirim panelinden yönetici tarafından onaylandı', ?)
                """, (b_kodu, sirket_val, enc_tc, gln_val, now_app, now_app, lisans_bitis_tarihi))

            # 🛡️ Onaylanan bayiyi silinen_bayiler tablosundan temizle
            c.execute("DELETE FROM silinen_bayiler WHERE bayi_kodu = ? OR tc_no = ?", (b_kodu, tc_val))
            if enc_tc:
                c.execute("DELETE FROM silinen_bayiler WHERE tc_no = ?", (enc_tc,))

            with _revoked_dealers_lock:
                _revoked_dealers.discard(b_kodu)
                if tc_val:
                    _revoked_dealers.discard(tc_val)
        c.execute("UPDATE sistem_bildirimleri SET okundu = 1 WHERE id = ?", (nid,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Bayi başarıyla onaylandı ve yetkilendirildi.'})
    except Exception as e:
        logger.error("api_admin_bildirim_onayla error for %s: %s", nid, e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/bildirim/<int:nid>/reddet', methods=['POST'])
def api_admin_bildirim_reddet(nid):
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403
    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        c.execute("SELECT bayi_kodu, tc_no FROM sistem_bildirimleri WHERE id = ?", (nid,))
        row = c.fetchone()
        if row and (row[0] or row[1]):
            b_kodu = str(row[0] or '').strip()
            tc_val = str(row[1] or '').strip()
            enc_tc = encrypt_credential(tc_val) if tc_val else ''
            c.execute("""
                UPDATE bayiler SET durum = 'REDDEDILDI'
                WHERE (bayi_kodu = ? AND bayi_kodu != '') OR (bkst_kullanici != '' AND (bkst_kullanici = ? OR bkst_kullanici = ?))
            """, (b_kodu, enc_tc, tc_val))
        c.execute("UPDATE sistem_bildirimleri SET okundu = 1 WHERE id = ?", (nid,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Başvuru reddedildi.'})
    except Exception as e:
        logger.error("api_admin_bildirim_reddet error for %s: %s", nid, e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/api/admin/sync_all', methods=['POST'])
def api_admin_sync_all():
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    conn = None
    try:
        now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        conn = get_sqlite_connection()
        c = conn.cursor()

        dealers = c.execute("SELECT bayi_kodu, bayi_adi, remote_url FROM bayiler").fetchall()
        if not dealers:
            conn.close()
            return jsonify({'success': True, 'synced_count': 0, 'failed_count': 0, 'total': 0, 'message': 'Kayıtlı bayi bulunamadı.'})

        synced_dealers = []
        failed_dealers = []
        import requests

        for row in dealers:
            b_kodu, remote_url = row[0], row[2]
            c_ip = c.execute("SELECT ip_adresi FROM aktif_cihazlar WHERE bayi_kodu = ? ORDER BY son_gorulme DESC LIMIT 1", (b_kodu,)).fetchone()
            target_ip = c_ip[0] if c_ip else ""
            target_url = remote_url or (f"http://{target_ip}:5000" if target_ip and target_ip != '127.0.0.1' else "")

            # İstemciler için revizyon sinyali oluştur
            rev_id = f"push_{int(time.time())}_{b_kodu}"
            set_system_setting(f"exit_list_rev_{b_kodu}", rev_id)

            if target_url:
                try:
                    r_ping = requests.get(f"{target_url.rstrip('/')}/api/system/version", timeout=2.0)
                    if r_ping.status_code in (200, 302, 401, 403):
                        synced_dealers.append(b_kodu)
                        c.execute("UPDATE bayiler SET son_senkronizasyon = ? WHERE bayi_kodu = ?", (now_dt, b_kodu))
                    else:
                        failed_dealers.append(b_kodu)
                except Exception as _e_ping:
                    logger.debug(f"Dealer {b_kodu} sync ping failed: {_e_ping}")
                    failed_dealers.append(b_kodu)
            else:
                failed_dealers.append(b_kodu)

        conn.commit()
        conn.close()

        ok_count = len(synced_dealers)
        fail_count = len(failed_dealers)
        total_count = len(dealers)

        if ok_count > 0:
            msg = f"{ok_count} bayi eşitlendi, {fail_count} bayi çevrimdışı."
            log_debug("SENKRON", f"🔄 Bayiler Canlı Eşitlendi ({msg})", seviye="INFO")
            return jsonify({
                'success': True,
                'synced_count': ok_count,
                'failed_count': fail_count,
                'total': total_count,
                'message': msg
            })
        else:
            msg = f"Hiçbir bayiye ulaşılamadı. {fail_count} bayi çevrimdışı."
            log_debug("SENKRON", f"⚠️ Bayi Eşitleme Başarısız ({msg})", seviye="WARN")
            return jsonify({
                'success': False,
                'synced_count': 0,
                'failed_count': fail_count,
                'total': total_count,
                'error': msg,
                'message': msg
            })
    except Exception as e:
        if conn:
            try:
                conn.close()
            except Exception as _e_close:
                logger.debug("Failed closing DB connection in sync_all: %s", _e_close)
        logger.error(f"api_admin_sync_all error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

# ==============================================================================


@admin_bp.route('/api/admin/push_update_to_remote', methods=['POST'])
def api_admin_push_update_to_remote():
    """
    Bu bilgisayardaki güncel kaynak kodları (app.py, static/*, templates/*)
    farklı ağdaki uzak merkez sunucuya (Cloudflare tüneli üzerinden) tek tuşla gönderir
    ve uzak sunucuyu + tünelini yeniden başlatır.
    """
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.'}), 403

    data = request.get_json(silent=True) or {}
    target_url = str(data.get('remote_url') or '').strip().rstrip('/')
    if not target_url:
        target_url = get_merkez_sunucu_url(force_refresh=True)
    if not target_url:
        return jsonify({'success': False, 'error': 'Uzak sunucu adresi bulunamadı.'}), 400

    # NEDEN: deploy_secret HTTPS disinda gonderilmez; admin parolasi ag uzerinden iletilmez (Madde 9)
    if not target_url.lower().startswith('https://') and not target_url.startswith('http://127.0.0.1') and not target_url.startswith('http://localhost'):
        return jsonify({'success': False, 'error': 'Guvenlik uyarisi: Uzak guncelleme yalnizca HTTPS uzerinden gerceklestirilebilir.'}), 400

    admin_u = str(data.get('admin_username') or get_system_setting("admin_kullanici_adi", "admin")).strip()
    deploy_secret = hmac.new(current_app.secret_key.encode('utf-8'), b"OTA_REMOTE_DEPLOY_V1", hashlib.sha256).hexdigest()

    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    files_to_send = [
        'app.py',
        'sunucu_app.py',
        'version.json',
        'static/app.js',
        'static/device_tracker.js',
        'static/sw.js',
        'static/style.css',
        'templates/index.html',
        'templates/cikis.html',
        'templates/cikis_listesi.html',
        'templates/depo_kabul.html',
        'templates/depo_stoklari.html',
        'templates/kullaniciya_satis.html',
        'templates/istatistikler.html',
        'templates/admin_panel.html',
        'templates/login.html',
        'templates/mobil_sayim.html',
        'templates/admin_dealers.html',
        'templates/admin_logs.html',
        'templates/admin_notifications.html',
        'templates/admin_reports.html',
        'templates/admin_sales.html',
        'templates/admin_users.html',
        'templates/mobile_scanner.html'
    ]

    for folder in ('core', 'services', 'blueprints', 'workers', 'models'):
        f_dir = os.path.join(base_dir, folder)
        if os.path.exists(f_dir):
            for fname in os.listdir(f_dir):
                if fname.endswith('.py'):
                    files_to_send.append(f"{folder}/{fname}")

    import base64
    files_payload = {}
    for rel in files_to_send:
        if rel == 'sunucu_app.py' and os.path.exists(os.path.join(base_dir, 'sunucu dosyaları', 'sunucu_app.py')):
            fpath = os.path.join(base_dir, 'sunucu dosyaları', 'sunucu_app.py')
        else:
            fpath = os.path.join(base_dir, *rel.split('/'))
        if os.path.exists(fpath):
            with open(fpath, 'rb') as f_in:
                files_payload[rel] = base64.b64encode(f_in.read()).decode('ascii')

    try:
        # NEDEN: admin_password ag uzerinden gonderilmez; HMAC deploy_secret kullanilir (Madde 9)
        resp = requests.post(
            f"{target_url}/api/sync/remote_deploy",
            json={
                'admin_username': admin_u,
                'deploy_secret': deploy_secret,
                'files': files_payload,
                'restart_tunnel': bool(data.get('restart_tunnel', False)),
                'restart_server': bool(data.get('restart_server', True))
            },
            timeout=30.0
        )
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        logger.error("api_admin_push_update_to_remote error: %s", e, exc_info=True)
        return jsonify({'success': False, 'error': f"Uzak sunucuya bağlanılamadı: {e}"}), 500





# ── 👑 SİBER GÜVENLİK VE SUNUCU KONTROL MERKEZİ (SECURITY HUB) ───────────────

@admin_bp.route('/api/admin/security/overview', methods=['GET'])
def api_admin_security_overview():
    """
    Siber saldırı radar durumu, anlık veri transfer hızları,
    aktif banlı IP'ler ve güvenlik duvarı istatistiklerini döndürür.
    """
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    try:
        from core.security_shield import SecurityShield
        shield = SecurityShield.get_instance()

        radar = shield.get_threat_radar()
        throughput = shield.get_network_throughput()
        banned_ips = shield.get_banned_ips()
        stats = shield.get_stats()

        return jsonify({
            'success': True,
            'radar': radar,
            'throughput': throughput,
            'banned_ips': banned_ips,
            'stats': stats,
            'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })
    except Exception as e:
        logger.error(f"api_admin_security_overview error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/security/devices', methods=['GET'])
def api_admin_security_devices():
    """Bağlantı yapan tüm cihazların anlık okuma/yazma hızları ve durumlarını listeler."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    try:
        from core.security_shield import SecurityShield
        from services.device_identity import normalize_ip, same_device_across_ip_families
        from services.admin_audit_service import active_admin_device_ids
        shield = SecurityShield.get_instance()
        mem_metrics = {d['device_id']: d for d in shield.get_device_metrics_list()}
        now_dt = datetime.now()
        admin_session_ids = active_admin_device_ids()

        all_devices = []
        seen_device_ids = set()

        def _is_same_machine(d_existing, check_cid, check_cname, check_ip, check_bayi):
            e_id = d_existing.get('device_id', '')
            e_name = d_existing.get('device_name', '')
            e_ip = d_existing.get('ip', '')
            e_bayi = d_existing.get('dealer_code', '')
            # Mobil cihaz ile masaüstü cihazı aynı Wi-Fi IP'sinde olsa bile asla birleştirme
            if check_cid.startswith('mob_') != e_id.startswith('mob_'):
                return False
            if check_cid.startswith('mob_') and e_id.startswith('mob_'):
                return check_cid == e_id
            # IP eşleşmesi (::ffff:a.b.c.d ve loopback biçimleri tek biçime indirgenir)
            check_ip, e_ip = normalize_ip(check_ip), normalize_ip(e_ip)
            if check_ip and check_ip != '127.0.0.1' and e_ip == check_ip:
                return True
            # Hostname / İsim eşleşmesi (örn: pc_Fatih-Desktop ile Fatih-Desktop içeren dsk_)
            c_raw_host = check_cid.replace('pc_', '').replace('dsk_', '').lower()
            e_raw_host = e_id.replace('pc_', '').replace('dsk_', '').lower()
            if c_raw_host and len(c_raw_host) > 3 and (c_raw_host in e_name.lower() or c_raw_host in e_id.lower()):
                return True
            if e_raw_host and len(e_raw_host) > 3 and (e_raw_host in check_cname.lower() or e_raw_host in check_cid.lower()):
                return True
            # Aynı bayi kodu ve masaüstü tipi
            if check_bayi and e_bayi and check_bayi == e_bayi and (check_cid.startswith(('dsk_', 'pc_')) and e_id.startswith(('dsk_', 'pc_'))):
                return True
            return False

        def _find_duplicate(cid, cname, cip, cbayi, ctype=''):
            """Aynı fiziksel cihaz (aynı makine veya IPv4/IPv6 ikizi) zaten listede varsa onu döndürür."""
            cand = {'device_id': cid, 'device_name': cname or '', 'ip': cip or '', 'dealer_code': cbayi or '', 'device_type': ctype or ''}
            for d in all_devices:
                if cid.startswith(('dsk_', 'pc_')) and _is_same_machine(d, cid, cname, cip, cbayi):
                    return d
                if same_device_across_ip_families(cand, d):
                    return d
            return None

        try:
            with get_sqlite_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT id, cihaz_id, cihaz_adi, cihaz_turu, ip_adresi, user_agent, aktif_sayfa, son_gorulme, durum, bayi_kodu
                    FROM aktif_cihazlar
                    WHERE cihaz_id IS NOT NULL AND TRIM(cihaz_id) != ''
                      AND bayi_kodu NOT IN ('bayi_perf_test')
                    ORDER BY son_gorulme DESC
                    LIMIT 100
                """)
                rows = cursor.fetchall()

                for r in rows:
                    _id, cid, cname, ctype, cip, cua, cpage, clast, cdurum, cbayi = r
                    cid = str(cid).strip()
                    # Mükerrer masaüstü ayıklama: Aynı makine/istasyona ait dsk_ veya pc_ varsa birleştir
                    if not cid or cid in seen_device_ids:
                        continue
                    dup_dev = _find_duplicate(cid, cname, cip, cbayi, ctype)
                    if dup_dev is not None:
                        # Mükerrer satır gizlenir; ikiz yönetici oturumundaysa kalan satıra yönetici bilgisi aktarılır
                        if dup_dev.get('status') == 'ONLINE' and (cid in admin_session_ids or shield.is_admin_device(cid)):
                            dup_dev['is_admin'] = True
                        continue
                    seen_device_ids.add(cid)

                    # Online/Offline hesabı (son 120 sn ve OFFLINE işaretlenmemişse)
                    db_is_explicit_offline = (str(cdurum or '').upper() == 'OFFLINE')
                    is_online = False
                    if not db_is_explicit_offline:
                        try:
                            dt_seen = datetime.strptime(str(clast), '%Y-%m-%d %H:%M:%S')
                            diff_sec = max(0, int((now_dt - dt_seen).total_seconds()))
                            if diff_sec <= 120:
                                is_online = True
                        except Exception:
                            is_online = (str(cdurum).upper() == 'ONLINE')

                    # Kısıtlama kontrolü (SecurityShield)
                    r_info = shield._restricted_devices.get(cid)
                    status = 'ONLINE' if is_online else ('OFFLINE' if db_is_explicit_offline else 'IDLE')
                    reason = ''
                    if r_info and time.monotonic() < r_info.get('unfreeze_ts', 0):
                        status = r_info['status']
                        reason = r_info.get('reason', '')

                    # Bellek içi hız/I/O metrikleri varsa eşleştir
                    mem = mem_metrics.get(cid, {})
                    reads_total = mem.get('reads_total', 0)
                    writes_total = mem.get('writes_total', 0)
                    reads_pm = mem.get('reads_per_min', 0)
                    writes_pm = mem.get('writes_per_min', 0)
                    speed_kb_s = mem.get('speed_kb_s', 0.0)
                    avg_lat = mem.get('avg_latency_ms', 0.0)
                    total_mb = mem.get('total_mb', 0.0)

                    if not db_is_explicit_offline and mem.get('status') == 'ONLINE':
                        status = 'ONLINE'

                    # 👑 YÖNETİCİ Tacı Kuralları:
                    # 1. Cihaz OFFLINE veya IDLE ise yönetici tacı kesinlikle gösterilmez.
                    # 2. Cihaz bir bayi oturumu açmışsa (cbayi dolu ve 'ADMIN' değilse) yönetici tacı gösterilmez.
                    # 3. Cihaz ONLINE ve admin oturumu aktifse (cbayi == 'ADMIN' veya shield.is_admin_device(cid)) gösterilir.
                    cbayi_upper = str(cbayi or '').strip().upper()
                    is_dealer_session = bool(cbayi_upper and cbayi_upper != 'ADMIN')
                    # Bu cihazdan admin paneline GİRİLMİŞSE (aktif admin oturumu) bayi oturumu olsa bile yönetici sayılır
                    is_admin_dev = bool(
                        status == 'ONLINE'
                        and (
                            cid in admin_session_ids
                            or shield.is_admin_device(cid)
                            or (
                                not is_dealer_session
                                and (cbayi_upper == 'ADMIN' or mem.get('is_admin', False) or cid.startswith('adm_'))
                            )
                        )
                    )
                    all_devices.append({
                        'device_id': cid,
                        'device_name': cname or cid,
                        'device_type': ctype or 'Cihaz',
                        'dealer_code': cbayi or '',
                        'active_page': cpage or '-',
                        'ip': cip or mem.get('ip', '-'),
                        'status': status,
                        'is_admin': is_admin_dev,
                        'reason': reason,
                        'reads_total': reads_total,
                        'writes_total': writes_total,
                        'reads_per_min': reads_pm,
                        'writes_per_min': writes_pm,
                        'speed_kb_s': speed_kb_s,
                        'avg_latency_ms': avg_lat,
                        'total_mb': total_mb,
                        'last_seen': str(clast) if clast else mem.get('last_seen', '-')
                    })
        except Exception as _e_db:
            logger.warning(f"Error merging aktif_cihazlar with security shield: {_e_db}")

        # Bellekte olup henüz DB'de görünmeyen (yeni bağlanmış) cihazları da ekle
        for cid, mem in mem_metrics.items():
            if cid in seen_device_ids:
                continue
            # Eğer bellekteki cihaz masaüstü cihazı ise ve aynı makineye ait cihaz zaten eklenmişse atla
            mem_ip = mem.get('ip') or ''
            mem_name = mem.get('device_name') or ''
            dup_mem = _find_duplicate(cid, mem_name, mem_ip, '')
            if dup_mem is not None:
                if dup_mem.get('status') == 'ONLINE' and (cid in admin_session_ids or shield.is_admin_device(cid)):
                    dup_mem['is_admin'] = True
                continue
            # Sadece ONLINE veya son zamanlarda aktivite göstermiş olanları ekle
            if mem.get('status') == 'ONLINE' or mem.get('reads_per_min', 0) > 0 or mem.get('writes_per_min', 0) > 0:
                seen_device_ids.add(cid)
                # Admin bayrağını yalnızca cihaz ONLINE ise teyit et
                mem['is_admin'] = bool(
                    mem.get('status') == 'ONLINE'
                    and (cid in admin_session_ids or shield.is_admin_device(cid) or mem.get('is_admin', False) or cid.startswith('adm_'))
                )
                all_devices.append(mem)

        # Sıralama: Önce kısıtlı/online olanlar, sonra aktiviteye göre
        all_devices.sort(
            key=lambda x: (
                x.get('status') in ('FROZEN', 'BANNED', 'ONLINE'),
                x.get('status') == 'ONLINE',
                x.get('reads_per_min', 0) + x.get('writes_per_min', 0)
            ),
            reverse=True
        )

        # Yönetici oturumundaki cihazların adının başına 'Yönetici' yazılır
        for d in all_devices:
            if d.get('is_admin') and not str(d.get('device_name') or '').startswith('Yönetici'):
                d['device_name'] = f"Yönetici - {d.get('device_name') or d.get('device_id')}"

        return jsonify({
            'success': True,
            'devices': all_devices,
            'total_devices': len(all_devices)
        })
    except Exception as e:
        logger.error(f"api_admin_security_devices error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/erisim_gunlugu', methods=['GET'])
def api_admin_erisim_gunlugu():
    """Admin paneline hangi cihazdan, ne zaman, ne kadar süre girildiği ve hangi işlemlerin yapıldığı."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401
    try:
        from services.admin_audit_service import list_sessions
        limit = int(request.args.get('limit', 50))
        sessions = list_sessions(limit=limit)
        return jsonify({'success': True, 'oturumlar': sessions, 'toplam': len(sessions)})
    except Exception as e:
        logger.error(f"api_admin_erisim_gunlugu error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/security/ip_ban', methods=['POST'])
def api_admin_security_ip_ban():
    """IP adresini anında geçici veya kalıcı olarak engeller."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    data = request.get_json(silent=True) or {}
    ip = str(data.get('ip') or '').strip()
    duration = int(data.get('duration_sec') or 3600)
    reason = str(data.get('reason') or 'Yönetici Tarafından Engellendi').strip()
    permanent = bool(data.get('permanent', False))

    if not ip:
        return jsonify({'success': False, 'error': 'Engellenecek IP adresi belirtilmelidir.'}), 400

    try:
        from core.security_shield import SecurityShield
        SecurityShield.get_instance().ban_ip(ip, duration_sec=duration, reason=reason, permanent=permanent)
        log_debug("GUVENLIK_ISLEM", f"🚫 IP Engellendi: {ip}", detay=f"Süre: {duration}s, Sebep: {reason}, Kalıcı: {permanent}", seviye="WARNING")
        return jsonify({
            'success': True,
            'message': f"'{ip}' IP adresi {'kalıcı olarak' if permanent else f'{duration} saniyeliğine'} engellendi."
        })
    except Exception as e:
        logger.error(f"api_admin_security_ip_ban error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/security/ip_unban', methods=['POST'])
def api_admin_security_ip_unban():
    """Engellenen bir IP adresinin engelini anında kaldırır."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    data = request.get_json(silent=True) or {}
    ip = str(data.get('ip') or '').strip()

    if not ip:
        return jsonify({'success': False, 'error': 'Engeli kaldırılacak IP adresi belirtilmelidir.'}), 400

    try:
        from core.security_shield import SecurityShield
        SecurityShield.get_instance().unban_ip(ip)
        log_debug("GUVENLIK_ISLEM", f"✅ IP Engeli Kaldırıldı: {ip}", seviye="INFO")
        return jsonify({'success': True, 'message': f"'{ip}' IP adresinin engeli kaldırıldı."})
    except Exception as e:
        logger.error(f"api_admin_security_ip_unban error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/security/device_action', methods=['POST'])
def api_admin_security_device_action():
    """Cihazı geçici dondur (freeze), çöz (unfreeze), kalıcı banla (ban) veya engeli kaldır (unban)."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    data = request.get_json(silent=True) or {}
    device_id = str(data.get('device_id') or '').strip()
    action = str(data.get('action') or '').strip().lower()
    reason = str(data.get('reason') or 'Yönetici Müdahalesi').strip()
    duration = int(data.get('duration_sec') or 3600)

    if not device_id or action not in ('freeze', 'unfreeze', 'ban', 'unban'):
        return jsonify({'success': False, 'error': 'Geçersiz cihaz kimliği veya işlem türü.'}), 400

    try:
        from core.security_shield import SecurityShield
        shield = SecurityShield.get_instance()

        if action == 'freeze':
            shield.freeze_device(device_id, duration_sec=duration, reason=reason)
            msg = f"Cihaz ({device_id}) {duration} saniyeliğine donduruldu."
        elif action == 'unfreeze':
            shield.unfreeze_device(device_id)
            msg = f"Cihaz ({device_id}) dondurması kaldırıldı."
        elif action == 'ban':
            shield.ban_device(device_id, reason=reason)
            msg = f"Cihaz ({device_id}) kalıcı olarak engellendi."
        elif action == 'unban':
            shield.unban_device(device_id)
            msg = f"Cihaz ({device_id}) engeli kaldırıldı."

        log_debug("GUVENLIK_ISLEM", f"📱 Cihaz Eylemi [{action.upper()}]: {device_id}", detay=reason, seviye="WARNING")
        return jsonify({'success': True, 'message': msg})
    except Exception as e:
        logger.error(f"api_admin_security_device_action error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/security/toggle_maintenance', methods=['POST'])
def api_admin_security_toggle_maintenance():
    """Sunucuyu anında Acil Durum / Bakım Moduna alır veya açar (İstemci trafiğini anında keser/açar)."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    data = request.get_json(silent=True) or {}
    enabled = bool(data.get('enabled', False))
    reason = str(data.get('reason') or 'Sunucu yönetici tarafından bakım/acil durum moduna alındı.').strip()

    try:
        from core.security_shield import SecurityShield
        SecurityShield.get_instance().set_maintenance_mode(enabled, reason)
        log_debug("GUVENLIK_ISLEM", f"🛑 Sunucu Acil Durum Modu: {'AÇIK' if enabled else 'KAPALI'}", detay=reason, seviye="CRITICAL" if enabled else "INFO")
        return jsonify({
            'success': True,
            'maintenance_mode': enabled,
            'message': f"Sunucu acil durum / bakım modu {'ETKİNLEŞTİRİLDİ (İstemci trafiği kesildi)' if enabled else 'DEVRE DIŞI BIRAKILDI (Normal çalışma)'}."
        })
    except Exception as e:
        logger.error(f"api_admin_security_toggle_maintenance error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/security/restart_server', methods=['POST'])
def api_admin_security_restart_server():
    """Sunucu sürecini güvenle yeniden başlatır."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    try:
        from core.config import AppConfig

        def _bg_restart():
            time.sleep(1.0)
            try:
                # Yalnizca bu ortamin takilmis tunel sureci sonlandirilir (diger ortama dokunulmaz)
                pid_file = os.path.join(BASE_DIR, "cloudflared.pid")
                if os.path.exists(pid_file):
                    with open(pid_file, "r", encoding="utf-8") as f_pid:
                        own_pid = f_pid.read().strip()
                    if own_pid.isdigit():
                        subprocess.run(["taskkill", "/F", "/PID", own_pid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                # Uzaktan guncelleme scripti (tum python sureclerini oldurur) yalnizca production'da calisir;
                # test ortami yalnizca kendini kapatir, Gozetmen (Supervisor) yeniden baslatir.
                _dagitim = (os.environ.get("QR_DAGITIM_ADRESI") or "").strip()
                if AppConfig.get_instance().is_production and _dagitim:
                    subprocess.Popen([
                        "powershell.exe", "-ExecutionPolicy", "Bypass", "-NoProfile",
                        "-Command", f"irm http://{_dagitim}/guncelle.ps1 | iex"
                    ], cwd=BASE_DIR)
                time.sleep(0.5)
            except Exception as e_rst:
                logger.error(f"Restart background error: {e_rst}")
            finally:
                os._exit(0)

        threading.Thread(target=_bg_restart, daemon=True).start()
        return jsonify({'success': True, 'message': 'Sunucu ve tünel otomatik güncelleme komutu verildi.'})
    except Exception as e:
        logger.error(f"api_admin_security_restart_server error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


# ── 🗄️ VERİTABANI RAPORLARI, SİSTEM İSTATİSTİKLERİ & CANLI DB GEZGİNİ ───────────

@admin_bp.route('/api/admin/database/overview', methods=['GET'])
def api_admin_database_overview():
    """
    Veritabanının diskte kapladığı alan (DB, WAL, SHM), boş disk kapasitesi,
    SQLite pragma ayarları, veri bütünlüğü ve tüm tabloların canlı kayıt sayılarını döndürür.
    """
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    try:
        import shutil
        from core.database import get_sqlite_connection, DatabaseManager

        db_path = os.path.abspath(DB_PATH)
        wal_path = f"{db_path}-wal"
        shm_path = f"{db_path}-shm"

        db_size_bytes = os.path.getsize(db_path) if os.path.exists(db_path) else 0
        wal_size_bytes = os.path.getsize(wal_path) if os.path.exists(wal_path) else 0
        shm_size_bytes = os.path.getsize(shm_path) if os.path.exists(shm_path) else 0
        total_db_bytes = db_size_bytes + wal_size_bytes + shm_size_bytes

        drive_dir = os.path.dirname(db_path) or '.'
        disk_usage = shutil.disk_usage(drive_dir)
        free_disk_gb = round(disk_usage.free / (1024 ** 3), 2)
        total_disk_gb = round(disk_usage.total / (1024 ** 3), 2)

        table_counts = {}
        pragma_info = {}
        integrity_status = "Bilinmiyor"

        with DatabaseManager.get_instance().get_connection() as conn:
            c = conn.cursor()
            pragma_info['page_count'] = c.execute("PRAGMA page_count").fetchone()[0]
            pragma_info['page_size'] = c.execute("PRAGMA page_size").fetchone()[0]
            pragma_info['cache_size'] = c.execute("PRAGMA cache_size").fetchone()[0]
            pragma_info['journal_mode'] = str(c.execute("PRAGMA journal_mode").fetchone()[0]).upper()
            pragma_info['busy_timeout'] = c.execute("PRAGMA busy_timeout").fetchone()[0]
            pragma_info['sqlite_version'] = sqlite3.sqlite_version

            try:
                row_chk = c.execute("PRAGMA integrity_check").fetchone()
                integrity_status = row_chk[0] if row_chk else "ok"
            except Exception as _e_chk:
                integrity_status = f"Hata: {_e_chk}"

            monitored_tables = [
                'bayiler', 'cikis_kayitlari', 'bkst_depo_verileri', 'satis_arsivi',
                'aktif_cihazlar', 'debug_loglari', 'mobile_quick_tokens',
                'senkron_silme_kuyrugu', 'silinen_bayiler', 'sistem_ayarlari',
                'ciftciler', 'bkst_ilac_rehberi'
            ]
            for t_name in monitored_tables:
                try:
                    cnt = c.execute(f"SELECT COUNT(*) FROM {t_name}").fetchone()[0]
                    table_counts[t_name] = cnt
                except Exception:
                    table_counts[t_name] = 0

        return jsonify({
            'success': True,
            'storage': {
                'db_size_bytes': db_size_bytes,
                'db_size_mb': round(db_size_bytes / (1024 * 1024), 2),
                'wal_size_mb': round(wal_size_bytes / (1024 * 1024), 2),
                'shm_size_kb': round(shm_size_bytes / 1024, 1),
                'total_db_mb': round(total_db_bytes / (1024 * 1024), 2),
                'free_disk_gb': free_disk_gb,
                'total_disk_gb': total_disk_gb,
                'disk_usage_percent': round((disk_usage.used / disk_usage.total) * 100, 1),
                'db_path': db_path
            },
            'pragmas': pragma_info,
            'integrity': integrity_status,
            'tables': table_counts,
            'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })
    except Exception as e:
        logger.error(f"api_admin_database_overview error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/database/table_data', methods=['GET'])
def api_admin_database_table_data():
    """
    Canlı Veritabanı Gezgini: İstenen SQLite tablosunu güvenli,
    sayfalanmış ve aranabilir şekilde doğrudan okur ve döndürür.
    """
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    table_name = str(request.args.get('table', 'cikis_kayitlari')).strip().lower()

    try:
        page = max(1, int(request.args.get('page', 1)))
        limit = min(200, max(5, int(request.args.get('limit', 50))))
        offset = (page - 1) * limit
        search = str(request.args.get('search', '')).strip()

        from core.database import get_sqlite_connection, DatabaseManager
        with DatabaseManager.get_instance().get_connection() as conn:
            c = conn.cursor()
            existing_tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()}
            if table_name not in existing_tables:
                return jsonify({'success': False, 'error': f"Veritabanında '{table_name}' adında bir tablo bulunamadı."}), 400

            info_rows = c.execute(f"PRAGMA table_info([{table_name}])").fetchall()
            columns = [{'name': r[1], 'type': r[2], 'pk': bool(r[5])} for r in info_rows]
            col_names = [col['name'] for col in columns]

            where_clauses = []
            params = []
            if search:
                text_cols = [c_meta['name'] for c_meta in columns if 'TEXT' in c_meta['type'].upper() or 'CHAR' in c_meta['type'].upper() or not c_meta['type']]
                if not text_cols:
                    text_cols = col_names
                or_parts = [f"[{col}] LIKE ?" for col in text_cols]
                where_clauses.append(f"({' OR '.join(or_parts)})")
                params.extend([f"%{search}%"] * len(text_cols))

            where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
            total_count = c.execute(f"SELECT COUNT(*) FROM [{table_name}] {where_sql}", params).fetchone()[0]

            order_col = 'id' if 'id' in col_names else col_names[0]
            query_sql = f"SELECT * FROM [{table_name}] {where_sql} ORDER BY [{order_col}] DESC LIMIT ? OFFSET ?"
            query_params = params + [limit, offset]

            rows = c.execute(query_sql, query_params).fetchall()

            sanitized_rows = []
            for r in rows:
                row_dict = {}
                for idx, col in enumerate(col_names):
                    val = r[idx]
                    if col in ('bkst_sifre', 'admin_sifre_hash', 'sifre') and val:
                        val = "*** [ŞİFRELİ / GİZLENDİ] ***"
                    elif isinstance(val, (bytes, bytearray)):
                        val = f"<BLOB: {len(val)} bytes>"
                    row_dict[col] = val
                sanitized_rows.append(row_dict)

            total_pages = max(1, (total_count + limit - 1) // limit)

            return jsonify({
                'success': True,
                'table': table_name,
                'columns': columns,
                'rows': sanitized_rows,
                'total_rows': total_count,
                'page': page,
                'limit': limit,
                'total_pages': total_pages
            })
    except Exception as e:
        logger.error(f"api_admin_database_table_data error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/dealers/inventory_summary', methods=['GET'])
def api_admin_dealers_inventory_summary():
    """
    Bayi Yönetimi ve Depo Stok Özetleri: Her bayinin stok kalemleri,
    bugünkü çıkışları, toplam geçmiş satışları ve bekleyen senkron kayıtlarını listeler.
    """
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    try:
        from core.database import get_sqlite_connection, DatabaseManager
        with DatabaseManager.get_instance().get_connection() as conn:
            c = conn.cursor()

            bayi_rows = c.execute("""
                SELECT id, bayi_kodu, bayi_adi, durum, gln_no, test_modu
                FROM bayiler
                WHERE durum != 'SILINDI'
                ORDER BY durum ASC, bayi_adi ASC
            """).fetchall()

            today_str = datetime.now().strftime('%Y-%m-%d')
            summary = []

            for b in bayi_rows:
                b_id, b_kod, b_ad, b_durum, b_gln, b_test = b

                stok_cnt = c.execute("SELECT COUNT(*) FROM bkst_depo_verileri WHERE kullanici_adi = ? OR kullanici_adi = ?", (b_kod, b_gln)).fetchone()[0]
                today_exits = c.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE bayi_kodu = ? AND tarih LIKE ? AND COALESCE(silindi, 0) = 0", (b_kod, f"{today_str}%")).fetchone()[0]
                total_exits = c.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE bayi_kodu = ? AND COALESCE(silindi, 0) = 0", (b_kod,)).fetchone()[0]
                arsiv_cnt = c.execute("SELECT COUNT(*) FROM satis_arsivi WHERE bayi_kodu = ?", (b_kod,)).fetchone()[0]
                pending_sync = c.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE bayi_kodu = ? AND (sync_durum IS NULL OR sync_durum != 'ESITLENDI') AND COALESCE(silindi, 0) = 0", (b_kod,)).fetchone()[0]
                active_devs = c.execute("SELECT COUNT(*) FROM aktif_cihazlar WHERE bayi_kodu = ? AND durum = 'ONLINE'", (b_kod,)).fetchone()[0]

                summary.append({
                    'id': b_id,
                    'bayi_kodu': b_kod,
                    'bayi_adi': b_ad or b_kod,
                    'durum': b_durum,
                    'gln_no': b_gln or '-',
                    'test_modu': bool(b_test),
                    'stok_sayisi': stok_cnt,
                    'bugun_cikis': today_exits,
                    'toplam_cikis': total_exits,
                    'arsiv_satis': arsiv_cnt,
                    'bekleyen_senkron': pending_sync,
                    'aktif_cihaz_sayisi': active_devs
                })

            return jsonify({
                'success': True,
                'dealers': summary,
                'total_dealers': len(summary)
            })
    except Exception as e:
        logger.error(f"api_admin_dealers_inventory_summary error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/database/delete_row', methods=['POST'])
def api_admin_database_delete_row():
    """Seçilen tablodan bir satırı doğrudan ve kalıcı olarak siler."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    data = request.get_json(silent=True) or {}
    table_name = str(data.get('table') or '').strip().lower()
    pk_col = str(data.get('pk_col') or 'id').strip()
    pk_val = data.get('pk_val')
    if pk_val is None or str(pk_val).strip() == '':
        return jsonify({'success': False, 'error': 'Silinecek kaydın anahtar değeri belirtilmelidir.'}), 400

    try:
        from core.database import get_sqlite_connection, DatabaseManager
        from core.state import _global_state

        with _global_state.db_write_lock:
            with DatabaseManager.get_instance().get_connection() as conn:
                c = conn.cursor()
                existing_tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()}
                if table_name not in existing_tables:
                    return jsonify({'success': False, 'error': f"Geçersiz tablo: {table_name}"}), 400

                cols = [r[1] for r in c.execute(f"PRAGMA table_info([{table_name}])").fetchall()]
                if pk_col not in cols:
                    return jsonify({'success': False, 'error': f"Geçersiz birincil anahtar kolonu: {pk_col}"}), 400

                c.execute(f"DELETE FROM [{table_name}] WHERE [{pk_col}] = ?", (pk_val,))
                conn.commit()

        log_debug("ADMIN_DB_DELETE", f"🗑️ Veritabanı Satırı Silindi: {table_name}.{pk_col}={pk_val}", seviye="WARNING")
        return jsonify({
            'success': True,
            'message': f"'{table_name}' tablosundaki {pk_col}={pk_val} kaydı başarıyla silindi."
        })
    except Exception as e:
        logger.error(f"api_admin_database_delete_row error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/database/update_row', methods=['POST'])
def api_admin_database_update_row():
    """Seçilen tablodaki bir satırın alanlarını doğrudan günceller."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    data = request.get_json(silent=True) or {}
    table_name = str(data.get('table') or '').strip().lower()
    pk_col = str(data.get('pk_col') or 'id').strip()
    pk_val = data.get('pk_val')
    values = data.get('values') or {}

    if pk_val is None or str(pk_val).strip() == '':
        return jsonify({'success': False, 'error': 'Güncellenecek kaydın anahtar değeri belirtilmelidir.'}), 400
    if not values or not isinstance(values, dict):
        return jsonify({'success': False, 'error': 'Güncellenecek alanlar belirtilmelidir.'}), 400

    try:
        from core.database import get_sqlite_connection, DatabaseManager
        from core.state import _global_state

        with _global_state.db_write_lock:
            with DatabaseManager.get_instance().get_connection() as conn:
                c = conn.cursor()
                existing_tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()}
                if table_name not in existing_tables:
                    return jsonify({'success': False, 'error': f"Geçersiz tablo: {table_name}"}), 400

                valid_cols = {r[1] for r in c.execute(f"PRAGMA table_info([{table_name}])").fetchall()}
                if pk_col not in valid_cols:
                    return jsonify({'success': False, 'error': f"Geçersiz birincil anahtar kolonu: {pk_col}"}), 400

                update_fields = []
                params = []
                for k, v in values.items():
                    if k in valid_cols and k != pk_col:
                        update_fields.append(f"[{k}] = ?")
                        params.append(v)

                if not update_fields:
                    return jsonify({'success': False, 'error': 'Güncellenebilecek geçerli alan bulunamadı.'}), 400

                params.append(pk_val)
                sql = f"UPDATE [{table_name}] SET {', '.join(update_fields)} WHERE [{pk_col}] = ?"
                c.execute(sql, params)
                conn.commit()

        log_debug("ADMIN_DB_UPDATE", f"✏️ Veritabanı Satırı Güncellendi: {table_name}.{pk_col}={pk_val}", seviye="INFO")
        return jsonify({
            'success': True,
            'message': f"'{table_name}' tablosundaki {pk_col}={pk_val} kaydı başarıyla güncellendi."
        })
    except Exception as e:
        logger.error(f"api_admin_database_update_row error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/database/repair', methods=['POST'])
def api_admin_database_repair():
    """Veritabanındaki bozuk B-Tree sayfalarını ve indeksleri onarır."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    try:
        from core.database import get_sqlite_connection, DatabaseManager
        ok, msg = DatabaseManager.get_instance().repair_database()
        chk = DatabaseManager.get_instance().integrity_check()
        return jsonify({
            'success': ok,
            'message': msg,
            'integrity': chk
        })
    except Exception as e:
        logger.error(f"api_admin_database_repair error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/bayi/<bayi_kodu>/purge', methods=['POST', 'DELETE'])
def api_admin_purge_bayi(bayi_kodu):
    """
    Süper Admin: Bir bayiyi ve o bayiye ait TÜM verileri (stoklar, çıkış kayıtları,
    satış arşivi, cihazlar, silme kuyrukları) veritabanından kalıcı olarak temizler.
    """
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    try:
        from core.database import get_sqlite_connection, DatabaseManager
        from core.state import _global_state

        bayi_kodu = str(bayi_kodu or '').strip()
        if not bayi_kodu:
            return jsonify({'success': False, 'error': 'Geçersiz bayi kodu.'}), 400

        with _global_state.db_write_lock:
            with DatabaseManager.get_instance().get_connection() as conn:
                c = conn.cursor()

                # Bayi bilgilerini al (TC, GLN vs.)
                row = c.execute("SELECT id, bayi_adi, bkst_kullanici, gln_no FROM bayiler WHERE bayi_kodu = ?", (bayi_kodu,)).fetchone()
                bayi_adi = row[1] if row else bayi_kodu
                raw_u = row[2] if row else ''
                dec_u = decrypt_credential(raw_u) or raw_u
                gln = row[3] if row else ''

                deleted_counts = {}

                # 1. Bayiler tablosundan sil
                c.execute("DELETE FROM bayiler WHERE bayi_kodu = ?", (bayi_kodu,))
                deleted_counts['bayiler'] = c.rowcount

                # 2. Aktif Cihazlar
                c.execute("DELETE FROM aktif_cihazlar WHERE bayi_kodu = ?", (bayi_kodu,))
                deleted_counts['aktif_cihazlar'] = c.rowcount

                # 3. Çıkış Kayıtları
                c.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu = ?", (bayi_kodu,))
                deleted_counts['cikis_kayitlari'] = c.rowcount

                # 4. Satış Arşivi
                c.execute("DELETE FROM satis_arsivi WHERE bayi_kodu = ?", (bayi_kodu,))
                deleted_counts['satis_arsivi'] = c.rowcount

                # 5. Depo Stok Verileri
                stok_query = "DELETE FROM bkst_depo_verileri WHERE kullanici_adi = ?"
                stok_params = [bayi_kodu]
                if dec_u:
                    stok_query += " OR kullanici_adi = ?"
                    stok_params.append(dec_u)
                if gln:
                    stok_query += " OR kullanici_adi = ?"
                    stok_params.append(gln)
                c.execute(stok_query, tuple(stok_params))
                deleted_counts['bkst_depo_verileri'] = c.rowcount

                # 6. Silme Kuyruğu ve Tokenlar
                c.execute("DELETE FROM senkron_silme_kuyrugu WHERE bayi_kodu = ?", (bayi_kodu,))
                deleted_counts['senkron_silme_kuyrugu'] = c.rowcount
                c.execute("DELETE FROM mobile_quick_tokens WHERE bayi_kodu = ?", (bayi_kodu,))
                deleted_counts['mobile_quick_tokens'] = c.rowcount
                c.execute("DELETE FROM silinen_bayiler WHERE bayi_kodu = ?", (bayi_kodu,))

                conn.commit()

        # Oturum ve kalkan revocation
        with _revoked_dealers_lock:
            _revoked_dealers.add(bayi_kodu)
            if dec_u:
                _revoked_dealers.add(dec_u)

        admin_uname = flask_session.get('admin_username', 'admin')
        ip_addr = request.headers.get('X-Forwarded-For', request.remote_addr or '127.0.0.1')
        log_debug(
            "GUVENLIK_DENETIM",
            f"💥 Kalıcı Bayi Silme: '{admin_uname}', '{bayi_adi}' ({bayi_kodu}) bayisini ve tüm verilerini ({deleted_counts}) veritabanından kalıcı olarak sildi. IP: {ip_addr}",
            seviye="WARNING",
            bayi_kodu=bayi_kodu
        )

        return jsonify({
            'success': True,
            'message': f"'{bayi_adi}' ({bayi_kodu}) bayisi ve ilişkili tüm verileri veritabanından kalıcı olarak silindi.",
            'deleted_counts': deleted_counts
        })
    except Exception as e:
        logger.error(f"api_admin_purge_bayi error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/database/execute_sql', methods=['POST'])
def api_admin_database_execute_sql():
    """
    Süper Admin Canlı SQL Konsolu:
    Doğrudan SQL sorgusu çalıştırır, SELECT sorguları için verileri tablo olarak,
    DML/DDL sorguları için ise etkilenen satır sayısını döndürür.
    """
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    data = request.get_json(silent=True) or {}
    raw_sql = str(data.get('sql') or '').strip()
    if not raw_sql:
        return jsonify({'success': False, 'error': 'Çalıştırılacak SQL sorgusu belirtilmelidir.'}), 400

    sql_upper = raw_sql.upper().lstrip()
    is_select = sql_upper.startswith(('SELECT', 'PRAGMA', 'EXPLAIN', 'WITH'))

    # Koruma: tablo silme / veritabanı ekleme / şema bozma ifadeleri konsoldan çalıştırılamaz (tablo temizleme için ayrı uç nokta vardır)
    import re as _re_sql
    if _re_sql.match(r'^(DROP|ATTACH|DETACH)\b', sql_upper) or _re_sql.search(r'WRITABLE_SCHEMA|LOAD_EXTENSION|VACUUM\s+INTO', sql_upper):
        log_debug("ADMIN_SQL_EXECUTE", f"⛔ Engellenen yıkıcı SQL: {raw_sql[:120]}", seviye="WARNING")
        return jsonify({'success': False, 'error': 'DROP / ATTACH / DETACH ve şema değiştiren ifadeler SQL konsolunda engellenmiştir.'}), 400
    # WHERE içermeyen toplu DELETE/UPDATE yalnızca açık onayla çalışır
    if _re_sql.match(r'^(DELETE|UPDATE)\b', sql_upper) and not _re_sql.search(r'\bWHERE\b', sql_upper) and data.get('confirm_destructive') is not True:
        return jsonify({'success': False, 'error': 'WHERE koşulu olmayan toplu DELETE/UPDATE için confirm_destructive onayı gerekir.', 'requires_confirm': True}), 400

    try:
        from core.database import get_sqlite_connection, DatabaseManager
        from core.state import _global_state

        t_start = time.perf_counter()
        with _global_state.db_write_lock:
            with DatabaseManager.get_instance().get_connection() as conn:
                c = conn.cursor()
                c.execute(raw_sql)

                if is_select and c.description:
                    columns = [d[0] for d in c.description]
                    rows_raw = c.fetchmany(500)
                    total_fetched = len(rows_raw)
                    rows = []
                    for r in rows_raw:
                        row_dict = {}
                        for idx, col in enumerate(columns):
                            val = r[idx]
                            if (col in ('bkst_sifre', 'admin_sifre_hash', 'sifre') or any(k in raw_sql.lower() for k in ('bkst_sifre', 'admin_sifre', 'master_key', 'flask_secret'))) and isinstance(val, str) and (val.startswith('ENC:') or col in ('bkst_sifre', 'admin_sifre_hash', 'sifre')) and val:
                                val = "*** [ŞİFRELİ / GİZLENDİ] ***"
                            elif isinstance(val, (bytes, bytearray)):
                                val = f"<BLOB: {len(val)} bytes>"
                            row_dict[col] = val
                        rows.append(row_dict)
                    t_elapsed = round((time.perf_counter() - t_start) * 1000, 2)
                    return jsonify({
                        'success': True,
                        'is_select': True,
                        'columns': columns,
                        'rows': rows,
                        'total_rows': total_fetched,
                        'elapsed_ms': t_elapsed
                    })
                else:
                    conn.commit()
                    rows_affected = c.rowcount
                    t_elapsed = round((time.perf_counter() - t_start) * 1000, 2)
                    log_debug("ADMIN_SQL_EXECUTE", f"⚡ SQL Konsolu Çalıştırıldı: {raw_sql[:200]}... (Etkilenen: {rows_affected}, Süre: {t_elapsed}ms)", seviye="WARNING")
                    return jsonify({
                        'success': True,
                        'is_select': False,
                        'rows_affected': rows_affected,
                        'message': f"Sorgu başarıyla çalıştırıldı ({rows_affected} satır etkilendi).",
                        'elapsed_ms': t_elapsed
                    })
    except Exception as e:
        logger.error(f"api_admin_database_execute_sql error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 400


@admin_bp.route('/api/admin/database/insert_row', methods=['POST'])
def api_admin_database_insert_row():
    """Seçilen tabloya yeni bir satır doğrudan ekler."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    data = request.get_json(silent=True) or {}
    table_name = str(data.get('table') or '').strip().lower()
    values = data.get('values') or {}

    if not table_name:
        return jsonify({'success': False, 'error': 'Tablo adı belirtilmelidir.'}), 400
    if not values or not isinstance(values, dict):
        return jsonify({'success': False, 'error': 'Eklenecek alanlar belirtilmelidir.'}), 400

    try:
        from core.database import get_sqlite_connection, DatabaseManager
        from core.state import _global_state

        with _global_state.db_write_lock:
            with DatabaseManager.get_instance().get_connection() as conn:
                c = conn.cursor()
                existing_tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()}
                if table_name not in existing_tables:
                    return jsonify({'success': False, 'error': f"Geçersiz tablo: {table_name}"}), 400

                valid_cols = {r[1] for r in c.execute(f"PRAGMA table_info([{table_name}])").fetchall()}
                insert_cols = []
                insert_vals = []
                placeholders = []
                for k, v in values.items():
                    if k in valid_cols and v is not None and str(v).strip() != '':
                        insert_cols.append(f"[{k}]")
                        insert_vals.append(v)
                        placeholders.append("?")

                if not insert_cols:
                    return jsonify({'success': False, 'error': 'Eklenecek geçerli kolon ve değer bulunamadı.'}), 400

                sql = f"INSERT INTO [{table_name}] ({', '.join(insert_cols)}) VALUES ({', '.join(placeholders)})"
                c.execute(sql, insert_vals)
                new_id = c.lastrowid
                conn.commit()

        log_debug("ADMIN_DB_INSERT", f"➕ Veritabanına Yeni Satır Eklendi: {table_name} [ID={new_id}]", seviye="INFO")
        return jsonify({
            'success': True,
            'message': f"'{table_name}' tablosuna yeni kayıt başarıyla eklendi (ID: {new_id}).",
            'id': new_id
        })
    except Exception as e:
        logger.error(f"api_admin_database_insert_row error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/database/truncate_table', methods=['POST'])
def api_admin_database_truncate_table():
    """Seçilen tablonun tüm kayıtlarını kalıcı olarak temizler."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    data = request.get_json(silent=True) or {}
    table_name = str(data.get('table') or '').strip().lower()

    protected_tables = {'sqlite_sequence', 'sqlite_master', 'bayiler', 'sistem_ayarlari'}
    if table_name in protected_tables:
        return jsonify({'success': False, 'error': f"'{table_name}' tablosu korumalıdır ve temizlenemez."}), 400

    try:
        from core.database import get_sqlite_connection, DatabaseManager
        from core.state import _global_state

        with _global_state.db_write_lock:
            with DatabaseManager.get_instance().get_connection() as conn:
                c = conn.cursor()
                existing_tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()}
                if table_name not in existing_tables:
                    return jsonify({'success': False, 'error': f"Geçersiz tablo: {table_name}"}), 400

                c.execute(f"DELETE FROM [{table_name}]")
                deleted_rows = c.rowcount
                conn.commit()
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

        log_debug("ADMIN_DB_TRUNCATE", f"🧹 Tablo Tamamen Temizlendi: {table_name} ({deleted_rows} satır silindi)", seviye="WARNING")
        return jsonify({
            'success': True,
            'message': f"'{table_name}' tablosu tamamen boşaltıldı ({deleted_rows} satır silindi).",
            'deleted_rows': deleted_rows
        })
    except Exception as e:
        logger.error(f"api_admin_database_truncate_table error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/database/vacuum', methods=['POST'])
def api_admin_database_vacuum():
    """Veritabanını sıkıştırır, boş sayfaları serbest bırakır ve DB boyutunu küçültür (VACUUM)."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    try:
        from core.database import get_sqlite_connection, DatabaseManager
        from core.state import _global_state

        db_path = os.path.abspath(DB_PATH)
        wal_path = f"{db_path}-wal"
        shm_path = f"{db_path}-shm"

        with _global_state.db_write_lock:
            with DatabaseManager.get_instance().get_connection() as conn:
                # 1. Bekleyen WAL kayıtlarını ana veritabanına yaz ve WAL dosyasını sıfırla
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                # 2. Silinen satırların B-Tree boş sayfalarını (freelist) işletim sistemine geri ver
                conn.execute("VACUUM")
                # 3. VACUUM sonrası oluşan logları sıfırla
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                # 4. SQLite sorgu planlayıcı ve istatistikleri optimize et
                conn.execute("PRAGMA optimize")

        db_size_bytes = os.path.getsize(db_path) if os.path.exists(db_path) else 0
        wal_size_bytes = os.path.getsize(wal_path) if os.path.exists(wal_path) else 0
        shm_size_bytes = os.path.getsize(shm_path) if os.path.exists(shm_path) else 0
        total_mb = round((db_size_bytes + wal_size_bytes + shm_size_bytes) / (1024 * 1024), 2)

        log_debug("ADMIN_DB_VACUUM", f"🧹 Veritabanı VACUUM tamamlandı, yeni fiziksel boyut: {total_mb} MB", seviye="INFO")
        return jsonify({
            'success': True,
            'message': f'Veritabanı boş alanları temizlendi ve disk alanı serbest bırakıldı. Yeni Boyut: {total_mb} MB',
            'new_total_mb': total_mb,
            'db_size_mb': round(db_size_bytes / (1024 * 1024), 2),
            'wal_size_mb': round(wal_size_bytes / (1024 * 1024), 2)
        })
    except Exception as e:
        logger.error(f"api_admin_database_vacuum error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/database/checkpoint', methods=['POST'])
def api_admin_database_checkpoint():
    """WAL dosyasını ana veritabanına yazar ve temizler (PRAGMA wal_checkpoint(TRUNCATE))."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    try:
        from core.database import get_sqlite_connection, DatabaseManager
        from core.state import _global_state

        with _global_state.db_write_lock:
            with DatabaseManager.get_instance().get_connection() as conn:
                res = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()

        log_debug("ADMIN_DB_CHECKPOINT", f"⚡ WAL Checkpoint tamamlandı: busy={res[0]}, log={res[1]}, checkpointed={res[2]}", seviye="INFO")
        return jsonify({
            'success': True,
            'message': 'WAL dosyası ana veritabanına aktarıldı ve sıfırlandı.',
            'checkpoint_result': {'busy': res[0], 'log': res[1], 'checkpointed': res[2]}
        })
    except Exception as e:
        logger.error(f"api_admin_database_checkpoint error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/database/tables', methods=['GET'])
def api_admin_database_tables():
    """Veritabanındaki tüm tabloları ve canlı satır sayılarını listeler."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    try:
        from core.database import get_sqlite_connection, DatabaseManager
        with DatabaseManager.get_instance().get_connection() as conn:
            c = conn.cursor()
            table_names = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name ASC").fetchall()]
            tables = []
            for t in table_names:
                try:
                    cnt = c.execute(f"SELECT COUNT(*) FROM [{t}]").fetchone()[0]
                except Exception:
                    cnt = 0
                tables.append({'name': t, 'count': cnt})

        return jsonify({'success': True, 'tables': tables})
    except Exception as e:
        logger.error(f"api_admin_database_tables error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/database/download_backup', methods=['GET'])
def api_admin_database_download_backup():
    """Canlı cikis_kayitlari.db dosyasını tarayıcıya yedek olarak indirir."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yönetici yetkisi gereklidir.'}), 401

    try:
        from flask import send_file
        now_tag = datetime.now().strftime('%Y%m%d_%H%M%S')
        return send_file(DB_PATH, as_attachment=True, download_name=f"cikis_kayitlari_backup_{now_tag}.db")
    except Exception as e:
        logger.error(f"api_admin_database_download_backup error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@admin_bp.route('/api/admin/diagnostics/tunnel_status', methods=['GET'])
def api_admin_diagnostics_tunnel_status():
    """Tünel ve süreç durumunu raporlar."""
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.'}), 401

    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    logs = {}
    for log_name in ['cloudflared_output.log', 'workers/cloudflared_output.log', 'TUNEL_BAGLANTI_ADRESI.txt', 'sunucu_adresi.txt']:
        lp = os.path.join(base_dir, log_name)
        if os.path.exists(lp):
            try:
                with open(lp, 'r', encoding='utf-8', errors='ignore') as f:
                    lines = f.readlines()
                    logs[log_name] = ''.join(lines[-30:])
            except Exception as e:
                logs[log_name] = f"Hata: {e}"
        else:
            logs[log_name] = "Mevcut değil"

    running_procs = []
    try:
        out = subprocess.check_output(['tasklist', '/FI', 'IMAGENAME eq cloudflared.exe', '/FO', 'CSV'], text=True, errors='ignore')
        running_procs = [l.strip() for l in out.splitlines() if 'cloudflared' in l.lower()]
    except Exception as e:
        running_procs = [f"Tasklist hata: {e}"]

    return jsonify({
        'success': True,
        'logs': logs,
        'running_procs': running_procs
    })


@admin_bp.route('/api/admin/device_audit_history', methods=['GET'])
def api_admin_device_audit_history():
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim'}), 403

    cihaz_id = request.args.get('cihaz_id', '').strip()
    bayi_kodu = request.args.get('bayi_kodu', '').strip()
    limit = min(int(request.args.get('limit', 100)), 500)

    conn = get_sqlite_connection(DB_PATH)
    c = conn.cursor()

    query = """
        SELECT id, tarih, cihaz_id, cihaz_adi, cihaz_turu, ip_adresi, bayi_kodu, kullanici_adi, rol, islem_tipi, aciklama, user_agent
        FROM cihaz_denetim_kayitlari
    """
    params = []
    conditions = []
    if cihaz_id:
        conditions.append("cihaz_id = ?")
        params.append(cihaz_id)
    if bayi_kodu:
        conditions.append("bayi_kodu = ?")
        params.append(bayi_kodu)

    if conditions:
        query += " WHERE " + " AND ".join(conditions)

    query += " ORDER BY id DESC LIMIT ?"
    params.append(limit)

    c.execute(query, tuple(params))
    rows = c.fetchall()
    conn.close()

    history = []
    for r in rows:
        history.append({
            'id': r[0],
            'tarih': r[1],
            'cihaz_id': r[2],
            'cihaz_adi': r[3],
            'cihaz_turu': r[4],
            'ip_adresi': r[5],
            'bayi_kodu': r[6],
            'kullanici_adi': r[7],
            'rol': r[8],
            'islem_tipi': r[9],
            'aciklama': r[10],
            'user_agent': r[11]
        })

    return jsonify({'success': True, 'records': history, 'count': len(history)})
