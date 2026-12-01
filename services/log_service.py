# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - ASENKRON LOG SERVISI (LOG SERVICE)
Kullanici/bayi debug loglari, hassas veri maskeleme, cihaz denetim kayitlari ve kuyruk tabanli disk yazimi.
GEMINI.md Anayasasi Kural 4.3 (Maskeleme) ve Kural 7.1 ile tam uyumlu.
"""
import os
import sys
import json
import queue
import sqlite3
import logging
import threading
import time
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple

from core.constants import DB_PATH, ADMIN_BAYI_KODU, LOG_CATEGORIES

logger = logging.getLogger("qr_compare.log_service")

_async_debug_log_queue = queue.Queue(maxsize=50000)
_async_debug_log_worker_started = False
_async_debug_log_worker_lock = threading.Lock()

def get_client_real_ip(req=None) -> str:
    """
    Cloudflare, Nginx ters vekil ve tüneller arkasındaki gerçek dış istemci IP adresini bulur.
    Global dağıtımda IP bazlı denetim sağlar.
    """
    try:
        from flask import request, has_request_context
        r = req or (request if has_request_context() else None)
        if not r:
            return "127.0.0.1"
        cf_ip = r.headers.get("CF-Connecting-IP")
        if cf_ip and cf_ip.strip():
            return cf_ip.strip()
        x_real = r.headers.get("X-Real-IP")
        if x_real and x_real.strip():
            return x_real.strip()
        xff = r.headers.get("X-Forwarded-For")
        if xff:
            parts = [p.strip() for p in xff.split(",") if p.strip()]
            if parts:
                return parts[0]
        return r.remote_addr or "127.0.0.1"
    except Exception:
        return "127.0.0.1"

def get_client_device_id(req=None) -> str:
    """İstemci tarayıcısının veya uygulamasının tekil donanım/cihaz kimliğini okur."""
    try:
        from flask import request, has_request_context
        r = req or (request if has_request_context() else None)
        if not r:
            return ""
        return (r.cookies.get("bkst_device_id") or r.headers.get("X-Device-Id") or "").strip()
    except Exception:
        return ""

def normalize_log_category(cat: str) -> str:
    """Log kayıtlarını 6 standart kategoriye haritalar."""
    c = str(cat or 'SİSTEM').strip().upper()
    if any(k in c for k in ['GÜVEN', 'GUVEN', 'AUTH', '2FA', 'ŞİFRE', 'SIFRE', 'TOKEN', 'IZIN', 'REVOKE']):
        return 'GÜVENLİK'
    if any(k in c for k in ['OTURUM', 'LOGIN', 'LOGOUT', 'SESSION', 'GIRIS', 'CIKIS_OTURUM']):
        return 'OTURUM'
    if any(k in c for k in ['SENK', 'SYNC', 'PULL', 'PUSH', 'KUYRUK', 'DELTA']):
        return 'SENKRONİZASYON'
    if any(k in c for k in ['KARE', 'STOK', 'TEREK', 'ÇIKIŞ', 'CIKIS', 'QR', 'SAYIM', 'KOLİ', 'KOLI', 'DEPO']):
        return 'KAREKOD_STOK'
    if any(k in c for k in ['BAKAN', 'BKST', 'ITS', 'API', 'SOAP', 'REST']):
        return 'BAKANLIK_API'
    return 'SİSTEM'

def _async_debug_log_worker():
    conn = None
    try:
        conn = sqlite3.connect(DB_PATH, timeout=30.0)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=30000")
    except Exception as e:
        logger.error(f"_async_debug_log_worker DB baglanti hatasi: {e}")
        return

    while True:
        try:
            item = _async_debug_log_queue.get(timeout=2.0)
            batch = [item]
            while len(batch) < 100:
                try:
                    batch.append(_async_debug_log_queue.get_nowait())
                except queue.Empty:
                    break

            try:
                # 11 kolon: tarih, bayi_kodu, seviye, kategori, baslik, detay, req_str, resp_str, cihaz_id, ip_adresi, kullanici_adi
                clean_batch = []
                for b in batch:
                    if isinstance(b, (tuple, list)):
                        row = list(b[:11])
                        while len(row) < 11:
                            row.append('')
                        clean_batch.append(tuple(row))
                    else:
                        clean_batch.append(b)

                c = conn.cursor()
                c.executemany("""
                    INSERT INTO debug_loglari (
                        tarih, bayi_kodu, seviye, kategori, baslik, detay,
                        request_payload, response_payload, cihaz_id, ip_adresi, kullanici_adi
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, clean_batch)
                conn.commit()
            except Exception as _insert_err:
                logger.debug(f"_async_debug_log_worker insert notice: {_insert_err}")
                try:
                    conn.rollback()
                except Exception as _e_ign:
                    logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
                for b_item in batch:
                    if isinstance(b_item, (tuple, list)) and len(b_item) > 11:
                        retries = b_item[11]
                        base_tuple = b_item[:11]
                    else:
                        retries = 0
                        base_tuple = b_item if isinstance(b_item, tuple) else tuple(b_item)
                    if retries < 3:
                        try:
                            _async_debug_log_queue.put_nowait((*base_tuple, retries + 1))
                        except Exception as _e_ign:
                            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
        except queue.Empty as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
        except Exception as _worker_loop_err:
            logger.debug(f"_async_debug_log_worker loop notice: {_worker_loop_err}")
            time.sleep(1.0)

