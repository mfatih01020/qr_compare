# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - SENKRONIZASYON VE TUNEL BLUEPRINT (SYNC BP)
Merkez-bayi cift yonlu senkronizasyon, Cloudflare tunel durumu ve uzak ayarlar.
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
import hmac
import urllib.parse
from core.config import AppConfig, is_allowed_server_url
FIREBASE_RELAY_URL = 'https://qr-stok-64d79-default-rtdb.europe-west1.firebasedatabase.app'
import subprocess
from datetime import datetime
from typing import Dict, Any, List, Optional
from flask import Blueprint, request, jsonify, render_template, redirect, make_response, send_file, session as flask_session

from core.constants import DB_PATH, BASE_DIR
from core.crypto import decrypt_credential, encrypt_credential
from services.auth_service import AuthService, is_admin_authenticated

logger = logging.getLogger("qr_compare.sync_bp")
sync_bp = Blueprint('sync_bp', __name__)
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

_db_write_lock = _LockProxy('_db_write_lock')
_state_lock = _LockProxy('_state_lock')
_sync_lock = _LockProxy('_sync_lock')
_pending_logs_lock = _LockProxy('_pending_logs_lock')
_settings_mem_lock = _LockProxy('_settings_mem_lock')
_bkst_session_lock = _LockProxy('_bkst_session_lock')
_local_count_lock = _LockProxy('_local_count_lock')
_template_vars_lock = _LockProxy('_template_vars_lock')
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
_user_cache_map = _DictProxy('_user_cache_map')
from core.state import _global_state
_cache_access_order = _global_state.cache_access_order
_pending_client_debug_logs = _global_state.pending_client_debug_logs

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
try:
    from workers.sync_worker import _sync_http_post, _sync_http_get, _flush_pending_deletes, _set_sync_flag
except Exception:
    _sync_http_post = lambda url, **kw: requests.post(url, **kw)
    _sync_http_get = lambda url, **kw: requests.get(url, **kw)
    _flush_pending_deletes = lambda *a, **kw: None
    _set_sync_flag = lambda *a, **kw: None

mark_locally_deleted = lambda *a, **kw: _get_app_symbol('mark_locally_deleted')(*a, **kw)
normalize_qr = lambda *a, **kw: _get_app_symbol('normalize_qr')(*a, **kw)
parse_gs1_qr = lambda *a, **kw: _get_app_symbol('parse_gs1_qr')(*a, **kw)
acquire_sync_lock = lambda *a, **kw: _get_app_symbol('acquire_sync_lock')(*a, **kw)
release_sync_lock = lambda *a, **kw: _get_app_symbol('release_sync_lock')(*a, **kw)
is_recently_deleted = lambda *a, **kw: _get_app_symbol('is_recently_deleted')(*a, **kw)
get_current_tunnel_url = lambda *a, **kw: _get_app_symbol('get_current_tunnel_url')(*a, **kw)
get_local_ip = lambda *a, **kw: _get_app_symbol('get_local_ip')(*a, **kw)
get_local_inventory_brands = lambda *a, **kw: _get_app_symbol('get_local_inventory_brands')(*a, **kw)
_get_bku_rehber_rows = lambda *a, **kw: _get_app_symbol('_get_bku_rehber_rows')(*a, **kw)
_merge_bku_rehber_rows = lambda *a, **kw: _get_app_symbol('_merge_bku_rehber_rows')(*a, **kw)
publish_tunnel_to_firebase = lambda *a, **kw: _get_app_symbol('publish_tunnel_to_firebase')(*a, **kw)
def _read_log_file_lines(path, tail_count=500):
    """Verilen log dosyasının son satırlarını döndürür (bellek dostu: yalnızca son N satır tutulur)."""
    from collections import deque
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return list(deque(f, maxlen=int(tail_count)))
import_app_log_to_debug_logs = lambda *a, **kw: _get_app_symbol('import_app_log_to_debug_logs')(*a, **kw)
_start_cloudflare_tunnel = lambda *a, **kw: _get_app_symbol('_start_cloudflare_tunnel')(*a, **kw)
_tunnel_proc = lambda: _get_app_symbol('_tunnel_proc')
PUBLIC_TUNNEL_URL = ""

# ==============================================================================

def _authenticate_dealer_request(data, conn=None):
    """
    Tüm senkronizasyon ve veri aktarım uçları için katı, zaman-sabit kimlik doğrulayıcı.
    Dönüş: (success: bool, error_msg: str, status_code: int, target_bayi_kodu: str, dealer_row: tuple)
    dealer_row: (id, bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum)
    """
    from flask import session as flask_session

    # 1. Admin oturumu veya Admin Token varsa doğrudan yetkili
    from services.auth_service import is_admin_authenticated
    if flask_session.get('is_admin') or is_admin_authenticated(request):
        req_code = str(data.get('bayi_kodu') or '').strip()
        code = req_code or flask_session.get('active_bayi_kodu') or 'bayi_1'
        return True, "", 200, code, None

    bayi_kodu = str(data.get('bayi_kodu') or '').strip()
    raw_u = str(data.get('bkst_kullanici') or data.get('username') or '').strip()
    raw_p = str(data.get('bkst_sifre') or data.get('password') or '').strip()

    plain_u = decrypt_credential(raw_u) if raw_u.startswith('ENC:') else raw_u
    plain_p = decrypt_credential(raw_p) if raw_p.startswith('ENC:') else raw_p

    # 2. Aynı oturumda aktif olarak giriş yapmış bayi kontrolü
    sess_bk = str(flask_session.get('active_bayi_kodu') or '').strip()
    if flask_session.get('dealer_logged_in') and sess_bk:
        if not bayi_kodu or bayi_kodu == sess_bk:
            return True, "", 200, sess_bk, None

    # 3. Parametre denetimi: bayi_kodu veya kullanıcı bilgisi mutlaka belirtilmelidir
    if not bayi_kodu and not plain_u:
        return False, "Eksik parametre: Bayi kodu veya kullanıcı bilgisi gereklidir.", 400, "", None

    close_conn = False
    if conn is None:
        conn = sqlite3.connect(DB_PATH, timeout=5.0)
        close_conn = True

    try:
        c = conn.cursor()
        c.execute("SELECT id, bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum, COALESCE(test_modu, 0) FROM bayiler")
        rows = c.fetchall()

        matched_dealer = None
        # Öncelikle kullanıcı adı ile eşleştir (50-100 bayi izolasyonu)
        if plain_u:
            for r in rows:
                r_u = decrypt_credential(r[3]).strip() if r[3] else ""
                if r_u == plain_u or r[3] == raw_u or r[1] == plain_u:
                    matched_dealer = r
                    break

        # Kullanıcı adıyla bulunamadıysa bayi_kodu ile ara
        if not matched_dealer and bayi_kodu:
            for r in rows:
                if r[1] == bayi_kodu:
                    matched_dealer = r
                    break

        if not matched_dealer:
            return False, "Yetkisiz erişim: Bayi kaydı bulunamadı.", 401, "", None

        d_id, d_code, d_name, d_enc_u, d_enc_p, d_gln, d_durum, d_test = matched_dealer

        # Durum Denetimi (Lisans / İptal)
        if str(d_durum or '').upper().strip() != 'AKTIF':
            return False, "⛔ Bayilik yetkiniz durdurulmuştur veya yetkiniz bulunmamaktadır!", 403, d_code, matched_dealer

        # Şifre Doğrulama (Zaman-sabit hmac.compare_digest)
        d_plain_p = decrypt_credential(d_enc_p).strip() if d_enc_p else ""
        if d_plain_p:
            if not plain_p:
                return False, "Yetkisiz erişim: Bayi şifresi gereklidir.", 401, d_code, matched_dealer
            if not hmac.compare_digest(d_plain_p, plain_p):
                logger.warning(f"🚨 Bayi şifre doğrulaması başarısız: Bayi: {d_code}")
                return False, "❌ Giriş Başarısız: Girdiğiniz şifre hatalı!", 401, d_code, matched_dealer
        else:
            # Bayi şifresi DB'de boşsa, ancak istekte şifre gönderilmişse sunucu anahtarıyla kaydet; aksi halde reddet
            if not plain_p:
                return False, "Yetkisiz erişim: Bayi şifresi kayıtlı değil veya girilmedi.", 401, d_code, matched_dealer
            try:
                conn.execute("UPDATE bayiler SET bkst_sifre = ? WHERE id = ?", (encrypt_credential(plain_p), d_id))
                conn.commit()
            except Exception as e_p_up:
                logger.debug(f"Dealer initial pass save notice: {e_p_up}")

        return True, "", 200, d_code, matched_dealer
    finally:
        if close_conn:
            conn.close()

