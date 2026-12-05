# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - BAKANLIK STOK VERI CEKICI (BKST FETCHER SERVICE)
Bakanlik SOAP/REST servislerinden asenkron stok indirme ve veritabani kaydi.
GEMINI.md Anayasasi Kural 3.1 ve Kural 9.2 ile tam uyumlu.
"""
import os
import re
import sys
import json
import sqlite3
import logging
import threading
import time
from datetime import datetime
from typing import Dict, Any, List, Optional
import requests
import pandas as pd

from core.constants import DB_PATH
from core.crypto import decrypt_credential
from services.dealer_service import get_dealer_bkst_context
from services.bkst_service import validate_bkst_login_response
from workers.sync_worker import _auto_pull_exit_list_from_server, sync_pending_records_to_server

def check_internet_connection(host="1.1.1.1", port=53, timeout=3):
    import socket
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False

logger = logging.getLogger("qr_compare.bkst_fetcher")
SSL_VERIFY = True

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

_bkst_state_by_user = _DictProxy('_bkst_state_by_user')
_user_cache_map = _DictProxy('_user_cache_map')
resolve_dealer_code = lambda *a, **kw: _get_app_symbol('resolve_dealer_code')(*a, **kw)

bkst_status = "idle"
bkst_message = ""
bkst_online = None
bkst_fetched_count = 0

def _get_app_symbol(name, fallback=None):
    app_m = sys.modules.get('app')
    if app_m and hasattr(app_m, name):
        return getattr(app_m, name)
    try:
        import app
        return getattr(app, name, fallback)
    except Exception:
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

_db_write_lock = _LockProxy('_db_write_lock')
_state_lock = _LockProxy('_state_lock')
_local_count_lock = _LockProxy('_local_count_lock')
_local_count_cache_by_user = _DictProxy('_local_count_cache_by_user')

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
save_bkst_data_to_db = lambda *a, **kw: _get_app_symbol('save_bkst_data_to_db')(*a, **kw)
sync_dealer_inventory_bku_roadmap = lambda *a, **kw: _get_app_symbol('sync_dealer_inventory_bku_roadmap')(*a, **kw)

def _local_item_count(target_user=None):
    try:
        username = (target_user or "").strip()
        if not username:
            username, _, _, _ = read_bkst_credentials()
        if not username:
            try:
                from flask import session as flask_session, has_request_context
                if has_request_context():
                    username = (flask_session.get('dealer_username') or '').strip()
            except Exception as _e_ign:
                logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
        if not username:
            return 0
        with _state_lock:
            if username in _user_cache_map and _user_cache_map[username][0] is not None:
                return len(_user_cache_map[username][0])
        b_kodu = resolve_dealer_code('', username) or username
        conn = sqlite3.connect(DB_PATH, timeout=5.0)
        c = conn.cursor()
        r = c.execute(
            "SELECT COUNT(*) FROM bkst_depo_verileri WHERE kullanici_adi = ? OR kullanici_adi = ?",
            (username, b_kodu)
        ).fetchone()
        conn.close()
        return r[0] if r else 0
    except Exception:
        return 0

def _local_item_count_cached(target_user=None):
    username = (target_user or "").strip()
    if not username:
        try:
            username, _, _, _ = read_bkst_credentials()
        except Exception:
            username = ""
    if not username:
        try:
            from flask import session as flask_session, has_request_context
            if has_request_context():
                username = (flask_session.get('dealer_username') or '').strip()
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    if not username:
        return 0
    u_key = username
    now = time.monotonic()
    with _local_count_lock:
        entry = _local_count_cache_by_user.get(u_key)
        if entry is not None and (now - entry[1]) < 30.0:
            return entry[0]
    v = _local_item_count(username)
    with _local_count_lock:
        while len(_local_count_cache_by_user) > 200:
            try:
                oldest = next(iter(_local_count_cache_by_user))
                _local_count_cache_by_user.pop(oldest, None)
            except Exception:
                break
        _local_count_cache_by_user[u_key] = (v, time.monotonic())
    return v


def _set_bkst_state(status, message, online, fetched=0, username=None):
    global bkst_status, bkst_message, bkst_online, bkst_fetched_count
    u_key = (username or "").strip()
    if not u_key:
        try:
            u_key, _, _, _ = read_bkst_credentials()
        except Exception:
            u_key = ""
    with _state_lock:
        bkst_status = status
        bkst_message = message
        bkst_online = online
        bkst_fetched_count = fetched
        if u_key:
            _bkst_state_by_user[u_key] = {
                "status": status,
                "message": message,
                "online": online,
                "fetched_count": int(fetched or 0),
                "ts": time.time()
            }


def _mark_offline(reason, username=None):
    """Bakanlığa ulaşılamadı / veri gelmedi: yerel veriler korunur, sistem DEAKTİF işaretlenir."""
    local_cnt = _local_item_count(username)
    msg = (f"⚠️ SİSTEM DEAKTİF: {reason} Bakanlık verisi güncellenemedi. "
           f"Yerel veritabanındaki son kayıtlı {local_cnt} adet stok kullanılıyor.")
    logger.warning(f"BKST offline: {reason} (user={username}, local={local_cnt})")
    _set_bkst_state("offline", msg, False, 0, username=username)


def _fetch_single_gtin_detail(session, gln_guid, token2, idx_and_item, zaman=(4, 12), zaman_hazirlik=(4, 8)):
    """Tekil bir GTIN için Bakanlık stok detaylarını çeker."""
    idx, g_item = idx_and_item
    gtin_code = g_item.get("BARKOD")
    prod_name = g_item.get("URUNADI")
    rows_for_gtin = []
    try:
        # Önce doğrudan GetStockDetailList dene (istek sayısını yarıya indirir)
        r_detail = session.post(
            "https://bkst.tarbil.gov.tr/Main/GetStockDetailList",
            data={"CompanyAddressId": gln_guid, "Gtin": gtin_code, "__RequestVerificationToken": token2},
            verify=SSL_VERIFY, timeout=zaman
        )
        d_items = None
        if r_detail.status_code == 200:
            try:
                d_items = r_detail.json()
            except Exception:
                d_items = None
        # Eğer doğrudan çağrı boş veya hatalı döndüyse GetViewReport ile oturum bağlamını hazırlayıp tekrar dene
        if not isinstance(d_items, list) or len(d_items) == 0:
            session.post(
                "https://bkst.tarbil.gov.tr/Main/GetViewReport",
                data={"gtin": gtin_code, "gln": gln_guid, "__RequestVerificationToken": token2},
                verify=SSL_VERIFY, timeout=zaman_hazirlik
            )
            r_detail = session.post(
                "https://bkst.tarbil.gov.tr/Main/GetStockDetailList",
                data={"CompanyAddressId": gln_guid, "Gtin": gtin_code, "__RequestVerificationToken": token2},
                verify=SSL_VERIFY, timeout=zaman
            )
            if r_detail.status_code != 200:
                return idx, None, True
            d_items = r_detail.json()
        if not isinstance(d_items, list):
            return idx, None, True
        for item in d_items:
            koli = item.get("PAKETNO") or item.get("KOLINO") or item.get("PALETNO") or ""
            rows_for_gtin.append({
                "Koli Numarası": koli,
                "Ürün Adı": prod_name or item.get("URUNADI") or "",
                "Karekod": item.get("KAREKOD") or item.get("HAMKAREKOD") or "",
                "Gtin Numarası": item.get("BARKOD") or gtin_code or "",
                "Gtin / Barkod": item.get("BARKOD") or gtin_code or "",
                "gtin": item.get("BARKOD") or gtin_code or "",
                "Seri Numarası": item.get("SERINO") or "",
                "Parti Numarası": item.get("SARJNO") or "",
                "Palet Numarası": item.get("PALETNO") or "",
                "Üretim Tarihi": item.get("URETIMTARIHI") or "",
                "Son Kullanma Tarihi": item.get("SKT") or ""
            })
        return idx, rows_for_gtin, False
    except Exception as exc:
        logger.warning("BKST GTIN detail fetch error for gtin=%s idx=%s: %s", gtin_code, idx, exc)
        return idx, None, True


# Yavas/dengesiz aglarda 12 paralel istek zaman asimina dusebilir; hatali kalemler azalan paralellik ve artan
# bekleme sureleriyle yeniden denenir. Eksik kalem kalirsa kismi liste yine KAYDEDILMEZ (stok butunlugu).
_YENIDEN_DENEME_PLANI = (
    (3, (10, 30), (10, 20)),
    (2, (15, 45), (15, 30)),
    (1, (20, 60), (20, 40)),
)


def _detaylari_cek(session, gln_guid, token2, items, fetch_fn=None, durum_cb=None, bekle=None):
    """Tum kalemlerin detayini ceker. (sirali_sonuclar, hata_sayisi) doner; hatali kalem sonucu None kalir."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    fetch_fn = fetch_fn or _fetch_single_gtin_detail
    bekle = bekle or time.sleep
    toplam = len(items)
    sonuclar = [None] * toplam
    if not toplam:
        return sonuclar, 0

    def _tur(indeksler, isci, **zaman):
        hatali = []
        biten = 0
        with ThreadPoolExecutor(max_workers=max(1, min(isci, len(indeksler))), thread_name_prefix="BKSTGtinFetch") as havuz:
            fut_map = {havuz.submit(fetch_fn, session, gln_guid, token2, (i, items[i]), **zaman): i for i in indeksler}
            for fut in as_completed(fut_map):
                i = fut_map[fut]
                try:
                    _, g_rows, has_err = fut.result()
                except Exception:
                    g_rows, has_err = None, True
                biten += 1
                if has_err or g_rows is None:
                    hatali.append(i)
                else:
                    sonuclar[i] = g_rows
                if durum_cb and (biten == 1 or biten % 4 == 0 or biten == len(indeksler)):
                    durum_cb(biten, len(indeksler))
        return hatali

    hatali = _tur(list(range(toplam)), min(12, toplam))
    for isci, zaman, hazirlik in _YENIDEN_DENEME_PLANI:
        if not hatali:
            break
        logger.info("BKST: %d kalem detayi alinamadi, %d paralellikle yeniden deneniyor.", len(hatali), isci)
        bekle(2)
        hatali = _tur(hatali, isci, zaman=zaman, zaman_hazirlik=hazirlik)
    return sonuclar, len(hatali)


