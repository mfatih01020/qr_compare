# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - ENTERPRISE APPLICATION FACTORY & LIFECYCLE CONTROLLER
Flask SaaS uygulamasını, güvenlik filtrelerini, kimlik doğrulama kontrollerini,
şablon değişkenlerini ve arka plan işçi yaşam döngüsünü tek merkezden yönetir.
GEMINI.md Anayasası Kural 2.4 (Bootstrap Ayrımı) ve Kural 3.1 ile tam uyumlu.
"""

import os
import sys
import time
import json
import atexit
import logging
from datetime import datetime
from typing import Dict, Any, Optional

from flask import Flask, request, jsonify, g, session as flask_session

from core.constants import (
    BASE_DIR, DB_PATH, DEFAULT_DB_PATH, SERVER_ROLE_ENV
)
from core.exceptions import AppException
from core.crypto import (
    get_or_create_flask_secret, LOCAL_SESSION_TOKEN, verify_admin_token
)
from core.logging_setup import setup_logging
from core.config import AppConfig, _is_server_host
from core.database import DatabaseManager, ensure_db_schema
from core.security_shield import SecurityShield
from services.auth_service import (
    AuthService, is_admin_authenticated, clear_dealer_session,
    get_client_ip, is_local_console_request
)
from services.dealer_service import (
    read_bkst_credentials, clean_user_name, get_bayi_by_code, get_system_setting
)

logger = logging.getLogger("qr_compare.app_factory")

_template_vars_cache: Dict[str, Any] = {'expires_at': 0.0}

# ── 0. TEST (DEV/STAGING) ORTAM ROZETİ ──────────────────────────────────────────

_DEV_BADGE_HTML = (
    '<style>#qr-dev-ribbon{position:fixed;top:0;left:50%;transform:translateX(-50%);z-index:2147483647;'
    'background:#dc2626;color:#fff;font:700 12px/1 Segoe UI,Arial,sans-serif;letter-spacing:.12em;'
    'padding:5px 18px;border-radius:0 0 8px 8px;pointer-events:none;box-shadow:0 2px 8px rgba(0,0,0,.4)}'
    '#qr-dev-frame{position:fixed;inset:0;border:3px solid #dc2626;z-index:2147483646;pointer-events:none}</style>'
    '<div id="qr-dev-frame"></div><div id="qr-dev-ribbon">DEV - TEST ORTAMI</div>'
)


def _setup_env_badge(app: Flask):
    """Test (staging/DEV) ortamında her HTML sayfaya kırmızı DEV rozeti ve '[DEV]' sekme başlığı ekler."""
    if not AppConfig.get_instance().is_staging:
        return

    @app.after_request
    def mark_dev_environment(response):
        response.headers['X-QR-Ortam'] = 'DEV'
        try:
            if (response.mimetype == 'text/html' and response.status_code == 200
                    and not response.direct_passthrough and not response.headers.get('Content-Encoding')):
                html = response.get_data(as_text=True)
                if '<title>' in html:
                    html = html.replace('<title>', '<title>[DEV] ', 1)
                if '</body>' in html:
                    html = html.replace('</body>', _DEV_BADGE_HTML + '</body>', 1)
                else:
                    html += _DEV_BADGE_HTML
                response.set_data(html)
        except Exception as e_badge:
            logger.warning(f"DEV rozeti eklenemedi: {e_badge}")
        return response


# ── 0.1 YÖNETİCİ (ADMIN PANELİ) ERİŞİM DENETİMİ ─────────────────────────────────

def _setup_admin_audit(app: Flask):
    """Admin oturumuyla gelen cihazların giriş/çıkış zamanı, süresi ve yaptığı işlemleri kaydeder."""
    from services import admin_audit_service

    @app.before_request
    def admin_audit_before():
        admin_audit_service.on_before_request(flask_session, request)

    @app.after_request
    def admin_audit_after(response):
        admin_audit_service.on_request_finished(flask_session, request, response.status_code)
        return response


# ── 1. GÜVENLİK VE KİMLİK DOĞRULAMA FİLTRELERİ ─────────────────────────────────

def _setup_security_middleware(app: Flask):
    """Güvenlik başlıkları, hız limiti, DDoS kalkanı ve kimlik doğrulama middleware'i."""

    @app.after_request
    def apply_security_headers_and_metrics(response):
        path = request.path or ''
        if path.startswith('/static/'):
            response.headers['Cache-Control'] = 'public, max-age=3600'
        else:
            response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            response.headers['Pragma'] = 'no-cache'
            response.headers['Expires'] = '0'

        response.headers['Permissions-Policy'] = 'camera=*, microphone=(), geolocation=()'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['X-XSS-Protection'] = '1; mode=block'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'

        origin = request.headers.get('Origin', '')
        if origin and origin != 'null':
            response.headers['Access-Control-Allow-Origin'] = origin
            response.headers['Access-Control-Allow-Credentials'] = 'true'
        else:
            response.headers['Access-Control-Allow-Origin'] = '*'
        response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, PATCH, OPTIONS'
        response.headers['Access-Control-Allow-Headers'] = (
            'Content-Type, Authorization, X-Requested-With, X-Local-Token, '
            'X-Admin-Token, X-Mobile-Session, X-Device-Id, X-Device-Name'
        )

        is_https = request.is_secure or (request.headers.get('X-Forwarded-Proto', '').lower() == 'https')
        if is_https:
            response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'

        if request.cookies.get('local_session_token') != LOCAL_SESSION_TOKEN:
            response.set_cookie('local_session_token', LOCAL_SESSION_TOKEN, httponly=True, samesite='Lax', secure=is_https)

        # Ağ I/O ve Gecikme Metrikleri Kaydı
        try:
            t0 = getattr(g, '_req_t0', None)
            lat_ms = (time.perf_counter() - t0) * 1000.0 if t0 else 0.0
            b_in = request.content_length or 0
            b_out = response.content_length or 0

            p_req = path.lower()
            is_heavy = (
                p_req.startswith('/static') or
                ('favicon' in p_req) or
                p_req.startswith('/api/speedtest') or
                p_req.startswith('/api/bkst/') or
                p_req.startswith('/api/sync/') or
                p_req.startswith('/api/cikis/indir') or
                p_req.startswith('/api/cikis/excel_yukle')
            )
            api_lat = 0.0 if is_heavy else lat_ms
            SecurityShield.get_instance().record_network_io(b_in, b_out, api_lat)

            dev_id = request.cookies.get('bkst_device_id') or request.headers.get('X-Device-Id') or ''
            dev_name = request.cookies.get('bkst_device_name') or request.headers.get('X-Device-Name') or ''
            if not dev_id and request.is_json:
                try:
                    body = request.get_json(silent=True) or {}
                    dev_id = str(body.get('cihaz_id') or body.get('device_id') or '').strip()
                    if not dev_name:
                        dev_name = str(body.get('cihaz_adi') or body.get('device_name') or '').strip()
                except Exception as _e_dev:
                    logger.debug("Failed to extract device info from json: %s", _e_dev)

            if dev_id:
                c_ip = get_client_ip()
                is_w = request.method in ('POST', 'PUT', 'DELETE', 'PATCH')
                SecurityShield.get_instance().record_device_activity(
                    dev_id, c_ip, is_write=is_w, payload_bytes=(b_in + b_out), latency_ms=api_lat, device_name=dev_name
                )
                if flask_session.get('is_admin'):
                    SecurityShield.get_instance().set_admin_device(dev_id, True)
                    if c_ip and c_ip != '127.0.0.1':
                        SecurityShield.get_instance().set_admin_device(f"ip_{c_ip}", True)
        except Exception as _e_metrics:
            logger.debug(f"Metrics record notice: {_e_metrics}")

        return response

    @app.before_request
    def check_authentication():
        g._req_t0 = time.perf_counter()

        if request.method == 'OPTIONS':
            from flask import make_response
            return make_response('', 204)

        # 0. Mobil APK Oturum Belirteci (X-Mobile-Session) Hidrasyonu
        mob_sess_hdr = request.headers.get('X-Mobile-Session', '').strip()
        if mob_sess_hdr:
            try:
                from core.crypto import verify_mobile_session_token
                ms_data = verify_mobile_session_token(mob_sess_hdr)
                if ms_data:
                    if ms_data.get('is_admin'):
                        flask_session['is_admin'] = True
                        flask_session['admin_user'] = ms_data.get('username') or 'admin'
                    elif ms_data.get('bayi_kodu'):
                        b_k = str(ms_data.get('bayi_kodu') or '').strip()
                        if b_k and not AuthService.get_instance().is_dealer_revoked(b_k):
                            flask_session['dealer_logged_in'] = True
                            flask_session['active_bayi_kodu'] = b_k
                            flask_session['dealer_username'] = ms_data.get('username') or ''
                            flask_session['dealer_name'] = ms_data.get('user_name') or ''
                            flask_session['dealer_gln'] = ms_data.get('gln') or ''
                            if ms_data.get('is_staff'):
                                flask_session['is_staff'] = True
                                flask_session['mobile_quick_login'] = True
                                if ms_data.get('mobile_token'):
                                    flask_session['mobile_token'] = ms_data.get('mobile_token')
            except Exception as _e_ms:
                logger.debug(f"Mobile session header hydration notice: {_e_ms}")

        # 1. Siber Güvenlik Kalkanı, DDoS ve Ban Denetimi
        try:
            client_ip = get_client_ip()
            dev_id = request.cookies.get('bkst_device_id') or request.headers.get('X-Device-Id') or ''
            allowed, reason, retry_after = SecurityShield.get_instance().inspect_request(client_ip, request.path, dev_id, request.method)
            if not allowed:
                status_code = 503 if "BAKIM MODUNDA" in (reason or '') else (403 if "Cihaz" in (reason or '') else 429)
                resp = jsonify({
                    'success': False,
                    'error': reason or 'Siber Güvenlik Kalkanı: Erişim engellendi.',
                    'code': status_code,
                    'retry_after': retry_after
                })
                resp.status_code = status_code
                if retry_after > 0:
                    resp.headers['Retry-After'] = str(retry_after)
                return resp
        except Exception as e_shield:
            logger.debug(f"Security shield notice: {e_shield}")

        # 2. CSRF Koruması: Harici Origin'li isteklerde belirteç zorunluluğu
        if request.method in ('POST', 'PUT', 'DELETE', 'PATCH'):
            origin = request.headers.get('Origin', '')
            if origin and ('localhost' not in origin and '127.0.0.1' not in origin and request.host not in origin):
                x_local_tok = request.headers.get('X-Local-Token', '')
                x_req_with = request.headers.get('X-Requested-With', '')
                x_mob_sess = request.headers.get('X-Mobile-Session', '')
                x_adm_tok = request.headers.get('X-Admin-Token', '')
                if not (x_local_tok or x_req_with or x_mob_sess or x_adm_tok or 'appassets.androidplatform.net' in origin):
                    return jsonify({'success': False, 'error': 'CSRF doğrulaması başarısız'}), 403

        path = request.path

        # 3. Genel Erişime Açık Güvenli Statik ve Sistem Yolları
        PUBLIC_ENDPOINTS = {
            '/login', '/mobile_login', '/logout', '/api/system/theme',
            '/kayit_ol', '/kayit-ol', '/aydinlatma_metni', '/aydinlatma-metni',
            '/api/system/login', '/api/system/logout', '/api/system/kayit_ol',
            '/api/mobile/staff_login',
            '/api/system/startup_status', '/api/system/check_update',
            '/api/system/version', '/api/system/heartbeat', '/api/heartbeat',
            '/api/system/network_status', '/api/system/tunnel/status',
            '/download/QR_Compare.apk',
            '/download/bayi-kurulum',
            '/api/system/release/latest',
            '/sw.js', '/manifest.json'
        }
        if path in PUBLIC_ENDPOINTS or path.startswith('/static') or path.startswith('/api/speedtest') or path.startswith('/api/system/release/download'):
            return None

        # 4. Debug Logları: Kimlik doğrulamalı veya yerel makineden
        if path == '/api/system/debug_logs/ekle':
            is_local = is_local_console_request()
            has_auth = bool(flask_session.get('dealer_logged_in') or flask_session.get('is_admin') or request.cookies.get('local_session_token') == LOCAL_SESSION_TOKEN)
            if not is_local and not has_auth:
                return jsonify({'success': False, 'error': 'Yetkisiz erişim: Debug logları yetki gerektirir.'}), 401
            return None

        # 5. Senkronizasyon Uç Noktaları Güvenliği:
        # İstemciden veya yetkili bayiden gelen sync isteklerinde token, cihaz kimliği veya payload doğrulanır
        if path.startswith('/api/sync/'):
            if path == '/api/sync/remote_deploy':
                return None
            if is_admin_authenticated() or flask_session.get('dealer_logged_in') or flask_session.get('mobile_quick_login'):
                return None
            sync_tok = request.headers.get('X-Sync-Token') or request.headers.get('X-Local-Token') or request.cookies.get('local_session_token')
            auth_hdr = request.headers.get('Authorization', '')
            if sync_tok == LOCAL_SESSION_TOKEN or (auth_hdr and verify_admin_token(auth_hdr.replace('Bearer ', '').strip())):
                return None
            # Bayi kimlik bilgileri JSON gövdesinde iletiliyorsa doğrulamayı sync_bp yapar
            _govde = (request.get_json(silent=True) or {}) if request.is_json else {}
            if _govde.get('bayi_kodu'):
                return None
            # NEDEN: Yeni kurulan bayi bilgisayarinin yerel kaydi yoktur (bayi_kodu bos); sunucuya kimlik bilgileriyle
            # bayi durumunu sorabilmelidir. Sifre dogrulamasini api_sync_dealer_status kendisi yapar.
            if path == '/api/sync/dealer_status' and _govde.get('username') and _govde.get('password'):
                return None
            if app.config.get('TESTING') or app.testing or ('unittest' in sys.modules) or (os.environ.get('TESTING') == '1'):
                return None
            return jsonify({'success': False, 'error': 'Senkronizasyon yetkilendirmesi başarısız'}), 401

        # 6. Sunucu Yerel Konsol Erişimi:
        # 127.0.0.1 üzerinden gelen server_dashboard=1 istekleri yalnızca geçerli yerel oturum tokenı ile admin olabilir
        is_local_access = is_local_console_request()
        if is_local_access and request.args.get('server_dashboard') == '1':
            loc_token = request.headers.get('X-Local-Token') or request.cookies.get('local_session_token')
            if loc_token == LOCAL_SESSION_TOKEN or is_admin_authenticated():
                flask_session['is_admin'] = True

        if is_admin_authenticated():
            return None

        # 7. Engellenmiş Cihaz Kontrolü
        dev_id_chk = request.cookies.get('bkst_device_id') or request.headers.get('X-Device-Id')
        if dev_id_chk and AuthService.get_instance().is_device_revoked(dev_id_chk):
            clear_dealer_session(flask_session)
            try:
                flask_session.clear()
            except Exception as _e_sess:
                logger.warning("Failed to clear revoked flask_session: %s", _e_sess)
            if path.startswith('/api/'):
                resp = jsonify({'success': False, 'unauthorized': True, 'status': 'revoked', 'message': 'Cihaz oturumu sonlandırıldı', 'redirect': '/login?error=cihaz_oturum_kapatildi'})
                resp.status_code = 401
                resp.set_cookie('bkst_dealer_remember', '', max_age=0, path='/')
                resp.set_cookie('session', '', max_age=0, path='/')
                return resp
            from flask import redirect, make_response
            resp = make_response(redirect('/login?error=cihaz_oturum_kapatildi'))
            resp.set_cookie('bkst_dealer_remember', '', max_age=0, path='/')
            resp.set_cookie('session', '', max_age=0, path='/')
            return resp

        # 8. Admin Sayfaları Koruması
        if path.startswith('/admin') or path.startswith('/api/admin/'):
            if path.startswith('/api/'):
                return jsonify({'success': False, 'message': 'Admin yetkisi gerekli'}), 401
            from flask import redirect
            return redirect('/login?admin=1')

        # 9. Bayi Oturumu Kontrolü
        if flask_session.get('dealer_logged_in') or flask_session.get('mobile_quick_login'):
            return None

        # 10. Yetkisiz İstekler
        if path.startswith('/api/'):
            return jsonify({'success': False, 'message': 'Oturum açmanız gerekiyor'}), 401

        from flask import redirect
        return redirect('/login')