def _start_async_debug_log_worker():
    global _async_debug_log_worker_started
    if not _async_debug_log_worker_started:
        with _async_debug_log_worker_lock:
            if not _async_debug_log_worker_started:
                t = threading.Thread(target=_async_debug_log_worker, name="AsyncDebugLogWorker", daemon=True)
                t.start()
                _async_debug_log_worker_started = True

def log_debug(kategori, baslik, detay="", req_payload=None, resp_payload=None, seviye="INFO", bayi_kodu=None, cihaz_id=None, ip_adresi=None, kullanici_adi=None):
    """
    Sistem genelindeki olaylari, API istek/yanitlarini ve hatalari debug_loglari tablosuna kaydeder.
    Cihaz ID, Gercek IP ve kullanici kimligini otomatik olarak ilistirir.
    """
    try:
        tarih_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        kat_norm = normalize_log_category(kategori)

        if not bayi_kodu or not kullanici_adi or not cihaz_id or not ip_adresi:
            try:
                from flask import session as flask_session, has_request_context, request
                if has_request_context():
                    if not ip_adresi:
                        ip_adresi = get_client_real_ip(request)
                    if not cihaz_id:
                        cihaz_id = get_client_device_id(request)
                    if not kullanici_adi:
                        kullanici_adi = flask_session.get('dealer_username') or ('admin' if flask_session.get('is_admin') else '')
                    if not bayi_kodu:
                        if flask_session.get('is_admin'):
                            bayi_kodu = ADMIN_BAYI_KODU
                        else:
                            bayi_kodu = flask_session.get('active_bayi_kodu') or ADMIN_BAYI_KODU
                else:
                    if not ip_adresi:
                        ip_adresi = "127.0.0.1"
                    if not bayi_kodu:
                        bayi_kodu = ADMIN_BAYI_KODU
            except Exception:
                if not bayi_kodu:
                    bayi_kodu = ADMIN_BAYI_KODU
                if not ip_adresi:
                    ip_adresi = "127.0.0.1"

        cihaz_id = str(cihaz_id or '').strip()
        ip_adresi = str(ip_adresi or '127.0.0.1').strip()
        kullanici_adi = str(kullanici_adi or '').strip()

        req_str = ""
        if req_payload is not None:
            if isinstance(req_payload, (dict, list)):
                try:
                    if isinstance(req_payload, dict):
                        masked_req = dict(req_payload)
                        for k in list(masked_req.keys()):
                            if any(p in k.lower() for p in ['password', 'sifre', 'secret', 'pin', 'totp']):
                                masked_req[k] = '***'
                        req_str = json.dumps(masked_req, ensure_ascii=False, indent=2)
                    else:
                        req_str = json.dumps(req_payload, ensure_ascii=False, indent=2)
                except Exception:
                    req_str = str(req_payload)
            else:
                req_str = str(req_payload)

        resp_str = ""
        if resp_payload is not None:
            if isinstance(resp_payload, (dict, list)):
                try:
                    resp_str = json.dumps(resp_payload, ensure_ascii=False, indent=2)
                except Exception:
                    resp_str = str(resp_payload)
            else:
                resp_str = str(resp_payload)

        _start_async_debug_log_worker()
        log_tuple = (
            tarih_str,
            str(bayi_kodu),
            str(seviye).upper(),
            kat_norm,
            str(baslik),
            str(detay or ''),
            req_str,
            resp_str,
            cihaz_id,
            ip_adresi,
            kullanici_adi
        )
        try:
            _async_debug_log_queue.put_nowait(log_tuple)
        except queue.Full:
            try:
                _async_debug_log_queue.get_nowait()
                _async_debug_log_queue.put_nowait(log_tuple)
            except Exception as _e_ign:
                logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    except Exception as e:
        logger.debug(f"log_debug kuyruk hatasi: {e}")

