# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - KIMLIK VE OTURUM YONETIMI BLUEPRINT (AUTH BP)
Bayi girisi, admin girisi, logout, brute-force korumasi ve personel oturum sonlandirma.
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
import base64
import hmac
import hashlib
import secrets
import requests
import socket
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from flask import Blueprint, request, jsonify, render_template, redirect, make_response, send_file, current_app, session as flask_session

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

try:
    from core.constants import DB_PATH, BASE_DIR
except (ImportError, ModuleNotFoundError):
    BASE_DIR = _ROOT_DIR
    DB_PATH = os.path.join(BASE_DIR, 'cikis_kayitlari.db')
from core.crypto import (
    decrypt_credential, encrypt_credential, verify_admin_password,
    generate_admin_token, generate_mobile_session_token, LOCAL_SESSION_TOKEN
)
from core.state import _global_state
from services.auth_service import AuthService
from services.bkst_service import validate_bkst_login_response
from services.dealer_service import fetch_official_ministry_dealer_info, clean_dealer_name
from core.config import _is_server_host

logger = logging.getLogger("qr_compare.auth_bp")
auth_bp = Blueprint('auth_bp', __name__)
SSL_VERIFY = True
_app_bkst_synced = False
bkst_status = 'idle'
bkst_message = ''
bkst_online = None
bkst_fetched_count = 0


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
    except Exception as e_sym:
        logger.debug("AppState symbol retrieval failed for '%s': %s", name, e_sym)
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

_state_lock = _LockProxy('_state_lock')
_settings_mem_lock = _LockProxy('_settings_mem_lock')
_bkst_session_lock = _LockProxy('_bkst_session_lock')
_local_count_lock = _LockProxy('_local_count_lock')
_template_vars_lock = _LockProxy('_template_vars_lock')
_db_write_lock = _LockProxy('_db_write_lock')
_login_attempts_lock = _LockProxy('_login_attempts_lock')
_revoked_dealers_lock = _LockProxy('_revoked_dealers_lock')

_revoked_dealers = _SetProxy('_revoked_dealers')
_revoked_mobile_tokens = _SetProxy('_revoked_mobile_tokens')
_revoked_staff_dealers = _SetProxy('_revoked_staff_dealers')

_settings_mem_cache = _DictProxy('_settings_mem_cache')
_bkst_session_cache = _DictProxy('_bkst_session_cache')
_bkst_sessions_by_user = _DictProxy('_bkst_sessions_by_user')
_bkst_state_by_user = _DictProxy('_bkst_state_by_user')
_local_count_cache_by_user = _DictProxy('_local_count_cache_by_user')
_template_vars_cache = _DictProxy('_template_vars_cache')
_login_attempts = _DictProxy('_login_attempts')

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
# LOCAL_SESSION_TOKEN is imported directly from core.crypto
find_dealer_by_credential = lambda *a, **kw: _get_app_symbol('find_dealer_by_credential')(*a, **kw)
resolve_dealer_code = lambda *a, **kw: _get_app_symbol('resolve_dealer_code')(*a, **kw)
_auto_pull_exit_list_from_server = lambda *a, **kw: _get_app_symbol('_auto_pull_exit_list_from_server')(*a, **kw)
get_local_ip = lambda *a, **kw: _get_app_symbol('get_local_ip')(*a, **kw)


def _record_login_fail(ip: str):
    now_m = time.monotonic()
    with _login_attempts_lock:
        if not hasattr(api_system_login, '_fail_tracker'):
            api_system_login._fail_tracker = {}
        fails = [ts for ts in api_system_login._fail_tracker.get(ip, []) if now_m - ts < 300]
        fails.append(now_m)
        api_system_login._fail_tracker[ip] = fails


def _register_mobile_device_on_login(bayi_kodu: str, cihaz_id: str, cihaz_adi: str, ip: str, ua: str):
    """Mobil uygulama giriş yaptığında aktif_cihazlar tablosuna anında ONLINE olarak kaydeder."""
    if not bayi_kodu or not cihaz_id:
        return
    clean_name = (cihaz_adi or '').strip()
    if not clean_name or clean_name.startswith('Terminal'):
        clean_name = "📱 Mobil Uygulama (Android)"
    elif "📱" not in clean_name and "Mobil" not in clean_name:
        clean_name = f"📱 {clean_name}"
    dev_type = "📱 Mobil Uygulama (Android)"
    now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    try:
        with _db_write_lock:
            with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA busy_timeout=15000")
                c = conn.cursor()
                c.execute(
                    "SELECT id FROM aktif_cihazlar WHERE bayi_kodu = ? AND cihaz_id = ? ORDER BY son_gorulme DESC LIMIT 1",
                    (bayi_kodu, cihaz_id)
                )
                row = c.fetchone()
                if row:
                    c.execute("""
                        UPDATE aktif_cihazlar
                        SET cihaz_adi = ?, cihaz_turu = ?, ip_adresi = ?, user_agent = ?, aktif_sayfa = '📱 Mobil Kokpit', son_gorulme = ?, durum = 'ONLINE'
                        WHERE id = ?
                    """, (clean_name, dev_type, ip, ua, now_dt, row[0]))
                else:
                    c.execute("""
                        INSERT INTO aktif_cihazlar (bayi_kodu, cihaz_id, cihaz_adi, cihaz_turu, ip_adresi, user_agent, aktif_sayfa, son_gorulme, durum)
                        VALUES (?, ?, ?, ?, ?, ?, '📱 Mobil Kokpit', ?, 'ONLINE')
                    """, (bayi_kodu, cihaz_id, clean_name, dev_type, ip, ua, now_dt))
                conn.commit()
    except Exception as e_reg:
        logger.debug(f"Mobile login device register notice: {e_reg}")