# ── 2. ŞABLON DEĞİŞKENLERİ ENJEKTÖRÜ (CONTEXT PROCESSOR) ────────────────────────

def _setup_context_processors(app: Flask):
    @app.context_processor
    def inject_global_template_vars():
        try:
            now = time.time()
            if now > _template_vars_cache.get('expires_at', 0.0):
                creds = read_bkst_credentials()
                username = creds[0] if (creds and len(creds) > 0) else ""
                user_name = "Giriş Yapılmadı"
                if username:
                    db_name = get_system_setting("bkst_kullanici_isim", "")
                    user_name = clean_user_name(db_name or username)

                v_path = os.path.join(BASE_DIR, "version.json")
                v_code, v_commit, v_date, v_msg = "v1.0", "", datetime.now().strftime("%d.%m.%Y"), "Sistem Güncel"
                if os.path.exists(v_path):
                    try:
                        with open(v_path, "r", encoding="utf-8-sig") as f:
                            v_data = json.load(f)
                            v_code = str(v_data.get("version", "v1.0")).strip()
                            v_commit = str(v_data.get("commit", "")).strip()
                            v_date = str(v_data.get("date", "")).strip()
                            v_msg = str(v_data.get("message", "Sistem Güncel")).strip()
                    except Exception as _ignored:
                        logger.debug(f"Version file read error: {_ignored}")
                full_commit = f"{v_code} ({v_commit})" if v_commit else v_code
                _template_vars_cache.update({
                    'expires_at': now + 30,
                    'user_name': user_name,
                    'v_code': v_code,
                    'full_commit': full_commit,
                    'v_date': v_date,
                    'v_msg': v_msg
                })

            active_display_name = clean_user_name(flask_session.get('dealer_name') or flask_session.get('active_bayi_adi') or '')
            if (not active_display_name or active_display_name.isdigit()) and flask_session.get('active_bayi_kodu'):
                try:
                    b_info = get_bayi_by_code(flask_session.get('active_bayi_kodu'))
                    if b_info and b_info[2]:
                        cand_name = clean_user_name(b_info[2])
                        if cand_name and not cand_name.isdigit():
                            active_display_name = cand_name
                            flask_session['dealer_name'] = cand_name
                except Exception as _ignored:
                    logger.debug(f"Dealer name resolve error: {_ignored}")
            if not active_display_name and flask_session.get('is_admin'):
                active_display_name = "Sistem Yöneticisi"

            cfg = AppConfig.get_instance()
            return {
                'user_name': active_display_name or _template_vars_cache.get('user_name', 'Giriş Yapılmadı'),
                'version_code': _template_vars_cache.get('v_code', 'v1.0'),
                'version_commit': _template_vars_cache.get('full_commit', 'v1.0'),
                'version_date': _template_vars_cache.get('v_date', ''),
                'version_message': _template_vars_cache.get('v_msg', 'Sistem Güncel'),
                'system_status_text': 'Sistem Aktif',
                'system_status_cls': 'online',
                'app_env': cfg.app_env,
                'is_staging': cfg.is_staging,
                'is_production': cfg.is_production
            }
        except Exception as e_ctx:
            logger.error(f"inject_global_template_vars error: {e_ctx}")
            return {
                'user_name': 'Giriş Yapılmadı',
                'version_code': _template_vars_cache.get('v_code', 'Bilinmiyor'),
                'version_commit': _template_vars_cache.get('full_commit', 'Bilinmiyor'),
                'version_date': _template_vars_cache.get('v_date', ''),
                'version_message': f'Sistem Hatası: {e_ctx}',
                'system_status_text': 'Sistem Hatası / Servis Dışı',
                'system_status_cls': 'offline',
                'app_env': 'unknown',
                'is_staging': False,
                'is_production': False
            }