@sync_bp.route('/api/sync/push', methods=['POST'])
def api_sync_push_to_server():
    """
    İstemci cihazların (dükkandaki bilgisayar / terminal) yerel veritabanında okutulmuş
    çıkış kayıtlarını, satış arşivini ve çiftçileri merkezi sunucuya aktarmasını sağlar.
    """
    data = request.get_json(silent=True) or {}
    conn = None
    try:
        # NEDEN: Bayi bazlı kilit; /delete ve cikis_bp yazımlarıyla aynı kilidi paylaşır (global kilit onlarla çakışmıyordu).
        with get_dealer_write_lock(str(data.get('bayi_kodu') or '').strip()):
            conn = sqlite3.connect(DB_PATH, timeout=30.0)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=30000")
            c = conn.cursor()

            ok, err, status_code, target_bayi_kodu, dealer_row = _authenticate_dealer_request(data, conn)
            if not ok:
                conn.close()
                return jsonify({'success': False, 'error': err, 'unauthorized': True}), status_code

            push_cid = str(data.get('cihaz_id') or '').strip()
            if push_cid or data.get('clear_admin'):
                try:
                    from core.security_shield import SecurityShield
                    if push_cid:
                        SecurityShield.get_instance().set_admin_device(push_cid, False)
                        c.execute("DELETE FROM aktif_cihazlar WHERE cihaz_id = ? AND bayi_kodu = 'ADMIN'", (push_cid,))
                except Exception as _e_ign:
                    logger.warning("Senkron yan işlemi başarısız: %s", _e_ign, exc_info=True)

            # Eğer bayinin kullanıcı adı, şifresi veya adı istemciden geldiyse sunucudaki kayıtlı bilgileri sunucu anahtarıyla güncelle
            raw_bk_u = str(data.get('bkst_kullanici') or '').strip()
            raw_bk_p = str(data.get('bkst_sifre') or '').strip()
            plain_u = decrypt_credential(raw_bk_u) if raw_bk_u.startswith('ENC:') else raw_bk_u
            plain_p = decrypt_credential(raw_bk_p) if raw_bk_p.startswith('ENC:') else raw_bk_p
            gln_no = str(data.get('gln_no') or '').strip()
            bayi_adi = str(data.get('bayi_adi') or '').strip()

            if dealer_row:
                d_id = dealer_row[0]
                # Sunucudaki geçerli şifreyi/kullanıcıyı rutin veri itiminde (push) asla ezme!
                srv_u = dealer_row[3] or ''
                srv_p = dealer_row[4] or ''
                new_sifre = srv_p if srv_p.strip() else (encrypt_credential(plain_p) if plain_p else '')
                new_user = srv_u if srv_u.strip() else (encrypt_credential(plain_u) if plain_u else '')
                new_gln = gln_no if gln_no else dealer_row[5]
                clean_incoming_adi = clean_user_name(bayi_adi)
                old_clean_adi = clean_user_name(dealer_row[2] or '')
                if clean_incoming_adi and not clean_incoming_adi.isdigit():
                    new_adi = clean_incoming_adi
                elif old_clean_adi and not old_clean_adi.isdigit():
                    new_adi = old_clean_adi
                else:
                    new_adi = clean_incoming_adi or old_clean_adi
                c.execute("""
                    UPDATE bayiler 
                    SET bkst_kullanici = ?, bkst_sifre = ?, gln_no = ?, bayi_adi = ?
                    WHERE id = ?
                """, (new_user, new_sifre, new_gln, new_adi, d_id))
                conn.commit()

            inserted_cikis = 0
            updated_cikis = 0
            now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

            # 1. Çıkış Kayıtları (Okutulan Karekodlar)
            if data.get('temizle_once'):
                c.execute("UPDATE cikis_kayitlari SET silindi = 1, silinme_tarihi = ?, sync_durum = 'ESITLENDI' WHERE (bayi_kodu = ?) AND COALESCE(silindi, 0) = 0", (now_dt, target_bayi_kodu))

            cikis_items = data.get('cikis_kayitlari') or data.get('records') or []
            for itm in cikis_items:
                hk = itm.get('ham_karekod') or ''
                seri = itm.get('seri_no') or ''
                barkod = itm.get('barkod') or ''

                existing_row = None
                if hk:
                    c.execute("SELECT id, tarih, COALESCE(silindi, 0), COALESCE(silinme_tarihi, '') FROM cikis_kayitlari WHERE ham_karekod = ? AND (bayi_kodu = ?)", (hk, target_bayi_kodu))
                    existing_row = c.fetchone()
                elif seri and barkod:
                    c.execute("SELECT id, tarih, COALESCE(silindi, 0), COALESCE(silinme_tarihi, '') FROM cikis_kayitlari WHERE seri_no = ? AND barkod = ? AND (bayi_kodu = ?)", (seri, barkod, target_bayi_kodu))
                    existing_row = c.fetchone()

                itm_dev_name = str(itm.get('cihaz_adi') or 'Masaüstü PC').strip()
                itm_dev_id = str(itm.get('cihaz_id') or '').strip()

                is_item_deleted = 1 if itm.get('silindi') in (1, '1', True) else 0
                del_time = itm.get('silinme_tarihi') or ''
                raw_cli_tarih = str(itm.get('tarih') or '').strip()
                cli_tarih = now_dt
                if raw_cli_tarih:
                    try:
                        dt_parsed = datetime.strptime(raw_cli_tarih[:19], '%Y-%m-%d %H:%M:%S')
                        diff_sec = (dt_parsed - datetime.now()).total_seconds()
                        if -86400 * 365 < diff_sec < 600:
                            cli_tarih = raw_cli_tarih
                    except Exception:
                        cli_tarih = now_dt
                cli_ts = del_time if is_item_deleted else cli_tarih

                # 🛡️ Yakın zamanda silinmiş karekod koruması (Resurrection Shield)
                # Yalnızca istemciden de silindi bildirimi (is_item_deleted == 1) geldiyse dikkate alınır.
                # Aktif bir okutma (is_item_deleted == 0) ise kullanıcı bu ürünü bilerek okutmuştur, engelleme!
                if not is_item_deleted:
                    try:
                        from services.exit_service import unmark_locally_deleted
                        unmark_locally_deleted(hk)
                        if seri:
                            unmark_locally_deleted(seri)
                    except Exception as _e_ign:
                        logger.warning("Senkron yan işlemi başarısız: %s", _e_ign, exc_info=True)
                else:
                    if is_recently_deleted(hk, 86400) or is_recently_deleted(seri, 86400):
                        continue

                if not existing_row:
                    c.execute("""
                        INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, koli_no, seri_no, parti_no, uretim_tarihi, skt, ham_karekod, bayi_kodu, sync_durum, cihaz_adi, cihaz_id, silindi, silinme_tarihi)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ESITLENDI', ?, ?, ?, ?)
                    """, (
                        cli_tarih,
                        itm.get('urun_adi') or '',
                        barkod,
                        itm.get('koli_no') or '',
                        seri,
                        itm.get('parti_no') or '',
                        itm.get('uretim_tarihi') or '',
                        itm.get('skt') or '',
                        hk,
                        target_bayi_kodu,
                        itm_dev_name,
                        itm_dev_id,
                        is_item_deleted,
                        del_time
                    ))
                    if not is_item_deleted:
                        inserted_cikis += 1
                else:
                    existing_id, srv_tarih, srv_silindi, srv_sil_tarihi = existing_row
                    srv_ts = srv_sil_tarihi if srv_silindi == 1 else srv_tarih

                    # En Son Değişiklik Kuralı:
                    if is_item_deleted and srv_ts and cli_ts and srv_ts > cli_ts and srv_silindi == 0:
                        # Sunucudaki taze okutma istemcideki eski silmeden daha yeni ise sunucu korunur
                        continue

                    # 🛡️ Silinmiş Ürün Canlandırma Kuralı:
                    # Sunucuda bu ürün zaten silinmişse (srv_silindi == 1) ve istemciden aktif (is_item_deleted == 0) geldiyse:
                    # Kullanıcı barkodu yeniden okuttuğu için CANLANDIRILIR (silindi=0 yapılır).
                    # Yalnızca sunucudaki silinme tarihi istemcinin taze okutmasından daha yeni ise (srv_ts > cli_tarih) silme korunur.
                    if not is_item_deleted and srv_silindi == 1:
                        if srv_ts and cli_tarih and srv_ts > cli_tarih:
                            continue
                        updated_cikis += 1

                    if is_item_deleted:
                        if hk:
                            c.execute("""
                                UPDATE cikis_kayitlari 
                                SET silindi = 1, silinme_tarihi = COALESCE(NULLIF(?, ''), silinme_tarihi, ?), sync_durum = 'ESITLENDI'
                                WHERE ham_karekod = ? AND (bayi_kodu = ?)
                            """, (del_time, now_dt, hk, target_bayi_kodu))
                        else:
                            c.execute("""
                                UPDATE cikis_kayitlari 
                                SET silindi = 1, silinme_tarihi = COALESCE(NULLIF(?, ''), silinme_tarihi, ?), sync_durum = 'ESITLENDI'
                                WHERE id = ?
                            """, (del_time, now_dt, existing_id))
                    else:
                        if hk:
                            c.execute("""
                                UPDATE cikis_kayitlari 
                                SET tarih = COALESCE(NULLIF(?, ''), tarih),
                                    urun_adi = COALESCE(NULLIF(?, ''), urun_adi),
                                    barkod = COALESCE(NULLIF(?, ''), barkod),
                                    koli_no = COALESCE(NULLIF(?, ''), koli_no),
                                    seri_no = COALESCE(NULLIF(?, ''), seri_no),
                                    parti_no = COALESCE(NULLIF(?, ''), parti_no),
                                    uretim_tarihi = COALESCE(NULLIF(?, ''), uretim_tarihi),
                                    skt = COALESCE(NULLIF(?, ''), skt),
                                    cihaz_adi = COALESCE(NULLIF(?, ''), cihaz_adi),
                                    cihaz_id = COALESCE(NULLIF(?, ''), cihaz_id),
                                    silindi = 0,
                                    silinme_tarihi = NULL,
                                    sync_durum = 'ESITLENDI'
                                WHERE id = ?
                            """, (
                                cli_tarih,
                                itm.get('urun_adi'),
                                barkod,
                                itm.get('koli_no'),
                                seri,
                                itm.get('parti_no'),
                                itm.get('uretim_tarihi'),
                                itm.get('skt'),
                                itm_dev_name,
                                itm_dev_id,
                                existing_id
                            ))
                            c.execute("""
                                DELETE FROM cikis_kayitlari
                                WHERE ham_karekod = ? AND id != ? AND (bayi_kodu = ?)
                            """, (hk, existing_id, target_bayi_kodu))
                        else:
                            c.execute("""
                                UPDATE cikis_kayitlari 
                                SET tarih = COALESCE(NULLIF(?, ''), tarih),
                                    urun_adi = COALESCE(NULLIF(?, ''), urun_adi),
                                    barkod = COALESCE(NULLIF(?, ''), barkod),
                                    koli_no = COALESCE(NULLIF(?, ''), koli_no),
                                    seri_no = COALESCE(NULLIF(?, ''), seri_no),
                                    parti_no = COALESCE(NULLIF(?, ''), parti_no),
                                    uretim_tarihi = COALESCE(NULLIF(?, ''), uretim_tarihi),
                                    skt = COALESCE(NULLIF(?, ''), skt),
                                    cihaz_adi = COALESCE(NULLIF(?, ''), cihaz_adi),
                                    cihaz_id = COALESCE(NULLIF(?, ''), cihaz_id),
                                    silindi = 0,
                                    silinme_tarihi = NULL,
                                    sync_durum = 'ESITLENDI'
                                WHERE id = ?
                            """, (
                                cli_tarih,
                                itm.get('urun_adi'),
                                barkod,
                                itm.get('koli_no'),
                                seri,
                                itm.get('parti_no'),
                                itm.get('uretim_tarihi'),
                                itm.get('skt'),
                                itm_dev_name,
                                itm_dev_id,
                                existing_id
                            ))
                    updated_cikis += 1

            # Mükerrer satırları kesin olarak temizle (Her bayinin kendi kayıtları korunur)
            c.execute("""
                DELETE FROM cikis_kayitlari
                WHERE id NOT IN (
                    SELECT MAX(id)
                    FROM cikis_kayitlari
                    WHERE ham_karekod IS NOT NULL AND ham_karekod != ''
                    GROUP BY ham_karekod, COALESCE(bayi_kodu, 'bayi_1')
                )
                AND ham_karekod IS NOT NULL AND ham_karekod != ''
            """)

            # 2. Satış Arşivi
            satis_items = data.get('satis_arsivi', [])
            inserted_satis = 0
            for itm in satis_items:
                hk = itm.get('ham_karekod') or ''
                seri = itm.get('seri_no') or ''
                if hk:
                    c.execute("SELECT id FROM satis_arsivi WHERE ham_karekod = ? AND (bayi_kodu = ?)", (hk, target_bayi_kodu))
                else:
                    c.execute("SELECT id FROM satis_arsivi WHERE seri_no = ? AND (bayi_kodu = ?)", (seri, target_bayi_kodu))
                if not c.fetchone():
                    c.execute("""
                        INSERT INTO satis_arsivi (tarih, urun_adi, barkod, seri_no, koli_no, ham_karekod, bayi_kodu)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (
                        itm.get('tarih') or now_dt,
                        itm.get('urun_adi') or '',
                        itm.get('barkod') or '',
                        seri,
                        itm.get('koli_no') or '',
                        hk,
                        target_bayi_kodu
                    ))
                    inserted_satis += 1

            # 3. Çiftçiler
            ciftciler = data.get('ciftciler', [])
            for cf in ciftciler:
                tc = cf.get('tc_no') or ''
                if tc:
                    c.execute("SELECT id FROM ciftciler WHERE tc_no = ? AND kullanici_adi = ?", (tc, target_bayi_kodu))
                    if not c.fetchone():
                        c.execute("""
                            INSERT OR IGNORE INTO ciftciler (ad_soyad, tc_no, telefon, il, ilce, koy, notlar, kullanici_adi)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """, (cf.get('ad_soyad') or 'Kayıtlı Çiftçi', tc, cf.get('telefon'), cf.get('il'), cf.get('ilce'), cf.get('koy'), cf.get('notlar'), target_bayi_kodu))

            # 3b. Bayi Depo Stok Verileri (bkst_depo_verileri) sunucuya iletilmez; doğrudan Bakanlık'tan çekilir.

            # Toplam güncel bekleyen kutu sayısı (sadece canlı olanlar)
            c.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE (bayi_kodu = ?) AND COALESCE(silindi, 0) = 0", (target_bayi_kodu,))
            total_pending = c.fetchone()[0]

            # Bayi son senkronizasyon saatini güncelle
            c.execute("UPDATE bayiler SET son_senkronizasyon = ? WHERE bayi_kodu = ?", (now_dt, target_bayi_kodu))
            conn.commit()
            conn.close()

        # 4. 3. Katman Merkezi Bulut Bilgi Havuzu (İlaç & Ruhsat Rotaları - conn kapandıktan sonra çalışır, Self-Deadlock olmaz!)
        bku_rehber_items = data.get('bku_rehber_items', [])
        if bku_rehber_items and isinstance(bku_rehber_items, list):
            try:
                _merge_bku_rehber_rows(bku_rehber_items, default_source='BAYI_KESIF')
                set_system_setting('bku_pool_rev', datetime.now().strftime('%Y%m%d%H%M%S'))
            except Exception as _e_bku_p:
                logger.warning("sync push bku_rehber_items birleştirme hatası: %s", _e_bku_p, exc_info=True)

        if inserted_cikis > 0 or updated_cikis > 0:
            # Başka bir cihazdan yeni okutma/güncelleme geldi: tüm cihazlar otomatik çeksin
            set_system_setting(f"exit_list_rev_{target_bayi_kodu}", str(int(time.time() * 1000)))

        log_debug("SENKRON", f"📥 İstemciden {inserted_cikis} Adet Çıkış Kaydı Merkeze Aktarıldı (Toplam Bekleyen: {total_pending})", seviye="INFO", bayi_kodu=target_bayi_kodu)

        return jsonify({
            'success': True,
            'bayi_kodu': target_bayi_kodu,
            'inserted_cikis': inserted_cikis,
            'total_pending': total_pending,
            'inserted_satis': inserted_satis,
            'bku_pool_rev': get_system_setting('bku_pool_rev', ''),
            'message': f'{inserted_cikis} adet yeni çıkış kaydı merkeze aktarıldı. Toplam bekleyen kutu: {total_pending}'
        })
    except Exception as e:
        logger.error(f"api_sync_push error: {e}", exc_info=True)
        if conn is not None:
            try:
                conn.rollback()
                conn.close()
            except sqlite3.Error as e_cl:
                logger.warning("api_sync_push bağlantısı kapatılamadı: %s", e_cl)
        # NEDEN: İstemci 200 görürse kayıtları ESITLENDI sayıp veri kaybı yaşanır; hata 500 dönmeli.
        return jsonify({'success': False, 'error': str(e)}), 500

@sync_bp.route('/api/sync/delete', methods=['POST'])
def api_sync_delete_from_client():
    """İstemcide silinen kutuları sunucudan da siler (silme günlüğü)."""
    data = request.get_json(silent=True) or {}
    req_bayi = str(data.get('bayi_kodu') or '').strip()
    conn = None
    try:
        with get_dealer_write_lock(req_bayi):
            conn = sqlite3.connect(DB_PATH, timeout=10.0)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=30000")
            ok, err, status_code, code, _ = _authenticate_dealer_request(data, conn)
            if not ok:
                conn.close()
                return jsonify({'success': False, 'error': err, 'unauthorized': True}), status_code

            raw_hks = data.get('ham_karekodlar') or []
            if not raw_hks and data.get('ham_karekod'):
                raw_hks = [data.get('ham_karekod')]
            hks = [str(h).strip() for h in raw_hks if str(h).strip()]
            if not hks:
                conn.close()
                return jsonify({'success': True, 'deleted': 0, 'bayi_kodu': code})

            deleted = 0
            for i in range(0, len(hks), 500):
                chunk = hks[i:i + 500]
                ph = ','.join('?' * len(chunk))
                del_ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                cur = conn.execute(f"UPDATE cikis_kayitlari SET silindi = 1, silinme_tarihi = ?, sync_durum = 'ESITLENDI' WHERE ham_karekod IN ({ph}) AND (bayi_kodu = ?)",
                                   [del_ts] + chunk + [code])
                deleted += cur.rowcount
            conn.commit()
            conn.close()

        if deleted > 0:
            set_system_setting(f"exit_list_rev_{code}", str(int(time.time() * 1000)))
            log_debug("SENKRON", f"🗑️ İstemciden {deleted} kutu silme isteği uygulandı", seviye="INFO", bayi_kodu=code)
        return jsonify({'success': True, 'deleted': deleted, 'bayi_kodu': code})
    except Exception as e:
        logger.error(f"api_sync_delete error: {e}", exc_info=True)
        if conn is not None:
            try:
                conn.rollback()
                conn.close()
            except sqlite3.Error as e_cl:
                logger.warning("api_sync_delete bağlantısı kapatılamadı: %s", e_cl)
        return jsonify({'success': False, 'error': str(e)}), 500

@sync_bp.route('/api/sync/dealer_status', methods=['POST'])
def api_sync_dealer_status():
    """İstemcilerin yetki durumunu merkez sunucudan doğrulaması için güvenli endpoint."""
    data = request.get_json(silent=True) or {}
    try:
        with _db_write_lock:
            conn = sqlite3.connect(DB_PATH, timeout=30.0)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=30000")
            ok, err, status_code, b_kodu, matched = _authenticate_dealer_request(data, conn)
            if not ok:
                conn.close()
                return jsonify({'success': False, 'error': err, 'durum': 'PASIF', 'unauthorized': True}), status_code

            current_db_adi = clean_user_name(matched[2])
            req_b_adi = clean_user_name(str(data.get('bayi_adi') or '').strip())
            if req_b_adi and not req_b_adi.startswith('bayi_') and not req_b_adi.isdigit():
                if not current_db_adi or current_db_adi.startswith('bayi_') or current_db_adi.isdigit():
                    try:
                        conn.execute("UPDATE bayiler SET bayi_adi = ? WHERE id = ?", (req_b_adi, matched[0]))
                        conn.commit()
                        current_db_adi = req_b_adi
                    except Exception as e_up:
                        logger.debug(f"Dealer name update notice: {e_up}")
            conn.close()

        return jsonify({
            'success': True,
            'bayi_kodu': b_kodu,
            'durum': 'AKTIF',
            'bayi_adi': current_db_adi or (matched[2] if matched else ''),
            'test_modu': bool(matched[7] if matched and len(matched) > 7 else False),
            'gln_no': matched[5] if matched and len(matched) > 5 else '',
            'unauthorized': False
        })
    except Exception as e:
        logger.error(f"api_sync_dealer_status error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e), 'durum': 'PASIF', 'unauthorized': True}), 500

@sync_bp.route('/api/sync/dealer_registration', methods=['POST'])
def api_sync_dealer_registration():
    """İstemciden gelen yeni bayi üyelik talebini merkezi sunucu veritabanına ve bildirimlerine ekler."""
    data = request.get_json(silent=True) or {}
    b_kodu = str(data.get('bayi_kodu') or '').strip()
    b_adi = str(data.get('bayi_adi') or '').strip()
    raw_u = str(data.get('bkst_kullanici') or data.get('tc_no') or '').strip()
    raw_p = str(data.get('bkst_sifre') or '').strip()
    gln = str(data.get('gln_no') or '').strip()
    tc = str(data.get('tc_no') or '').strip()
    notif_msg = str(data.get('notif_msg') or '').strip()
    tarih = str(data.get('tarih') or datetime.now().strftime('%Y-%m-%d %H:%M:%S')).strip()
    durum_init = str(data.get('durum') or 'ONAY_BEKLIYOR').upper()
    telefon = str(data.get('telefon') or '').strip()
    yetkili_adi = str(data.get('yetkili_adi') or '').strip()
    req_tur = str(data.get('tur') or 'BAYI_BASVURUSU').strip()
    baslik_str = '📝 Yeni Bayi Kayıt Başvurusu' if req_tur == 'BAYI_BASVURUSU' else '🔔 Yeni Bayi Üyelik Talebi'

    if not b_kodu or not raw_u:
        return jsonify({'success': False, 'error': 'Eksik veri'}), 400

    plain_u = decrypt_credential(raw_u) if raw_u.startswith('ENC:') else raw_u
    plain_p = decrypt_credential(raw_p) if raw_p.startswith('ENC:') else raw_p
    enc_u = encrypt_credential(plain_u) if plain_u else ''
    enc_p = encrypt_credential(plain_p) if plain_p else ''

    try:
        conn = sqlite3.connect(DB_PATH, timeout=10.0)
        c = conn.cursor()
        
        # Bayiyi hem bayi_kodu, hem enc_u, hem düz TC, hem de GLN ile ara
        c.execute("SELECT id, bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum FROM bayiler")
        rows = c.fetchall()
        matched = None
        for r in rows:
            r_u = decrypt_credential(r[3]).strip() if r[3] else ""
            if (b_kodu and r[1] == b_kodu) or (plain_u and (r_u == plain_u or r[1] == plain_u)) or (gln and r[5] == gln):
                matched = r
                break

        valid_b_adi = clean_user_name(b_adi)
        is_real_name = bool(valid_b_adi and not valid_b_adi.startswith("bayi_") and not valid_b_adi.isdigit())

        # EĞER BAYİ ZATEN 'AKTIF' ONAYLI İSE: BİLDİRİM OLUŞTURMA!
        if matched and str(matched[6] or '').upper() == 'AKTIF':
            if is_real_name:
                c.execute("UPDATE bayiler SET son_senkronizasyon = ?, bayi_adi = ?, bkst_sifre = COALESCE(NULLIF(?, ''), bkst_sifre), telefon = COALESCE(NULLIF(?, ''), telefon), yetkili_kisi = COALESCE(NULLIF(?, ''), yetkili_kisi) WHERE id = ?", (tarih, valid_b_adi, enc_p, telefon, yetkili_adi, matched[0]))
            else:
                c.execute("UPDATE bayiler SET son_senkronizasyon = ?, bkst_sifre = COALESCE(NULLIF(?, ''), bkst_sifre), telefon = COALESCE(NULLIF(?, ''), telefon), yetkili_kisi = COALESCE(NULLIF(?, ''), yetkili_kisi) WHERE id = ?", (tarih, enc_p, telefon, yetkili_adi, matched[0]))
            conn.commit()
            conn.close()
            return jsonify({'success': True, 'already_active': True})

        if not matched:
            c.execute("""
                INSERT INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum, son_senkronizasyon, eklenme_tarihi, notlar, telefon, yetkili_kisi)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Uygulama üzerinden kayıt oluşturuldu', ?, ?)
            """, (b_kodu, valid_b_adi or b_adi, enc_u, enc_p, gln, durum_init, tarih, tarih, telefon, yetkili_adi))
        else:
            if is_real_name:
                c.execute("UPDATE bayiler SET durum = ?, gln_no = ?, bayi_adi = ?, bkst_sifre = COALESCE(NULLIF(?, ''), bkst_sifre), telefon = COALESCE(NULLIF(?, ''), telefon), yetkili_kisi = COALESCE(NULLIF(?, ''), yetkili_kisi) WHERE id = ?", (durum_init, gln, valid_b_adi, enc_p, telefon, yetkili_adi, matched[0]))
            else:
                c.execute("UPDATE bayiler SET durum = ?, gln_no = ?, bkst_sifre = COALESCE(NULLIF(?, ''), bkst_sifre), telefon = COALESCE(NULLIF(?, ''), telefon), yetkili_kisi = COALESCE(NULLIF(?, ''), yetkili_kisi) WHERE id = ?", (durum_init, gln, enc_p, telefon, yetkili_adi, matched[0]))

        # Bildirim sadece daha önce okunmamış bekleyen talep yoksa eklenir!
        c.execute("""
            SELECT id FROM sistem_bildirimleri 
            WHERE (bayi_kodu = ? OR tc_no = ?) AND okundu = 0 AND tur IN ('UYE_TALEBI', 'BAYI_BASVURUSU')
        """, (b_kodu, tc))
        existing_notif = c.fetchone()

        if not existing_notif:
            c.execute("""
                INSERT INTO sistem_bildirimleri (tarih, baslik, mesaj, tur, bayi_kodu, tc_no, sirket_adi, gln, okundu)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
            """, (tarih, baslik_str, notif_msg or f"TC: {tc} bilgisine sahip bayi kayıt başvurusu oluşturdu.", req_tur, b_kodu, tc, b_adi, gln))
            logger.info(f"🔔 İstemciden yeni bayi başvuru talebi başarıyla alındı: {b_adi} ({tc})")

        conn.commit()
        conn.close()
        return jsonify({'success': True})
    except Exception as e:
        logger.error(f"api_sync_dealer_registration error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500

@sync_bp.route('/api/sync/rev', methods=['POST'])
def api_sync_rev():
    """İstemcilerin değişiklik olup olmadığını hafifçe sorgulaması için güncel çıkış listesi revizyonu."""
    data = request.get_json(silent=True) or {}
    conn = None
    try:
        conn = sqlite3.connect(DB_PATH, timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=10000")
        ok, err, status_code, code, _ = _authenticate_dealer_request(data, conn)
        if not ok:
            return jsonify({'success': False, 'error': err, 'unauthorized': True}), status_code

        # İstemci masaüstü uygulaması (ServerPullWatcher) aktif olduğu sürece cihazı Çevrimiçi tut
        req_cid = str(data.get('cihaz_id') or request.headers.get('X-Device-Id') or '').strip()
        if data.get('unrevoke') or data.get('is_login'):
            if req_cid:
                AuthService.get_instance().unrevoke_device_session(req_cid)
        elif req_cid and AuthService.get_instance().is_device_revoked(req_cid):
            return jsonify({
                'success': False,
                'error': 'Bu cihazın oturumu sistem yöneticisi tarafından sonlandırılmıştır.',
                'unauthorized': True,
                'status': 'revoked',
                'redirect': '/login?error=cihaz_oturum_kapatildi'
            }), 401
        if req_cid and code:
            try:
                from core.security_shield import SecurityShield
                SecurityShield.get_instance().set_admin_device(req_cid, False)
                req_ip = str(
                    data.get('ip_adresi')
                    or request.headers.get('CF-Connecting-IP')
                    or request.headers.get('X-Forwarded-For')
                    or request.remote_addr
                    or ''
                ).split(',')[0].strip()
                if req_ip in ('127.0.0.1', 'localhost', '::1', ''):
                    req_ip = get_local_ip()
                if req_ip and req_ip not in ('127.0.0.1', 'localhost', '::1'):
                    SecurityShield.get_instance().set_admin_device(f"ip_{req_ip}", False)
                req_cname = str(data.get('cihaz_adi') or f"Windows PC ({req_ip})").strip()
                req_ctype = str(data.get('cihaz_turu') or 'Windows PC').strip()
                SecurityShield.get_instance().record_device_activity(req_cid, req_ip, is_write=False, payload_bytes=64, latency_ms=1.0, device_name=req_cname)
                now_rev_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                with _db_write_lock:
                    conn.execute("DELETE FROM aktif_cihazlar WHERE cihaz_id = ? AND bayi_kodu = 'ADMIN'", (req_cid,))
                    r_ex = conn.execute("""
                        SELECT id FROM aktif_cihazlar 
                        WHERE bayi_kodu = ? AND cihaz_id NOT LIKE 'mob_%' AND (cihaz_id = ? OR (cihaz_id LIKE 'pc_%' AND ? LIKE 'dsk_%'))
                        ORDER BY (CASE WHEN cihaz_id = ? THEN 0 ELSE 1 END), son_gorulme DESC LIMIT 1
                    """, (code, req_cid, req_cid, req_cid)).fetchone()
                    if r_ex:
                        conn.execute("""
                            UPDATE aktif_cihazlar
                            SET cihaz_id = ?, cihaz_adi = ?, cihaz_turu = ?, ip_adresi = ?, son_gorulme = ?, durum = 'ONLINE'
                            WHERE id = ?
                        """, (req_cid, req_cname, req_ctype, req_ip, now_rev_dt, r_ex[0]))
                        conn.execute("""
                            DELETE FROM aktif_cihazlar 
                            WHERE bayi_kodu = ? AND id != ? AND cihaz_id NOT LIKE 'mob_%' AND (cihaz_id = ? OR (cihaz_id LIKE 'pc_%' AND ? LIKE 'dsk_%'))
                        """, (code, r_ex[0], req_cid, req_cid))
                    else:
                        conn.execute("""
                            INSERT INTO aktif_cihazlar (bayi_kodu, cihaz_id, cihaz_adi, cihaz_turu, ip_adresi, user_agent, aktif_sayfa, son_gorulme, durum)
                            VALUES (?, ?, ?, ?, ?, 'QR_Compare Desktop', 'Masaüstü Uygulaması Açık', ?, 'ONLINE')
                        """, (code, req_cid, req_cname, req_ctype, req_ip, now_rev_dt))
                    conn.commit()
            except Exception as _e_dev_rev:
                try:
                    conn.rollback()
                except Exception as _e_rb:
                    logger.warning("DB rollback failed during sync rev: %s", _e_rb)
                logger.warning("sync_rev cihaz kaydı güncellenemedi: %s", _e_dev_rev)

        rev = get_system_setting(f"exit_list_rev_{code}", "")
        if not rev:
            _cnt = conn.execute("SELECT COUNT(*), COALESCE(MAX(id),0) FROM cikis_kayitlari WHERE bayi_kodu = ? AND COALESCE(silindi, 0) = 0", (code,)).fetchone()
            rev = f"auto_{_cnt[0]}_{_cnt[1]}"
        clear_history_rev = get_system_setting(f"clear_history_rev_{code}", "")
        clear_history_flags_raw = get_system_setting(f"clear_history_flags_{code}", "")
        clear_history_flags = {}
        if clear_history_flags_raw:
            try:
                clear_history_flags = json.loads(clear_history_flags_raw)
            except Exception as e_json:
                logger.warning(f"clear_history_flags JSON ayrıştırma hatası: {e_json}")
                clear_history_flags = {}
        bku_pool_rev = get_system_setting("bku_pool_rev", "")
        return jsonify({
            'success': True,
            'bayi_kodu': code,
            'rev': rev,
            'bku_pool_rev': bku_pool_rev,
            'clear_history_rev': clear_history_rev,
            'clear_history_flags': clear_history_flags
        })
    except Exception as e:
        logger.error(f"api_sync_rev error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception as _e_cl:
                logger.debug("DB close failed in api_sync_rev: %s", _e_cl)

@sync_bp.route('/api/sync/pull', methods=['POST'])
def api_sync_pull_from_server():
    """
    İstemci cihazların (dükkandaki bilgisayar veya yeni açılan cihazlar)
    merkez sunucudan o bayiye ait tüm çıkış kayıtlarını, satış arşivini, çiftçi verilerini
    ve 3. Katman İlaç/Ruhsat Bilgi Havuzunu çekmesini sağlar.
    """
    data = request.get_json(silent=True) or {}
    conn = None
    try:
        conn = sqlite3.connect(DB_PATH, timeout=10.0)
        c = conn.cursor()

        ok, err, status_code, bayi_kodu, dealer_row = _authenticate_dealer_request(data, conn)
        if not ok:
            conn.close()
            return jsonify({'success': False, 'error': err, 'unauthorized': True}), status_code

        # 1. Çıkış Kayıtları (Bekleyen çıkışlar)
        c.execute("""
            SELECT id, tarih, urun_adi, barkod, koli_no, seri_no, parti_no, uretim_tarihi, skt, ham_karekod, cihaz_adi, cihaz_id,
                   CASE WHEN COALESCE(silindi, 0) = 1 OR COALESCE(admin_gizli, 0) = 1 THEN 1 ELSE 0 END as silindi,
                   COALESCE(silinme_tarihi, '')
            FROM cikis_kayitlari
            WHERE bayi_kodu = ?
            ORDER BY id ASC
        """, (bayi_kodu,))
        cikis_rows = c.fetchall()
        cikis_items = []
        for r in cikis_rows:
            cikis_items.append({
                'id': r[0], 'tarih': r[1], 'urun_adi': r[2], 'barkod': r[3],
                'koli_no': r[4], 'seri_no': r[5], 'parti_no': r[6],
                'uretim_tarihi': r[7], 'skt': r[8], 'ham_karekod': r[9],
                'cihaz_adi': r[10] or 'Masaüstü PC', 'cihaz_id': r[11] or '',
                'silindi': r[12], 'silinme_tarihi': r[13]
            })

        # 2. Son 500 Satış Arşivi
        c.execute("""
            SELECT id, tarih, urun_adi, barkod, seri_no, koli_no, ham_karekod
            FROM satis_arsivi
            WHERE bayi_kodu = ?
            ORDER BY id DESC LIMIT 500
        """, (bayi_kodu,))
        satis_rows = c.fetchall()
        satis_items = []
        for r in satis_rows:
            satis_items.append({
                'id': r[0], 'tarih': r[1], 'urun_adi': r[2], 'barkod': r[3],
                'seri_no': r[4], 'koli_no': r[5], 'ham_karekod': r[6]
            })

        # 3. Kayıtlı Çiftçiler (Yalnızca bu bayiye ait çiftçiler - Tenant İzolasyonu)
        bkst_user = ""
        if dealer_row and len(dealer_row) > 3 and dealer_row[3]:
            bkst_user = decrypt_credential(dealer_row[3]) if str(dealer_row[3]).startswith("ENC:") else str(dealer_row[3])
        if not bkst_user:
            bkst_user = str(data.get('bkst_kullanici') or data.get('username') or '')

        c.execute("""
            SELECT id, ad_soyad, tc_no, telefon, il, ilce, koy, notlar 
            FROM ciftciler 
            WHERE kullanici_adi = ? OR (kullanici_adi = ? AND ? != '') OR (kullanici_adi IS NULL AND ? = 'bayi_1')
            ORDER BY ad_soyad ASC
        """, (bayi_kodu, bkst_user, bkst_user, bayi_kodu))
        ciftci_rows = c.fetchall()
        ciftciler = []
        for r in ciftci_rows:
            ciftciler.append({
                'id': r[0], 'ad_soyad': r[1], 'tc_no': r[2], 'telefon': r[3],
                'il': r[4], 'ilce': r[5], 'koy': r[6], 'notlar': r[7]
            })

        # 4. Bayi Depo Stok Verileri (bkst_depo_verileri) sunucudan indirilmez; her bayi doğrudan Bakanlık'tan çeker.
        depo_items = []

        current_rev = get_system_setting(f"exit_list_rev_{bayi_kodu}", "")
        bku_pool_rev = get_system_setting("bku_pool_rev", "")
        conn.close()

        # 5. 3. Katman Merkezi Bulut Bilgi Havuzu (İlaç & Ruhsat Rotaları - Bayi Depo Stok Odaklı)
        bku_since = str(data.get('bku_since_ts') or '').strip()
        client_brands = data.get('brands') or data.get('inventory_brands') or []
        client_drugs = data.get('drugs') or []
        bku_rehber_items = _get_bku_rehber_rows(since_ts=bku_since, limit=1500, brands=client_brands, drugs=client_drugs, bayi_kodu=bayi_kodu)

        return jsonify({
            'success': True,
            'bayi_kodu': bayi_kodu,
            'revision': current_rev,
            'bku_pool_rev': bku_pool_rev,
            'cikis_kayitlari': cikis_items,
            'satis_arsivi': satis_items,
            'ciftciler': ciftciler,
            'depo_verileri': depo_items,
            'bku_rehber_items': bku_rehber_items,
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        })
    except Exception as e:
        logger.error(f"api_sync_pull error: {e}", exc_info=True)
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error as e_cl:
                logger.warning("api_sync_pull bağlantısı kapatılamadı: %s", e_cl)
        return jsonify({'success': False, 'error': str(e)}), 500

@sync_bp.route('/api/sync/manual', methods=['POST'])
def api_sync_manual_trigger():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

    bayi_kodu, _ = get_current_active_bayi()
    if not acquire_sync_lock(bayi_kodu):
        return jsonify({'success': False, 'message': 'Senkronizasyon işlemi zaten devam ediyor.'}), 409
    try:
        return _do_api_sync_manual_trigger(bayi_kodu)
    finally:
        release_sync_lock(bayi_kodu)

def _do_api_sync_manual_trigger(bayi_kodu):
    from flask import session as flask_session
    """
    İadeli Taahhütlü (Two-Way Handshake) Manuel Senkronizasyon:
    1. Bağlantı Kontrolü (Ping): Merkez sunucuya ulaşılamıyorsa DERHAL hata döndürür, asla başarılı demez.
    2. Karşılıklı Liste Karşılaştırması:
       - Merkezdeki mevcut kayıtları çeker.
       - Cihazdaki aktif (silindi = 0) kayıtları inceler.
       - Merkezde olmayan veya sync_durum != 'ESITLENDI' olan tüm kayıtları tespit eder.
    3. İadeli Taahhütlü İletim (Push & Soft Delete):
       - Eksik/güncel kayıtları sunucuya PUSH eder.
       - Sunucunun HTTP 200 ve {success: true} yanıtı DOĞRULANMADAN kayıtlar eşitlendi sayılmaz.
       - Sunucuya silinen kutuları (/api/sync/delete) bildirir.
    4. İadeli Taahhütlü Çekme (Pull) & Yerel Güncelleme:
       - Sunucudaki yeni veya silinmiş kayıtları cihaza yansıtır.
    5. Son Doğrulama (Verification Handshake):
       - Sunucunun bildirdiği aktif ürün sayısı ile yerel aktif ürün sayısı birebir karşılaştırılır.
       - Sayılar veya veriler uyuşmazsa ASLA 'Başarılı' denmez, detaylı durum ve fark kullanıcıya bildirilir.
       - Ancak ve ancak iki taraf da tam mutabakata vardığında 'ESITLENDI' damgası vurulur ve Başarılı mesajı verilir.
    """
    from flask import session as flask_session
    # ── 0. MERKEZ SUNUCU KONTROLÜ (SUNUCU KENDİSİYLE EŞİTLEME YAPMAZ) ──────
    if _is_server_host():
        global PUBLIC_TUNNEL_URL, _tunnel_proc
        tunnel_live = bool(PUBLIC_TUNNEL_URL and _tunnel_proc and _tunnel_proc.poll() is None)
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5.0)
            c = conn.cursor()
            c.execute("UPDATE cikis_kayitlari SET sync_durum = 'ESITLENDI' WHERE sync_durum != 'ESITLENDI'")
            conn.commit()
            conn.close()
        except Exception as _ignored_err:
            logger.warning("Senkron yan işlemi başarısız: %s", _ignored_err, exc_info=True)

        if not tunnel_live:
            return jsonify({
                'success': True,
                'tunnel_active': False,
                'message': 'Kayıtlar yerel depoya kaydedildi. Tünel bağlantısı gelince sunucuya eşitlenecektir.'
            })
        return jsonify({
            'success': True,
            'tunnel_active': True,
            'message': '✅ Merkez & Dış Tünel aktif. Tüm kayıtlar senkronize edildi.'
        })

    bayi_kodu = flask_session.get('active_bayi_kodu')
    if not bayi_kodu or bayi_kodu in ('bayi_1', '__YETKISIZ__', '__NONE__'):
        saved_k = get_system_setting("active_bayi_kodu", "").strip()
        if saved_k and saved_k not in ('bayi_1', '__YETKISIZ__', '__NONE__'):
            bayi_kodu = saved_k
        else:
            c_u, _, _, _ = read_bkst_credentials()
            if c_u:
                b_cand = find_dealer_by_credential(c_u)
                if b_cand:
                    bayi_kodu = b_cand[1]

    if (not bayi_kodu or bayi_kodu in ('bayi_1', '__YETKISIZ__', '__NONE__')) and flask_session.get('is_admin'):
        return jsonify({
            'success': True,
            'message': '👑 Yönetici modundasınız. Tüm bayileri toplu eşitlemek için "Tüm Bayileri Şimdi Eşitle" butonunu kullanabilirsiniz.'
        })
    if not bayi_kodu or bayi_kodu in ('bayi_1', '__YETKISIZ__', '__NONE__'):
        return jsonify({'success': False, 'error': 'Aktif bayi oturumu bulunamadı. Lütfen giriş yapınız.'}), 403

    username = flask_session.get('dealer_username', '')
    merkez_url = get_system_setting("merkez_sunucu_url", "").strip()
    cfg_file = os.path.join(BASE_DIR, "sunucu_adresi.txt")
    if not merkez_url and os.path.exists(cfg_file):
        try:
            with open(cfg_file, "r", encoding="utf-8") as f_u:
                merkez_url = f_u.read().strip()
        except Exception as _ignored_err:
            logger.debug(f"Suppressed notice: {_ignored_err}")
    # remote_url kullanıcı gövdesinden kabul edilmez (SSRF ve Credential Sızıntısı Koruması)

    if merkez_url and not (merkez_url.startswith('http://') or merkez_url.startswith('https://')):
        merkez_url = f"http://{merkez_url}"

    # Eğer merkez_url boşsa Firebase'den canlı tünel adresini al:

    # Hala yoksa Firebase'den al
    if not merkez_url:
        try:
            import urllib.request, json
            req_fb = urllib.request.Request(FIREBASE_RELAY_URL, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req_fb, timeout=2.5) as r_fb:
                data_fb = json.loads(r_fb.read().decode('utf-8'))
                if data_fb and data_fb.get('tunnel_url'):
                    merkez_url = str(data_fb['tunnel_url']).strip().rstrip('/')
                    set_system_setting("merkez_sunucu_url", merkez_url)
        except Exception as _ignored_err:
            logger.debug(f"Suppressed notice: {_ignored_err}")
    if merkez_url:
        try:
            # 1. ADIM: İadeli Taahhüt Ön Kontrolü - Sunucu Ayakta mı?
            server_ping_ok = False
            try:
                ping_resp = _sync_http_get(f"{merkez_url}/api/system/version", timeout=3.0)
                if ping_resp.status_code == 200:
                    server_ping_ok = True
            except Exception:
                server_ping_ok = False

            if not server_ping_ok:
                # Tünel adresi değişmiş olabilir, Firebase'den canlı adresi tekrar çek
                try:
                    fresh_url = get_merkez_sunucu_url(force_refresh=True)
                    if fresh_url and fresh_url != merkez_url:
                        merkez_url = fresh_url
                        ping_resp2 = _sync_http_get(f"{merkez_url}/api/system/version", timeout=3.5)
                        if ping_resp2.status_code == 200:
                            server_ping_ok = True
                except Exception as _ignored_err:
                    logger.debug(f"Firebase refresh ping error: {_ignored_err}")

            if not server_ping_ok:
                return jsonify({
                    'success': False,
                    'offline': True,
                    'error': "Kayıtlar yerel depoya kaydedildi. Tünel bağlantısı gelince sunucuya eşitlenecektir."
                })

            # Yerel veritabanından bayinin güncel Bakanlık giriş bilgilerini ve GLN'ini oku
            c_user, c_pass, c_gln, c_name = read_bkst_credentials()
            target_u = c_user or username or ""
            target_p = c_pass or ""
            if not target_p and bayi_kodu:
                b_tmp = get_bayi_by_code(bayi_kodu)
                if b_tmp and b_tmp[4]:
                    target_p = decrypt_credential(b_tmp[4])

            # 2. ADIM: Sunucudaki Mevcut Kayıtları Çek (Ön Keşif) - Veritabanı kilidi olmadan önce çekilir (BKU rotalarını ön keşifte atla)
            pull_url = f"{merkez_url}/api/sync/pull"
            try:
                init_pull_resp = _sync_http_post(
                    pull_url,
                    json={"bayi_kodu": bayi_kodu, "bkst_kullanici": target_u, "bkst_sifre": target_p, "bku_since_ts": "9999-12-31"},
                    timeout=10.0
                )
                if init_pull_resp.status_code != 200:
                    return jsonify({'success': False, 'error': f"❌ Sunucudan veri listesi alınamadı (HTTP {init_pull_resp.status_code})"})
                init_pull_data = init_pull_resp.json()
                if not init_pull_data.get('success', True):
                    return jsonify({'success': False, 'error': f"❌ Sunucu veri listesi hatası: {init_pull_data.get('error')}"})
            except Exception as e_init_pull:
                return jsonify({'success': False, 'error': f"❌ Sunucudan ön kontrol listesi alınamadı: {str(e_init_pull)}"})

            now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            remote_cikis_init = init_pull_data.get('cikis_kayitlari', [])
            remote_hk_map = {itm.get('ham_karekod'): itm for itm in remote_cikis_init if itm.get('ham_karekod')}

            # 3. ADIM: Yerel Kayıtları İncele - Hızlıca Oku ve Bağlantıyı Kapat (Kilitlenmeyi Önler)
            conn = sqlite3.connect(DB_PATH, timeout=30.0)
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA busy_timeout = 30000")
            c = conn.cursor()
            c.execute("""
                SELECT id, tarih, urun_adi, barkod, koli_no, seri_no, parti_no, uretim_tarihi, skt, ham_karekod, cihaz_adi, cihaz_id,
                       COALESCE(silindi, 0), COALESCE(silinme_tarihi, ''), sync_durum
                FROM cikis_kayitlari
                WHERE bayi_kodu = ?
                ORDER BY id ASC
            """, (bayi_kodu,))
            local_all_rows = c.fetchall()

            items_to_push = []
            hks_to_delete_remote = []

            for r in local_all_rows:
                r_id, r_tarih, r_urun, r_barkod, r_koli, r_seri, r_parti, r_urt, r_skt, r_hk, r_dev, r_dev_id, r_silindi, r_sil_time, r_sync = r
                r_dict = {
                    'id': r_id, 'tarih': r_tarih, 'urun_adi': r_urun, 'barkod': r_barkod,
                    'koli_no': r_koli, 'seri_no': r_seri, 'parti_no': r_parti,
                    'uretim_tarihi': r_urt, 'skt': r_skt, 'ham_karekod': r_hk,
                    'cihaz_adi': r_dev or 'Masaüstü PC', 'cihaz_id': r_dev_id or '',
                    'silindi': r_silindi, 'silinme_tarihi': r_sil_time
                }
                loc_ts = r_sil_time if r_silindi == 1 else r_tarih

                if r_hk in remote_hk_map:
                    rem_itm = remote_hk_map[r_hk]
                    rem_silindi = 1 if rem_itm.get('silindi') in (1, '1', True) else 0
                    rem_del_time = rem_itm.get('silinme_tarihi') or ''
                    rem_tarih = rem_itm.get('tarih') or ''
                    rem_ts = rem_del_time if rem_silindi == 1 else rem_tarih

                    if rem_ts and loc_ts and rem_ts > loc_ts:
                        if rem_silindi == 1 and r_silindi == 0:
                            c.execute("UPDATE cikis_kayitlari SET silindi = 1, silinme_tarihi = ?, sync_durum = 'ESITLENDI' WHERE id = ?", (rem_del_time or now_dt, r_id))
                        elif rem_silindi == 0 and r_silindi == 1:
                            c.execute("UPDATE cikis_kayitlari SET silindi = 0, silinme_tarihi = NULL, sync_durum = 'ESITLENDI' WHERE id = ?", (r_id,))
                        else:
                            c.execute("UPDATE cikis_kayitlari SET sync_durum = 'ESITLENDI' WHERE id = ?", (r_id,))
                    elif loc_ts and rem_ts and loc_ts > rem_ts:
                        if r_silindi == 1:
                            items_to_push.append(r_dict)
                            hks_to_delete_remote.append(r_hk)
                        else:
                            items_to_push.append(r_dict)
                    else:
                        if rem_silindi == 1:
                            c.execute("UPDATE cikis_kayitlari SET silindi = 1, silinme_tarihi = ?, sync_durum = 'ESITLENDI' WHERE id = ?", (rem_del_time or now_dt, r_id))
                        else:
                            c.execute("UPDATE cikis_kayitlari SET sync_durum = 'ESITLENDI' WHERE id = ?", (r_id,))
                else:
                    if r_silindi == 0:
                        items_to_push.append(r_dict)

            conn.commit()
            conn.close() # ⚡ AĞ İSTEKLERİNDEN ÖNCE VERİTABANI MUTLAKA KAPATILIR

            # 4. ADIM: İadeli Taahhütlü PUSH (Ağ transferi sırasında veritabanı kilitli tutulmaz)
            pushed_count = 0
            local_inv_b = get_local_inventory_brands(bayi_kodu)
            local_bku_rows = _get_bku_rehber_rows(limit=1000, brands=local_inv_b)
            if items_to_push or local_bku_rows:
                push_payload = {
                    "bayi_kodu": bayi_kodu,
                    "bkst_kullanici": target_u,
                    "bkst_sifre": target_p,
                    "gln_no": c_gln or "",
                    "bayi_adi": c_name or "",
                    "cikis_kayitlari": items_to_push,
                    "bku_rehber_items": local_bku_rows
                }
                try:
                    push_resp = _sync_http_post(f"{merkez_url}/api/sync/push", json=push_payload, timeout=20.0)
                    if push_resp.status_code != 200:
                        return jsonify({'success': False, 'error': f"❌ Sunucuya veri aktarımı başarısız oldu (HTTP {push_resp.status_code}). Kayıtlar henüz eşitlenmedi."})
                    p_json = push_resp.json()
                    if not p_json.get('success', False):
                        return jsonify({'success': False, 'error': f"❌ Sunucu verileri kabul etmedi: {p_json.get('error', 'Bilinmeyen hata')}. Eşitleme iptal edildi."})
                    pushed_count = len(items_to_push)
                except Exception as e_push:
                    return jsonify({'success': False, 'error': f"❌ Sunucuya veri aktarılırken bağlantı kesildi: {str(e_push)}. İşlem iptal edildi."})

            if hks_to_delete_remote:
                try:
                    _sync_http_post(
                        f"{merkez_url}/api/sync/delete",
                        json={"bayi_kodu": bayi_kodu, "bkst_kullanici": target_u, "bkst_sifre": target_p, "ham_karekodlar": hks_to_delete_remote},
                        timeout=8.0
                    )
                except Exception as e_del_fwd:
                    logger.debug(f"Manual delete fwd notice: {e_del_fwd}")
            _flush_pending_deletes(merkez_url)

            # 5. ADIM: Merkezdeki Son Durumu Çek ve Yerel Veritabanına Yansıt
            try:
                local_inv_brands = get_local_inventory_brands(bayi_kodu)
                final_pull_resp = _sync_http_post(
                    pull_url,
                    json={"bayi_kodu": bayi_kodu, "bkst_kullanici": target_u, "bkst_sifre": target_p, "brands": local_inv_brands},
                    timeout=15.0
                )
                if final_pull_resp.status_code != 200:
                    return jsonify({'success': False, 'error': f"❌ Sunucudan son durum alınamadı (HTTP {final_pull_resp.status_code})"})
                remote_final_data = final_pull_resp.json()
            except Exception as e_final_pull:
                return jsonify({'success': False, 'error': f"❌ Sunucu son durum çekilemedi: {str(e_final_pull)}"})

            remote_final_cikis = remote_final_data.get('cikis_kayitlari', [])
            remote_bku_items = remote_final_data.get('bku_rehber_items', [])
            if remote_bku_items and isinstance(remote_bku_items, list):
                try:
                    _merge_bku_rehber_rows(remote_bku_items, default_source='MERKEZ_SUNUCU')
                except Exception as e_bku_merge:
                    logger.warning(f"Merkez sunucudan gelen BKU rehberi birleştirilemedi: {e_bku_merge}")

            # Ağdan veriler alındı; şimdi tek ve hızlı bir işlemle yerel veritabanına yaz
            conn = sqlite3.connect(DB_PATH, timeout=30.0)
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA busy_timeout = 30000")
            c = conn.cursor()
            _set_sync_flag('ayna_modu', '1', conn)

            local_hk_set = set(r[9] for r in local_all_rows if r[9])
            inserted_cikis = 0
            for itm in remote_final_cikis:
                hk = itm.get('ham_karekod') or ''
                if not hk:
                    continue
                r_silindi = 1 if itm.get('silindi') in (1, '1', True) else 0
                r_del_time = itm.get('silinme_tarihi') or ''
                r_tarih = itm.get('tarih') or now_dt

                if hk not in local_hk_set:
                    c.execute("""
                        INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, koli_no, seri_no, parti_no, uretim_tarihi, skt, ham_karekod, bayi_kodu, sync_durum, cihaz_adi, cihaz_id, silindi, silinme_tarihi)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ESITLENDI', ?, ?, ?, ?)
                    """, (r_tarih, itm.get('urun_adi'), itm.get('barkod'), itm.get('koli_no'), itm.get('seri_no'), itm.get('parti_no'), itm.get('uretim_tarihi'), itm.get('skt'), hk, bayi_kodu, itm.get('cihaz_adi') or 'Masaüstü PC', itm.get('cihaz_id') or '', r_silindi, r_del_time))
                    if not r_silindi:
                        inserted_cikis += 1

            for cf in remote_final_data.get('ciftciler', []):
                tc = cf.get('tc_no') or ''
                if tc:
                    c.execute("SELECT id FROM ciftciler WHERE tc_no = ? AND kullanici_adi = ?", (tc, bayi_kodu))
                    if not c.fetchone():
                        c.execute("""
                            INSERT OR IGNORE INTO ciftciler (ad_soyad, tc_no, telefon, il, ilce, koy, notlar, kullanici_adi)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """, (cf.get('ad_soyad') or 'Kayıtlı Çiftçi', tc, cf.get('telefon'), cf.get('il'), cf.get('ilce'), cf.get('koy'), cf.get('notlar'), bayi_kodu))

            conn.commit()

            # 6. ADIM: İADELİ TAAHHÜTLÜ NİHAİ DOĞRULAMA (Verification Handshake)
            server_active_count = len([x for x in remote_final_cikis if not (x.get('silindi') in (1, '1', True))])

            c.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE (bayi_kodu = ?) AND COALESCE(silindi, 0) = 0", (bayi_kodu,))
            local_active_count = c.fetchone()[0]

            if server_active_count != local_active_count:
                conn.close()
                log_debug("SENKRON", f"⚠️ Doğrulama Uyuşmazlığı: Sunucu={server_active_count}, Cihaz={local_active_count}", seviye="WARN", bayi_kodu=bayi_kodu)
                return jsonify({
                    'success': False,
                    'server_active_count': server_active_count,
                    'local_active_count': local_active_count,
                    'error': f"⚠️ Senkronizasyon doğrulaması uyuşmadı: Sunucuda {server_active_count} adet, Cihazınızda {local_active_count} adet aktif ürün var. Veriler tam mutabakata varamadı. Lütfen sunucu sürümünü kontrol edip tekrar deneyiniz."
                })

            c.execute("UPDATE cikis_kayitlari SET sync_durum = 'ESITLENDI' WHERE (bayi_kodu = ?)", (bayi_kodu,))
            now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            c.execute("UPDATE bayiler SET son_senkronizasyon = ? WHERE bayi_kodu = ?", (now_dt, bayi_kodu))
            conn.commit()
            conn.close()

            if pushed_count > 0 or inserted_cikis > 0:
                log_debug("SENKRON", f"✅ İadeli Taahhütlü Senkronizasyon Başarılı: Sunucu={server_active_count}, Yerel={local_active_count}, İletilen={pushed_count}", seviye="INFO", bayi_kodu=bayi_kodu)
            else:
                log_debug("SENKRON", f"İadeli Taahhütlü Senkronizasyon (Eşit): Sunucu={server_active_count}, Yerel={local_active_count}", seviye="DEBUG", bayi_kodu=bayi_kodu)
            return jsonify({
                'success': True,
                'mode': 'remote',
                'server_active_count': server_active_count,
                'local_active_count': local_active_count,
                'pushed_count': pushed_count,
                'new_count': inserted_cikis,
                'message': f"✅ İadeli Taahhütlü Senkronizasyon Başarılı!\nSunucu ve cihaz tam olarak doğrulandı: {local_active_count} adet aktif ürün eşitlenmiş durumda."
            })
        except Exception as e_rem:
            logger.error(f"manual sync remote error: {e_rem}")
            return jsonify({'success': False, 'error': f"❌ Sunucu senkronizasyonunda beklenmeyen hata: {str(e_rem)}"})

    # Eğer merkez_url tanımlı değilse (doğrudan ana sunucu üzerindeyiz):
    try:
        conn = sqlite3.connect(DB_PATH, timeout=5.0)
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE (bayi_kodu = ?) AND COALESCE(silindi, 0) = 0", (bayi_kodu,))
        cnt = c.fetchone()[0]
        now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        c.execute("UPDATE bayiler SET son_senkronizasyon = ? WHERE bayi_kodu = ?", (now_dt, bayi_kodu))
        conn.commit()
        conn.close()
        return jsonify({
            'success': True,
            'mode': 'local',
            'current_count': cnt,
            'message': f"Doğrudan ana veritabanı aktif: {cnt} adet kayıt güncel ve eşitlenmiş durumda."
        })
    except Exception as e_loc:
        return jsonify({'success': False, 'error': str(e_loc)})

@sync_bp.route('/api/sync/configure_remote', methods=['POST'])
def api_sync_configure_remote():
    from flask import session as flask_session
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Bu işlem yalnızca Yönetici (Admin) yetkisi gerektirir.', 'code': 403}), 403
    data = request.json or {}
    url = str(data.get('remote_url', '')).strip().rstrip('/')
    if not url:
        return jsonify({'success': False, 'error': 'Sunucu adresi boş bırakılamaz.'}), 400
    if not is_allowed_server_url(url):
        return jsonify({'success': False, 'error': 'Güvenlik ihlali: Belirtilen adres izin verilen allowlist listesinde yer almıyor (SSRF Koruması).'}), 400
    set_system_setting("merkez_sunucu_url", url)
    return jsonify({'success': True, 'merkez_sunucu_url': url, 'message': 'Merkez sunucu adresi başarıyla kaydedildi.'})

@sync_bp.route('/api/system/server_url', methods=['GET', 'POST'])
def api_system_server_url():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin') or is_admin_authenticated()):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

    cfg_file = os.path.join(BASE_DIR, "sunucu_adresi.txt")
    if request.method == 'POST':
        if not is_admin_authenticated():
            return jsonify({'success': False, 'error': 'Yetkisiz erişim: Bu işlem yalnızca Yönetici (Admin) yetkisi gerektirir.', 'code': 403}), 403
        data = request.get_json(silent=True) or {}
        new_url = str(data.get('server_url') or '').strip().rstrip('/')
        if not new_url:
            return jsonify({'success': False, 'error': 'Geçerli bir sunucu veya tünel adresi giriniz.'}), 400
        
        if not (new_url.startswith('http://') or new_url.startswith('https://')):
            new_url = f"https://{new_url}"

        if not is_allowed_server_url(new_url):
            return jsonify({'success': False, 'error': 'Güvenlik ihlali: Belirtilen adres izin verilen allowlist listesinde yer almıyor (SSRF Koruması).'}), 400
            
        set_system_setting("merkez_sunucu_url", new_url)
        try:
            with open(cfg_file, "w", encoding="utf-8") as f:
                f.write(new_url)
        except Exception as e:
            logger.warning(f"sunucu_adresi.txt write error: {e}")
            
        return jsonify({'success': True, 'server_url': new_url, 'message': 'Sunucu/tünel bağlantı adresi kaydedildi.'})
    
    # GET
    current_url = get_system_setting("merkez_sunucu_url", "")
    if not current_url and os.path.exists(cfg_file):
        try:
            with open(cfg_file, "r", encoding="utf-8") as f:
                current_url = f.read().strip()
        except Exception as _ignored_err:
            logger.debug(f"Suppressed notice: {_ignored_err}")
    tun_url = get_current_tunnel_url()
    return jsonify({
        'success': True,
        'server_url': current_url or tun_url or PUBLIC_TUNNEL_URL or '',
        'public_tunnel_url': tun_url or PUBLIC_TUNNEL_URL or ''
    })

@sync_bp.route('/api/system/tunnel_debug', methods=['GET'])
def api_system_tunnel_debug():
    from services.auth_service import is_admin_authenticated
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim. Yönetici yetkisi gereklidir.'}), 403
    base = BASE_DIR
    cand_paths = [
        os.path.join(base, "cloudflared.exe"),
        r"F:\BkstSunucu\cloudflared.exe",
        r"C:\BkstSunucu\cloudflared.exe",
        "cloudflared.exe"
    ]
    found_exe = None
    for p in cand_paths:
        if os.path.exists(p):
            found_exe = p
            break
    has_marker = os.path.exists(os.path.join(base, "SUNUCU_CIHAZ.txt"))
    log_file = os.path.join(base, "cloudflared_output.log")
    log_content = ""
    if os.path.exists(log_file):
        try:
            with open(log_file, "r", encoding="utf-8", errors="replace") as f_l:
                log_content = f_l.read()[-3000:]
        except Exception as e_l:
            log_content = f"Log okuma hatası: {e_l}"
    return jsonify({
        'base_dir': base,
        'has_marker': has_marker,
        'is_server_host': _is_server_host(),
        'found_exe': found_exe,
        'public_tunnel_url': PUBLIC_TUNNEL_URL,
        'log_content': log_content,
        'files_in_base': os.listdir(base)[:40]
    })

@sync_bp.route('/api/system/tunnel/status', methods=['GET'])
def api_system_tunnel_status():
    global PUBLIC_TUNNEL_URL
    return jsonify({
        'success': True,
        'public_tunnel_url': PUBLIC_TUNNEL_URL or get_current_tunnel_url(),
        'is_server_host': _is_server_host(),
        'local_ip': get_local_ip()
    })

@sync_bp.route('/api/system/tunnel/start', methods=['POST'])
def api_system_start_tunnel():
    from services.auth_service import is_admin_authenticated, is_local_console_request
    if not is_admin_authenticated() and not is_local_console_request():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim. Lütfen admin olarak giriş yapınız.'}), 403
    try:
        marker = os.path.join(BASE_DIR, "SUNUCU_CIHAZ.txt")
        if not os.path.exists(marker):
            with open(marker, "w", encoding="utf-8") as f_m:
                f_m.write("SUNUCU\n")
        _start_cloudflare_tunnel(force=True)
        return jsonify({'success': True, 'message': '🚀 Cloudflare tüneli bu cihazda başlatılıyor. Birkaç saniye içinde aktifleşecektir.'})
    except Exception as e:
        logger.error(f"api_system_start_tunnel error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@sync_bp.route('/api/system/tunnel/stop', methods=['POST'])
def api_system_stop_tunnel():
    from services.auth_service import is_admin_authenticated, is_local_console_request
    if not is_admin_authenticated() and not is_local_console_request():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim. Lütfen admin olarak giriş yapınız.'}), 403
    try:
        global PUBLIC_TUNNEL_URL, _tunnel_proc
        # Yalnizca bu ortamin tunel sureci sonlandirilir (ayni cihazdaki diger ortamin tuneline dokunulmaz)
        pid_file = os.path.join(BASE_DIR, "cloudflared.pid")
        if os.name == 'nt' and os.path.exists(pid_file):
            with open(pid_file, "r", encoding="utf-8") as f_pid:
                own_pid = f_pid.read().strip()
            if own_pid.isdigit():
                subprocess.run(["taskkill", "/F", "/PID", own_pid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
        PUBLIC_TUNNEL_URL = ""
        publish_tunnel_to_firebase("")
        return jsonify({'success': True, 'message': '🛑 Tünel durduruldu ve Firebase çevrimdışı yapıldı.'})
    except Exception as e:
        logger.error(f"api_system_stop_tunnel error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@sync_bp.route('/api/admin/server_system_logs', methods=['GET'])
def api_admin_get_server_system_logs():
    from flask import session as flask_session
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403
    
    cand_logs = [
        os.path.join(BASE_DIR, "logs", "app.log"),
        os.path.join(BASE_DIR, "app.log"),
        os.path.join(BASE_DIR, "supervisor.log")
    ]
    raw_lines = []
    for lp in cand_logs:
        if os.path.exists(lp):
            try:
                raw_lines = _read_log_file_lines(lp, tail_count=800)
                if raw_lines:
                    break
            except Exception as e:
                raw_lines = [f"Log okuma hatası: {e}\n"]

    tunnel_log_path = os.path.join(BASE_DIR, "cloudflared_output.log")
    tunnel_lines = []
    if os.path.exists(tunnel_log_path):
        try:
            tunnel_lines = _read_log_file_lines(tunnel_log_path, tail_count=150)
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

    import platform
    sys_info = {
        'os': platform.platform(),
        'python': platform.python_version(),
        'server_role': 'MERKEZ SUNUCU' if _is_server_host() else 'ISTEMCI',
        'port': AppConfig.get_instance().port,
        'db_size': os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0,
        'local_ip': get_local_ip(),
        'public_tunnel': PUBLIC_TUNNEL_URL
    }

    return jsonify({
        'success': True,
        'lines': raw_lines,
        'tunnel_lines': tunnel_lines,
        'system_info': sys_info
    })

@sync_bp.route('/api/admin/download_app_log', methods=['GET'])
def api_admin_download_app_log():
    if not is_admin_authenticated():
        return "Yetkisiz", 403
    for cand_lp in (os.path.join(BASE_DIR, "logs", "app.log"), os.path.join(BASE_DIR, "app.log")):
        if os.path.exists(cand_lp):
            from flask import send_file
            return send_file(cand_lp, as_attachment=True, download_name=f"qrcompare_server_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
    return "Log dosyası bulunamadı", 404

@sync_bp.route('/api/admin/debug_logs', methods=['GET'])
def api_admin_get_debug_logs():
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    # Her istekte app.log dosyasındaki taze hata ve uyarıları debug_loglari tablosuna aktar
    try:
        import_app_log_to_debug_logs()
    except Exception as _e_imp:
        logger.debug(f"Log import notice: {_e_imp}")

    bayi_kodu = request.args.get('bayi_kodu', '').strip()
    kategori = request.args.get('kategori', '').strip().upper()
    seviye = request.args.get('seviye', '').strip().upper()
    cihaz_id = request.args.get('cihaz_id', '').strip()
    ip_adresi = request.args.get('ip_adresi', '').strip()
    q = request.args.get('q', '').strip()
    try:
        limit = min(int(request.args.get('limit', 300)), 2000)
    except Exception:
        limit = 300

    try:
        conn = sqlite3.connect(DB_PATH, timeout=10.0)
        c = conn.cursor()

        query = """
            SELECT id, tarih, bayi_kodu, seviye, kategori, baslik, detay,
                   request_payload, response_payload,
                   COALESCE(cihaz_id, ''), COALESCE(ip_adresi, ''), COALESCE(kullanici_adi, '')
            FROM debug_loglari WHERE 1=1
        """
        params = []

        if bayi_kodu:
            candidate_dealers = {bayi_kodu}
            c.execute("SELECT bayi_kodu, bkst_kullanici, bayi_adi FROM bayiler WHERE bayi_kodu = ? OR bkst_kullanici = ?", (bayi_kodu, bayi_kodu))
            for b_row in c.fetchall():
                if b_row[0]: candidate_dealers.add(b_row[0])
                if b_row[1]:
                    candidate_dealers.add(b_row[1])
                    dec = decrypt_credential(b_row[1])
                    if dec: candidate_dealers.add(dec)

            ph = ','.join('?' for _ in candidate_dealers)
            if 'bayi_00000' in candidate_dealers or 'bayi_1' in candidate_dealers:
                query += f" AND (bayi_kodu IN ({ph}) OR bayi_kodu IS NULL OR bayi_kodu = '' OR bayi_kodu = 'bayi_00000' OR bayi_kodu = 'bayi_1')"
            else:
                query += f" AND bayi_kodu IN ({ph})"
            params.extend(list(candidate_dealers))

        if cihaz_id:
            query += " AND cihaz_id = ?"
            params.append(cihaz_id)

        if ip_adresi:
            query += " AND ip_adresi = ?"
            params.append(ip_adresi)

        # Geçmişi temizleme zamanı filtresi (Eski logların geri gelmesini %100 engeller)
        clr_time_dealer = ""
        if bayi_kodu:
            clr_time_dealer = get_system_setting(f"logs_cleared_at_{bayi_kodu}", "")
        clr_time_all = get_system_setting("logs_cleared_at_all", "")
        effective_clr = max(clr_time_dealer, clr_time_all) if (clr_time_dealer and clr_time_all) else (clr_time_dealer or clr_time_all)
        if effective_clr:
            query += " AND tarih > ?"
            params.append(effective_clr)

        if kategori:
            query += " AND kategori = ?"
            params.append(kategori)

        if seviye:
            if seviye in ['ERROR', 'HATA', 'CRITICAL']:
                query += " AND seviye IN ('ERROR', 'HATA', 'CRITICAL')"
            elif seviye in ['WARNING', 'WARN', 'UYARI']:
                query += " AND seviye IN ('WARNING', 'WARN', 'UYARI')"
            elif seviye in ['INFO', 'BILGI']:
                query += " AND seviye IN ('INFO', 'BILGI')"
            else:
                query += " AND seviye = ?"
                params.append(seviye)

        if q:
            query += " AND (baslik LIKE ? OR detay LIKE ? OR request_payload LIKE ? OR response_payload LIKE ?)"
            like_q = f"%{q}%"
            params.extend([like_q, like_q, like_q, like_q])

        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)

        c.execute(query, tuple(params))
        rows = c.fetchall()

        # Kategori istatistiklerini hesapla
        cat_query = "SELECT kategori, COUNT(*) FROM debug_loglari WHERE 1=1"
        cat_params = []
        if bayi_kodu:
            ph = ','.join('?' for _ in candidate_dealers)
            if 'bayi_00000' in candidate_dealers or 'bayi_1' in candidate_dealers:
                cat_query += f" AND (bayi_kodu IN ({ph}) OR bayi_kodu IS NULL OR bayi_kodu = '' OR bayi_kodu = 'bayi_00000' OR bayi_kodu = 'bayi_1')"
            else:
                cat_query += f" AND bayi_kodu IN ({ph})"
            cat_params.extend(list(candidate_dealers))
        if effective_clr:
            cat_query += " AND tarih > ?"
            cat_params.append(effective_clr)
        cat_query += " GROUP BY kategori"
        c.execute(cat_query, tuple(cat_params))
        kategori_stats = {r[0]: r[1] for r in c.fetchall()}

        conn.close()

        logs = []
        for r in rows:
            raw_sev = str(r[3] or 'INFO').upper()
            norm_sev = 'ERROR' if raw_sev in ['ERROR', 'CRITICAL', 'HATA'] else ('WARNING' if raw_sev in ['WARNING', 'WARN', 'UYARI'] else raw_sev)
            logs.append({
                'id': r[0],
                'tarih': r[1],
                'bayi_kodu': r[2] or 'bayi_00000',
                'seviye': norm_sev,
                'kategori': r[4] or 'SİSTEM',
                'baslik': r[5],
                'detay': r[6],
                'request_payload': r[7],
                'response_payload': r[8],
                'cihaz_id': r[9] if len(r) > 9 else '',
                'ip_adresi': r[10] if len(r) > 10 else '',
                'kullanici_adi': r[11] if len(r) > 11 else ''
            })

        return jsonify({'success': True, 'logs': logs, 'kategori_stats': kategori_stats})
    except Exception as e:
        logger.error(f"api_admin_get_server_system_logs error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@sync_bp.route('/api/admin/debug_logs/temizle', methods=['POST'])
def api_admin_clear_debug_logs():
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    try:
        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        conn = sqlite3.connect(DB_PATH, timeout=10.0)
        c = conn.cursor()
        c.execute("DELETE FROM debug_loglari")
        set_system_setting("logs_cleared_at_all", now_str, conn=conn)
        conn.commit()
        conn.close()

        log_debug("ADMIN", "Tüm Hata Günlükleri Temizlendi", seviye="INFO")
        return jsonify({'success': True, 'message': 'Loglar temizlendi.'})
    except Exception as e:
        logger.error(f"api_admin_clear_debug_logs error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@sync_bp.route('/api/system/debug_logs/ekle', methods=['POST'])
def api_add_client_debug_log():
    """
    İstemci (JavaScript) tarafındaki hataların sunucuya loglanmasını sağlar.
    """
    data = request.json or {}
    kategori = data.get('kategori', 'JS_HATA')
    baslik = data.get('baslik', 'İstemci Hatası')
    detay = data.get('detay', '')
    req_p = data.get('request_payload')
    resp_p = data.get('response_payload')
    seviye = data.get('seviye', 'ERROR')
    bayi_kodu = data.get('bayi_kodu')
    log_debug(kategori, baslik, detay, req_p, resp_p, seviye, bayi_kodu)
    return jsonify({'success': True})

@sync_bp.route('/api/admin/bayi/gecmis_temizle', methods=['POST'])
def api_admin_clear_dealer_history():
    """
    Seçilen bayiye ait geçmiş satış arşivi, çıkış kayıtları ve mobil oturum geçmişini
    kullanıcının seçtiği kutucuklara (parametrelerine) göre hassas biçimde temizler.
    """
    from flask import session as flask_session
    if not flask_session.get('is_admin'):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'code': 403}), 403

    data = request.get_json(silent=True) or {}
    bayi_kodu = str(data.get('bayi_kodu') or '').strip()
    if not bayi_kodu:
        return jsonify({'success': False, 'error': 'Bayi kodu belirtilmedi.'}), 400

    sil_bekleyen = bool(data.get('sil_bekleyen', False))
    sil_bugun_satis = bool(data.get('sil_bugun_satis', False))
    sil_gecmis_satis = bool(data.get('sil_gecmis_satis', True))
    sil_oturumlar = bool(data.get('sil_oturumlar', True))
    sil_loglar = bool(data.get('sil_loglar', False))

    try:
        conn = sqlite3.connect(DB_PATH, timeout=10.0)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA busy_timeout = 8000")
        c = conn.cursor()

        # Sadece ve sadece seçilen bayinin kodunu bul (Diğer bayiler %100 izole kalır)
        c.execute("SELECT bayi_kodu, bkst_kullanici, bayi_adi FROM bayiler WHERE bayi_kodu = ? OR bkst_kullanici = ?", (bayi_kodu, bayi_kodu))
        b_rows = c.fetchall()
        candidate_dealers = set()
        b_adi = bayi_kodu
        for b_row in b_rows:
            if b_row[0]: candidate_dealers.add(str(b_row[0]).strip())
            if b_row[2]: b_adi = b_row[2]
            if b_row[1]:
                dec = decrypt_credential(b_row[1])
                if dec: candidate_dealers.add(str(dec).strip())

        if not candidate_dealers:
            candidate_dealers.add(bayi_kodu)

        # Boş veya geçersiz değerleri filtrele
        candidate_dealers = {x for x in candidate_dealers if x and len(x) > 1}
        ph = ','.join('?' for _ in candidate_dealers)
        params = list(candidate_dealers)
        bugun_tarih = datetime.now().strftime('%Y-%m-%d')
        now_dt_full = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        satis_silindi = 0
        cikis_silindi = 0
        log_silindi = 0

        # 1. Satış arşivi silme mantığı (SADECE bu bayiye ait kayıtlar)
        if sil_gecmis_satis and sil_bugun_satis:
            # Hem geçmiş hem bugünkü satışlar silinsin
            c.execute(f"DELETE FROM satis_arsivi WHERE bayi_kodu IN ({ph})", tuple(params))
            satis_silindi = c.rowcount
        elif sil_gecmis_satis and not sil_bugun_satis:
            # Sadece bugünden önceki satışlar silinsin, bugünküler KORUNSUN!
            c.execute(f"DELETE FROM satis_arsivi WHERE bayi_kodu IN ({ph}) AND tarih < ?", (*params, f"{bugun_tarih} 00:00:00"))
            satis_silindi = c.rowcount
        elif sil_bugun_satis and not sil_gecmis_satis:
            # Sadece bugünkü satışlar silinsin
            c.execute(f"DELETE FROM satis_arsivi WHERE bayi_kodu IN ({ph}) AND tarih >= ? AND tarih <= ?", (*params, f"{bugun_tarih} 00:00:00", f"{bugun_tarih} 23:59:59"))
            satis_silindi = c.rowcount

        # 2. Bekleyen çıkış listesi (SADECE bu bayiye ait bekleyen kutular)
        if sil_bekleyen:
            c.execute(f"DELETE FROM cikis_kayitlari WHERE bayi_kodu IN ({ph})", tuple(params))
            cikis_silindi = c.rowcount

        # 3. Mobil oturum ve cihaz kayıtlarını sıfırla (SADECE bu bayiye ait)
        if sil_oturumlar:
            c.execute(f"DELETE FROM mobile_quick_tokens WHERE bayi_kodu IN ({ph})", tuple(params))
            c.execute(f"DELETE FROM aktif_cihazlar WHERE bayi_kodu IN ({ph})", tuple(params))

        # 4. Hata ve Log kayıtlarını sil (Hata Günlüğü - SADECE bu bayiye ait)
        if sil_loglar:
            c.execute(f"DELETE FROM debug_loglari WHERE bayi_kodu IN ({ph})", tuple(params))
            log_silindi = c.rowcount
            for code in candidate_dealers:
                set_system_setting(f"logs_cleared_at_{code}", now_dt_full, conn=conn)
            if 'bayi_1' in candidate_dealers or bayi_kodu == 'bayi_1':
                set_system_setting("logs_cleared_at_all", now_dt_full, conn=conn)

        # 5. Revizyon numaralarını ve silme kurallarını güncelle
        now_ts = str(int(time.time() * 1000))
        clr_payload = json.dumps({
            'ts': now_ts,
            'sil_bekleyen': sil_bekleyen,
            'sil_bugun_satis': sil_bugun_satis,
            'sil_gecmis_satis': sil_gecmis_satis,
            'sil_loglar': sil_loglar
        })
        for code in candidate_dealers:
            set_system_setting(f"exit_list_rev_{code}", now_ts, conn=conn)
            set_system_setting(f"clear_history_rev_{code}", now_ts, conn=conn)
            set_system_setting(f"clear_history_flags_{code}", clr_payload, conn=conn)

        conn.commit()
        conn.close()

        detay_ozet = []
        if sil_gecmis_satis: detay_ozet.append("Geçmiş Satışlar")
        if sil_bugun_satis: detay_ozet.append("Bugün Satılanlar")
        if sil_bekleyen: detay_ozet.append(f"Bekleyen Kutular ({cikis_silindi} adet)")
        if sil_oturumlar: detay_ozet.append("Mobil Oturumlar")
        if sil_loglar: detay_ozet.append(f"Hata Günlüğü ({log_silindi} kayıt)")

        log_debug("ADMIN", f"🗑️ Bayi Geçmiş Verileri Temizlendi ({b_adi})",
                  f"Temizlenen Gruplar: {', '.join(detay_ozet)}. Toplam silinen satış: {satis_silindi}, silinen çıkış listesi: {cikis_silindi}, silinen log: {log_silindi}",
                  seviye="UYARI", bayi_kodu=bayi_kodu)

        return jsonify({
            'success': True,
            'message': f"'{b_adi}' bayisine ait seçilen veriler başarıyla temizlendi! ({', '.join(detay_ozet)})",
            'deleted_sales': satis_silindi,
            'deleted_exit_list': cikis_silindi,
            'deleted_logs': log_silindi
        })
    except Exception as e:
        logger.error(f"api_admin_clear_dealer_history error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@sync_bp.route('/api/sync/client_debug_logs', methods=['POST'])
def api_sync_client_debug_logs():
    """
    İstemci (bayi masaüstü bilgisayarı) tarafında oluşan hataları, 
    app.log satırlarını ve debug loglarını merkez sunucuya kaydeder.
    """
    data = request.get_json(silent=True) or {}
    bayi_kodu = str(data.get('bayi_kodu') or 'bayi_1').strip()
    logs = data.get('logs', [])
    raw_log_lines = data.get('raw_log_lines', [])

    if not logs and not raw_log_lines:
        return jsonify({'success': True, 'count': 0})

    try:
        ensure_db_schema()
        conn = sqlite3.connect(DB_PATH, timeout=10.0)
        c = conn.cursor()

        # Bu bayinin geçmiş log temizleme zamanını kontrol et (eski logların sunucuya tekrar yüklenmesini engeller)
        clr_time_dealer = get_system_setting(f"logs_cleared_at_{bayi_kodu}", "")
        clr_time_all = get_system_setting("logs_cleared_at_all", "")
        effective_clr = max(clr_time_dealer, clr_time_all) if (clr_time_dealer and clr_time_all) else (clr_time_dealer or clr_time_all)

        inserted_count = 0
        for l in logs:
            tar = l.get('tarih') or datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            if effective_clr and str(tar) <= effective_clr:
                continue
            b_kod = l.get('bayi_kodu') or bayi_kodu
            sev = str(l.get('seviye') or 'INFO').upper()
            kat = str(l.get('kategori') or 'BAYI_ISTEMCI').upper()
            bas = str(l.get('baslik') or 'İstemci Kaydı')[:200]
            det = str(l.get('detay') or '')
            req_p = l.get('request_payload') or ''
            resp_p = l.get('response_payload') or ''

            # Aynı logu mükerrer eklememek için kontrol
            c.execute("""
                SELECT id FROM debug_loglari 
                WHERE tarih = ? AND bayi_kodu = ? AND baslik = ?
                LIMIT 1
            """, (tar, b_kod, bas))
            if not c.fetchone():
                c.execute("""
                    INSERT INTO debug_loglari (tarih, bayi_kodu, seviye, kategori, baslik, detay, request_payload, response_payload)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (tar, b_kod, sev, kat, bas, det, req_p, resp_p))
                inserted_count += 1

        # app.log'dan gelen ham hata ve uyarı satırları
        for line in raw_log_lines:
            line_str = str(line).strip()
            if not line_str:
                continue
            sev = "ERROR" if "ERROR" in line_str else ("WARNING" if "WARN" in line_str else "INFO")
            t_match = re.match(r'^(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})', line_str)
            tar = t_match.group(1) if t_match else datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            if effective_clr and str(tar) <= effective_clr:
                continue
            baslik = line_str[:120]

            c.execute("""
                SELECT id FROM debug_loglari 
                WHERE tarih = ? AND bayi_kodu = ? AND baslik = ?
                LIMIT 1
            """, (tar, bayi_kodu, baslik))
            if not c.fetchone():
                c.execute("""
                    INSERT INTO debug_loglari (tarih, bayi_kodu, seviye, kategori, baslik, detay, request_payload, response_payload)
                    VALUES (?, ?, ?, 'APP_LOG', ?, ?, '', '')
                """, (tar, bayi_kodu, sev, baslik, line_str))
                inserted_count += 1

        # Tabloyu son 5000 kayıtta tut
        c.execute("""
            DELETE FROM debug_loglari WHERE id NOT IN (
                SELECT id FROM debug_loglari ORDER BY id DESC LIMIT 5000
            )
        """)
        conn.commit()
        conn.close()

        if inserted_count > 0:
            logger.info(f"📥 [{bayi_kodu}] İstemciden {inserted_count} adet hata/debug günlüğü merkeze işlendi.")
        return jsonify({'success': True, 'inserted': inserted_count})
    except Exception as e:
        logger.error(f"api_sync_client_debug_logs error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500



@sync_bp.route('/api/sync/remote_deploy', methods=['POST'])
def api_sync_remote_deploy():
    """
    Farklı ağdaki uzak sunucunun kodlarını güvenli bir şekilde (Admin kimlik doğrulamasıyla)
    günceller, derleme/kontrol yapar ve sunucu ile Cloudflare tünelini yeniden başlatır.
    """
    data = request.get_json(silent=True) or {}
    import hashlib
    from core.crypto import verify_admin_password
    from app import _login_attempts, _login_attempts_lock
    # NEDEN: admin_password agdan tamamen kaldirildi; yalnizca HMAC deploy_secret dogrulanir (Madde 9)
    deploy_secret = str(data.get('deploy_secret') or '').strip()

    from flask import session as flask_session
    is_authorized = bool(flask_session.get('is_admin'))
    client_ip = (
        request.headers.get('CF-Connecting-IP')
        or request.headers.get('X-Forwarded-For')
        or request.remote_addr
        or 'unknown'
    ).split(',')[0].strip()

    if not is_authorized and deploy_secret:
        with _login_attempts_lock:
            attempts, first_time = _login_attempts.get(client_ip, (0, time.time()))
            if attempts >= 5 and (time.time() - first_time) < 300:
                logger.warning(f"🚨 [OTA Deploy Rate Limit] IP: {client_ip} bloke edildi.")
                return jsonify({'success': False, 'error': 'Çok fazla başarısız deneme! Lütfen 5 dakika sonra tekrar deneyiniz.'}), 429

        from flask import current_app
        expected_sig = hmac.new(current_app.secret_key.encode('utf-8'), b"OTA_REMOTE_DEPLOY_V1", hashlib.sha256).hexdigest()
        if hmac.compare_digest(deploy_secret, expected_sig):
            is_authorized = True
            with _login_attempts_lock:
                _login_attempts.pop(client_ip, None)
        else:
            with _login_attempts_lock:
                if time.time() - first_time > 300:
                    _login_attempts[client_ip] = (1, time.time())
                else:
                    _login_attempts[client_ip] = (attempts + 1, first_time)
            logger.warning(f"🚨 [OTA Deploy Yetkisiz Deneme] Hatalı deploy_secret! IP: {client_ip}")

    if not is_authorized:
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Uzaktan güncelleme için Yönetici yetkisi gereklidir.'}), 403

    files_map = data.get('files', {})
    restart_tunnel = bool(data.get('restart_tunnel', False))
    restart_server = bool(data.get('restart_server', False))
    reset_2fa = bool(data.get('reset_2fa', False))
    if reset_2fa:
        try:
            from services.two_factor_service import TwoFactorAuthService
            TwoFactorAuthService().disable_2fa()
            logger.info("[OTA Remote Deploy] 2FA devre disi birakildi.")
        except Exception as _e_2fa_dis:
            logger.warning(f"OTA 2FA reset notice: {_e_2fa_dis}")

    sync_2fa_sec = data.get('sync_2fa_secret')
    if sync_2fa_sec:
        try:
            from services.two_factor_service import TwoFactorAuthService
            from core.crypto import encrypt_credential, decrypt_credential
            tfa_srv = TwoFactorAuthService()
            plain_sec = str(sync_2fa_sec).strip()
            if plain_sec.startswith("ENC:"):
                plain_sec = decrypt_credential(plain_sec)
            if plain_sec:
                enc_on_server = encrypt_credential(plain_sec)
                tfa_srv._set_setting("admin_2fa_secret", enc_on_server)
                tfa_srv._set_setting("admin_2fa_secret_enc", enc_on_server)
                tfa_srv._set_setting("admin_2fa_enabled", "1")
                logger.info("[OTA Remote Deploy] 2FA secret ve aktiflik sunucu anahtarıyla senkronize edildi.")
        except Exception as _e_2fa_sync:
            logger.warning(f"OTA 2FA sync notice: {_e_2fa_sync}")

    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    allowed_Top_dirs = {'static', 'templates', 'core', 'services', 'blueprints', 'workers', 'models', 'repositories', 'schemas', 'clients', 'tools'}
    allowed_Top_files = {'app.py', 'sunucu_app.py', 'sunucu_supervisor.py', 'build_exe.ps1', 'requirements.txt', 'version.json'}

    updated_files = []
    try:
        import base64
        for rel_path, content_b64 in files_map.items():
            clean_rel = rel_path.replace('\\', '/').lstrip('/')
            if '..' in clean_rel:
                continue
            parts = clean_rel.split('/')
            if len(parts) == 1 and parts[0] not in allowed_Top_files:
                continue
            if len(parts) > 1 and parts[0] not in allowed_Top_dirs:
                continue

            target_path = os.path.join(base_dir, *parts)
            os.makedirs(os.path.dirname(target_path), exist_ok=True)
            raw_bytes = base64.b64decode(content_b64)

            # Eğer app.py güncelleniyorsa yazmadan önce sözdizimi (syntax) doğrulaması yap!
            if clean_rel == 'app.py':
                try:
                    compile(raw_bytes.decode('utf-8'), 'app.py', 'exec')
                except SyntaxError as syn_err:
                    return jsonify({'success': False, 'error': f"Güncelleme reddedildi (app.py Syntax Hatası): {syn_err}"}), 400
                try:
                    s_target = os.path.join(base_dir, 'sunucu_app.py')
                    if os.path.exists(s_target):
                        with open(s_target, 'wb') as f_s_out:
                            f_s_out.write(raw_bytes)
                        updated_files.append('sunucu_app.py')
                    sup_target = os.path.join(base_dir, 'sunucu_supervisor.py')
                    if os.path.exists(sup_target):
                        with open(sup_target, 'r', encoding='utf-8', errors='ignore') as f_sup_r:
                            sup_txt = f_sup_r.read()
                        if 'LOG_FILE = os.path.join(BASE_DIR, "app.log")' in sup_txt:
                            sup_txt = sup_txt.replace('LOG_FILE = os.path.join(BASE_DIR, "app.log")', 'LOG_FILE = os.path.join(BASE_DIR, "supervisor.log")')
                            with open(sup_target, 'w', encoding='utf-8') as f_sup_w:
                                f_sup_w.write(sup_txt)
                            updated_files.append('sunucu_supervisor.py')
                except Exception as _e_sync_s:
                    logger.debug(f"OTA server script auto-heal notice: {_e_sync_s}")

            with open(target_path, 'wb') as f_out:
                f_out.write(raw_bytes)
            updated_files.append(clean_rel)

        if reset_2fa:
            try:
                from services.two_factor_service import TwoFactorAuthService
                TwoFactorAuthService().disable_2fa()
                logger.info("🛡️ [OTA Remote Deploy] 2FA koruması talep üzerine devre dışı bırakıldı.")
            except Exception as _e_2fa_dis:
                logger.warning(f"OTA 2FA reset notice: {_e_2fa_dis}")

        if restart_tunnel:
            def _restart_tun_bg():
                time.sleep(1.0)
                try:
                    global _tunnel_proc, _tunnel_thread_started
                    if _tunnel_proc:
                        try:
                            _tunnel_proc.kill()
                        except Exception as e_tk_deploy:
                            logger.debug(f"Deploy tünel süreci kapatma bildirimi: {e_tk_deploy}")
                    if not _tunnel_thread_started:
                        _start_cloudflare_tunnel(force=True)
                except Exception as e_rt:
                    logger.debug(f"Remote tunnel restart notice: {e_rt}")
            threading.Thread(target=_restart_tun_bg, daemon=True).start()

        if restart_server:
            def _restart_srv_bg():
                time.sleep(1.5)
                try:
                    flags = 0x08000000 if os.name == 'nt' else 0
                    flags |= 0x00000008
                    bat_path = os.path.join(base_dir, "Sunucu_Baslat.bat")
                    sup_py = os.path.join(base_dir, "sunucu_supervisor.py")
                    if os.path.exists(bat_path):
                        subprocess.Popen(["cmd.exe", "/c", bat_path], cwd=base_dir, creationflags=flags)
                    elif os.path.exists(sup_py):
                        subprocess.Popen([sys.executable, sup_py], cwd=base_dir, creationflags=flags)
                    else:
                        subprocess.Popen([sys.executable, "app.py", "--server"], cwd=base_dir, creationflags=flags)
                except Exception as e_rs:
                    logger.warning(f"Server self-restart notice: {e_rs}")
                finally:
                    time.sleep(0.5)
                    os._exit(0)
            threading.Thread(target=_restart_srv_bg, daemon=True).start()

        logger.info(f"🚀 [OTA Uzaktan Güncelleme] {len(updated_files)} dosya güncellendi: {updated_files}")
        return jsonify({
            'success': True,
            'updated_files': updated_files,
            'restarting_tunnel': restart_tunnel,
            'restarting_server': restart_server,
            'message': f"Uzaktan güncelleme tamamlandı ({len(updated_files)} dosya). Tünel/Sunucu yenileniyor."
        })
    except Exception as e:
        logger.error(f"api_sync_remote_deploy error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


