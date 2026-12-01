# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - MERKEZ SUNUCU VERI CEKME ISCISI (SERVER PULL WORKER)
"""
import os
import sys
import time
import socket
import logging
import threading
import sqlite3
import requests
from datetime import datetime

from core.constants import DB_PATH
from core.database import DatabaseManager, resolve_tenant_identity

logger = logging.getLogger("qr_compare.server_pull_worker")
SSL_VERIFY = True

def _get_app_symbol(name, fallback=None):
    app_m = sys.modules.get('app')
    if app_m and hasattr(app_m, name):
        return getattr(app_m, name)
    try:
        import app
        return getattr(app, name, fallback)
    except Exception:
        return fallback

_is_server_host = lambda *a, **kw: _get_app_symbol('_is_server_host')(*a, **kw)
get_merkez_sunucu_url = lambda *a, **kw: _get_app_symbol('get_merkez_sunucu_url')(*a, **kw)
is_internet_available = lambda *a, **kw: _get_app_symbol('is_internet_available')(*a, **kw)
get_current_active_bayi = lambda *a, **kw: _get_app_symbol('get_current_active_bayi')(*a, **kw)
read_bkst_credentials = lambda *a, **kw: _get_app_symbol('read_bkst_credentials')(*a, **kw)
log_debug = lambda *a, **kw: _get_app_symbol('log_debug', lambda *args, **kwargs: None)(*a, **kw)
sync_dealer_inventory_bku_roadmap = lambda *a, **kw: _get_app_symbol('sync_dealer_inventory_bku_roadmap')(*a, **kw)
ensure_db_schema = lambda *a, **kw: _get_app_symbol('ensure_db_schema')(*a, **kw)
_set_sync_flag = lambda *a, **kw: _get_app_symbol('_set_sync_flag')(*a, **kw)
_merkez_url_cfg = lambda *a, **kw: _get_app_symbol('_merkez_url_cfg')(*a, **kw)
get_system_setting = lambda *a, **kw: _get_app_symbol('get_system_setting')(*a, **kw)
set_system_setting = lambda *a, **kw: _get_app_symbol('set_system_setting')(*a, **kw)
_flush_pending_deletes = lambda *a, **kw: _get_app_symbol('_flush_pending_deletes')(*a, **kw)
decrypt_credential = lambda *a, **kw: _get_app_symbol('decrypt_credential')(*a, **kw)
get_local_ip = lambda *a, **kw: _get_app_symbol('get_local_ip')(*a, **kw)
_sync_http_post = lambda *a, **kw: _get_app_symbol('_sync_http_post')(*a, **kw)
sync_pending_records_to_server = lambda *a, **kw: _get_app_symbol('sync_pending_records_to_server')(*a, **kw)
_auto_pull_exit_list_from_server = lambda *a, **kw: _get_app_symbol('_auto_pull_exit_list_from_server')(*a, **kw)
get_recent_app_log_errors = lambda *a, **kw: _get_app_symbol('get_recent_app_log_errors')(*a, **kw)

class _LogsProxy:
    def __enter__(self):
        lock = _get_app_symbol('_pending_client_debug_logs_lock')
        if lock: lock.acquire()
        return self
    def __exit__(self, exc_type, exc_val, exc_tb):
        lock = _get_app_symbol('_pending_client_debug_logs_lock')
        if lock: lock.release()
    def __iter__(self):
        logs = _get_app_symbol('_pending_client_debug_logs', [])
        return iter(logs)
    def __bool__(self):
        logs = _get_app_symbol('_pending_client_debug_logs', [])
        return bool(logs)
    def clear(self):
        logs = _get_app_symbol('_pending_client_debug_logs', [])
        if hasattr(logs, 'clear'): logs.clear()

_pending_client_debug_logs_lock = _LogsProxy()
_pending_client_debug_logs = _LogsProxy()


def handle_revocation_response(r_rev, dev_id_val):
    """Merkez sunucudan gelen oturum sonlandırma (401/403) yanıtını işler."""
    if r_rev.status_code in (401, 403):
        try:
            err_data = r_rev.json() or {}
            if err_data.get('unauthorized') or err_data.get('status') == 'revoked':
                logger.warning(f"🚨 Merkez sunucu bu cihaz oturumunu sonlandırdı ({dev_id_val}). Yerel oturum kapatılıyor.")
                from services.auth_service import AuthService
                if dev_id_val:
                    AuthService.get_instance().revoke_device_session(dev_id_val)
                set_system_setting("active_bayi_kodu", "")
                with DatabaseManager.get_instance().sync_transaction() as conn_r:
                    conn_r.execute("DELETE FROM aktif_cihazlar WHERE cihaz_id = ?", (dev_id_val,))
        except Exception as _e_parse:
            logger.error("Failed to revoke local device session for %s: %s", dev_id_val, _e_parse)


def _start_server_pull_worker():
    """İstemcide: sunucudaki çıkış listesi değiştiğinde (admin silme/ekleme, başka cihaz okutması) kendiliğinden çeker."""
    if _is_server_host():
        # Ana sunucu cihazı kendinden çekme yapmaz, gereksiz kaynak tüketimini önler
        return
    try:
        ensure_db_schema()
        _set_sync_flag('istemci', '1' if _merkez_url_cfg() else '0')
    except Exception as _ignored_err:
        logger.warning("Server pull worker ilk şema/bayrak hazırlığı başarısız: %s", _ignored_err, exc_info=True)
    def _loop():
        time.sleep(1)
        while True:
            try:
                active_b_pull = get_system_setting("active_bayi_kodu", "").strip()
                if not active_b_pull:
                    time.sleep(3.0)
                    continue
                merkez_url = get_merkez_sunucu_url()
                _set_sync_flag('istemci', '1' if merkez_url else '0')
                if merkez_url:
                    _flush_pending_deletes(merkez_url)   # internet gelince bekleyen silmeler iletilir
                    c_user, c_pass, _, _ = read_bkst_credentials()
                    local_code, _ = resolve_tenant_identity(c_user) if c_user else (active_b_pull, "")
                    if not local_code:
                        local_code = active_b_pull

                    if not local_code:
                        time.sleep(3.0)
                        continue

                    loc_ip_w = get_local_ip()
                    pc_host = socket.gethostname() or 'PC'
                    is_dealer_active_local = bool(c_user and active_b_pull)
                    
                    # Kanonik tekil masaüstü cihaz kimliğini al (dsk_ ile başlayan ortak kimlik)
                    canon_cid = ""
                    try:
                        from services.dealer_service import get_canonical_desktop_device_id
                        canon_cid = get_canonical_desktop_device_id()
                    except Exception as e_canon:
                        logger.warning("Kanonik cihaz kimliği alınamadı, yedek kimlik kullanılıyor: %s", e_canon)
                        canon_cid = get_system_setting("client_device_id", "").strip()
                    
                    dev_id_val = (canon_cid or f"dsk_{pc_host}") if is_dealer_active_local else ""
                    dev_name_val = f"Masaüstü Uygulama (Windows PC - {loc_ip_w})"
                    post_headers = {"X-Device-Id": dev_id_val, "X-Device-Name": dev_name_val} if dev_id_val else {}
                    r_rev = _sync_http_post(
                        f"{merkez_url.rstrip('/')}/api/sync/rev",
                        json={
                            "bayi_kodu": local_code,
                            "bkst_kullanici": c_user or '',
                            "bkst_sifre": c_pass or '',
                            "cihaz_id": dev_id_val,
                            "cihaz_adi": dev_name_val,
                            "cihaz_turu": "Windows PC",
                            "ip_adresi": loc_ip_w
                        },
                        headers=post_headers,
                        timeout=3.5
                    )
                    if r_rev.status_code in (401, 403):
                        handle_revocation_response(r_rev, dev_id_val)
                    elif r_rev.status_code == 200:
                        res_rev_data = r_rev.json() or {}
                        s_rev = res_rev_data.get('rev', '')
                        c_rev = res_rev_data.get('clear_history_rev', '')
                        b_rev = res_rev_data.get('bku_pool_rev', '')

                        # 0. Merkezi İlaç & Ruhsat Bilgi Havuzu revizyon kontrolü (En az 300 sn aralıkla)
                        now_mono = time.monotonic()
                        last_bku_chk = getattr(_loop, '_last_bku_chk', 0.0)
                        if b_rev and b_rev != get_system_setting("bku_pool_rev", "") and (now_mono - last_bku_chk > 300.0):
                            _loop._last_bku_chk = now_mono
                            try:
                                sync_dealer_inventory_bku_roadmap(username=c_user or local_code)
                                # NEDEN: Rev yalnızca başarıda işlenir; başarısız çekim sonraki turda yeniden denenir.
                                set_system_setting("bku_pool_rev", b_rev)
                            except Exception as e_bku_pull:
                                logger.warning(f"BKU havuzu çekilirken hata (sonraki turda tekrar denenecek): {e_bku_pull}")

                        # 1. Sunucudan geçmiş verileri temizleme talimatı geldiyse yereli de temizle
                        clr_key = f"clear_history_rev_{local_code}"
                        if c_rev and c_rev != get_system_setting(clr_key, ""):
                            clr_flags = res_rev_data.get('clear_history_flags') or {}
                            sil_bekleyen_flag = clr_flags.get('sil_bekleyen', True)
                            sil_bugun_flag = clr_flags.get('sil_bugun_satis', False)
                            sil_gecmis_flag = clr_flags.get('sil_gecmis_satis', True)
                            sil_loglar_flag = clr_flags.get('sil_loglar', False)

                            with DatabaseManager.get_instance().sync_transaction() as conn_clr:
                                if sil_bekleyen_flag:
                                    conn_clr.execute("DELETE FROM cikis_kayitlari WHERE (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))", (local_code, local_code))
                                
                                bugun_tarih = datetime.now().strftime('%Y-%m-%d')
                                if sil_gecmis_flag and sil_bugun_flag:
                                    conn_clr.execute("DELETE FROM satis_arsivi WHERE (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))", (local_code, local_code))
                                elif sil_gecmis_flag and not sil_bugun_flag:
                                    conn_clr.execute("DELETE FROM satis_arsivi WHERE (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1')) AND (tarih < ? AND tarih NOT LIKE ?)", (local_code, local_code, f"{bugun_tarih} 00:00:00", f"{bugun_tarih}%"))
                                elif sil_bugun_flag and not sil_gecmis_flag:
                                    conn_clr.execute("DELETE FROM satis_arsivi WHERE (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1')) AND (tarih LIKE ? OR DATE(tarih) = ?)", (local_code, local_code, f"{bugun_tarih}%", bugun_tarih))
                                
                                if sil_loglar_flag:
                                    conn_clr.execute("DELETE FROM debug_loglari WHERE (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))", (local_code, local_code))
                            set_system_setting(clr_key, c_rev)
                            now_ts = str(int(time.time() * 1000))
                            set_system_setting(f"exit_list_rev_{local_code}", now_ts)
                            logger.info(f"🗑️ [SYNC] Merkez sunucudan gelen talimatla yerel veriler seçici olarak temizlendi ({c_rev}).")

                        # 2. Çıkış listesi revizyonu kontrolü
                        key_w = f"exit_list_rev_{local_code}"
                        if s_rev and s_rev != get_system_setting(key_w, ""):
                            sync_pending_records_to_server()
                            if _auto_pull_exit_list_from_server(merkez_url, local_code, c_user or '', c_pass or ''):
                                set_system_setting(key_w, s_rev)
                                logger.info(f"⚡ [CANLI SYNC] Sunucudan yeni çıkış kayıtları masaüstüne aktarıldı: rev {s_rev}")

                    # ── 3. İSTEMCİ HATA & APP.LOG KAYITLARINI SUNUCUYA AKTAR ──
                    logs_to_send = []
                    with _pending_client_debug_logs_lock:
                        if _pending_client_debug_logs:
                            logs_to_send = list(_pending_client_debug_logs)
                            _pending_client_debug_logs.clear()

                    now_sec = time.time()
                    raw_lines = []
                    if logs_to_send or (now_sec - getattr(_loop, '_last_app_log_check', 0) > 20):
                        _loop._last_app_log_check = now_sec
                        raw_lines = get_recent_app_log_errors(max_lines=35)

                    if logs_to_send or raw_lines:
                        def _send_client_logs_bg(m_url, l_code, l_items, r_items):
                            try:
                                requests.post(
                                    f"{m_url.rstrip('/')}/api/sync/client_debug_logs",
                                    json={
                                        "bayi_kodu": l_code,
                                        "logs": l_items,
                                        "raw_log_lines": r_items
                                    },
                                    timeout=6.0
                                )
                            except Exception as _e_send_logs:
                                logger.debug(f"İstemci logları sunucuya aktarılamadı: {_e_send_logs}")
                        threading.Thread(target=_send_client_logs_bg, args=(merkez_url, local_code, logs_to_send, raw_lines), daemon=True).start()
            except (requests.RequestException, OSError) as e_net:
                logger.debug(f"server pull worker ağ hatası: {e_net}")
            except Exception as e_w:
                logger.warning("server pull worker döngü hatası: %s", e_w, exc_info=True)
            time.sleep(10.0)
    threading.Thread(target=_loop, name="ServerPullWatcher", daemon=True).start()

# ==============================================================================
# 🛡️ RAM & PERFORMANS KORUYUCU (MEMORY GUARDIAN - SIFIR KASMA / DONMA)
# ==============================================================================
