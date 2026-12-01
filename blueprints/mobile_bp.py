# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - MOBIL SAYIM VE HIZLI QR GIRISI BLUEPRINT (MOBILE BP)
Mobil token uretimi, 1 gunluk/ozel sureli QR olusturma, mobil login ve APK indirme.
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
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from core.config import AppConfig
from flask import Blueprint, request, jsonify, render_template, redirect, make_response, send_file, session as flask_session

from core.constants import DB_PATH, BASE_DIR
from core.crypto import decrypt_credential, encrypt_credential
from services.auth_service import AuthService

PUBLIC_TUNNEL_URL = ""
logger = logging.getLogger("qr_compare.mobile_bp")
mobile_bp = Blueprint('mobile_bp', __name__)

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

_revoked_dealers = _SetProxy('_revoked_dealers')
_revoked_mobile_tokens = _SetProxy('_revoked_mobile_tokens')
_revoked_staff_dealers = _SetProxy('_revoked_staff_dealers')
_revoked_dealers_lock = _LockProxy('_revoked_dealers_lock')
_db_write_lock = _LockProxy('_db_write_lock')

clean_user_name = lambda *a, **kw: _get_app_symbol('clean_user_name', lambda x: str(x or '').strip())(*a, **kw)
get_dealer_write_lock = lambda *a, **kw: _get_app_symbol('get_dealer_write_lock', lambda b=None: _db_write_lock)(*a, **kw)
log_debug = lambda *a, **kw: _get_app_symbol('log_debug', lambda *args, **kwargs: None)(*a, **kw)
get_current_active_bayi = lambda *a, **kw: _get_app_symbol('get_current_active_bayi')(*a, **kw)
get_bayi_by_code = lambda *a, **kw: _get_app_symbol('get_bayi_by_code')(*a, **kw)
read_bkst_credentials = lambda *a, **kw: _get_app_symbol('read_bkst_credentials')(*a, **kw)
get_merkez_sunucu_url = lambda *a, **kw: _get_app_symbol('get_merkez_sunucu_url')(*a, **kw)
_is_server_host = lambda *a, **kw: _get_app_symbol('_is_server_host')(*a, **kw)
get_current_tunnel_url = lambda *a, **kw: _get_app_symbol('get_current_tunnel_url')(*a, **kw)
get_local_ip = lambda *a, **kw: _get_app_symbol('get_local_ip')(*a, **kw)
get_system_setting = lambda *a, **kw: _get_app_symbol('get_system_setting')(*a, **kw)
set_system_setting = lambda *a, **kw: _get_app_symbol('set_system_setting')(*a, **kw)
ensure_db_schema = lambda *a, **kw: _get_app_symbol('ensure_db_schema')(*a, **kw)


def generate_signed_mobile_token(bayi_kodu, exp_timestamp=None):
    if exp_timestamp is None:
        exp_timestamp = int(time.time()) + 86400 * 30
    # 256-bit kriptografik rastgele güvenli token (tahmin edilemez CSPRNG)
    rand_entropy = secrets.token_urlsafe(32)
    return f"qrm.{bayi_kodu}.{exp_timestamp}.{rand_entropy}"

def verify_signed_mobile_token(token):
    if not token or not str(token).startswith("qrm."):
        return False, None, 0
    try:
        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
            row = conn.execute(
                "SELECT bayi_kodu, expires_at, is_active FROM mobile_quick_tokens WHERE token = ?",
                (token,)
            ).fetchone()
            if row and row[2] == 1 and (not row[1] or row[1] > now_str):
                try:
                    exp_ts = int(datetime.strptime(row[1], '%Y-%m-%d %H:%M:%S').timestamp())
                except Exception:
                    exp_ts = int(time.time()) + 3600
                return True, row[0], exp_ts
    except Exception as e_tok:
        logger.debug(f"verify_signed_mobile_token db error: {e_tok}")
    return False, None, 0