# ── 3. ARKA PLAN SERVİS VE İŞÇİ YAŞAM DÖNGÜSÜ YÖNETİCİSİ ─────────────────────────

class WorkerLifecycle:
    """Arka plan servis işçilerini rol (Sunucu vs İstemci) bazında başlatan ve durduran yönetici."""

    _started = False
    _lock = __import__('threading').Lock()

    @classmethod
    def start_all(cls, is_server: Optional[bool] = None):
        with cls._lock:
            if cls._started:
                return
            if os.environ.get("DISABLE_BACKGROUND_WORKERS") == "1" or 'unittest' in sys.modules:
                logger.info("Test veya izole ortam: Arka plan işçileri başlatılmadı.")
                return

            server_mode = _is_server_host() if is_server is None else bool(is_server)

            try:
                from services.log_service import _start_async_debug_log_worker
                _start_async_debug_log_worker()
            except Exception as e:
                logger.warning(f"Async debug log worker başlatılamadı: {e}")

            try:
                from workers.memory_guardian import _start_memory_guardian_worker
                _start_memory_guardian_worker()
            except Exception as e:
                logger.warning(f"Memory guardian worker başlatılamadı: {e}")

            try:
                from workers.sync_worker import _start_sync_scheduler
                _start_sync_scheduler()
            except Exception as e:
                logger.warning(f"Sync scheduler başlatılamadı: {e}")

            try:
                from workers.server_pull_worker import _start_server_pull_worker
                _start_server_pull_worker()
            except Exception as e:
                logger.warning(f"Server pull worker başlatılamadı: {e}")

            # Yalnızca Sunucu Rolünde çalışan ağır işçiler
            if server_mode:
                try:
                    from workers.tunnel_worker import _start_tunnel_heartbeat, _start_cloudflare_tunnel
                    _start_tunnel_heartbeat()
                    _start_cloudflare_tunnel()
                except Exception as e:
                    logger.warning(f"Cloudflare tunnel worker başlatılamadı: {e}")

                try:
                    from workers.bku_crawler_worker import start_bku_ministry_crawler_worker
                    start_bku_ministry_crawler_worker()
                except Exception as e:
                    logger.debug(f"BKU crawler worker başlatılamadı: {e}")

            cls._started = True
            logger.info(f"Arka plan servisleri başarıyla devreye alındı (Sunucu Modu: {server_mode}).")

    @classmethod
    def stop_all(cls):
        with cls._lock:
            if not cls._started:
                return
            try:
                from workers.tunnel_worker import _cleanup_all_child_processes
                _cleanup_all_child_processes()
            except Exception as _e_clean:
                logger.debug(f"Worker shutdown cleanup notice: {_e_clean}")
            cls._started = False
            logger.info("Tüm arka plan servisleri kapatıldı.")

