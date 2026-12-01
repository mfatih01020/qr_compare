# -*- coding: utf-8 -*-
"""
QR COMPARE - YONETICI (ADMIN PANELI) ERISIM DENETIMI
Admin oturumuyla gelen her cihaz icin: hangi cihazdan, ne zaman girdi, ne kadar sure acik kaldi ve
admin paneli uzerinde hangi islemleri yapti kaydi tutulur. Kayitlar admin_erisim_oturumlari ve
admin_islem_gunlugu tablolarina, ozet satirlar ise cihaz denetim gunlugune (cihaz_denetim_kayitlari) yazilir.

Gizlilik: istek govdesi, parola, token ve sorgu dizesi ASLA kaydedilmez; yalnizca metot + yol + durum kodu.
Maliyet: oturum satiri en fazla 10 sn'de bir guncellenir (SQLite yazma yuku dusuk tutulur).
"""

import logging
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Dict, List, Set

from core.constants import DB_PATH
from services.device_identity import normalize_ip

logger = logging.getLogger('qr_compare.admin_audit')

IDLE_SESSION_SEC = 900          # 15 dk istek gelmezse sonraki istek yeni oturum sayilir
ACTIVE_WINDOW_SEC = 300         # son 5 dk icinde istek varsa "su an yonetici" kabul edilir
DB_FLUSH_INTERVAL_SEC = 10.0
LOGOUT_PATHS = ('/logout', '/api/system/logout')
STATE_CHANGING_METHODS = ('POST', 'PUT', 'PATCH', 'DELETE')

_lock = threading.Lock()
_state: Dict[int, Dict[str, Any]] = {}


def _now_str() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


@contextmanager
def _db():
    """Yazma/okuma baglantisi: basariyla biterse commit eder ve HER durumda kapatir."""
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _is_action(method: str, path: str) -> bool:
    """Yalnizca admin paneline ait islemler 'islem' sayilir; arka plan yoklamalari (GET) sayilmaz."""
    if path == '/admin':
        return method == 'GET'
    return method in STATE_CHANGING_METHODS and (path.startswith('/api/admin') or path.startswith('/admin'))


def _device_info(req) -> Dict[str, str]:
    from services.auth_service import get_client_ip
    dev_id = (req.cookies.get('bkst_device_id') or req.headers.get('X-Device-Id') or '').strip()
    dev_name = (req.cookies.get('bkst_device_name') or req.headers.get('X-Device-Name') or '').strip()
    ip = normalize_ip(get_client_ip())
    if not dev_id:
        dev_id = f"ip_{ip}" if ip else 'bilinmiyor'
    return {
        'cihaz_id': dev_id,
        'cihaz_adi': dev_name,
        'ip': ip,
        'user_agent': (req.headers.get('User-Agent') or '')[:200],
    }