def _post_mobile_token_to_server(cloud_base, token, bayi_kodu, dealer_name, dealer_gln, created_at, expires_at, u_user, u_pass):
    """Mobil tokeni merkez sunucuya bayi kimliğiyle iletir. Başarılıysa True döner."""
    import requests
    depo_verileri = []
    try:
        with sqlite3.connect(DB_PATH, timeout=5.0) as conn_stk:
            rows = conn_stk.execute(
                "SELECT gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod "
                "FROM bkst_depo_verileri WHERE kullanici_adi = ? LIMIT 3000",
                (u_user or '',)
            ).fetchall()
        keys = ('gtin', 'urun_adi', 'seri_no', 'parti_no', 'koli_no', 'palet_no', 'uretim_tarihi', 'skt', 'tam_karekod')
        depo_verileri = [{k: (v or '') for k, v in zip(keys, r)} for r in rows]
    except Exception as e_stk:
        logger.warning(f"Depo verisi okunamadı, token stoksuz iletilecek: {e_stk}")
    payload = {
        'token': token, 'bayi_kodu': bayi_kodu, 'dealer_name': dealer_name, 'dealer_gln': dealer_gln or '',
        'bkst_kullanici': u_user or '', 'bkst_sifre': encrypt_credential(u_pass) if u_pass else '',
        'created_at': created_at, 'expires_at': expires_at, 'depo_verileri': depo_verileri,
    }
    r = requests.post(f"{cloud_base.rstrip('/')}/api/sync/mobile_token", json=payload, timeout=8.0)
    ok = r.status_code == 200 and bool((r.json() or {}).get('success'))
    if not ok:
        logger.warning(f"Mobil token merkez sunucu yanıtı: {r.status_code}")
    return ok


def _mark_mobile_token_synced(token, synced):
    try:
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("UPDATE mobile_quick_tokens SET server_synced = ? WHERE token = ?", (1 if synced else 0, token))
            conn.commit()
    except Exception as e_mark:
        logger.warning(f"Mobil token senkron durumu yazılamadı: {e_mark}")


def retry_pending_mobile_tokens():
    """İletilemeyen (server_synced=0), süresi dolmamış ve aktif mobil tokenleri merkez sunucuya tekrar iletir."""
    if _is_server_host():
        return 0
    try:
        merkez = get_merkez_sunucu_url()
    except Exception as e_url:
        logger.warning(f"Merkez sunucu adresi okunamadı: {e_url}")
        return 0
    if not merkez or not str(merkez).startswith("http") or "127.0.0.1" in merkez or "localhost" in merkez:
        return 0
    now_s = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
        rows = conn.execute(
            "SELECT token, bayi_kodu, dealer_name, dealer_gln, created_at, expires_at FROM mobile_quick_tokens "
            "WHERE COALESCE(server_synced, 1) = 0 AND is_active = 1 AND expires_at > ? LIMIT 20", (now_s,)
        ).fetchall()
    sent = 0
    for tok, bk, dname, dgln, c_at, e_at in rows:
        try:
            b_info = get_bayi_by_code(bk)
            u_user = decrypt_credential(b_info[3]) if b_info and b_info[3] else ''
            u_pass = decrypt_credential(b_info[4]) if b_info and b_info[4] else ''
            if not (u_user and u_pass):
                logger.warning(f"Mobil token iletilemedi: {bk} için yerel Bakanlık kimliği yok")
                continue
            if _post_mobile_token_to_server(merkez, tok, bk, dname, dgln, c_at, e_at, u_user, u_pass):
                _mark_mobile_token_synced(tok, True)
                sent += 1
        except Exception as e_retry:
            logger.warning(f"Mobil token yeniden deneme hatası ({bk}): {e_retry}")
            break
    return sent