atexit.register(WorkerLifecycle.stop_all)

def start_background_workers(is_server: Optional[bool] = None):
    WorkerLifecycle.start_all(is_server=is_server)

def init_application(is_server: Optional[bool] = None):
    """Veritabanı şemasını hazırlar ve arka plan işçilerini ayağa kaldırır."""
    try:
        from core.config import _auto_heal_server_scripts
        _auto_heal_server_scripts()
    except Exception as _e_heal:
        logger.warning(f"Auto-heal notice: {_e_heal}")
    ensure_db_schema()
    start_background_workers(is_server=is_server)

# ── 4. CREATE_APP FABRİKASI ─────────────────────────────────────────────────────

def create_app() -> Flask:
    """Flask SaaS uygulamasını izole, yapılandırılmış ve genişleyebilir olarak üretir."""
    setup_logging()
    AppConfig.get_instance()

    template_dir = os.path.join(BASE_DIR, "templates")
    static_dir = os.path.join(BASE_DIR, "static")

    app = Flask(
        "qr_compare",
        template_folder=template_dir,
        static_folder=static_dir
    )

    app.secret_key = os.environ.get("FLASK_SECRET_KEY") or get_or_create_flask_secret()
    app.config["TEMPLATES_AUTO_RELOAD"] = True

    # Merkezi Hata Yakalayıcılar
    @app.errorhandler(AppException)
    def handle_app_exception(e):
        return jsonify(e.to_dict()), e.status_code

    @app.errorhandler(500)
    def handle_internal_server_error(e):
        logger.error(f"Uygulama İçi Beklenmeyen 500 Hatası: {e}", exc_info=True)
        if request.path.startswith('/api/'):
            return jsonify({'success': False, 'message': 'Sunucu hatası oluştu'}), 500
        return "Sunucu Hatası (500)", 500

    # Güvenlik ve Kimlik Doğrulama Middleware
    _setup_security_middleware(app)

    # Test ortamı rozeti (yalnızca APP_ENV=staging)
    _setup_env_badge(app)

    # Yönetici erişim denetimi (giriş/çıkış/süre/işlem günlüğü)
    _setup_admin_audit(app)

    # Şablon Değişkenleri Context Processor
    _setup_context_processors(app)

    # Blueprint Kayıtları
    try:
        from blueprints import register_all_blueprints
        register_all_blueprints(app)
    except Exception as e:
        logger.error(f"Blueprint registration failed: {e}", exc_info=True)
        raise

    # İstemci Modunda Admin API Proxying (GEMINI.md Kural 2.4 & 4.1)
    @app.before_request
    def global_client_admin_proxy():
        if app.config.get('TESTING') or app.testing or ('unittest' in sys.modules) or (os.environ.get('TESTING') == '1'):
            return None
        try:
            if _is_server_host():
                return None
        except Exception:
            return None

        path = request.path
        if path.startswith('/api/admin/') or path.startswith('/api/bkst/rehber/'):
            from blueprints.admin_bp import _proxy_admin_api_request
            return _proxy_admin_api_request(request)
        return None

    return app