def record_device_audit(cihaz_id: str, islem_tipi: str, aciklama: str = "",
                        cihaz_adi: str = "", cihaz_turu: str = "",
                        ip_adresi: str = None, bayi_kodu: str = None,
                        kullanici_adi: str = None, rol: str = None,
                        user_agent: str = None):
    """
    Cihaz bazlı oturum ve işlem denetim kaydını cihaz_denetim_kayitlari tablosuna yazar.
    Herhangi bir güvenlik sızıntısı veya işlem takibinde hangi cihazdan ne yapıldığını belgeler.
    """
    def _worker():
        try:
            tarih_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            cid = str(cihaz_id or '').strip()
            if not cid:
                return

            c_ip = str(ip_adresi or get_client_real_ip()).strip()
            b_kodu = str(bayi_kodu or ADMIN_BAYI_KODU).strip()
            k_adi = str(kullanici_adi or '').strip()
            u_rol = str(rol or 'BAYİ').strip()
            u_agent = str(user_agent or '').strip()

            conn = sqlite3.connect(DB_PATH, timeout=15.0)
            c = conn.cursor()
            c.execute("""
                INSERT INTO cihaz_denetim_kayitlari (
                    tarih, cihaz_id, cihaz_adi, cihaz_turu, ip_adresi,
                    bayi_kodu, kullanici_adi, rol, islem_tipi, aciklama, user_agent
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (tarih_str, cid, cihaz_adi, cihaz_turu, c_ip, b_kodu, k_adi, u_rol, islem_tipi, aciklama, u_agent))
            conn.commit()
            conn.close()
        except Exception as _e:
            logger.debug(f"record_device_audit hatasi: {_e}")

    threading.Thread(target=_worker, daemon=True).start()

# ── Log Dosyasi Okuma ve Ice Aktarma (Kural 3.1) ──────────────────────────────

def _read_log_file_lines(max_lines: int = 500) -> List[str]:
    """Sistem log dosyasinin son satirlarini dondurur."""
    from core.constants import LOG_FILE_PATH
    if not os.path.exists(LOG_FILE_PATH):
        return []
    try:
        with open(LOG_FILE_PATH, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
            return lines[-max_lines:]
    except Exception as e:
        logger.debug(f"_read_log_file_lines hatasi: {e}")
        return []

def get_recent_app_log_errors(max_lines: int = 100) -> List[str]:
    """Son gercek hata kayitlarini dondurur."""
    lines = _read_log_file_lines(max_lines * 5)
    errors = [l for l in lines if "ERROR" in l or "CRITICAL" in l or "Traceback" in l]
    return errors[-max_lines:]

def import_app_log_to_debug_logs() -> int:
    """Rutin logger ciktilarini gereksiz yere hata sayacina basmaz; guvenli no-op."""
    return 0