def _open_session(flask_session, req) -> int:
    info = _device_info(req)
    kullanici = str(flask_session.get('admin_user') or 'admin')
    now = _now_str()
    with _db() as conn:
        cur = conn.execute(
            "INSERT INTO admin_erisim_oturumlari (giris_zamani, son_islem, cihaz_id, cihaz_adi, ip_adresi, kullanici, user_agent) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (now, now, info['cihaz_id'], info['cihaz_adi'], info['ip'], kullanici, info['user_agent']))
        audit_id = int(cur.lastrowid)
    with _lock:
        _state[audit_id] = {'last_ts': time.time(), 'last_flush': time.monotonic(), 'requests': 0, 'actions': 0}
    _device_audit('YONETICI_GIRIS', f"Admin paneline giris: {info['cihaz_adi'] or info['cihaz_id']} ({info['ip']})", info, kullanici)
    return audit_id


def _device_audit(islem_tipi: str, aciklama: str, info: Dict[str, str], kullanici: str):
    try:
        from services.log_service import record_device_audit
        record_device_audit(info['cihaz_id'], islem_tipi, aciklama, cihaz_adi=info['cihaz_adi'], cihaz_turu='Yonetici',
                            ip_adresi=info['ip'], kullanici_adi=kullanici, rol='YONETICI', user_agent=info['user_agent'])
    except Exception as e:
        logger.debug(f"Cihaz denetim kaydi yazilamadi: {e}")


def _session_is_usable(audit_id: int) -> bool:
    """Kayitli oturum hala acik ve bosta kalma suresini asmamis mi? (sunucu yeniden basladiysa veritabanindan bakar)"""
    with _lock:
        st = _state.get(audit_id)
    if st is not None:
        return (time.time() - st['last_ts']) <= IDLE_SESSION_SEC
    try:
        with _db() as conn:
            row = conn.execute("SELECT son_islem, cikis_zamani, istek_sayisi, islem_sayisi FROM admin_erisim_oturumlari WHERE id = ?",
                               (audit_id,)).fetchone()
        if not row or row[1]:
            return False
        last = datetime.strptime(row[0], '%Y-%m-%d %H:%M:%S')
        if (datetime.now() - last).total_seconds() > IDLE_SESSION_SEC:
            return False
        with _lock:
            _state[audit_id] = {'last_ts': time.time(), 'last_flush': time.monotonic(),
                                'requests': int(row[2] or 0), 'actions': int(row[3] or 0)}
        return True
    except Exception:
        return False


def on_request_finished(flask_session, req, status_code: int):
    """after_request: admin oturumu varsa erisimi kaydeder. Hata verirse istegi ASLA bozmaz."""
    try:
        if not flask_session.get('is_admin'):
            return
        path = req.path or ''
        if path.startswith('/static') or 'favicon' in path:
            return
        audit_id = flask_session.get('admin_audit_id')
        if not audit_id or not _session_is_usable(int(audit_id)):
            audit_id = _open_session(flask_session, req)
            flask_session['admin_audit_id'] = audit_id
        audit_id = int(audit_id)

        action = _is_action(req.method, path)
        with _lock:
            st = _state.setdefault(audit_id, {'last_ts': time.time(), 'last_flush': 0.0, 'requests': 0, 'actions': 0})
            st['last_ts'] = time.time()
            st['requests'] += 1
            if action:
                st['actions'] += 1
            due = action or (time.monotonic() - st['last_flush']) >= DB_FLUSH_INTERVAL_SEC
            if due:
                st['last_flush'] = time.monotonic()
            req_n, act_n = st['requests'], st['actions']
        if due:
            with _db() as conn:
                conn.execute("UPDATE admin_erisim_oturumlari SET son_islem = ?, istek_sayisi = ?, islem_sayisi = ? WHERE id = ?",
                             (_now_str(), req_n, act_n, audit_id))
                if action:
                    conn.execute("INSERT INTO admin_islem_gunlugu (oturum_id, zaman, metot, yol, durum) VALUES (?, ?, ?, ?, ?)",
                                 (audit_id, _now_str(), req.method, path[:200], int(status_code or 0)))
        if action:
            info = _device_info(req)
            _device_audit('YONETICI_ISLEM', f"{req.method} {path} -> {status_code}", info, str(flask_session.get('admin_user') or 'admin'))
    except Exception as e:
        logger.debug(f"Admin erisim kaydi yazilamadi: {e}")


def on_before_request(flask_session, req):
    """before_request: cikis istekleri oturum temizlenmeden ONCE yakalanir ve oturum kapatilir."""
    try:
        if (req.path or '') not in LOGOUT_PATHS or not flask_session.get('is_admin'):
            return
        audit_id = flask_session.get('admin_audit_id')
        if not audit_id:
            return
        close_session(int(audit_id), _device_info(req), str(flask_session.get('admin_user') or 'admin'))
    except Exception as e:
        logger.debug(f"Admin cikis kaydi yazilamadi: {e}")


def close_session(audit_id: int, info: Dict[str, str], kullanici: str):
    now = _now_str()
    with _db() as conn:
        row = conn.execute("SELECT giris_zamani FROM admin_erisim_oturumlari WHERE id = ?", (audit_id,)).fetchone()
        conn.execute("UPDATE admin_erisim_oturumlari SET cikis_zamani = ?, son_islem = ? WHERE id = ? AND cikis_zamani IS NULL",
                     (now, now, audit_id))
    with _lock:
        _state.pop(audit_id, None)
    sure = _duration_sec(row[0], now) if row else 0
    _device_audit('YONETICI_CIKIS', f"Admin oturumu kapandi (sure: {format_duration(sure)})", info, kullanici)


def _duration_sec(giris: str, bitis: str) -> int:
    try:
        a = datetime.strptime(giris, '%Y-%m-%d %H:%M:%S')
        b = datetime.strptime(bitis, '%Y-%m-%d %H:%M:%S')
        return max(0, int((b - a).total_seconds()))
    except Exception:
        return 0


def format_duration(sec: int) -> str:
    sec = int(sec or 0)
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    if h:
        return f"{h} sa {m} dk"
    if m:
        return f"{m} dk {s} sn"
    return f"{s} sn"


def active_admin_device_ids() -> Set[str]:
    """Son 5 dakikada admin olarak istek yapmis (ve cikis yapmamis) cihaz kimlikleri."""
    try:
        esik = (datetime.now() - timedelta(seconds=ACTIVE_WINDOW_SEC)).strftime('%Y-%m-%d %H:%M:%S')
        with _db() as conn:
            rows = conn.execute("SELECT DISTINCT cihaz_id FROM admin_erisim_oturumlari WHERE cikis_zamani IS NULL AND son_islem >= ?",
                                (esik,)).fetchall()
        return {r[0] for r in rows if r[0]}
    except Exception:
        return set()


def list_sessions(limit: int = 50, with_actions: int = 15) -> List[Dict[str, Any]]:
    limit = max(1, min(int(limit or 50), 200))
    out: List[Dict[str, Any]] = []
    now = datetime.now()
    with _db() as conn:
        rows = conn.execute(
            "SELECT id, giris_zamani, son_islem, cikis_zamani, cihaz_id, cihaz_adi, ip_adresi, kullanici, istek_sayisi, islem_sayisi "
            "FROM admin_erisim_oturumlari ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        for r in rows:
            bitis = r[3] or r[2]
            try:
                aktif = (not r[3]) and (now - datetime.strptime(r[2], '%Y-%m-%d %H:%M:%S')).total_seconds() <= ACTIVE_WINDOW_SEC
            except Exception:
                aktif = False
            sure = _duration_sec(r[1], bitis)
            islemler = []
            if with_actions:
                islemler = [{'zaman': a[0], 'metot': a[1], 'yol': a[2], 'durum': a[3]} for a in conn.execute(
                    "SELECT zaman, metot, yol, durum FROM admin_islem_gunlugu WHERE oturum_id = ? ORDER BY id DESC LIMIT ?",
                    (r[0], with_actions)).fetchall()]
            out.append({
                'id': r[0], 'giris': r[1], 'son_islem': r[2], 'cikis': r[3] or '',
                'cihaz_id': r[4], 'cihaz_adi': r[5] or r[4], 'ip': r[6], 'kullanici': r[7],
                'istek_sayisi': r[8], 'islem_sayisi': r[9],
                'sure_sn': sure, 'sure': format_duration(sure),
                'durum': 'AKTIF' if aktif else ('KAPANDI' if r[3] else 'ZAMAN ASIMI'),
                'islemler': islemler,
            })
    return out