@auth_bp.route('/api/system/login', methods=['POST'])
def api_system_login():
    from flask import session as flask_session
    with _state_lock:
        global _app_bkst_synced
        _app_bkst_synced = False

    data = request.json or {}
    username = str(data.get('username', '')).strip()
    password = str(data.get('password', '')).strip()
    address_id = str(data.get('address_id', '')).strip()
    req_cihaz_id = str(data.get('cihaz_id') or request.headers.get('X-Device-Id') or '').strip()
    req_cihaz_adi = str(data.get('cihaz_adi') or request.headers.get('X-Device-Name') or '').strip()
    req_ua = request.headers.get('User-Agent', '')
    client_ip = (request.headers.get('CF-Connecting-IP') or request.headers.get('X-Forwarded-For') or request.remote_addr or '127.0.0.1').split(',')[0].strip()
    is_https = request.is_secure or (request.headers.get('X-Forwarded-Proto', '').lower() == 'https')

    if not username or not password:
        # NEDEN: Eksik parametre ile gelen login isteklerinde HTTP standardı gereği 400 Bad Request dönülmelidir.
        return jsonify({'success': False, 'error': 'Kullanıcı adı ve şifre giriniz.'}), 400

    # ── 1. SÜPER YÖNETİCİ (ADMIN) GİRİŞİ KONTROLÜ ─────────────────────────
    admin_user = get_system_setting("admin_kullanici_adi", "admin")
    stored_admin_hash = get_system_setting("admin_sifre_hash", "")
    if not stored_admin_hash:
        # NEDEN: admin_sifre veya 'admin2026' duz metin fallback'i kaldirildi (Madde 10). Ilk kurulumda hash yoksa guvenli PBKDF2 hash'i uretilip saklanir.
        from core.crypto import hash_admin_password, create_initial_admin_password
        stored_admin_hash = hash_admin_password(create_initial_admin_password())
        set_system_setting("admin_sifre_hash", stored_admin_hash)

    # NEDEN: Türkçe büyük/küçük harf ('İ' -> 'i') normalizasyon hatasını önlemek için ASCII normalize NFKD kullanılır.
    import unicodedata
    def _norm_user(s: str) -> str:
        return unicodedata.normalize('NFKD', str(s or '').strip()).encode('ascii', 'ignore').decode().lower()

    is_admin_user_match = (_norm_user(username) == _norm_user(admin_user))
    if is_admin_user_match:
        client_ip_adm = (request.headers.get('CF-Connecting-IP') or request.headers.get('X-Forwarded-For') or request.remote_addr or '127.0.0.1').split(',')[0].strip()
        # NEDEN: Waitress 64-thread ortamında fail_list okuma ve yazma işlemlerinin yarış durumu (race condition) yaratmaması için _login_attempts_lock kullanılır.
        with _login_attempts_lock:
            now_mono = time.monotonic()
            if not hasattr(api_system_login, '_fail_tracker'):
                api_system_login._fail_tracker = {}
            fail_list = [ts for ts in api_system_login._fail_tracker.get(client_ip_adm, []) if now_mono - ts < 300]
            if len(fail_list) >= 5:
                return jsonify({
                    'success': False,
                    'error': '⛔ Çok fazla hatalı yönetici şifresi denemesi! Güvenlik kilidi: Lütfen 5 dakika bekleyiniz.'
                }), 429

        # NEDEN: Sabit parola fallback'i kaldirildi, yalnizca PBKDF2 hash dogrulamasi yapilir (Madde 10)
        is_valid_admin = verify_admin_password(password, stored_admin_hash)
        if is_valid_admin:
            # 🛡️ 2FA (Google / Microsoft Authenticator) Doğrulaması
            from services.two_factor_service import TwoFactorAuthService
            from services.auth_service import is_local_console_request

            tfa_service = TwoFactorAuthService()
            is_local_host_console = is_local_console_request() and _is_server_host()

            # Otomasyon / Deploy scripti geçerli X-Deploy-Secret başlığıyla geliyorsa 2FA gerektirmez
            dep_sec = request.headers.get('X-Deploy-Secret') or ''
            is_deploy_runner = False
            if dep_sec:
                import hmac, hashlib
                from flask import current_app
                expected_sig = hmac.new(current_app.secret_key.encode('utf-8'), b"OTA_REMOTE_DEPLOY_V1", hashlib.sha256).hexdigest()
                if hmac.compare_digest(dep_sec, expected_sig):
                    is_deploy_runner = True

            # 🚨 SIFIR GÜVEN (ZERO TRUST): İstemci cihazlarda veya uzak bağlantılarda 2FA ASLA ATLANAMAZ (ZORUNLUDUR)
            is_client_or_remote = not is_local_host_console
            requires_2fa_check = (not is_deploy_runner) and (is_client_or_remote or tfa_service.is_2fa_enabled())

            if requires_2fa_check:
                # 2FA henüz aktif edilmemişse veya gizli anahtar kurulmamışsa:
                if not tfa_service.is_2fa_enabled() or not tfa_service.has_secret():
                    if is_client_or_remote:
                        return jsonify({
                            'success': False,
                            'error': '⛔ Güvenlik Engeli: İstemci cihazlardan Yönetici (Admin) girişine yalnızca 2FA (İki Adımlı Doğrulama) aktifken izin verilir. Lütfen önce sunucu cihazından Admin paneline girerek 2FA kurulumunu (QR Kod eşleştirmesini) tamamlayınız.'
                        }), 403
                    # Sunucu ana konsolunda henüz 2FA kurulmamışsa admin doğrudan girebilir ve admin panelinden kurulum yapabilir
                else:
                    req_totp = str(data.get('totp_code') or request.headers.get('X-TOTP-Code') or '').strip()
                    if not req_totp:
                        return jsonify({
                            'success': False,
                            'requires_2fa': True,
                            'message': '🛡️ 2FA Doğrulama Kodu Gerekli: Authenticator uygulamanızdaki 6 haneli kodu giriniz.'
                        }), 200
                    if not tfa_service.verify_code(req_totp):
                        return jsonify({
                            'success': False,
                            'requires_2fa': True,
                            'error': '❌ 2FA Doğrulama Kodu hatalı veya süresi dolmuş. Lütfen tekrar deneyiniz.'
                        }), 401

            with _login_attempts_lock:
                api_system_login._fail_tracker.pop(client_ip_adm, None)
            flask_session.clear()
            flask_session['is_admin'] = True
            flask_session['admin_user'] = username
            flask_session.permanent = True
            adm_tok = generate_admin_token(username)
            _adm_cid = str((request.is_json and request.json and request.json.get('cihaz_id')) or request.cookies.get('bkst_device_id') or request.headers.get('X-Device-Id') or '').strip()
            pc_host_login = socket.gethostname() or ''
            if _adm_cid:
                AuthService.get_instance().unrevoke_device_session(_adm_cid)
            if pc_host_login:
                AuthService.get_instance().unrevoke_device_session(f"pc_{pc_host_login}")
            try:
                with sqlite3.connect(DB_PATH, timeout=3.0) as _conn_adm_off:
                    if _adm_cid:
                        _conn_adm_off.execute("DELETE FROM aktif_cihazlar WHERE cihaz_id = ?", (_adm_cid,))
                    if pc_host_login:
                        _conn_adm_off.execute("DELETE FROM aktif_cihazlar WHERE cihaz_id = ? OR cihaz_adi LIKE ?", (f"pc_{pc_host_login}", f"%{pc_host_login}%"))
                    _conn_adm_off.commit()
            except Exception as e_adm_off:
                logger.debug(f"Admin girişinde eski cihaz temizlenemedi: {e_adm_off}")
            log_debug("SISTEM_GIRIS", "👑 Yönetici (Admin) Girişi Başarılı", detay=f"Kullanıcı: {username}", seviye="INFO")
            is_https = request.is_secure or (request.headers.get('X-Forwarded-Proto', '').lower() == 'https')
            mob_adm_tok = generate_mobile_session_token({
                'role': 'admin',
                'is_admin': True,
                'username': username,
                'user_name': 'Sistem Yöneticisi'
            })
            resp = make_response(jsonify({
                'success': True,
                'is_admin': True,
                'role': 'admin',
                'user_name': 'Sistem Yöneticisi',
                'admin_token': adm_tok,
                'mobile_session_token': mob_adm_tok,
                'token': LOCAL_SESSION_TOKEN,
                'redirect': '/admin',
                'message': '👑 Yönetici Girişi Başarılı! Yönetim Paneline yönlendiriliyorsunuz...'
            }))
            # NEDEN: Guvenlik icin token cerezleri httponly=True olarak set edilir (Madde 6)
            # Admin oturumu asla kalıcı olamaz: tarayıcı kapatıldığında otomatik silinir
            flask_session.permanent = False
            resp.set_cookie('bkst_admin_token', adm_tok, max_age=None, expires=None, path='/', httponly=True, samesite='Lax', secure=is_https)
            resp.set_cookie('local_session_token', LOCAL_SESSION_TOKEN, max_age=30*86400, path='/', httponly=True, samesite='Lax', secure=is_https)
            return resp
        else:
            with _login_attempts_lock:
                now_mono = time.monotonic()
                fail_list = [ts for ts in api_system_login._fail_tracker.get(client_ip_adm, []) if now_mono - ts < 300]
                fail_list.append(now_mono)
                api_system_login._fail_tracker[client_ip_adm] = fail_list
            log_debug("GUVENLIK_DENETIM", "⚠️ Hatalı Yönetici (Admin) Şifre Denemesi", detay=f"IP: {client_ip_adm}, Kullanıcı: {username}", seviye="WARNING")
            return jsonify({
                'success': False,
                'error': '❌ Yönetici (Admin) şifresi hatalı!'
            }), 401

    # NEDEN: Bayi girisine IP ve kullanici bazli hiz sinirlama (Madde 13 - 5 denemede 5 dk kilit)
    client_ip_dlr = (request.headers.get('CF-Connecting-IP') or request.headers.get('X-Forwarded-For') or request.remote_addr or '127.0.0.1').split(',')[0].strip()
    rate_key_dlr = f"{client_ip_dlr}_{username}"
    with _login_attempts_lock:
        now_mono = time.monotonic()
        if not hasattr(api_system_login, '_dealer_fail_tracker'):
            api_system_login._dealer_fail_tracker = {}
        dlr_fails = [ts for ts in api_system_login._dealer_fail_tracker.get(rate_key_dlr, []) if now_mono - ts < 300]
        if len(dlr_fails) >= 5:
            return jsonify({
                'success': False,
                'error': '⛔ Çok fazla hatalı bayi girişi denemesi! Güvenlik kilidi: Lütfen 5 dakika bekleyiniz.'
            }), 429

    enc_u = encrypt_credential(username)
    enc_p = encrypt_credential(password)
    now_dt_b = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    # ── 1. ÖNCELİKLİ SUNUCU / VERİTABANI YETKİ KONTROLÜ ──
    b_row = find_dealer_by_credential(username, address_id)

    # NEDEN: find_dealer_by_credential() indeks 7'de test_modu taşır, indeks 6 şifreli kullanıcı adı stringidir; test modu tespiti en başta ve doğru indeksle yapılmalıdır.
    is_test_dealer = bool(b_row[7] if b_row and len(b_row) > 7 else 0) or (bool(b_row) and b_row[1] in ('bayi_test', 'bayi_perf_test'))

    # 🛡️ Eğer bayi sistemde kayıtlı ve durumu AKTİF ise:
    # NEDEN: Login sırasında veritabanından silinen_bayiler temizliği yapılmamalıdır (yalnızca admin panelinde yapılır); login anında yalnızca bellek içi _revoked_dealers seti temizlenir.
    if b_row and str(b_row[2] or '').upper().strip() == 'AKTIF':
        # ⏱️ Deneme Sürümü / Lisans Bitiş Tarihi Kontrolü
        if len(b_row) > 8:
            b_lisans_bitis = str(b_row[8] or '').strip()
            if b_lisans_bitis and b_lisans_bitis not in ('SURESIS', 'LIMITSIZ', '-'):
                today_str = datetime.now().strftime('%Y-%m-%d')
                if b_lisans_bitis < today_str:
                    return jsonify({
                        'success': False,
                        'unauthorized': True,
                        'error': f'⛔ Deneme süreniz / Lisans yetkiniz {b_lisans_bitis} tarihinde sona ermiştir! Sisteme erişim sağlamak için lütfen sistem yöneticisi ile iletişime geçiniz.'
                    }), 403

        b_kod_clean = str(b_row[1] or '')
        with _revoked_dealers_lock:
            _revoked_dealers.discard(username)
            if b_kod_clean:
                _revoked_dealers.discard(b_kod_clean)
    else:
        # Bayi aktif değilse veya sistemde kayıtlı değilse: SİLİNMİŞ / ERİŞİMİ KAPATILMIŞ BAYİ KONTROLÜ
        try:
            conn_sil = sqlite3.connect(DB_PATH, timeout=5.0)
            c_sil = conn_sil.cursor()
            c_sil.execute("CREATE TABLE IF NOT EXISTS silinen_bayiler (id INTEGER PRIMARY KEY AUTOINCREMENT, bayi_kodu TEXT, tc_no TEXT, silinme_tarihi TEXT)")
            sil_row = c_sil.execute("SELECT id FROM silinen_bayiler WHERE tc_no = ? OR bayi_kodu = ?", (username, username)).fetchone()
            conn_sil.close()
            if sil_row:
                with _revoked_dealers_lock:
                    _revoked_dealers.add(username)
                return jsonify({
                    'success': False,
                    'unauthorized': True,
                    'error': '⛔ Bayilik erişim yetkiniz sonlandırılmıştır! Bu bilgilerle sisteme giriş yapılamaz. Lütfen sistem yöneticisiyle iletişime geçiniz.'
                })
        except Exception as _ignored_err:
            logger.debug(f"Suppressed notice: {_ignored_err}")
    user_name = clean_user_name(b_row[3]) if (b_row and b_row[3] and not clean_user_name(b_row[3]).isdigit()) else username
    u_mask = ("***" + str(username)[-4:]) if len(str(username)) >= 4 else "***"
    logger.info(f"Bayi kimlik doğrulama isteği: username={u_mask}, kayıt={'MEVCUT' if b_row else 'YENI'}")

    # ⚡ HIZLI GİRİŞ (FAST-PATH LOGIN):
    # NEDEN: Hızlı giriş (fast-path) çevrimdışı modda, Bakanlık erişimi yokken veya sunucuda/mobil uygulamada kayıtlı aktif bayi için anında yanıt verir.
    is_offline_req = bool(data.get('offline_mode') or request.args.get('offline') or not is_internet_available(timeout=0.8))
    is_ministry_applicable = bool(username.isdigit() and len(username) == 11 and not is_test_dealer)
    if b_row and str(b_row[2] or '').upper().strip() == 'AKTIF' and (is_offline_req or not is_ministry_applicable or req_cihaz_id.startswith('mob_') or _is_server_host()):
        b_id = b_row[0]
        b_kodu_sess = b_row[1]
        b_ad = b_row[3]
        b_sifre_kayitli = b_row[4]
        b_gln_kayitli = b_row[5] or address_id or ""
        dec_saved_p = (decrypt_credential(b_sifre_kayitli) or "").strip()

        # NEDEN: Yetkisi sonlandırılmış bayilerin DB gecikmelerinde fast-path üzerinden sisteme sızmasını önlemek için revoke seti kontrol edilir.
        with _revoked_dealers_lock:
            if b_kodu_sess in _revoked_dealers or username in _revoked_dealers:
                return jsonify({
                    'success': False,
                    'unauthorized': True,
                    'error': '⛔ Bayilik erişim yetkiniz sonlandırılmıştır! Lütfen sistem yöneticisiyle iletişime geçiniz.'
                }), 403

        if dec_saved_p and password.strip() == dec_saved_p:
            effective_name = clean_user_name(b_ad) or clean_user_name(user_name) or username
            effective_gln = b_gln_kayitli or address_id or "OFFLINE"

            # NEDEN: Önceki bayinin bakanlık oturumunun yeni bayiye sızmasını (cross-tenant leak) engellemek için cache sıfırlanmalıdır.
            with _bkst_session_lock:
                _bkst_session_cache.update({"session": None, "gln": None, "token2": None, "ts": 0})

            # NEDEN: Yeni giriş yapan bayinin bilgilerinin şablonlara anında yansıması için template önbelleği geçersiz kılınmalıdır.
            with _template_vars_lock:
                _template_vars_cache['expires_at'] = 0

            with _db_write_lock:
                conn_b = sqlite3.connect(DB_PATH, timeout=30.0)
                try:
                    conn_b.execute("PRAGMA journal_mode=WAL")
                    conn_b.execute("PRAGMA busy_timeout=30000")
                    c_b = conn_b.cursor()
                    if not (req_cihaz_id.startswith('mob_') and _is_server_host()):
                        for k, v in [("bkst_kullanici_adi", enc_u), ("bkst_sifre", enc_p), ("bkst_adres_id", effective_gln), ("bkst_kullanici_isim", effective_name), ("active_bayi_kodu", b_kodu_sess)]:
                            c_b.execute("""
                                INSERT INTO sistem_ayarlari (anahtar, deger, guncelleme_tarihi)
                                VALUES (?, ?, ?)
                                ON CONFLICT(anahtar) DO UPDATE SET
                                deger = excluded.deger,
                                guncelleme_tarihi = excluded.guncelleme_tarihi
                            """, (k, str(v or ''), now_dt_b))
                    c_b.execute("UPDATE bayiler SET son_senkronizasyon = ? WHERE id = ?", (now_dt_b, b_id))
                    conn_b.commit()
                finally:
                    conn_b.close()

            with _settings_mem_lock:
                _settings_mem_cache.clear()

            flask_session['dealer_logged_in'] = True
            flask_session['dealer_username'] = username
            flask_session['dealer_name'] = effective_name
            flask_session['dealer_gln'] = effective_gln
            flask_session['active_bayi_kodu'] = b_kodu_sess
            flask_session['offline_mode'] = is_test_dealer
            # NEDEN: Fast-path'te Bakanlık API çağrılmadığı için ministry_connected False olmalıdır.
            flask_session['ministry_connected'] = False
            flask_session.permanent = True

            with _revoked_dealers_lock:
                # NEDEN: encrypt_credential rastgele IV ürettiği için discard(enc_u) no-op'tur; in-memory sette yalnızca plaintext değerler tutulur.
                _revoked_dealers.discard(b_kodu_sess)
                _revoked_dealers.discard(username)

            cid_login = str((request.is_json and request.json and request.json.get('cihaz_id')) or request.cookies.get('bkst_device_id') or '').strip()
            if cid_login:
                AuthService.get_instance().unrevoke_device_session(cid_login)

            cred_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bakanlik_giris_bilgileri.txt")
            if os.path.exists(cred_file):
                try:
                    os.remove(cred_file)
                except Exception as _remove_err:
                    logger.warning("Failed to remove plaintext credential file %s: %s", cred_file, _remove_err)

            # Arka planda sunucu senkronizasyonunu ve stok çekimini başlat (kullanıcıyı asla bekletmez)
            def _bg_fast_login_sync(b_kod, u_name, p_word, g_no, d_name):
                try:
                    m_url = get_merkez_sunucu_url(force_refresh=False)
                    if not m_url:
                        return
                    import requests
                    loc_ip_login = get_local_ip()
                    pc_host_login = socket.gethostname() or 'PC'
                    requests.post(
                        f"{m_url.rstrip('/')}/api/sync/push",
                        json={"bayi_kodu": b_kod, "bkst_kullanici": u_name, "bkst_sifre": p_word, "gln_no": g_no, "bayi_adi": d_name, "cihaz_id": cid_login or f"pc_{pc_host_login}"},
                        timeout=5.0
                    )
                    requests.post(
                        f"{m_url.rstrip('/')}/api/sync/rev",
                        json={"bayi_kodu": b_kod, "bkst_kullanici": u_name, "bkst_sifre": p_word, "cihaz_id": cid_login or f"pc_{pc_host_login}", "cihaz_adi": f"Windows PC ({pc_host_login} - {loc_ip_login})", "cihaz_turu": "Windows PC", "ip_adresi": loc_ip_login, "unrevoke": True, "is_login": True},
                        timeout=3.5
                    )
                    _auto_pull_exit_list_from_server(m_url, b_kod, u_name, p_word)
                except Exception as _bg_err:
                    logger.debug(f"Fast login background sync notice: {_bg_err}")
            if req_cihaz_id.startswith('mob_'):
                _register_mobile_device_on_login(b_kodu_sess, req_cihaz_id, req_cihaz_adi, client_ip_dlr, req_ua)
            elif not _is_server_host():
                threading.Thread(target=_bg_fast_login_sync, args=(b_kodu_sess, username, password, effective_gln, effective_name), daemon=True).start()

            log_debug("SISTEM_GIRIS", f"⚡ Hızlı Bayi Girişi Onaylandı ({b_kodu_sess})", detay=f"Bayi: {effective_name}", seviye="INFO", bayi_kodu=b_kodu_sess)
            mob_sess_tok = generate_mobile_session_token({
                'role': 'bayi',
                'bayi_kodu': b_kodu_sess,
                'username': username,
                'user_name': effective_name,
                'gln': effective_gln
            })
            resp_dealer = make_response(jsonify({
                'success': True,
                'role': 'bayi',
                'bayi_kodu': b_kodu_sess,
                'gln': effective_gln,
                'username': username,
                'offline_mode': is_test_dealer,
                'ministry_connected': False,
                'message': 'Giriş başarılı. Hoş geldiniz.',
                'user_name': effective_name,
                'mobile_session_token': mob_sess_tok,
                'token': LOCAL_SESSION_TOKEN
            }))
            resp_dealer.set_cookie('bkst_dealer_remember', f"{b_kodu_sess}:{username}", max_age=90*86400, path='/', httponly=True, samesite='Lax', secure=is_https)
            return resp_dealer

    # Eğer merkez sunucu tanımlıysa ve bayi veritabanında varsa durumunu anında teyit et
    merkez_url = get_system_setting("merkez_sunucu_url", "")
    cfg_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sunucu_adresi.txt")
    if not merkez_url and os.path.exists(cfg_file):
        try:
            with open(cfg_file, "r", encoding="utf-8") as f_u:
                merkez_url = f_u.read().strip()
        except Exception as _ignored_err:
            logger.debug(f"Suppressed notice: {_ignored_err}")
    remote_auth_success = False
    remote_auth_error = ""
    srv_test = 0
    srv_kodu = ""
    srv_gln = address_id or ""
    if merkez_url and not _is_server_host():
        try:
            import requests
            req_b_kodu = b_row[1] if b_row else ""
            # NEDEN: Yeni kurulumda yerel kayit yok; sunucu kapisi (app_factory) bos bayi_kodu'nu reddettigi icin
            # yer tutucu gonderilir. Sunucu once kullanici adi+sifre ile eslestirir, bayi_kodu yalniz yedek aramadir.
            req_gln = (b_row[5] if b_row else address_id) or ""
            r_stat = requests.post(
                f"{merkez_url.rstrip('/')}/api/sync/dealer_status",
                json={"username": username, "password": password, "gln": req_gln, "bayi_kodu": req_b_kodu or "yeni_kurulum", "bayi_adi": user_name},
                timeout=4.0
            )
            if r_stat.status_code == 200:
                js_stat = r_stat.json()
                if js_stat.get('success') and js_stat.get('bayi_kodu'):
                    remote_auth_success = True
                    b_durum_fresh = str(js_stat.get('durum') or 'AKTIF').upper().strip()
                    srv_kodu = str(js_stat.get('bayi_kodu')).strip()
                    srv_adi = clean_user_name(str(js_stat.get('bayi_adi') or user_name).strip())
                    srv_test = 1 if js_stat.get('test_modu') else 0
                    srv_gln = js_stat.get('gln_no') or req_gln
                    if srv_adi and not srv_adi.isdigit():
                        user_name = srv_adi
                    else:
                        srv_adi = user_name
                    # İstemci kendi yerel DB'sine şifreyi sızdırmaz; sadece bayi yetki durumunu ve test modunu eşitler
                    with sqlite3.connect(DB_PATH, timeout=10.0) as conn_up:
                        conn_up.execute("PRAGMA journal_mode=WAL")
                        c_up = conn_up.cursor()
                        if b_row:
                            c_up.execute("""
                                UPDATE bayiler SET durum = ?, bayi_kodu = ?, bayi_adi = ?, gln_no = ?, test_modu = ?
                                WHERE id = ? OR bayi_kodu = ? OR bkst_kullanici = ? OR bkst_kullanici = ?
                            """, (b_durum_fresh, srv_kodu, user_name, srv_gln, srv_test, b_row[0], b_row[1], enc_u, username))
                        else:
                            c_up.execute("""
                                INSERT INTO bayiler (bayi_kodu, bayi_adi, durum, bkst_kullanici, gln_no, test_modu, son_senkronizasyon, eklenme_tarihi)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """, (srv_kodu, user_name, b_durum_fresh, enc_u, srv_gln, srv_test, now_dt_b, now_dt_b))
                        conn_up.commit()
                    b_row = (b_row[0] if b_row else 1, srv_kodu, b_durum_fresh, user_name, "", srv_gln, enc_u, srv_test)
            elif r_stat.status_code in (401, 403):
                js_stat = r_stat.json() if r_stat.text else {}
                remote_auth_error = js_stat.get('error') or "❌ Giriş Başarısız: Girdiğiniz şifre hatalı!"
        except Exception as e_st:
            logger.warning(f"Dealer status remote sync notice: {e_st}")

    # Eğer bayi sistemde kayıtlıysa ve yetkisi PASİF / ASKIYA ALINDI ise derhal reddet!
    if b_row:
        b_durum_norm = str(b_row[2] or '').upper().strip()
        if b_durum_norm == 'OFFLINE_GIRIS':
            # NEDEN: İnternetsiz ilk girişte oluşan OFFLINE_GIRIS statüsü login'i bloke etmemeli; internet varken sunucu/Bakanlık akışına devam edebilmelidir.
            pass
        elif b_durum_norm in ('ASKIYA_ALINDI', 'PASIF'):
            with _revoked_dealers_lock:
                _revoked_dealers.add(b_row[1])
                _revoked_dealers.add(username)
            log_debug("ERISIM_ENGELI", f"⛔ Yetkisi Durdurulmuş Bayi Girişi ({b_row[1]})", detay=f"Bayi: {b_row[3]}", seviye="UYARI")
            return jsonify({
                'success': False,
                'unauthorized': True,
                'error': '⛔ Uygulama yetkiniz bulunmamaktadır! Yetkiniz sonlandırılmıştır. Yetki verilene kadar bu bilgilerle giriş yapılamaz. Lütfen sistem yöneticisiyle iletişime geçiniz.'
            }), 403
        elif b_durum_norm == 'ONAY_BEKLIYOR':
            log_debug("ONAY_BEKLEYEN_GIRIS", f"⏳ Onay Bekleyen Bayi Girişi ({b_row[1]})", detay=f"Bayi: {b_row[3]}", seviye="INFO")
            return jsonify({
                'success': False,
                'unauthorized': True,
                'error': '⏳ Uygulama yetkiniz henüz onaylanmamıştır! Yetki verilene kadar bu bilgilerle giriş yapılamaz. Lütfen sistem yöneticisiyle iletişime geçiniz.'
            }), 403

    # NEDEN: find_dealer_by_credential şemasında test_modu indeks 7'dedir; indeks 6 şifreli kullanıcı adı stringidir.
    is_test_dealer = bool(b_row[7] if b_row and len(b_row) > 7 else 0) or (bool(b_row) and b_row[1] in ('bayi_test', 'bayi_perf_test'))

    if remote_auth_error:
        # Eğer gerçek bir bayi ise (11 haneli TC ve test bayisi değil), Bakanlık doğrulamasına izin ver.
        # Çünkü merkez sunucudaki yerel şifre anahtar farkından dolayı eşleşmemiş olabilir, asıl otorite Bakanlık'tır.
        if not (username.isdigit() and len(username) == 11 and not is_test_dealer):
            return jsonify({
                'success': False,
                'error': remote_auth_error
            }), 401

    # ── 1.5. TEST BAYİSİ İÇİN MERKEZ SUNUCU ONAYI (ŞİFRE SIZDIRMADAN MERKEZİ DOĞRULAMA) ──
    if remote_auth_success and is_test_dealer:
        effective_name = user_name or username
        effective_gln = srv_gln or address_id or "TEST"
        effective_code = srv_kodu or (b_row[1] if b_row else 'bayi_1')
        with sqlite3.connect(DB_PATH, timeout=30.0) as conn_b:
            conn_b.execute("PRAGMA journal_mode=WAL")
            conn_b.execute("PRAGMA busy_timeout=30000")
            c_b = conn_b.cursor()
            for k, v in [("bkst_kullanici_adi", enc_u), ("bkst_sifre", enc_p), ("bkst_adres_id", effective_gln), ("bkst_kullanici_isim", effective_name), ("active_bayi_kodu", effective_code)]:
                c_b.execute("""
                    INSERT INTO sistem_ayarlari (anahtar, deger, guncelleme_tarihi)
                    VALUES (?, ?, ?)
                    ON CONFLICT(anahtar) DO UPDATE SET
                    deger = excluded.deger,
                    guncelleme_tarihi = excluded.guncelleme_tarihi
                """, (k, str(v or ''), now_dt_b))
            conn_b.commit()

        with _settings_mem_lock:
            _settings_mem_cache.clear()

        flask_session['dealer_logged_in'] = True
        flask_session['dealer_username'] = username
        flask_session['dealer_name'] = effective_name
        flask_session['dealer_gln'] = effective_gln
        flask_session['active_bayi_kodu'] = effective_code
        flask_session['offline_mode'] = True
        flask_session['ministry_connected'] = False
        flask_session.permanent = True

        if req_cihaz_id.startswith('mob_'):
            _register_mobile_device_on_login(effective_code, req_cihaz_id, req_cihaz_adi, client_ip_dlr, req_ua)
        log_debug("SISTEM_GIRIS", f"🧪 Test Bayisi Girişi Onaylandı: {effective_code}", detay=f"Bayi: {effective_name}, Merkez sunucu yetki onayı ile açıldı.", seviye="INFO")
        mob_sess_tok = generate_mobile_session_token({
            'role': 'bayi',
            'bayi_kodu': effective_code,
            'username': username,
            'user_name': effective_name,
            'gln': effective_gln
        })

        return jsonify({
            'success': True,
            'role': 'bayi',
            'bayi_kodu': effective_code,
            'gln': effective_gln,
            'username': username,
            'offline_mode': True,
            'ministry_connected': False,
            'message': '🟢 Test Modu Aktif: Sisteme başarıyla giriş yapıldı.',
            'user_name': effective_name,
            'mobile_session_token': mob_sess_tok,
            'token': LOCAL_SESSION_TOKEN
        })

    # ── 2. BAKANLIK SİSTEMİNE (BKST) BAĞLANTI DENEMESİ ──
    ministry_success = False
    ministry_http_reached = False
    if not is_test_dealer:
        try:
            import requests
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

            session = requests.Session()
            session.headers.update({
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Accept": "*/*",
                "X-Requested-With": "XMLHttpRequest"
            })

            r_home = session.get("https://bkst.tarbil.gov.tr/", verify=SSL_VERIFY, timeout=(3.0, 5.0))
            token_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_home.text)
            token1 = token_match.group(1) if token_match else ""

            login_payload = {"tcNo": username, "sifre": password, "__RequestVerificationToken": token1}
            res_login = session.post("https://bkst.tarbil.gov.tr/UserOperation/GetUserInf", data=login_payload, verify=SSL_VERIFY, timeout=(3.0, 6.0))
            if res_login.status_code == 200:
                ministry_http_reached = True

            is_login_valid, _, resp_jdata = validate_bkst_login_response(res_login.text, res_login.status_code)
            if is_login_valid:
                ministry_success = True
                try:
                    jdata = res_login.json()
                    if isinstance(jdata, dict):
                        fetched_name = jdata.get("NameSurname") or jdata.get("UserName") or jdata.get("Name")
                        if fetched_name:
                            user_name = fetched_name
                except Exception as _ignored_err:
                    logger.debug(f"Suppressed notice: {_ignored_err}")

                # 🏛️ Bakanlıktan Resmi Bayi Ünvanını ve GLN Bilgisini Kesintisiz Çek (İsim Doğruluğu Garantisi)
                try:
                    r_stock = session.get("https://bkst.tarbil.gov.tr/Main/StockList", verify=SSL_VERIFY, timeout=(3.0, 5.0))
                    token2_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_stock.text)
                    token2 = token2_match.group(1) if token2_match else token1

                    for f_type in ["0", "1", "2"]:
                        r_gln = session.post("https://bkst.tarbil.gov.tr/Partial/GetGLN", data={"FirmType": f_type, "__RequestVerificationToken": token2}, verify=SSL_VERIFY, timeout=(3.0, 5.0))
                        if r_gln.status_code == 200:
                            gln_data = r_gln.json()
                            if isinstance(gln_data, list) and len(gln_data) > 0:
                                val_gln = str(gln_data[0].get("Value") or "").strip()
                                raw_text = str(gln_data[0].get("Text") or "").strip()
                                if val_gln:
                                    address_id = val_gln
                                if raw_text:
                                    clean_name = clean_dealer_name(raw_text)
                                    if clean_name and not clean_name.isdigit():
                                        user_name = clean_name
                                        break
                except Exception as _ignored_err:
                    logger.debug(f"Ministry GetGLN refresh notice: {_ignored_err}")

                if not address_id and b_row and b_row[5]:
                    address_id = str(b_row[5]).strip()
        except Exception as e_min:
            logger.warning(f"Ministry connection check notice: {e_min}")
            ministry_success = False

    # ── 3. GİRİŞ SONUÇ DEĞERLENDİRMESİ ──
    if ministry_success:
        # ✅ Bakanlık Doğrulaması Başarılı (Normal Online Prosedür)
        user_name = clean_user_name(user_name)
        if b_row and b_row[3] and (not user_name or user_name.isdigit()):
            saved_clean_name = clean_user_name(b_row[3])
            if saved_clean_name and not saved_clean_name.isdigit():
                user_name = saved_clean_name

        with sqlite3.connect(DB_PATH, timeout=30.0) as conn_b:
            conn_b.execute("PRAGMA journal_mode=WAL")
            conn_b.execute("PRAGMA busy_timeout=30000")
            c_b = conn_b.cursor()

            for k, v in [("bkst_kullanici_adi", enc_u), ("bkst_sifre", enc_p), ("bkst_adres_id", address_id), ("bkst_kullanici_isim", user_name), ("active_bayi_kodu", b_kodu_sess if "b_kodu_sess" in locals() and b_kodu_sess else (b_row[1] if b_row else "bayi_1"))]:
                c_b.execute("""
                    INSERT INTO sistem_ayarlari (anahtar, deger, guncelleme_tarihi)
                    VALUES (?, ?, ?)
                    ON CONFLICT(anahtar) DO UPDATE SET
                    deger = excluded.deger,
                    guncelleme_tarihi = excluded.guncelleme_tarihi
                """, (k, str(v or ''), now_dt_b))

            if not b_row and address_id:
                b_row = find_dealer_by_credential(username, address_id)
                if not b_row:
                    row_chk = c_b.execute("""
                        SELECT id, bayi_kodu, durum, bayi_adi, bkst_sifre, gln_no, bkst_kullanici, COALESCE(test_modu, 0)
                        FROM bayiler 
                        WHERE gln_no = ? AND gln_no != ''
                        ORDER BY (CASE WHEN UPPER(COALESCE(durum, '')) = 'AKTIF' THEN 0 ELSE 1 END) ASC
                        LIMIT 1
                    """, (address_id,)).fetchone()
                    if row_chk:
                        b_row = (row_chk[0], row_chk[1], row_chk[2], row_chk[3], row_chk[4], row_chk[5], row_chk[7])

            if b_row and str(b_row[2] or '').upper().strip() != 'AKTIF':
                b_durum_norm = str(b_row[2] or '').upper().strip()
                if b_durum_norm == 'OFFLINE_GIRIS':
                    # NEDEN: OFFLINE_GIRIS statüsündeki bayi Bakanlık tarafından onaylandığı için engellenmez; durumu AKTIF yapılır.
                    pass
                elif b_durum_norm in ('ASKIYA_ALINDI', 'PASIF'):
                    return jsonify({
                        'success': False,
                        'unauthorized': True,
                        'error': '⛔ Uygulama yetkiniz bulunmamaktadır! Yetkiniz sonlandırılmıştır. Yetki verilene kadar bu bilgilerle giriş yapılamaz. Lütfen sistem yöneticisiyle iletişime geçiniz.'
                    }), 403
                else:
                    return jsonify({
                        'success': False,
                        'unauthorized': True,
                        'error': '⏳ Uygulama yetkiniz henüz onaylanmamıştır! Yetki verilene kadar bu bilgilerle giriş yapılamaz. Lütfen sistem yöneticisiyle iletişime geçiniz.'
                    }), 403

            if not b_row:
                _record_login_fail(client_ip)
                log_debug("BASARISIZ_GIRIS", "Kayıtsız Bayi Giriş Denemesi", detay=f"TC: {username} için sistemde kayıtlı bayi profili bulunamadı.", seviye="UYARI")
                return jsonify({
                    'success': False,
                    'error': '❌ Kullanıcı adı veya şifre hatalı! Henüz kayıtlı bir bayiliğiniz yoksa lütfen "Kayıt Ol" sayfasından başvuru yapınız.'
                }), 401

            # ⏱️ Deneme Sürümü / Lisans Bitiş Tarihi Kontrolü
            c_lic = c_b.execute("SELECT COALESCE(lisans_bitis_tarihi, '') FROM bayiler WHERE id = ?", (b_row[0],)).fetchone()
            b_lisans_bitis = str(c_lic[0] or '').strip() if c_lic else ''
            if b_lisans_bitis and b_lisans_bitis not in ('SURESIS', 'LIMITSIZ', '-'):
                today_str = datetime.now().strftime('%Y-%m-%d')
                if b_lisans_bitis < today_str:
                    return jsonify({
                        'success': False,
                        'unauthorized': True,
                        'error': f'⛔ Deneme süreniz / Lisans yetkiniz {b_lisans_bitis} tarihinde sona ermiştir! Sisteme erişim sağlamak için lütfen sistem yöneticisi ile iletişime geçiniz.'
                    }), 403

            b_id, b_kodu_sess, b_durum, b_ad = b_row[:4]
            c_b.execute("""
                UPDATE bayiler 
                SET bayi_adi = ?, bkst_kullanici = ?, bkst_sifre = ?, gln_no = ?, son_senkronizasyon = ?, durum = 'AKTIF'
                WHERE id = ?
            """, (user_name, enc_u, enc_p, address_id, now_dt_b, b_id))
            conn_b.commit()

        with _settings_mem_lock:
            _settings_mem_cache.clear()

        flask_session['dealer_logged_in'] = True
        flask_session['dealer_username'] = username
        flask_session['dealer_name'] = user_name
        flask_session['dealer_gln'] = address_id
        flask_session['active_bayi_kodu'] = b_kodu_sess
        flask_session['offline_mode'] = False
        flask_session['ministry_connected'] = True
        flask_session.permanent = True

        with _revoked_dealers_lock:
            # NEDEN: encrypt_credential rastgele IV ürettiği için discard(enc_u) no-op'tur; yalnızca plaintext kullanıcı adı ve kod temizlenir.
            _revoked_dealers.discard(b_kodu_sess)
            _revoked_dealers.discard(username)

        cid_login = str((request.is_json and request.json and request.json.get('cihaz_id')) or request.cookies.get('bkst_device_id') or request.headers.get('X-Device-Id') or '').strip()
        if cid_login:
            AuthService.get_instance().unrevoke_device_session(cid_login)
        pc_host_login = socket.gethostname() or ''
        if pc_host_login:
            AuthService.get_instance().unrevoke_device_session(f"pc_{pc_host_login}")

        cred_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bakanlik_giris_bilgileri.txt")
        if os.path.exists(cred_file):
            try:
                os.remove(cred_file)
            except Exception as _ignored_err:
                logger.debug(f"Suppressed notice: {_ignored_err}")
        with _bkst_session_lock:
            _bkst_session_cache.update({"session": None, "gln": None, "token2": None, "ts": 0})
        with _template_vars_lock:
            _template_vars_cache['expires_at'] = 0

        # İstemci ise bilgileri ana sunucuya ilet ve o bayinin güncel listesini sunucudan çek
        if merkez_url:
            def _fwd_login_creds():
                try:
                    import requests
                    loc_ip_login = get_local_ip()
                    pc_host_login = socket.gethostname() or 'PC'
                    requests.post(
                        f"{merkez_url.rstrip('/')}/api/sync/push",
                        json={
                            "bayi_kodu": b_kodu_sess,
                            "bkst_kullanici": username,
                            "bkst_sifre": password,
                            "gln_no": address_id or "",
                            "bayi_adi": user_name or "",
                            "cihaz_id": cid_login or f"pc_{pc_host_login}"
                        },
                        timeout=5.0
                    )
                    requests.post(
                        f"{merkez_url.rstrip('/')}/api/sync/rev",
                        json={
                            "bayi_kodu": b_kodu_sess,
                            "bkst_kullanici": username,
                            "bkst_sifre": password,
                            "cihaz_id": cid_login or f"pc_{pc_host_login}",
                            "cihaz_adi": f"Windows PC ({pc_host_login} - {loc_ip_login})",
                            "cihaz_turu": "Windows PC",
                            "ip_adresi": loc_ip_login,
                            "unrevoke": True,
                            "is_login": True
                        },
                        timeout=3.5
                    )
                    _auto_pull_exit_list_from_server(merkez_url, b_kodu_sess, username, password)
                except Exception as _ignored_err:
                    logger.debug(f"Suppressed notice: {_ignored_err}")
            if not req_cihaz_id.startswith('mob_') and not _is_server_host():
                threading.Thread(target=_fwd_login_creds, daemon=True).start()
        if req_cihaz_id.startswith('mob_'):
            _register_mobile_device_on_login(b_kodu_sess, req_cihaz_id, req_cihaz_adi, client_ip_dlr, req_ua)

        mob_sess_tok = generate_mobile_session_token({
            'role': 'bayi',
            'bayi_kodu': b_kodu_sess,
            'username': username,
            'user_name': user_name,
            'gln': address_id or ''
        })
        return jsonify({
            'success': True,
            'role': 'bayi',
            'bayi_kodu': b_kodu_sess,
            'gln': address_id or '',
            'username': username,
            'offline_mode': False,
            'ministry_connected': True,
            'message': 'Giriş başarılı ve Bakanlık ile senkronize edildi.',
            'user_name': user_name,
            'mobile_session_token': mob_sess_tok,
            'token': LOCAL_SESSION_TOKEN
        })

    else:
        # ⚠️ Bakanlık Doğrulaması Başarısız veya Bakanlık Sunucusuna Ulaşılamadı
        # NEDEN: b_row[6] şifreli kullanıcı adı stringi olduğu için test modu kontrolünde kullanılmaz; fonksiyonun başında indeks 7 ile hesaplanan is_test_dealer kullanılır.
        # EĞER Bakanlık sunucusuna ulaşıldıysa ve test modu AKTİF DEĞİLSE:
        # Bu durum kesin olarak KULLANICI ADI VEYA ŞİFRENİN YANLIŞ OLDUĞUNU gösterir!
        if ministry_http_reached and username.isdigit() and len(username) == 11 and not is_test_dealer:
            if b_row and str(b_row[2] or '').upper().strip() == 'AKTIF':
                return jsonify({
                    'success': False,
                    'error': '❌ Giriş Başarısız: Girdiğiniz Bakanlık (BKST) şifresi hatalı! Lütfen şifrenizi kontrol edip tekrar deneyiniz.'
                }), 401

        has_net = ministry_http_reached or is_internet_available(timeout=1.2)

        # 1. Eğer sunucuda yetkili (AKTİF) bir bayi ise (veya test modundaysa) -> Kayıtlı şifreyi doğrula ve ÇEVRİMDIŞI / TEST MODDA aç!
        if b_row and str(b_row[2] or '').upper().strip() == 'AKTIF':
            b_id, b_kodu_sess, b_durum, b_ad, b_sifre_kayitli, b_gln_kayitli = b_row[:6]
            dec_saved_p = (decrypt_credential(b_sifre_kayitli) or "").strip()
            pwd_matches = bool(dec_saved_p and password.strip() == dec_saved_p)

            # EĞER TEST BAYİSİ İSE:
            # Henüz şifresi DB'de kayıtlı değilse (boşsa), kullanıcının girdiği şifreyi kaydet ve anında onayla
            if is_test_dealer:
                if not dec_saved_p and password.strip():
                    pwd_matches = True
                    dec_saved_p = password.strip()
                    enc_p_new = encrypt_credential(password.strip())
                    try:
                        with sqlite3.connect(DB_PATH, timeout=5.0) as conn_setp:
                            conn_setp.execute("UPDATE bayiler SET bkst_sifre = ? WHERE id = ?", (enc_p_new, b_id))
                            conn_setp.commit()
                    except Exception as _e_p:
                        logger.debug(f"Test dealer auto pass save notice: {_e_p}")
                elif dec_saved_p and password.strip() == dec_saved_p:
                    pwd_matches = True

            if pwd_matches:
                effective_name = clean_user_name(b_ad) or clean_user_name(user_name) or username
                effective_gln = b_gln_kayitli or address_id or "OFFLINE"

                with _db_write_lock:
                    with sqlite3.connect(DB_PATH, timeout=30.0) as conn_b:
                        conn_b.execute("PRAGMA journal_mode=WAL")
                        conn_b.execute("PRAGMA busy_timeout=30000")
                        c_b = conn_b.cursor()

                        for k, v in [("bkst_kullanici_adi", enc_u), ("bkst_sifre", enc_p), ("bkst_adres_id", effective_gln), ("bkst_kullanici_isim", effective_name), ("active_bayi_kodu", b_kodu_sess)]:
                            c_b.execute("""
                                INSERT INTO sistem_ayarlari (anahtar, deger, guncelleme_tarihi)
                                VALUES (?, ?, ?)
                                ON CONFLICT(anahtar) DO UPDATE SET
                                deger = excluded.deger,
                                guncelleme_tarihi = excluded.guncelleme_tarihi
                            """, (k, str(v or ''), now_dt_b))

                        c_b.execute("UPDATE bayiler SET son_senkronizasyon = ? WHERE id = ?", (now_dt_b, b_id))
                        conn_b.commit()

                with _settings_mem_lock:
                    _settings_mem_cache.clear()

                # NEDEN: Giriş yapan bayinin bilgilerinin arayüze anında yansıması için template önbelleği geçersiz kılınmalıdır.
                with _template_vars_lock:
                    _template_vars_cache['expires_at'] = 0

                flask_session['dealer_logged_in'] = True
                flask_session['dealer_username'] = username
                flask_session['dealer_name'] = effective_name
                flask_session['dealer_gln'] = effective_gln
                flask_session['active_bayi_kodu'] = b_kodu_sess
                flask_session['offline_mode'] = True
                flask_session['ministry_connected'] = False
                flask_session.permanent = True

                if merkez_url:
                    def _fwd_offline_login():
                        try:
                            _auto_pull_exit_list_from_server(merkez_url, b_kodu_sess, username, password)
                        except Exception as e_fwd_off:
                            logger.debug(f"Offline login pull error: {e_fwd_off}")
                    threading.Thread(target=_fwd_offline_login, daemon=True).start()

                with _revoked_dealers_lock:
                    # NEDEN: encrypt_credential rastgele IV ürettiği için discard(enc_u) no-op'tur.
                    _revoked_dealers.discard(b_kodu_sess)
                    _revoked_dealers.discard(username)

                log_debug("SISTEM_GIRIS", f"🟢 Yetkili Bayi Çevrimdışı (Offline) Girişi: {b_kodu_sess}", 
                          detay=f"Bayi: {effective_name}, Bakanlık bağlantısı olmadan çevrimdışı modda başlatıldı.", seviye="INFO")

                if req_cihaz_id.startswith('mob_'):
                    _register_mobile_device_on_login(b_kodu_sess, req_cihaz_id, req_cihaz_adi, client_ip_dlr, req_ua)
                mob_sess_tok = generate_mobile_session_token({
                    'role': 'bayi',
                    'bayi_kodu': b_kodu_sess,
                    'username': username,
                    'user_name': effective_name,
                    'gln': effective_gln
                })
                return jsonify({
                    'success': True,
                    'role': 'bayi',
                    'bayi_kodu': b_kodu_sess,
                    'gln': effective_gln,
                    'username': username,
                    'offline_mode': True,
                    'ministry_connected': False,
                    'message': '🟢 Test Modu Aktif: Sisteme başarıyla giriş yapıldı.' if is_test_dealer else '🟢 Sunucu yetkiniz onaylandı. Bakanlık bağlantısı kurulamadığı için çevrimdışı (offline) modda giriş yapıldı.',
                    'user_name': effective_name,
                    'mobile_session_token': mob_sess_tok,
                    'token': LOCAL_SESSION_TOKEN
                })
            else:
                return jsonify({
                    'success': False,
                    'error': '❌ Giriş Başarısız: Girdiğiniz şifre hatalı veya Bakanlık doğrulaması yapılamadı!'
                }), 401

        # 2. Eğer bayi 'ONAY_BEKLIYOR' veya 'PASIF' durumundaysa:
        if b_row:
            b_durum_cur = str(b_row[2] or '').upper().strip()
            if b_durum_cur in ('PASIF', 'ASKIYA_ALINDI'):
                return jsonify({
                    'success': False,
                    'unauthorized': True,
                    'error': '⛔ Bayilik erişim yetkiniz sonlandırılmıştır! Lütfen sistem yöneticisiyle iletişime geçiniz.'
                }), 403
            else:
                return jsonify({
                    'success': False,
                    'unauthorized': True,
                    'error': '⏳ Bayilik başvurunuz onay beklemektedir. Yönetici onay verdikten sonra sisteme giriş yapabilirsiniz.'
                }), 403

        # 3. Bayi sistemde kayıtlı DEĞİL:
        _record_login_fail(client_ip)
        log_debug("BASARISIZ_GIRIS", "Kayıtsız Bayi Giriş Denemesi", detay=f"TC: {username} için sistemde kayıtlı bayi profili bulunamadı.", seviye="UYARI")
        return jsonify({
            'success': False,
            'error': '❌ Kullanıcı adı veya şifre hatalı! Henüz kayıtlı bir bayiliğiniz yoksa lütfen "Kayıt Ol" sayfasından başvuru yapınız.'
        }), 401




@auth_bp.route('/api/system/kayit_ol', methods=['POST'])
def api_system_kayit_ol():
    """
    Yeni bayi kayıt başvurusu uç noktası.
    Form alanları:
    - tc: T.C. Kimlik No / Kullanıcı Adı
    - sifre: Şifre
    - ad_soyad: Yetkili Adı Soyadı
    - bayi_adi: Bayi / Firma Adı
    - telefon: Telefon Numarası
    - aydinlatma_onay: Aydınlatma Metni onayı (Zorunlu)
    - sorumluluk_onay: Sorumluluk Beyanı onayı (Zorunlu)
    """
    data = request.get_json(silent=True) or {}
    tc = str(data.get('tc') or '').strip()
    sifre = str(data.get('sifre') or '').strip()
    ad_soyad = str(data.get('ad_soyad') or '').strip()
    bayi_adi = str(data.get('bayi_adi') or '').strip()
    telefon = str(data.get('telefon') or '').strip()
    aydinlatma_onay = bool(data.get('aydinlatma_onay'))
    sorumluluk_onay = bool(data.get('sorumluluk_onay'))

    if not aydinlatma_onay or not sorumluluk_onay:
        return jsonify({
            'success': False,
            'error': 'Lütfen Aydınlatma Metnini ve Sorumluluk Beyanını onaylayınız.'
        }), 400

    if not tc or not sifre or not ad_soyad or not bayi_adi or not telefon:
        return jsonify({
            'success': False,
            'error': 'Lütfen tüm zorunlu alanları (T.C., Şifre, Yetkili Adı Soyadı, Bayi Adı, Telefon) doldurunuz.'
        }), 400

    now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    enc_tc = encrypt_credential(tc)
    enc_sifre = encrypt_credential(sifre)

    # 🏛️ Bakanlıktan (BKST) Resmi Ünvan ve GLN Kontrolü Yap
    # Kural: Bayinin girdiği firma adı yalnızca değerlendirme (basvuru_firma_adi) içindir.
    # Resmi bayi_adi ve oturum ismi Bakanlıktan gelen resmi ünvandır.
    official_min_title = None
    ministry_gln = ""
    ministry_person = ""
    try:
        min_t, min_g, min_p = fetch_official_ministry_dealer_info(tc, sifre)
        if min_t:
            official_min_title = min_t
        if min_g:
            ministry_gln = min_g
        if min_p:
            ministry_person = min_p
    except Exception as _e_min_fetch:
        logger.debug(f"Registration ministry query notice: {_e_min_fetch}")

    effective_bayi_adi = official_min_title or clean_dealer_name(bayi_adi)
    effective_yetkili = ministry_person or ad_soyad
    basvuru_girilen_firma = clean_dealer_name(bayi_adi)

    with _db_write_lock:
        with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=30000")
            c = conn.cursor()

            # Mevcut bayi kontrolü: hem düz TC, hem enc_tc, hem bayi_kodu
            c.execute("""
                SELECT id, bayi_kodu, durum, bayi_adi, bkst_kullanici
                FROM bayiler
                WHERE bayi_kodu = ? OR bkst_kullanici = ? OR bkst_kullanici = ?
            """, (tc, enc_tc, tc))
            ex_row = c.fetchone()

            if not ex_row:
                c.execute("SELECT id, bayi_kodu, durum, bayi_adi, bkst_kullanici FROM bayiler")
                for r in c.fetchall():
                    dec_u = decrypt_credential(r[4]).strip() if r[4] else ""
                    if dec_u == tc or r[1] == tc:
                        ex_row = r
                        break

            notif_msg = (
                f"Yeni bayi kayıt başvurusu alındı.\n"
                f"Bakanlık Resmi Ünvanı: {effective_bayi_adi}\n"
                f"Başvuruda Girilen Firma: {basvuru_girilen_firma}\n"
                f"Yetkili: {effective_yetkili}\nTC: {tc}\nTelefon: {telefon}"
            )
            if ministry_gln:
                notif_msg += f"\nBakanlık GLN: {ministry_gln}"

            if ex_row:
                ex_durum = str(ex_row[2] or '').upper().strip()
                if ex_durum == 'AKTIF':
                    return jsonify({
                        'success': False,
                        'error': 'Bu T.C. Kimlik No / Kullanıcı Adı ile zaten aktif bir bayilik hesabı mevcuttur. Lütfen giriş yapınız.'
                    }), 400
                elif ex_durum == 'ONAY_BEKLIYOR':
                    return jsonify({
                        'success': False,
                        'error': 'Bu T.C. Kimlik No / Kullanıcı Adı ile daha önce kayıt başvurusu yapılmıştır ve yönetici onayı beklenmektedir.'
                    }), 400
                elif ex_durum in ('ASKIYA_ALINDI', 'PASIF', 'REDDEDILDI'):
                    c.execute("""
                        UPDATE bayiler
                        SET bayi_adi = ?, bkst_kullanici = ?, bkst_sifre = ?, gln_no = ?, telefon = ?,
                            yetkili_kisi = ?, durum = 'ONAY_BEKLIYOR', notlar = ?, basvuru_firma_adi = ?
                        WHERE id = ?
                    """, (effective_bayi_adi, enc_tc, enc_sifre, ministry_gln, telefon, effective_yetkili, notif_msg, basvuru_girilen_firma, ex_row[0]))
                    b_kodu = ex_row[1]
            else:
                b_kodu = f"bayi_{int(time.time())}"
                c.execute("""
                    INSERT INTO bayiler (
                        bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum,
                        eklenme_tarihi, notlar, telefon, yetkili_kisi, basvuru_firma_adi
                    ) VALUES (?, ?, ?, ?, ?, 'ONAY_BEKLIYOR', ?, ?, ?, ?, ?)
                """, (b_kodu, effective_bayi_adi, enc_tc, enc_sifre, ministry_gln, now_dt, notif_msg, telefon, effective_yetkili, basvuru_girilen_firma))

            # Bildirim oluştur
            c.execute("""
                INSERT INTO sistem_bildirimleri (tarih, baslik, mesaj, tur, bayi_kodu, tc_no, sirket_adi, gln, okundu)
                VALUES (?, '📝 Yeni Bayi Kayıt Başvurusu', ?, 'BAYI_BASVURUSU', ?, ?, ?, ?, 0)
            """, (now_dt, notif_msg, b_kodu, tc, effective_bayi_adi, ministry_gln))

            conn.commit()

    log_debug("BAYI_BASVURUSU", "Yeni Bayi Kayıt Başvurusu", detay=notif_msg, seviye="BILGI")

    # İstemci modundaysa merkezi sunucuya ilet
    merkez_url = get_system_setting("merkez_sunucu_url", "").strip()
    if merkez_url and not _is_server_host():
        def _fwd_reg():
            try:
                import requests
                requests.post(
                    f"{merkez_url.rstrip('/')}/api/sync/dealer_registration",
                    json={
                        "bayi_kodu": b_kodu,
                        "bayi_adi": bayi_adi,
                        "bkst_kullanici": tc,
                        "bkst_sifre": sifre,
                        "tc_no": tc,
                        "telefon": telefon,
                        "yetkili_adi": ad_soyad,
                        "notif_msg": notif_msg,
                        "tarih": now_dt,
                        "tur": "BAYI_BASVURUSU",
                        "durum": "ONAY_BEKLIYOR"
                    },
                    timeout=6.0
                )
            except Exception as _ignored_err:
                logger.warning(f"Dealer registration forward error: {_ignored_err}")
        threading.Thread(target=_fwd_reg, daemon=True).start()

    return jsonify({
        'success': True,
        'message': 'Kayıt başvurunuz başarıyla alındı! Yönetici onayından sonra sisteme giriş yapabilirsiniz.'
    })


def _bg_logout_cleanup(is_worker, m_token, cookie_cid, pc_cid, active_b, candidate_codes):
    """Arka planda cihaz durumunu ve uzak sunucu çıkışını sıfırlar; HTTP yanıtını bloklamaz."""
    try:
        with _db_write_lock:
            with sqlite3.connect(DB_PATH, timeout=30.0) as conn_l:
                conn_l.execute("PRAGMA journal_mode=WAL")
                conn_l.execute("PRAGMA busy_timeout=30000")
                c_l = conn_l.cursor()
                for cid_off in (cookie_cid, pc_cid, f"mob_{m_token[:8]}" if m_token else "", f"mob_{hashlib.md5(m_token.encode('utf-8')).hexdigest()[:10]}" if m_token else ""):
                    if cid_off:
                        c_l.execute("UPDATE aktif_cihazlar SET durum = 'OFFLINE', son_gorulme = '2000-01-01 00:00:00' WHERE cihaz_id = ?", (cid_off,))
                if not is_worker:
                    for bc in candidate_codes:
                        c_l.execute("UPDATE aktif_cihazlar SET durum = 'OFFLINE', son_gorulme = '2000-01-01 00:00:00' WHERE bayi_kodu = ?", (bc,))
                conn_l.commit()
    except Exception as _ignored_err:
        logger.debug(f"Logout db cleanup notice: {_ignored_err}")

    if not is_worker:
        cred_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bakanlik_giris_bilgileri.txt")
        if os.path.exists(cred_file):
            try:
                os.remove(cred_file)
            except Exception as e_rm_cred:
                logger.debug(f"Bakanlık kimlik dosyası silinemedi: {e_rm_cred}")

    try:
        merkez_url = get_merkez_sunucu_url()
        if merkez_url and not _is_server_host():
            import requests
            first_bc = next(iter(candidate_codes), '') if candidate_codes else ''
            sent_any = False
            for d_id in (cookie_cid, pc_cid):
                if d_id:
                    try:
                        requests.post(
                            f"{merkez_url.rstrip('/')}/api/system/cihaz_kapat",
                            json={"cihaz_id": d_id, "bayi_kodu": first_bc},
                            headers={"X-Forwarded-From-Client": "true", "X-Requested-With": "XMLHttpRequest"},
                            timeout=3.0
                        )
                        sent_any = True
                    except Exception as e_rem_d:
                        logger.warning("Remote logout notification to %s for device %s failed: %s", merkez_url, d_id, e_rem_d)
            if not sent_any and first_bc:
                try:
                    requests.post(
                        f"{merkez_url.rstrip('/')}/api/system/cihaz_kapat",
                        json={"bayi_kodu": first_bc},
                        headers={"X-Forwarded-From-Client": "true", "X-Requested-With": "XMLHttpRequest"},
                        timeout=3.0
                    )
                except Exception as e_rem_bc:
                    logger.warning("Remote logout notification to %s for dealer %s failed: %s", merkez_url, first_bc, e_rem_bc)
    except Exception as e_rem_th:
        logger.debug(f"Uzak çıkış bildirim bildirimi: {e_rem_th}")

@auth_bp.route('/api/system/logout', methods=['POST', 'GET'])
def api_system_logout():
    with _state_lock:
        global _app_bkst_synced, bkst_status, bkst_message, bkst_online, bkst_fetched_count
        _app_bkst_synced = False
        bkst_status = "idle"
        bkst_message = ""
        bkst_online = None
        bkst_fetched_count = 0
        _bkst_state_by_user.clear()
    with _local_count_lock:
        _local_count_cache_by_user.clear()

    from flask import session as flask_session
    active_b = flask_session.get('active_bayi_kodu') or get_system_setting("active_bayi_kodu", "")
    dealer_u = flask_session.get('dealer_username') or ''
    m_token = str(flask_session.get('mobile_token') or request.cookies.get('bkst_staff_token') or '').strip()
    cookie_cid = str(request.cookies.get('bkst_device_id') or '').strip()
    pc_cid = f"pc_{socket.gethostname() or 'PC'}"

    candidate_codes = set()
    if active_b:
        candidate_codes.add(active_b)
    if dealer_u:
        try:
            res_c = resolve_dealer_code(active_b or '', dealer_u)
            if res_c:
                candidate_codes.add(res_c)
        except Exception as e_res_c:
            logger.debug(f"Çıkış işleminde bayi kodu çözümleme bildirimi: {e_res_c}")

    # 🔒 Hızlı ve Doğrudan Veritabanı Oturum Sıfırlama (Testler ve tutarlılık için anında yazılır)
    try:
        with _db_write_lock:
            with sqlite3.connect(DB_PATH, timeout=30.0) as conn_s:
                conn_s.execute("PRAGMA journal_mode=WAL")
                conn_s.execute("PRAGMA busy_timeout=30000")
                now_dt_lg = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                for k in ["bkst_kullanici_adi", "bkst_sifre", "bkst_adres_id", "bkst_kullanici_isim", "active_bayi_kodu"]:
                    conn_s.execute("""
                        INSERT INTO sistem_ayarlari (anahtar, deger, guncelleme_tarihi)
                        VALUES (?, '', ?)
                        ON CONFLICT(anahtar) DO UPDATE SET deger='', guncelleme_tarihi=excluded.guncelleme_tarihi
                    """, (k, now_dt_lg))
                conn_s.commit()
    except Exception as _e_clr:
        logger.debug(f"Logout settings clear notice: {_e_clr}")

    with _settings_mem_lock:
        _settings_mem_cache.clear()

    with _bkst_session_lock:
        _bkst_session_cache.update({"session": None, "gln": None, "token2": None, "ts": 0})
        _bkst_sessions_by_user.clear()
    with _template_vars_lock:
        _template_vars_cache['expires_at'] = 0

    global _last_bku_synced, _last_bku_routes_count, _last_bku_msg
    _last_bku_synced = False
    _last_bku_routes_count = 0
    _last_bku_msg = ""

    flask_session.clear()
    flask_session.modified = True

    # 🔒 Arka planda cihaz durumu ve uzak sunucu temizliklerini çalıştır (HTTP yanıtını geciktirmez)
    threading.Thread(
        target=_bg_logout_cleanup,
        args=(False, m_token, cookie_cid, pc_cid, active_b, list(candidate_codes)),
        daemon=True
    ).start()

    resp = make_response(jsonify({'success': True, 'message': 'Oturum kapatıldı.', 'redirect': '/login?logout=1'}))
    cookie_name = current_app.config.get('SESSION_COOKIE_NAME') or 'session'
    for cn in [cookie_name, 'session', 'local_session_token', 'bkst_staff_token', 'bkst_device_id', 'bkst_admin_token', 'bkst_dealer_remember']:
        try:
            resp.set_cookie(cn, '', expires=0, max_age=0, path='/', httponly=True, samesite='Lax')
            resp.delete_cookie(cn, path='/')
        except Exception as e_del_ck:
            logger.debug(f"Çıkış çerez silme bildirimi: {e_del_ck}")
    return resp

@auth_bp.route('/logout', methods=['GET', 'POST'])
def route_logout():
    from flask import session as flask_session
    is_worker = flask_session.get('mobile_quick_login')
    m_token = str(flask_session.get('mobile_token') or request.cookies.get('bkst_staff_token') or '').strip()
    active_b = flask_session.get('active_bayi_kodu') or get_system_setting("active_bayi_kodu", "")
    dealer_u = flask_session.get('dealer_username') or ''
    cookie_cid = str(request.cookies.get('bkst_device_id') or '').strip()
    pc_cid = f"pc_{socket.gethostname() or 'PC'}"

    candidate_codes = set()
    if active_b:
        candidate_codes.add(active_b)
    if dealer_u:
        try:
            res_c = resolve_dealer_code(active_b or '', dealer_u)
            if res_c:
                candidate_codes.add(res_c)
        except Exception as e_res_c:
            logger.debug(f"Çıkış yönlendirmesinde bayi kodu çözümleme bildirimi: {e_res_c}")

    if not is_worker:
        try:
            with _db_write_lock:
                with sqlite3.connect(DB_PATH, timeout=30.0) as conn_s:
                    conn_s.execute("PRAGMA journal_mode=WAL")
                    conn_s.execute("PRAGMA busy_timeout=30000")
                    now_dt_lg = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    for k in ["bkst_kullanici_adi", "bkst_sifre", "bkst_adres_id", "bkst_kullanici_isim", "active_bayi_kodu"]:
                        conn_s.execute("""
                            INSERT INTO sistem_ayarlari (anahtar, deger, guncelleme_tarihi)
                            VALUES (?, '', ?)
                            ON CONFLICT(anahtar) DO UPDATE SET deger='', guncelleme_tarihi=excluded.guncelleme_tarihi
                        """, (k, now_dt_lg))
                    conn_s.commit()
        except Exception as _e_clr:
            logger.debug(f"Logout settings clear notice: {_e_clr}")

        with _state_lock:
            global _app_bkst_synced, bkst_status, bkst_message, bkst_online, bkst_fetched_count
            _app_bkst_synced = False
            bkst_status = "idle"
            bkst_message = ""
            bkst_online = None
            bkst_fetched_count = 0
            _bkst_state_by_user.clear()
        with _local_count_lock:
            _local_count_cache_by_user.clear()

        with _settings_mem_lock:
            _settings_mem_cache.clear()

        with _bkst_session_lock:
            _bkst_session_cache.update({"session": None, "gln": None, "token2": None, "ts": 0})
            _bkst_sessions_by_user.clear()
        with _template_vars_lock:
            _template_vars_cache['expires_at'] = 0

    global _last_bku_synced, _last_bku_routes_count, _last_bku_msg
    _last_bku_synced = False
    _last_bku_routes_count = 0
    _last_bku_msg = ""

    flask_session.clear()
    flask_session.modified = True

    # 🔒 Arka planda cihaz durumu ve uzak sunucu temizliklerini çalıştır (HTTP yanıtını geciktirmez)
    threading.Thread(
        target=_bg_logout_cleanup,
        args=(is_worker, m_token, cookie_cid, pc_cid, active_b, list(candidate_codes)),
        daemon=True
    ).start()

    if request.is_json or (request.headers.get('Accept') and 'application/json' in request.headers.get('Accept', '')):
        resp = make_response(jsonify({'success': True, 'message': 'Oturum kapatıldı.', 'redirect': '/login?logout=1'}))
    else:
        resp = make_response(redirect('/login?logout=1'))
    cookie_name = current_app.config.get('SESSION_COOKIE_NAME') or 'session'
    for cn in [cookie_name, 'session', 'local_session_token', 'bkst_staff_token', 'bkst_device_id']:
        try:
            resp.set_cookie(cn, '', expires=0, max_age=0, path='/', httponly=True, samesite='Lax')
            resp.delete_cookie(cn, path='/')
        except Exception as e_del_ck2:
            logger.debug(f"Çerez temizleme bildirimi: {e_del_ck2}")
    return resp

@auth_bp.route('/api/sync/revoke_mobile_tokens', methods=['POST'])
def api_sync_revoke_mobile_tokens():
    data = request.get_json(silent=True) or {}
    bayi_kodu = str(data.get('bayi_kodu') or '').strip()
    target_token = str(data.get('token') or '').strip()
    tokens = list(data.get('tokens') or [])
    if target_token and target_token not in tokens:
        tokens.append(target_token)

    candidate_codes = set()
    if bayi_kodu:
        candidate_codes.add(bayi_kodu)
    for c in (data.get('candidate_codes') or []):
        if c:
            candidate_codes.add(str(c).strip())

    for t in tokens:
        if t and t.startswith("qrm."):
            parts = t.split('.')
            if len(parts) >= 2 and parts[1]:
                candidate_codes.add(parts[1])

    bk_user = str(data.get('bkst_kullanici') or '').strip()
    if bk_user:
        resolved = resolve_dealer_code(bayi_kodu or 'bayi_1', bk_user)
        if resolved:
            candidate_codes.add(resolved)

    if not candidate_codes:
        candidate_codes.add('bayi_1')

    try:
        with _revoked_dealers_lock:
            for t in tokens:
                if t:
                    _revoked_mobile_tokens.add(t)
            for c_code in candidate_codes:
                _revoked_staff_dealers.add(c_code)

        for c_code in candidate_codes:
            AuthService.get_instance().revoke_dealer_staff(c_code)
        for t in tokens:
            if t:
                AuthService.get_instance().revoke_mobile_token(t)

        now_rev = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with _db_write_lock:
            with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA busy_timeout=30000")
                c = conn.cursor()
            for t in tokens:
                if t:
                    c.execute("UPDATE mobile_quick_tokens SET is_active = 0 WHERE token = ?", (t,))
                    t_md5 = hashlib.md5(t.encode('utf-8')).hexdigest()[:10]
                    c.execute("UPDATE aktif_cihazlar SET durum = 'OFFLINE', son_gorulme = '2000-01-01 00:00:00' WHERE cihaz_id IN (?, ?)", (f"mob_{t[:8]}", f"mob_{t_md5}"))
            for c_code in candidate_codes:
                c.execute("UPDATE mobile_quick_tokens SET is_active = 0 WHERE bayi_kodu = ?", (c_code,))
                c.execute("""
                    UPDATE aktif_cihazlar
                    SET durum = 'OFFLINE', son_gorulme = '2000-01-01 00:00:00'
                    WHERE bayi_kodu = ?
                      AND (cihaz_turu LIKE '%Mobil%' OR cihaz_turu LIKE '%Personel%' OR cihaz_turu LIKE '%Telefon%' OR cihaz_turu LIKE '%Tablet%'
                           OR cihaz_adi LIKE '%Personel%' OR cihaz_adi LIKE '%iPhone%' OR cihaz_adi LIKE '%Android%'
                           OR aktif_sayfa LIKE '%Mobil%' OR cihaz_id LIKE 'mob_%')
                """, (c_code,))
                c.execute("INSERT OR REPLACE INTO sistem_ayarlari (anahtar, deger) VALUES (?, ?)", (f"staff_revoked_at_{c_code}", now_rev))
            conn.commit()
        with _settings_mem_lock:
            _settings_mem_cache.clear()
        logger.info(f"🛑 [SYNC] Bayi ({candidate_codes}) mobil token iptali uygulandı.")
        target_bk = list(candidate_codes)[0] if candidate_codes else 'bayi_1'
        log_debug("MOBIL_OTURUM", "🛑 Personel Mobil Oturumu Merkezde Kapatıldı", f"Merkez sunucuda personelin mobil oturumları kapatıldı ({len(tokens)} token iptal edildi).", seviye="UYARI", bayi_kodu=target_bk)
        return jsonify({'success': True, 'revoked_at': now_rev, 'candidate_codes': list(candidate_codes)})
    except Exception as e:
        logger.error(f"api_sync_revoke_mobile_tokens error: {e}")
        log_debug("MOBIL_OTURUM", "Mobil Token İptal Hatası", f"Hata: {e}", seviye="ERROR")
        return jsonify({'success': False, 'error': str(e)}), 500

@auth_bp.route('/api/dealer/terminate_staff_sessions', methods=['POST'])
def api_dealer_terminate_staff_sessions():
    from flask import session as flask_session
    if not flask_session.get('dealer_logged_in') and not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.'}), 403

    data = request.get_json(silent=True) or {}
    target_token = str(data.get('token') or (request.form.get('token') if request.form else '')).strip()
    req_bayi = str(data.get('bayi_kodu') or '').strip()

    candidate_codes = set()
    if req_bayi:
        candidate_codes.add(req_bayi)
    sess_bayi = flask_session.get('active_bayi_kodu')
    if sess_bayi:
        candidate_codes.add(sess_bayi)

    dealer_u = flask_session.get('dealer_username') or ''
    if not dealer_u:
        try:
            u_cred, _, _, _ = read_bkst_credentials()
            if u_cred:
                dealer_u = u_cred
        except Exception as _ignored_err:
            logger.debug(f"Suppressed notice: {_ignored_err}")
    if dealer_u:
        res_code = resolve_dealer_code(sess_bayi or 'bayi_1', dealer_u)
        if res_code:
            candidate_codes.add(res_code)

    if not candidate_codes:
        candidate_codes.add('bayi_1')

    tokens_to_revoke = set()
    if target_token:
        tokens_to_revoke.add(target_token)

    now_rev = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    try:
        with _db_write_lock:
            with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
                conn.execute("PRAGMA journal_mode = WAL")
                conn.execute("PRAGMA busy_timeout = 30000")
                c = conn.cursor()
                placeholders = ','.join('?' for _ in candidate_codes)
                c.execute(f"SELECT token FROM mobile_quick_tokens WHERE bayi_kodu IN ({placeholders}) AND is_active = 1", tuple(candidate_codes))
                for r in c.fetchall():
                    if r[0]:
                        tokens_to_revoke.add(r[0])

                with _revoked_dealers_lock:
                    for t in tokens_to_revoke:
                        _revoked_mobile_tokens.add(t)
                    for c_code in candidate_codes:
                        _revoked_staff_dealers.add(c_code)

                for c_code in candidate_codes:
                    AuthService.get_instance().revoke_dealer_staff(c_code)
                for t in tokens_to_revoke:
                    AuthService.get_instance().revoke_mobile_token(t)

                for t in tokens_to_revoke:
                    c.execute("UPDATE mobile_quick_tokens SET is_active = 0 WHERE token = ?", (t,))
                    t_md5 = hashlib.md5(t.encode('utf-8')).hexdigest()[:10]
                    c.execute("UPDATE aktif_cihazlar SET durum = 'OFFLINE', son_gorulme = '2000-01-01 00:00:00' WHERE cihaz_id IN (?, ?)", (f"mob_{t[:8]}", f"mob_{t_md5}"))
                for c_code in candidate_codes:
                    c.execute("UPDATE mobile_quick_tokens SET is_active = 0 WHERE bayi_kodu = ?", (c_code,))
                    c.execute("""
                        UPDATE aktif_cihazlar
                        SET durum = 'OFFLINE', son_gorulme = '2000-01-01 00:00:00'
                        WHERE bayi_kodu = ?
                          AND (cihaz_turu LIKE '%Mobil%' OR cihaz_turu LIKE '%Personel%' OR cihaz_turu LIKE '%Telefon%' OR cihaz_turu LIKE '%Tablet%'
                               OR cihaz_adi LIKE '%Personel%' OR cihaz_adi LIKE '%iPhone%' OR cihaz_adi LIKE '%Android%'
                               OR aktif_sayfa LIKE '%Mobil%' OR cihaz_id LIKE 'mob_%')
                    """, (c_code,))
                    c.execute("INSERT OR REPLACE INTO sistem_ayarlari (anahtar, deger) VALUES (?, ?)", (f"staff_revoked_at_{c_code}", now_rev))
                conn.commit()
        with _settings_mem_lock:
            _settings_mem_cache.clear()

        # 🌐 MERKEZ SUNUCU İLE SENKRON KOPARMA (Arka planda çalıştırarak kullanıcıyı bekletmez ve 502 hatasını önler)
        merkez_url = get_merkez_sunucu_url(force_refresh=False)
        if merkez_url and not _is_server_host():
            def _async_revoke_remote(c_codes, t_revs, d_user, t_target, m_url):
                import requests
                for attempt in range(3):
                    try:
                        r = requests.post(
                            f"{m_url.rstrip('/')}/api/sync/revoke_mobile_tokens",
                            json={
                                'bayi_kodu': list(c_codes)[0] if c_codes else 'bayi_1',
                                'candidate_codes': list(c_codes),
                                'tokens': list(t_revs),
                                'token': t_target or '',
                                'bkst_kullanici': d_user
                            },
                            headers={'X-Requested-With': 'XMLHttpRequest'},
                            timeout=5.0
                        )
                        if r.status_code == 200:
                            logger.info(f"🌐 Merkez Sunucuyla Bağlantı Kesildi ve Teyit Edildi: {c_codes}")
                            break
                    except Exception as e_rev:
                        logger.debug(f"Merkez sunucu oturum iptal denemesi {attempt+1} bildirimi: {e_rev}")
                        time.sleep(0.5)
            threading.Thread(target=_async_revoke_remote, args=(candidate_codes, tokens_to_revoke, dealer_u, target_token, merkez_url), daemon=True).start()

        logger.info(f"🛑 Bayi ({candidate_codes}) personel mobil oturumu ve sunucu bağlantısı başarıyla kesildi.")
        target_bk = list(candidate_codes)[0] if candidate_codes else 'bayi_1'
        log_debug("MOBIL_OTURUM", "🛑 Personel Mobil Oturumu Kapatıldı", f"Bayi masaüstü uygulamasından personelin açık mobil oturumunu kapattı ({len(tokens_to_revoke)} token sonlandırıldı).", seviye="UYARI", bayi_kodu=target_bk)
        return jsonify({
            'success': True,
            'message': 'Personel mobil oturumu kapatıldı. Mobil cihazın erişimi durduruldu ve bağlantısı kesildi.'
        })
    except Exception as e:
        logger.error(f"Terminate staff session error: {e}")
        target_bk = list(candidate_codes)[0] if candidate_codes else 'bayi_1'
        log_debug("MOBIL_OTURUM", "Personel Oturumu Kapatma İstisnası", f"Hata: {e}", seviye="ERROR", bayi_kodu=target_bk)
        return jsonify({'success': False, 'error': str(e)}), 500

@auth_bp.route('/api/dealer/mobile_staff_sessions', methods=['GET'])
def api_dealer_mobile_staff_sessions():
    from flask import session as flask_session
    if not flask_session.get('dealer_logged_in') and not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.'}), 403

    bayi_kodu = flask_session.get('active_bayi_kodu') or 'bayi_1'
    try:
        with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute("""
                SELECT token, created_at, expires_at, login_count, last_used_at, is_active
                FROM mobile_quick_tokens
                WHERE bayi_kodu = ? AND is_active = 1 AND expires_at > datetime('now', 'localtime')
                ORDER BY created_at DESC LIMIT 10
            """, (bayi_kodu,))
            tokens = [dict(r) for r in c.fetchall()]

            c.execute("""
                SELECT id, cihaz_id, cihaz_adi, ip_adresi, aktif_sayfa, son_gorulme, durum
                FROM aktif_cihazlar
                WHERE bayi_kodu = ? AND (cihaz_turu LIKE '%Mobil%' OR cihaz_id LIKE 'mob_%') AND durum = 'ONLINE'
                ORDER BY son_gorulme DESC LIMIT 10
            """, (bayi_kodu,))
            devices = [dict(r) for r in c.fetchall()]

        return jsonify({'success': True, 'active_tokens_count': len(tokens), 'devices': devices})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# ==============================================================================
# 👑 SÜPER YÖNETİCİ (ADMIN HUB) & ÇOKLU BAYİ SENKRONİZASYON MOTORU