def _do_fetch_api_worker(user=None, pwd=None, addr=None, key=None):
    global _app_bkst_synced
    logger.info("BKST fetch_api worker thread started")

    ctx = get_dealer_bkst_context(username=user)
    if ctx.get('is_test') and ctx.get('auth_user'):
        username = ctx['auth_user']
        password = ctx['auth_pass']
        address_id = ctx.get('auth_gln', '')
        api_key = (key or "")
        storage_username = ctx.get('storage_user') or 'test'
        b_kodu = ctx.get('dealer_kodu') or 'bayi_test'
        logger.info(f"🧪 [TEST BAYİSİ] '{ctx.get('target_bayi_name')}' ({username}) adına Bakanlıktan stok ve yol haritası çekiliyor. Veritabanı sahibi: {storage_username}")
    elif user and pwd:
        username, password, address_id, api_key = user, pwd, (addr or ""), (key or "")
        storage_username = user
        b_kodu = resolve_dealer_code('', username) if username else ''
    else:
        username, password, address_id, api_key = read_bkst_credentials()
        storage_username = ctx.get('storage_user') or username
        b_kodu = ctx.get('dealer_kodu') or (resolve_dealer_code('', username) if username else '')

    if not username or not password:
        err_msg = "❌ HATA: Giriş bilgileri (KULLANICI_ADI / SIFRE) bulunamadı! Lütfen tekrar giriş yapın."
        _set_bkst_state("error", err_msg, False, 0, username=username)
        log_debug("BAKANLIK_API", "Bakanlık Giriş Bilgileri Eksik", err_msg, seviye="ERROR", bayi_kodu=b_kodu or 'bayi_1')
        return

    if not check_internet_connection():
        _mark_offline("İnternet bağlantısı yok.", username=username)
        log_debug("BAKANLIK_API", "İnternet Bağlantısı Yok", "Bakanlık stok sorgusu yapılamadı, internet bağlantısı tespit edilemedi.", seviye="UYARI", bayi_kodu=b_kodu or 'bayi_1')
        return

    # Doğrudan Bakanlık (bkst.tarbil.gov.tr) SOAP/REST servislerine bağlan
    logger.info(f"Connecting directly to Ministry BKST (bkst.tarbil.gov.tr) for dealer: {username}")
    try:
        import requests
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

        session = requests.Session()
        adapter = HTTPAdapter(pool_connections=50, pool_maxsize=50, max_retries=Retry(total=2, backoff_factor=0.3))
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "*/*",
            "X-Requested-With": "XMLHttpRequest"
        })
        if api_key:
            session.headers.update({"Authorization": f"Bearer {api_key}", "Key": api_key})

        # 1) Ana sayfa
        try:
            r_home = session.get("https://bkst.tarbil.gov.tr/", verify=SSL_VERIFY, timeout=(8, 15))
        except Exception as e_home:
            err_msg = f"Bakanlık sunucusuna (bkst.tarbil.gov.tr) ulaşılamıyor ({type(e_home).__name__})."
            _mark_offline(err_msg, username=username)
            log_debug("BAKANLIK_API", "Bakanlık Sunucusuna Erişilemedi", f"{err_msg} - {e_home}", seviye="ERROR", bayi_kodu=b_kodu or 'bayi_1')
            return
        if r_home.status_code != 200:
            err_msg = f"Bakanlık sunucusu hata döndürdü (HTTP {r_home.status_code})."
            _mark_offline(err_msg, username=username)
            log_debug("BAKANLIK_API", "Bakanlık Ana Sayfa Hatası", err_msg, resp_payload=r_home.text[:500], seviye="ERROR", bayi_kodu=b_kodu or 'bayi_1')
            return

        token_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_home.text)
        token1 = token_match.group(1) if token_match else ""

        # 2) Giriş
        res_login = session.post("https://bkst.tarbil.gov.tr/UserOperation/GetUserInf",
                                 data={"tcNo": username, "sifre": password, "__RequestVerificationToken": token1},
                                 verify=SSL_VERIFY, timeout=(10, 25))
        if res_login.status_code != 200:
            err_msg = f"Bakanlık giriş servisi yanıt vermiyor (HTTP {res_login.status_code})."
            _mark_offline(err_msg, username=username)
            log_debug("BAKANLIK_API", "Bakanlık Giriş Servisi Yanıt Vermedi", err_msg, req_payload={"tcNo": username}, resp_payload=res_login.text[:500], seviye="ERROR", bayi_kodu=b_kodu or 'bayi_1')
            return
        is_login_valid, login_err_msg, _login_data = validate_bkst_login_response(res_login.text, res_login.status_code)
        if not is_login_valid:
            err_msg = f"❌ HATA: {login_err_msg}"
            _set_bkst_state("error", err_msg, False, 0, username=username)
            log_debug("BAKANLIK_API", "Bakanlık Giriş Başarısız (Hatalı Şifre/TC)", err_msg, req_payload={"tcNo": username}, resp_payload=res_login.text[:500], seviye="ERROR", bayi_kodu=b_kodu or 'bayi_1')
            return

        # 3) Stok sayfası + GLN
        r_stock_page = session.get("https://bkst.tarbil.gov.tr/Main/StockList", verify=SSL_VERIFY, timeout=(8, 20))
        token2_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_stock_page.text)
        token2 = token2_match.group(1) if token2_match else token1

        gln_guid = address_id
        if not gln_guid or len(gln_guid) < 32:
            for f_type in ["0", "1", "2"]:
                try:
                    r_gln = session.post("https://bkst.tarbil.gov.tr/Partial/GetGLN",
                                         data={"FirmType": f_type, "__RequestVerificationToken": token2},
                                         verify=SSL_VERIFY, timeout=(5, 10))
                    if r_gln.status_code == 200:
                        gln_data = r_gln.json()
                        if isinstance(gln_data, list) and len(gln_data) > 0:
                            val = str(gln_data[0].get("Value") or "").strip()
                            if val and len(val) >= 32:
                                gln_guid = val
                                break
                except Exception as _ignored_err:
                    logger.debug(f"Suppressed notice: {_ignored_err}")
                if gln_guid and len(gln_guid) >= 32:
                    break
        if not gln_guid or len(gln_guid) < 32:
            gln_guid = address_id or ""
            if not gln_guid or len(gln_guid) < 32:
                err_msg = "Bakanlık şirket adres (GLN) bilgisi bulunamadı. Lütfen tekrar giriş yapınız."
                _mark_offline(err_msg, username=username)
                log_debug("BAKANLIK_API", "Bakanlık GLN Bilgisi Alınamadı", err_msg, seviye="ERROR", bayi_kodu=b_kodu or 'bayi_1')
                return

        # 4) Stok listesi
        r_grid = session.post("https://bkst.tarbil.gov.tr/Main/GetStockList",
                              data={"CompanyAddressId": gln_guid, "Gtin": "", "__RequestVerificationToken": token2},
                              verify=SSL_VERIFY, timeout=(5, 15))
        if r_grid.status_code != 200:
            err_msg = f"Bakanlık stok listesi servisi yanıt vermiyor (HTTP {r_grid.status_code})."
            _mark_offline(err_msg, username=username)
            log_debug("BAKANLIK_API", "Bakanlık Stok Listesi Servisi Hatası", err_msg, req_payload={"CompanyAddressId": gln_guid}, resp_payload=r_grid.text[:500], seviye="ERROR", bayi_kodu=b_kodu or 'bayi_1')
            return
        try:
            grid_json = r_grid.json()
        except Exception:
            err_msg = "Bakanlık stok listesi geçersiz yanıt döndürdü (oturum düşmüş olabilir)."
            _mark_offline(err_msg, username=username)
            log_debug("BAKANLIK_API", "Bakanlık Stok Listesi JSON Hatası", err_msg, resp_payload=r_grid.text[:500], seviye="ERROR", bayi_kodu=b_kodu or 'bayi_1')
            return
        gtin_list = grid_json.get("Data", []) if isinstance(grid_json, dict) else []

        # 5) Detaylar (18-19 veya 50-60+ kalem ilaç için 12 iş parçacıklı paralel ultra-hızlı çekim)
        all_rows = []
        detail_errors = 0
        valid_gtin_items = [g for g in gtin_list if isinstance(g, dict) and g.get("BARKOD")]
        total_gtins = len(valid_gtin_items)

        if total_gtins > 0:
            def _durum_yaz(biten, hedef):
                _set_bkst_state(
                    "fetching",
                    f"⚡ Bakanlık stok detayları çekiliyor ({biten}/{hedef} kalem ilaç)...",
                    False, 0, username=username
                )
            ordered_results, detail_errors = _detaylari_cek(session, gln_guid, token2, valid_gtin_items, durum_cb=_durum_yaz)
            for g_rows in ordered_results:
                if g_rows:
                    all_rows.extend(g_rows)

        # NEDEN: detail_errors > 0 oldugunda kismi listeyi kaydetme (Madde 16). Mevcut stok butunlugu korunur.
        if detail_errors > 0:
            err_msg = f"Bakanlık stok çekiminde {detail_errors} adet ürün detayı alınamadı. Mevcut stok bütünlüğünü korumak için güncelleme yapılmadı."
            _mark_offline(err_msg, username=username)
            log_debug("BAKANLIK_API", "Kısmi Stok Detay Hatası", err_msg, seviye="UYARI", bayi_kodu=b_kodu or 'bayi_1')
            return

        fetched = len(all_rows)
        if fetched == 0:
            # 0 adet veri = Bakanlık tarafında stok yok veya sorun. Yerel veriyi SİLMEYİZ.
            if not gtin_list:
                err_msg = "Bakanlık'tan 0 adet stok verisi geldi (stok listesi boş döndü)."
                _mark_offline(err_msg, username=username)
                log_debug("BAKANLIK_API", "Bakanlık Stok Listesi Boş", err_msg, seviye="UYARI", bayi_kodu=b_kodu or 'bayi_1')
            else:
                err_msg = f"Bakanlık'tan 0 adet karekod detayı alınabildi ({detail_errors} istek başarısız)."
                _mark_offline(err_msg, username=username)
                log_debug("BAKANLIK_API", "Bakanlık Detay Alınamadı", err_msg, seviye="ERROR", bayi_kodu=b_kodu or 'bayi_1')
            return

        try:
            save_bkst_data_to_db(pd.DataFrame(all_rows), storage_username)
        except Exception as db_err:
            logger.error(f"Error saving to db, attempting auto-repair: {db_err}", exc_info=True)
            try:
                ensure_db_schema()
                save_bkst_data_to_db(pd.DataFrame(all_rows), storage_username)
            except Exception as retry_err:
                logger.error(f"Failed to save to db after repair: {retry_err}", exc_info=True)
                err_msg = f"Bakanlık verileri çekildi ancak veritabanı kayıt hatası oluştu ({type(retry_err).__name__})."
                _mark_offline(err_msg, username=username)
                log_debug("BAKANLIK_API", "Veritabanı Kayıt Hatası", f"{err_msg} - {retry_err}", seviye="ERROR", bayi_kodu=b_kodu or 'bayi_1')
                return

        with _state_lock:
            _app_bkst_synced = True
        msg = f"🟢 SİSTEM AKTİF: Bakanlık'tan {fetched} adet stok verisi başarıyla çekildi."
        if detail_errors:
            msg += f" ({detail_errors} ürün detayı alınamadı.)"
        _set_bkst_state("done", msg, True, fetched, username=storage_username)
        logger.info(f"BKST fetch_api worker finished: fetched={fetched}, detail_errors={detail_errors}")
        log_debug("BAKANLIK_API", f"✅ Bakanlık Stok Verileri Çekildi: {fetched} Ürün", f"GLN: {gln_guid}, Farklı barkod çeşidi: {len(gtin_list)}, Hatalı detay: {detail_errors}", seviye="INFO", bayi_kodu=b_kodu or 'bayi_1')

        # ⚡ BAKANLIK VERİSİ ÇEKİLDİKTEN HEMEN SONRA: Bayinin deposundaki ürünlere özel akıllı yol haritasını anında senkronize et
        def _post_fetch_bku_worker():
            try:
                sync_dealer_inventory_bku_roadmap(username=username)
            except Exception as _e_p:
                logger.debug(f"Post-fetch inventory BKU worker notice: {_e_p}")

        threading.Thread(target=_post_fetch_bku_worker, name="PostFetchInventoryBkuWorker", daemon=True).start()

        try:
            threading.Thread(target=sync_pending_records_to_server, daemon=True).start()
        except Exception as _sync_err:
            logger.debug(f"Post-fetch sync notice: {_sync_err}")

    except Exception as e:
        logger.error(f"BKST fetch_api worker error: {e}", exc_info=True)
        err_msg = f"Bakanlık bağlantı hatası ({type(e).__name__})."
        _mark_offline(err_msg, username=username)
        log_debug("BAKANLIK_API", "Bakanlık Bağlantı İstisnası", f"{err_msg} - {e}", seviye="ERROR", bayi_kodu=b_kodu or 'bayi_1')