@mobile_bp.route('/api/sync/mobile_token', methods=['POST'])
def api_sync_mobile_token():
    data = request.get_json(silent=True) or {}
    tok = str(data.get('token') or '').strip()
    b_kodu = str(data.get('bayi_kodu') or '').strip()
    d_name = str(data.get('dealer_name') or 'Yetkili Bayi').strip()
    d_gln = str(data.get('dealer_gln') or '').strip()
    c_at = str(data.get('created_at') or datetime.now().strftime('%Y-%m-%d %H:%M:%S')).strip()
    e_at = str(data.get('expires_at') or '').strip()
    raw_bk_pass = str(data.get('bkst_sifre') or '').strip()
    bk_pass = decrypt_credential(raw_bk_pass) if raw_bk_pass.startswith('ENC:') else raw_bk_pass

    if not tok or not b_kodu or not e_at:
        return jsonify({'success': False, 'error': 'Eksik parametre'}), 400

    # 🛡️ Kimlik doğrulama: yalnızca admin, aynı bayinin oturumu veya bayi şifresini kanıtlayan istemci token kaydedebilir
    from blueprints.sync_bp import _authenticate_dealer_request
    auth_ok, auth_err, auth_status, auth_code, _auth_row = _authenticate_dealer_request(data)
    if not auth_ok:
        logger.warning(f"api_sync_mobile_token yetkisiz istek reddedildi: bayi={b_kodu}, neden={auth_err}")
        return jsonify({'success': False, 'error': auth_err or 'Yetkisiz erişim'}), auth_status
    if auth_code != b_kodu:
        logger.warning(f"api_sync_mobile_token bayi uyuşmazlığı: istenen={b_kodu}, doğrulanan={auth_code}")
        return jsonify({'success': False, 'error': 'Token yalnızca kendi bayiniz adına kaydedilebilir.'}), 403

    # Token biçimi: qrm.{bayi_kodu}.{exp_ts}.{rastgele_entropi}; bayi kodu doğrulanan bayiyle aynı olmalı
    parts_qrm = tok.split(".", 3)
    try:
        fmt_ok = (
            len(parts_qrm) == 4 and parts_qrm[0] == "qrm" and parts_qrm[1] == b_kodu
            and int(parts_qrm[2]) > time.time() and len(parts_qrm[3]) >= 16
        )
    except ValueError:
        fmt_ok = False
    if not fmt_ok or tok in _revoked_mobile_tokens:
        return jsonify({'success': False, 'error': 'Geçersiz, süresi dolmuş veya iptal edilmiş mobil token!'}), 400

    with sqlite3.connect(DB_PATH, timeout=5.0) as conn_chk:
        r_chk = conn_chk.execute("SELECT durum FROM bayiler WHERE bayi_kodu = ?", (b_kodu,)).fetchone()
    if not r_chk or str(r_chk[0] or '').upper() != 'AKTIF':
        return jsonify({'success': False, 'error': 'Bayi lisansı aktif değil.'}), 403

    bk_user = str(data.get('bkst_kullanici') or '').strip()

    try:
        with _db_write_lock:
            with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA busy_timeout=30000")
                c = conn.cursor()
                c.execute("""
                    INSERT OR REPLACE INTO mobile_quick_tokens 
                    (token, bayi_kodu, dealer_name, dealer_gln, created_at, expires_at, is_active)
                    VALUES (?, ?, ?, ?, ?, ?, 1)
                """, (tok, b_kodu, d_name, d_gln, c_at, e_at))

                # 🔐 Sunucuda Bakanlık Giriş Bilgilerini Güvenle Güncelle (Bakanlık API Stok Çekimi İçin)
                if bk_user and bk_pass:
                    enc_u = encrypt_credential(bk_user)
                    enc_p = encrypt_credential(bk_pass)
                    row_ex = c.execute("SELECT id FROM bayiler WHERE bayi_kodu = ?", (b_kodu,)).fetchone()
                    if row_ex:
                        c.execute("""
                            UPDATE bayiler 
                            SET bkst_kullanici = ?, bkst_sifre = ?, gln_no = COALESCE(NULLIF(?, ''), gln_no), bayi_adi = COALESCE(NULLIF(?, ''), bayi_adi), durum = 'AKTIF'
                            WHERE bayi_kodu = ?
                        """, (enc_u, enc_p, d_gln, d_name, b_kodu))
                    else:
                        now_s = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                        c.execute("""
                            INSERT INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum, son_senkronizasyon)
                            VALUES (?, ?, ?, ?, ?, 'AKTIF', ?)
                        """, (b_kodu, d_name, enc_u, enc_p, d_gln, now_s))

                # 📦 Eğer istemci depo stok verilerini göndermişse sunucuda kaydet (Mobil sayım çevrimdışı kalmasın)
                depo_rows = data.get('depo_verileri')
                if depo_rows and isinstance(depo_rows, list) and bk_user:
                    try:
                        c.execute("DELETE FROM bkst_depo_verileri WHERE kullanici_adi = ?", (bk_user,))
                        ins_data = []
                        now_stk = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                        for item in depo_rows:
                            ins_data.append((
                                item.get('gtin', ''),
                                item.get('urun_adi', ''),
                                item.get('seri_no', ''),
                                item.get('parti_no', ''),
                                item.get('koli_no', ''),
                                item.get('palet_no', ''),
                                item.get('uretim_tarihi', ''),
                                item.get('skt', ''),
                                item.get('tam_karekod', ''),
                                bk_user,
                                now_stk
                            ))
                        if ins_data:
                            c.executemany("""
                                INSERT OR REPLACE INTO bkst_depo_verileri
                                (gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod, kullanici_adi, guncelleme_tarihi)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """, ins_data)
                            logger.info(f"📦 [SYNC] {len(ins_data)} adet depo stok verisi sunucuya aktarıldı ({bk_user}).")
                    except Exception as e_stk:
                        logger.warning(f"Depo stok verisi kaydedilemedi: {e_stk}")

                conn.commit()

        # Yalnızca yeni üretilen tokeni iptal listesinden çıkar (eski sonlandırılmış oturumların kilidini kaldırma!)
        with _revoked_dealers_lock:
            _revoked_mobile_tokens.discard(tok)
            _revoked_dealers.discard(b_kodu)

        logger.info(f"✅ [SYNC] Mobil token ve Bakanlık bilgileri senkronize edildi: {b_kodu} -> {tok[:18]}...")
        return jsonify({'success': True, 'message': 'Token senkronize edildi'})
    except Exception as e:
        logger.error(f"❌ [SYNC] Token kaydedilemedi: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@mobile_bp.route('/api/auth/generate_mobile_qr', methods=['GET', 'POST'])
def api_generate_mobile_qr():
    from flask import session as flask_session
    if not flask_session.get('dealer_logged_in') and not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim. Lütfen sisteme giriş yapınız.'}), 401

    target_bayi_kodu = flask_session.get('active_bayi_kodu') or 'bayi_1'
    target_dealer_name = flask_session.get('dealer_name') or flask_session.get('active_bayi_adi') or 'Yetkili Bayi'
    target_dealer_gln = flask_session.get('dealer_gln') or ''

    try:
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("SELECT bayi_adi, gln_no FROM bayiler WHERE bayi_kodu = ?", (target_bayi_kodu,))
            row = c.fetchone()
            if row:
                if row[0]: target_dealer_name = row[0]
                if row[1]: target_dealer_gln = row[1]
    except Exception as _ignored_err:
        logger.debug(f"Suppressed notice: {_ignored_err}")
    # Oturum süresi parametresi (1, 3, 12 varsayılan, 24, 168 saat / 1 hafta)
    req_json = request.get_json(silent=True) or {}
    raw_duration = request.args.get('duration_hours') or req_json.get('duration_hours') or 12
    try:
        duration_hours = int(raw_duration)
    except Exception:
        duration_hours = 12
    if duration_hours not in (1, 3, 12, 24, 168):
        duration_hours = 12

    now_dt = datetime.now()
    exp_dt = now_dt + timedelta(hours=duration_hours)
    exp_ts = int(exp_dt.timestamp())
    token = generate_signed_mobile_token(target_bayi_kodu, exp_ts)
    created_at = now_dt.strftime('%Y-%m-%d %H:%M:%S')
    expires_at = exp_dt.strftime('%Y-%m-%d %H:%M:%S')

    try:
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT OR REPLACE INTO mobile_quick_tokens 
                (token, bayi_kodu, dealer_name, dealer_gln, created_at, expires_at, is_active, server_synced)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?)
            """, (token, target_bayi_kodu, target_dealer_name, target_dealer_gln, created_at, expires_at, 1 if _is_server_host() else 0))
            conn.commit()
    except Exception as e_tok:
        logger.error(f"Generate mobile token error: {e_tok}")
        return jsonify({'success': False, 'error': str(e_tok)}), 500

    lan_ip = "127.0.0.1"
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.3)
        s.connect(('8.8.8.8', 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except Exception as _ignored_err:
        logger.debug(f"Suppressed notice: {_ignored_err}")
    _port = AppConfig.get_instance().port
    lan_url = f"http://{lan_ip}:{_port}/mobile_login?token={token}"

    cloud_base = ""
    if _is_server_host() and PUBLIC_TUNNEL_URL and PUBLIC_TUNNEL_URL.startswith("http"):
        cloud_base = PUBLIC_TUNNEL_URL.rstrip('/')
    if not cloud_base:
        try:
            cloud_base = get_merkez_sunucu_url().rstrip('/')
        except Exception as _ignored_err:
            logger.debug(f"Suppressed notice: {_ignored_err}")
    if not cloud_base or not cloud_base.startswith("http") or "127.0.0.1" in cloud_base or "localhost" in cloud_base:
        if lan_ip and lan_ip != "127.0.0.1":
            cloud_base = f"http://{lan_ip}:{_port}"
        else:
            cloud_base = request.host_url.rstrip('/')

    cloud_url = f"{cloud_base}/mobile_login?token={token}"
    local_url = f"{request.host_url.rstrip('/')}/mobile_login?token={token}"

    # Yalnızca yeni üretilen tokeni iptal listesinden çıkar (eski sonlandırılmış oturumların kilidini kaldırma!)
    with _revoked_dealers_lock:
        _revoked_mobile_tokens.discard(token)
        _revoked_dealers.discard(target_bayi_kodu)

    # İstek bağlamından Bakanlık giriş bilgilerini oku
    u_user, u_pass, u_gln, _ = read_bkst_credentials()

    # 🌐 Merkez sunucuya tokeni ve depo stoklarını bildir (Senkron anlık teyit + Arka plan güvencesi)
    if not _is_server_host() and cloud_base.startswith("http") and not cloud_base.startswith("http://127.0.0.1") and not cloud_base.startswith("http://localhost"):
        def _sync_tok_remote():
            # Ağ kesintisine karşı artan beklemeli yeniden deneme; başarısız kalırsa zamanlayıcı (retry_pending_mobile_tokens) devralır
            for wait_s in (0, 3, 10, 30):
                if wait_s:
                    time.sleep(wait_s)
                try:
                    if _post_mobile_token_to_server(cloud_base, token, target_bayi_kodu, target_dealer_name,
                                                    target_dealer_gln or u_gln or '', created_at, expires_at, u_user, u_pass):
                        _mark_mobile_token_synced(token, True)
                        logger.info(f"Mobil token merkez sunucuya iletildi ({target_bayi_kodu})")
                        return
                except Exception as e_tok_sync:
                    logger.warning(f"Mobil token merkez sunucuya iletilemedi (bekleme {wait_s}s): {e_tok_sync}")
            logger.warning(f"Mobil token anlık iletilemedi, arka plan yeniden deneme kuyruğunda ({target_bayi_kodu})")

        sync_t = threading.Thread(target=_sync_tok_remote, daemon=True)
        sync_t.start()
        sync_t.join(timeout=0.8)

    # QR kod telefondan taranacağı için cloud veya lan adresini içerir
    qr_data_url = ""
    try:
        import qrcode
        import io
        import base64
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=10,
            border=2,
        )
        qr.add_data(cloud_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#0f172a", back_color="#ffffff")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        qr_b64 = base64.b64encode(buf.getvalue()).decode('ascii')
        qr_data_url = f"data:image/png;base64,{qr_b64}"
    except Exception as e_qr:
        logger.warning(f"QR code image generation warning: {e_qr}")

    return jsonify({
        'success': True,
        'token': token,
        'login_url': cloud_url,
        'local_login_url': local_url,
        'lan_login_url': lan_url,
        'cloud_login_url': cloud_url,
        'qr_data_url': qr_data_url,
        'bayi_kodu': target_bayi_kodu,
        'dealer_name': target_dealer_name,
        'dealer_gln': target_dealer_gln,
        'created_at': created_at,
        'expires_at': expires_at,
        'valid_hours': duration_hours
    })

@mobile_bp.route('/mobile_login', methods=['GET'])
def route_mobile_login():
    token = request.args.get('token', '').strip()
    client_ip = str(
        request.headers.get('CF-Connecting-IP')
        or request.headers.get('X-Forwarded-For')
        or request.headers.get('X-Real-IP')
        or request.remote_addr
        or ''
    ).split(',')[0].strip()
    if client_ip in ('127.0.0.1', 'localhost', '::1', ''):
        client_ip = get_local_ip()
    if not token:
        log_debug("MOBIL_OTURUM", "Mobil Giriş Başarısız", f"Giriş anahtarı (token) belirtilmedi. IP: {client_ip}", seviye="UYARI")
        return render_template('mobile_login_expired.html', 
                               error='Giriş anahtarı belirtilmedi.')

    now_dt = datetime.now()
    now_str = now_dt.strftime('%Y-%m-%d %H:%M:%S')

    # 1. Bellek içi İptal Kontrolü
    with _revoked_dealers_lock:
        if token in _revoked_mobile_tokens:
            log_debug("MOBIL_OTURUM", "Sonlandırılmış QR ile Mobil Giriş Engellendi", f"Bu personelin oturumu sonlandırılmıştır. Token: {token[:16]}..., IP: {client_ip}", seviye="UYARI")
            return render_template('mobile_login_expired.html', 
                                   error='Bu personelin oturumu bayi tarafından sonlandırılmıştır. Lütfen masaüstü uygulamasından yeni bir karekod okutunuz.')

    with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
        c = conn.cursor()
        c.execute("""
            SELECT token, bayi_kodu, dealer_name, dealer_gln, expires_at, is_active, login_count
            FROM mobile_quick_tokens
            WHERE token = ?
        """, (token,))
        row = c.fetchone()

        # Token yalnızca kimliği doğrulanmış kayıtla veritabanına girer; kayıt yoksa giriş reddedilir.
        if not row:
            log_debug("MOBIL_OTURUM", "Geçersiz QR ile Mobil Giriş Denendi", f"Geçersiz veya veritabanında bulunamayan token: {token[:20]}..., IP: {client_ip}", seviye="UYARI")
            return render_template('mobile_login_expired.html', 
                                   error='Geçersiz veya süresi dolmuş karekod! Lütfen masaüstü uygulamasından yeni bir karekod okutunuz.')

        t_token, t_bayi_kodu, t_dealer_name, t_dealer_gln, t_expires_at, t_is_active, t_login_cnt = row

        if not t_is_active:
            log_debug("MOBIL_OTURUM", "Devre Dışı Bırakılmış QR ile Giriş Denendi", f"Devre dışı token: {token[:20]}..., Bayi: {t_dealer_name}, IP: {client_ip}", seviye="UYARI", bayi_kodu=t_bayi_kodu)
            return render_template('mobile_login_expired.html', 
                                   error='Bu karekod devre dışı bırakılmış. Lütfen masaüstü uygulamasından yeni bir karekod oluşturunuz.')

        # Süre kontrolü: Hem timestamp hem string kontrolü
        is_expired = False
        try:
            exp_parsed = datetime.strptime(t_expires_at, '%Y-%m-%d %H:%M:%S')
            if exp_parsed < now_dt:
                is_expired = True
        except Exception:
            if t_expires_at < now_str:
                is_expired = True

        if is_expired:
            log_debug("MOBIL_OTURUM", "Süresi Dolan QR ile Mobil Giriş", f"Karekodun süresi dolmuş ({t_expires_at}). Bayi: {t_dealer_name}, IP: {client_ip}", seviye="UYARI", bayi_kodu=t_bayi_kodu)
            return render_template('mobile_login_expired.html', 
                                   error=f'Bu karekodun geçerlilik süresi dolmuş ({t_expires_at}). Güvenlik gereği lütfen masaüstü uygulamasından yeni bir karekod oluşturunuz.')

        # 🔓 Bayi yeni bir QR oluşturmuş ve personel yeni QR okutuyorsa eski bayi kilidini tamamen kaldır:
        with _revoked_dealers_lock:
            _revoked_staff_dealers.discard(t_bayi_kodu)
            _revoked_mobile_tokens.discard(token)
            _revoked_dealers.discard(t_bayi_kodu)
        AuthService.get_instance().unrevoke_dealer_staff(t_bayi_kodu)
        try:
            c.execute("DELETE FROM sistem_ayarlari WHERE anahtar = ?", (f"staff_revoked_at_{t_bayi_kodu}",))
        except Exception as e_del_rev:
            logger.warning(f"Eski personel kilit kaydı silinirken hata: {e_del_rev}")

        c.execute("""
            UPDATE mobile_quick_tokens 
            SET login_count = login_count + 1, last_used_at = ? 
            WHERE token = ?
        """, (now_str, token))
        conn.commit()

    from flask import session as flask_session
    flask_session['dealer_logged_in'] = True
    flask_session['active_bayi_kodu'] = t_bayi_kodu
    try:
        b_info = get_bayi_by_code(t_bayi_kodu)
        if b_info and b_info[3]:
            flask_session['dealer_username'] = decrypt_credential(b_info[3])
    except Exception as _ignored_err:
        logger.debug(f"Suppressed notice: {_ignored_err}")
    flask_session['dealer_name'] = clean_user_name(t_dealer_name)
    flask_session['dealer_gln'] = t_dealer_gln or ''
    flask_session['mobile_quick_login'] = True
    flask_session['is_staff'] = True
    flask_session['mobile_token'] = token
    flask_session['token_expires_at'] = t_expires_at
    flask_session['token_created_at'] = now_str
    flask_session.permanent = True

    # Geçerli ve aktif bir QR kod okutularak giriş yapıldığında bu oturuma izin ver
    with _revoked_dealers_lock:
        _revoked_staff_dealers.discard(t_bayi_kodu)
        _revoked_mobile_tokens.discard(token)

    cid_mob = str(request.cookies.get('bkst_device_id') or '').strip()
    if cid_mob:
        AuthService.get_instance().unrevoke_device_session(cid_mob)
    AuthService.get_instance().unrevoke_dealer_staff(t_bayi_kodu)

    cookie_dev_id = str(request.cookies.get('bkst_device_id') or '').strip()
    device_id = cookie_dev_id if cookie_dev_id else f"mob_{hashlib.md5(token.encode('utf-8')).hexdigest()[:10]}"
    try:
        user_agent = request.headers.get('User-Agent', '')
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn_dev:
            c_dev = conn_dev.cursor()
            c_dev.execute("DELETE FROM aktif_cihazlar WHERE bayi_kodu = ? AND (cihaz_id = ? OR cihaz_id = ?)", (t_bayi_kodu, f"mob_{token[:8]}", device_id))
            c_dev.execute("""
                INSERT OR REPLACE INTO aktif_cihazlar 
                (bayi_kodu, cihaz_id, cihaz_adi, cihaz_turu, ip_adresi, user_agent, aktif_sayfa, son_gorulme, durum)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ONLINE')
            """, (t_bayi_kodu, device_id, f"📱 Personel ({t_dealer_name[:12]})", "📱 Mobil Personel (Sayım)", client_ip, user_agent, "📱 Mobil Depo Sayımı", now_str))
            conn_dev.commit()
    except Exception as _ignored_err:
        logger.debug(f"Suppressed notice: {_ignored_err}")
    logger.info(f"📱 Mobil Giriş Başarılı: '{t_dealer_name}' ({t_bayi_kodu}) QR token ile oturum açtı.")
    log_debug("MOBIL_OTURUM", f"📱 Mobil Personel Giriş Yaptı: {t_dealer_name}", f"Cihaz: {device_id}, IP: {client_ip}, Geçerlilik: {t_expires_at}", seviye="INFO", bayi_kodu=t_bayi_kodu)
    resp = make_response(redirect('/cikis'))
    try:
        resp.set_cookie('bkst_device_id', device_id, max_age=31536000, path='/', samesite='Lax')
        resp.set_cookie('bkst_staff_token', token, max_age=86400 * 7, path='/', samesite='Lax')
    except Exception as e_ck:
        logger.debug(f"Mobil çerez tanımlama hatası: {e_ck}")
    return resp

@mobile_bp.route('/api/mobile/staff_login', methods=['POST'])
def api_mobile_staff_login():
    """Mobil APK üzerinden personel QR / token ile JSON tabanlı oturum açma."""
    from core.crypto import generate_mobile_session_token
    data = request.get_json(silent=True) or {}
    raw_input = str(data.get('token') or data.get('qr') or '').strip()
    if 'token=' in raw_input:
        raw_input = raw_input.split('token=')[-1].split('&')[0].strip()
    token = raw_input
    if not token or not token.startswith('qrm.'):
        return jsonify({'success': False, 'error': 'Geçerli bir personel karekodu (qrm....) okutunuz.'}), 400

    with _revoked_dealers_lock:
        if token in _revoked_mobile_tokens:
            return jsonify({'success': False, 'error': 'Bu personel karekodu bayi tarafından sonlandırılmıştır.'}), 403

    now_dt = datetime.now()
    now_str = now_dt.strftime('%Y-%m-%d %H:%M:%S')

    with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
        c = conn.cursor()
        row = c.execute(
            "SELECT token, bayi_kodu, dealer_name, dealer_gln, expires_at, is_active FROM mobile_quick_tokens WHERE token = ?",
            (token,)
        ).fetchone()
        if not row:
            return jsonify({'success': False, 'error': 'Geçersiz veya süresi dolmuş personel karekodu.'}), 401

        t_token, t_bayi_kodu, t_dealer_name, t_dealer_gln, t_expires_at, t_is_active = row
        if not t_is_active or (t_expires_at and t_expires_at < now_str):
            return jsonify({'success': False, 'error': 'Bu personel karekodunun süresi dolmuş veya kapatılmış.'}), 401

        c.execute("UPDATE mobile_quick_tokens SET login_count = login_count + 1, last_used_at = ? WHERE token = ?", (now_str, token))
        conn.commit()

    dealer_u = ''
    try:
        b_info = get_bayi_by_code(t_bayi_kodu)
        if b_info and b_info[3]:
            dealer_u = decrypt_credential(b_info[3])
    except Exception as e_dec:
        logger.error("Failed to decrypt dealer credentials for %s: %s", t_bayi_kodu, e_dec, exc_info=True)

    clean_dname = clean_user_name(t_dealer_name)
    flask_session['dealer_logged_in'] = True
    flask_session['active_bayi_kodu'] = t_bayi_kodu
    flask_session['dealer_username'] = dealer_u
    flask_session['dealer_name'] = clean_dname
    flask_session['dealer_gln'] = t_dealer_gln or ''
    flask_session['mobile_quick_login'] = True
    flask_session['is_staff'] = True
    flask_session['mobile_token'] = token
    flask_session['token_expires_at'] = t_expires_at
    flask_session['token_created_at'] = now_str
    flask_session.permanent = True

    mob_sess_tok = generate_mobile_session_token({
        'role': 'personel',
        'is_staff': True,
        'bayi_kodu': t_bayi_kodu,
        'username': dealer_u,
        'user_name': clean_dname,
        'gln': t_dealer_gln or '',
        'mobile_token': token
    })
    return jsonify({
        'success': True,
        'role': 'personel',
        'is_staff': True,
        'bayi_kodu': t_bayi_kodu,
        'user_name': clean_dname,
        'gln': t_dealer_gln or '',
        'expires_at': t_expires_at,
        'mobile_session_token': mob_sess_tok
    })

@mobile_bp.route('/download/QR_Compare.apk', methods=['GET'])
@mobile_bp.route('/download/app.apk', methods=['GET'])
def route_download_apk():
    from core.constants import BASE_DIR
    apk_path = os.path.join(BASE_DIR, 'QR_Compare.apk')
    if not os.path.exists(apk_path):
        apk_path = os.path.join(BASE_DIR, 'static', 'QR_Compare.apk')
    if os.path.exists(apk_path):
        return send_file(apk_path, as_attachment=True, download_name='QR_Compare.apk', mimetype='application/vnd.android.package-archive')
    return jsonify({'error': 'APK dosyası bulunamadı.'}), 404

