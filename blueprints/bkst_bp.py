def is_bku_scan_running() -> bool:
    try:
        import workers.bku_crawler_worker as bcw
        if getattr(bcw, '_bku_universal_scan_running', False):
            return True
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    try:
        import threading
        for t in threading.enumerate():
            if t.name in ("ManualUniversalBKUCrawler", "ActiveUniversalCrawler") and t.is_alive():
                return True
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    return False

# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - BAKANLIK STOK BILDIRIM VE REHBER BLUEPRINT (BKST BP)
Bakanlik recetesiz satis, dozaj, universel katalog ve canli rehber sorgulari.
GEMINI.md Anayasasi Kural 3.1 ve Kural 9.2 ile tam uyumlu.
"""
import os
import re
import io
import sys
import json
import sqlite3
import logging
import threading
import time
import urllib.parse
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional, Tuple
import requests
import pandas as pd
from flask import Blueprint, request, jsonify, send_file, current_app, session as flask_session

from core.constants import DB_PATH
from core.crypto import decrypt_credential
from services.auth_service import is_admin_authenticated
from services.gs1_parser import normalize_qr, parse_gs1_qr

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
_local_count_lock = _LockProxy('_local_count_lock')
_local_count_cache_by_user = _DictProxy('_local_count_cache_by_user')
_bku_scan_live_status = _DictProxy('_bku_scan_live_status')
_bkst_state_by_user = _DictProxy('_bkst_state_by_user')
_fetch_executor = lambda: _get_app_symbol('_fetch_executor')
_bku_universal_scan_running = lambda: _get_app_symbol('_bku_universal_scan_running', False)
_local_item_count_cached = lambda *a, **kw: _get_app_symbol('_local_item_count_cached')(*a, **kw)
_get_bku_roadmap_stats = lambda *a, **kw: _get_app_symbol('_get_bku_roadmap_stats')(*a, **kw)
resolve_product_from_cache = lambda *a, **kw: _get_app_symbol('resolve_product_from_cache')(*a, **kw)
get_dealer_bkst_context = lambda *a, **kw: _get_app_symbol('get_dealer_bkst_context')(*a, **kw)
get_known_pests_from_db = lambda *a, **kw: _get_app_symbol('get_known_pests_from_db')(*a, **kw)
run_server_universal_ministry_catalog_scan = lambda *a, **kw: _get_app_symbol('run_server_universal_ministry_catalog_scan')(*a, **kw)
from data.crop_plants import PREDEFINED_CROP_SUB_PLANTS
from data.bku_seed import INITIAL_BKU_SEED_DATA
from data.pesticide_kb import PESTICIDE_KNOWLEDGE_BASE

logger = logging.getLogger("qr_compare.bkst_bp")
bkst_bp = Blueprint('bkst_bp', __name__)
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



_db_write_lock = _LockProxy('_db_write_lock')
_bku_db_lock = _LockProxy('_bku_db_lock')
_sync_lock = _LockProxy('_sync_lock')

get_dealer_write_lock = lambda *a, **kw: _get_app_symbol('get_dealer_write_lock', lambda b=None: _db_write_lock)(*a, **kw)
log_debug = lambda *a, **kw: _get_app_symbol('log_debug', lambda *args, **kwargs: None)(*a, **kw)
get_current_active_bayi = lambda *a, **kw: _get_app_symbol('get_current_active_bayi', lambda: ('bayi_1', 'admin'))(*a, **kw)
get_bayi_by_code = lambda *a, **kw: _get_app_symbol('get_bayi_by_code', lambda *args: None)(*a, **kw)
read_bkst_credentials = lambda *a, **kw: _get_app_symbol('read_bkst_credentials', lambda: ('', '', '', ''))(*a, **kw)
get_bkst_authenticated_session = lambda *a, **kw: _get_app_symbol('get_bkst_authenticated_session', lambda: (None, None, None, 'Bakanlık oturumu bulunamadı'))(*a, **kw)
get_merkez_sunucu_url = lambda *a, **kw: _get_app_symbol('get_merkez_sunucu_url', lambda *args, **kwargs: '')(*a, **kw)
_is_server_host = lambda *a, **kw: _get_app_symbol('_is_server_host', lambda: False)(*a, **kw)
_sync_http_post = lambda *a, **kw: _get_app_symbol('_sync_http_post', lambda *args, **kwargs: None)(*a, **kw)
get_system_setting = lambda *a, **kw: _get_app_symbol('get_system_setting', lambda *args, **kwargs: '')(*a, **kw)
set_system_setting = lambda *a, **kw: _get_app_symbol('set_system_setting', lambda *args, **kwargs: None)(*a, **kw)
ensure_db_schema = lambda *a, **kw: _get_app_symbol('ensure_db_schema', lambda: None)(*a, **kw)
is_internet_available = lambda *a, **kw: _get_app_symbol('is_internet_available', lambda: True)(*a, **kw)

# BKU Engine methods
_tr_norm = lambda *a, **kw: _get_app_symbol('_tr_norm')(*a, **kw)
detect_pesticide_intent = lambda *a, **kw: _get_app_symbol('detect_pesticide_intent')(*a, **kw)
fetch_real_pests_for_plant = lambda *a, **kw: _get_app_symbol('fetch_real_pests_for_plant')(*a, **kw)
get_sub_plants_for_crop = lambda *a, **kw: _get_app_symbol('get_sub_plants_for_crop')(*a, **kw)
resolve_dynamic_bku_and_pest = lambda *a, **kw: _get_app_symbol('resolve_dynamic_bku_and_pest')(*a, **kw)
resolve_dynamic_bku_for_crop = lambda *a, **kw: _get_app_symbol('resolve_dynamic_bku_for_crop')(*a, **kw)
try:
    from services.bku_engine import is_product_registered_for_crops
except Exception:
    is_product_registered_for_crops = lambda *a, **kw: (True, "Ruhsatlı")
save_bku_route_to_db = lambda *a, **kw: _get_app_symbol('save_bku_route_to_db')(*a, **kw)
probe_and_verify_bku_registration = lambda *a, **kw: _get_app_symbol('probe_and_verify_bku_registration')(*a, **kw)
_infer_crop_group_from_plant_name = lambda *a, **kw: _get_app_symbol('_infer_crop_group_from_plant_name')(*a, **kw)
_get_bku_rehber_rows = lambda *a, **kw: _get_app_symbol('_get_bku_rehber_rows')(*a, **kw)
_merge_bku_rehber_rows = lambda *a, **kw: _get_app_symbol('_merge_bku_rehber_rows')(*a, **kw)
_push_bku_route_to_central_pool_async = lambda *a, **kw: _get_app_symbol('_push_bku_route_to_central_pool_async')(*a, **kw)
_pull_bku_pool_from_server_or_cloud = lambda *a, **kw: _get_app_symbol('_pull_bku_pool_from_server_or_cloud')(*a, **kw)
sync_dealer_inventory_bku_roadmap = lambda *a, **kw: _get_app_symbol('sync_dealer_inventory_bku_roadmap')(*a, **kw)
get_local_inventory_drugs = lambda *a, **kw: _get_app_symbol('get_local_inventory_drugs')(*a, **kw)
get_local_inventory_brands = lambda *a, **kw: _get_app_symbol('get_local_inventory_brands')(*a, **kw)
start_bku_ministry_crawler_worker = lambda *a, **kw: _get_app_symbol('start_bku_ministry_crawler_worker')(*a, **kw)
start_bku_preseed_worker = lambda *a, **kw: _get_app_symbol('start_bku_preseed_worker')(*a, **kw)
get_bkst_cache = lambda *a, **kw: _get_app_symbol('get_bkst_cache')(*a, **kw)

@bkst_bp.route('/api/bkst/urun_gercek_zararlilar', methods=['POST'])
def bkst_urun_gercek_zararlilar():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401
    """
    Seçilen bitki + ilaç için Bakanlıkta (BKST) GERÇEKTEN ruhsatlı olan zararlıları
    ve her biri için tavsiye dozu çeker.
    1. Önce bkst_ilac_rehberi yerel tablosundan 0 milisaniyede döner.
    2. Eğer veritabanında yoksa, akıllı kategori analizi ile doğrudan ilgili bitkide arar.
    3. Bulduğu tüm zararlı ve dozajları yerel veritabanına kaydeder; bir sonraki istekte 0 ms'de gelir.
    """
    data = request.json or {}
    bitki_no = str(data.get('bitki_no', '')).strip()
    bitki_adi = str(data.get('bitki_adi', '') or data.get('cks_urun_adi', '')).strip()
    urun_adi = str(data.get('urun_adi', '')).strip()
    if not urun_adi:
        return jsonify({'success': False, 'error': 'urun_adi gerekli.'})

    brand = _tr_norm(re.split(r'[\s]+', urun_adi)[0])
    words = [w for w in re.split(r'[\s\(\)\[\]\/\-\_]+', _tr_norm(urun_adi)) if len(w) >= 2 and not w.endswith('LT') and not w.endswith('KG') and not w.endswith('GR') and not w.endswith('ML')]

    # ── 1. ADIM: 0 ms Veritabanı Sorgusu (Bayii Satış Anında Asla Beklemez) ─
    db_pests, db_bno, db_bname = get_known_pests_from_db(brand, bitki_adi or 'FINDIK')
    if db_pests:
        return jsonify({
            'success': True,
            'zararlilar': db_pests,
            'cached': True,
            'bitki_no': db_bno or bitki_no or '71',
            'bitki_adi': db_bname or bitki_adi or 'FINDIK'
        })

    session, _, _, err = get_bkst_authenticated_session()
    if err or not session:
        return jsonify({'success': False, 'error': err or 'BKST oturumu açılamadı.'})

    try:
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

        if not bitki_no or bitki_no == '0':
            plant_search = bitki_adi or 'FINDIK'
            sub_p = get_sub_plants_for_crop(session, plant_search)
            if sub_p:
                bitki_no = str(sub_p[0].get('id', '71'))

        if not bitki_no or bitki_no == '0':
            bitki_no = '71'

        intent = detect_pesticide_intent(urun_adi)

        # Salyangoz / Pelet / Kültür zararlısı ise doğrudan Kültür Bitkileri (272)'yi öncelikli dene (ışık hızında)
        if intent in ('MOLLUSCICIDE', 'RODENTICIDE') and bitki_no != '272':
            sub_res = fetch_real_pests_for_plant(session, '272', brand, words)
            if sub_res:
                for sr in sub_res:
                    save_bku_route_to_db(brand, urun_adi, bitki_adi or '*', {
                        'bitkiNo': '272', 'bitkiName': 'KÜLTÜR BİTKİLERİ',
                        'zararliNo': sr['zararli_no'], 'zararliName': sr['zararli'],
                        'doz_miktar': sr['doz_miktar'], 'birim': sr['birim'], 'olcu': sr['olcu'],
                        'activeNo': sr['active_no'], 'activeName': sr['active_name'],
                        'formNo': sr['form_no'], 'formName': sr['form_name'],
                        'bkuNo': sr['ruhsat_no'], 'bkuName': sr['bku_adi']
                    })
                return jsonify({
                    'success': True,
                    'zararlilar': sub_res,
                    'cached': False,
                    'bitki_no': '272',
                    'bitki_adi': 'KÜLTÜR BİTKİLERİ'
                })

        results = fetch_real_pests_for_plant(session, bitki_no, brand, words)
        chosen_bitki_no = bitki_no
        chosen_bitki_adi = bitki_adi

        # Eğer ilk denenen bitkide zararlı bulunamadıysa alt bitkileri (Kültür Bitkileri vb.) kontrol et
        if not results:
            sub_plants = get_sub_plants_for_crop(session, bitki_adi or 'FINDIK')
            if intent == 'TOTAL_HERBICIDE':
                sub_plants = sorted(sub_plants, key=lambda x: 0 if str(x.get('id')) in ('473', '288') else 1)
            elif intent in ('MOLLUSCICIDE', 'RODENTICIDE'):
                sub_plants = sorted(sub_plants, key=lambda x: 0 if str(x.get('id')) == '272' else 1)

            for sp in sub_plants:
                sp_id = str(sp['id'])
                if sp_id == str(bitki_no):
                    continue
                sub_res = fetch_real_pests_for_plant(session, sp_id, brand, words)
                if sub_res:
                    results = sub_res
                    chosen_bitki_no = sp_id
                    chosen_bitki_adi = sp.get('name', 'KÜLTÜR BİTKİLERİ')
                    break

        if results:
            for sr in results:
                save_bku_route_to_db(brand, urun_adi, bitki_adi or '*', {
                    'bitkiNo': chosen_bitki_no, 'bitkiName': chosen_bitki_adi,
                    'zararliNo': sr['zararli_no'], 'zararliName': sr['zararli'],
                    'doz_miktar': sr['doz_miktar'], 'birim': sr['birim'], 'olcu': sr['olcu'],
                    'activeNo': sr['active_no'], 'activeName': sr['active_name'],
                    'formNo': sr['form_no'], 'formName': sr['form_name'],
                    'bkuNo': sr['ruhsat_no'], 'bkuName': sr['bku_adi']
                })

        return jsonify({
            'success': True,
            'zararlilar': results,
            'cached': False,
            'bitki_no': chosen_bitki_no,
            'bitki_adi': chosen_bitki_adi
        })
    except requests.exceptions.RequestException as e:
        logger.warning(f"urun_gercek_zararlilar connection error: {e}")
        return jsonify({'success': False, 'error': "Bakanlık sistemine bağlanılamadı. İnternet bağlantınızı kontrol edin."})
    except Exception as e:
        logger.error(f"urun_gercek_zararlilar error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

def _bku_pool_push_authorized(data: Dict[str, Any]) -> bool:
    """Havuza yazma yetkisi: açık oturum (bayi/yönetici) veya gövdedeki bayi kimlik bilgilerinin
    bayiler tablosunda AKTIF bir bayiyle birebir eşleşmesi. Aksi halde anonim havuz zehirlemesi mümkün olur."""
    if flask_session.get('dealer_logged_in') or flask_session.get('is_admin') or is_admin_authenticated():
        return True
    import hmac
    cred_u = str(data.get('bkst_kullanici') or '').strip()
    cred_p = str(data.get('bkst_sifre') or '').strip()
    if not cred_u or not cred_p:
        return False
    try:
        from services.dealer_service import find_dealer_by_credential
        row = find_dealer_by_credential(cred_u)
        if not row or str(row[2] or '').upper().strip() != 'AKTIF':
            return False
        stored_p = decrypt_credential(row[4]) or row[4] or ''
        return bool(stored_p) and hmac.compare_digest(str(stored_p).strip(), cred_p)
    except Exception as e_auth:
        logger.warning(f"bku_pool push auth notice: {e_auth}")
        return False


@bkst_bp.route('/api/sync/bku_pool/push', methods=['POST'])
def sync_bku_pool_push():
    """
    Bayilerden gelen doğrulanmış Bakanlık ilaç/ruhsat rotalarını Merkezi Sunucu havuzuna kaydeder
    ve Firebase Bulut Havuzuna yedekler.
    """
    try:
        data = request.get_json(silent=True) or {}
        if not _bku_pool_push_authorized(data):
            return jsonify({'success': False, 'error': 'Yetkisiz erişim.'}), 401
        items = data.get('items', [])
        if not items or not isinstance(items, list):
            return jsonify({'success': True, 'merged': 0})
        merged = _merge_bku_rehber_rows(items, default_source='BAYI_KESIF')
        set_system_setting('bku_pool_rev', datetime.now().strftime('%Y%m%d%H%M%S'))
        return jsonify({
            'success': True,
            'merged': merged,
            'bku_pool_rev': get_system_setting('bku_pool_rev', '')
        })
    except Exception as e:
        logger.warning(f"sync_bku_pool_push error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@bkst_bp.route('/api/sync/bku_pool/pull', methods=['GET', 'POST'])
def sync_bku_pool_pull():
    """
    Bayilerin Merkezi Sunucu ilaç/ruhsat bilgi havuzundan güncel kayıtları çekmesini sağlar.
    Bayi kendi depo stoklarındaki ürün markalarını (brands) gönderirse, sunucu sadece o
    ilaçlara ait ruhsat kombinasyonlarını döner (RAM, CPU ve ağ yükünü minimuma indirir).
    """
    try:
        data = request.get_json(silent=True) or {}
        since_ts = request.args.get('since_ts', '') or data.get('since_ts', '')
        brands = data.get('brands') or []
        drugs = data.get('drugs') or []
        bayi_kodu = str(data.get('bayi_kodu') or request.args.get('bayi_kodu', '')).strip()
        # Tenant izolasyonu: bayi kodu istemciden değil oturumdan alınır; oturumsuz istek başka bayinin stok imzasını çıkaramaz
        if not (flask_session.get('is_admin') or is_admin_authenticated()):
            bayi_kodu = str(flask_session.get('active_bayi_kodu') or '').strip() if flask_session.get('dealer_logged_in') else ''
        req_limit = min(int(data.get('limit') or request.args.get('limit') or 50000), 100000)
        rows = _get_bku_rehber_rows(since_ts=since_ts, limit=req_limit, brands=brands, drugs=drugs, bayi_kodu=bayi_kodu)
        return jsonify({
            'success': True,
            'items': rows,
            'count': len(rows),
            'bku_pool_rev': get_system_setting('bku_pool_rev', '')
        })
    except Exception as e:
        logger.warning(f"sync_bku_pool_pull error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@bkst_bp.route('/api/bkst/rehber/istatistik', methods=['GET'])
@bkst_bp.route('/api/admin/rehber/istatistik', methods=['GET'])
def bkst_rehber_istatistik():
    """
    Merkezi Bulut Bilgi Havuzu (Akıllı İlaç & Ruhsat Senkronizasyonu) durum ve istatistiklerini döner.
    """
    try:
        conn = sqlite3.connect(DB_PATH, timeout=5.0)
        c = conn.cursor()
        c.execute("SELECT COUNT(*), COUNT(DISTINCT clean_brand), COUNT(DISTINCT mahsul_grubu), MAX(guncelleme_tarihi) FROM bkst_ilac_rehberi WHERE COALESCE(durum, 'AKTIF') != 'PASIF'")
        row = c.fetchone()
        conn.close()
        running = is_bku_scan_running()
        live_status = {}
        try:
            from workers.bku_crawler_worker import _bku_scan_live_status
            live_status = dict(_bku_scan_live_status)
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
        if not live_status:
            try:
                import json
                raw_ls = get_system_setting('bku_scan_live_status', '')
                if raw_ls:
                    live_status = json.loads(raw_ls)
            except Exception as _e_ign:
                logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

        last_scan_dt = get_system_setting('last_nightly_bku_scan_ts', '')
        if not last_scan_dt or 'Merkez Sunucu' in last_scan_dt:
            last_scan_dt = row[3] if row and row[3] else 'Henüz Yapılmadı'

        # Canlı durum: Tarama bitse bile son durumu / hatayı koru
        if not running and not live_status:
            live_status = {'running': False, 'status_text': 'Hazır'}

        return jsonify({
            'success': True,
            'toplam_rota': row[0] if row else 0,
            'benzersiz_ilac_markasi': row[1] if row else 0,
            'mahsul_grubu_sayisi': row[2] if row else 0,
            'son_guncelleme': row[3] if row else '',
            'son_tarama_tarihi': last_scan_dt,
            'taraniyor': running,
            'canli_durum': live_status,
            'bku_pool_rev': get_system_setting('bku_pool_rev', ''),
            'bku_universal_scan_cursor': get_system_setting('bku_universal_scan_cursor', '0'),
            'son_gece_taramasi': last_scan_dt,
            'son_bulut_senkron': get_system_setting('bku_pool_last_sync_ts', ''),
            'planlanan_tarama_periyodu': 'Ayda Bir (30 Günde Bir Gece 03:00) veya Yönetici Butonuyla'
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@bkst_bp.route('/api/admin/bku/katalog', methods=['GET'])
def api_admin_bku_katalog():
    """
    Süper Admin için Bakanlık Yol Haritası ve Reçete Kataloğunu
    İlaç -> Mahsul -> Zararlı -> Dozaj/Uygulama hiyerarşik ağacı olarak döner.
    """
    from services.auth_service import is_admin_authenticated
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Erişim Engellendi: Bakanlık ilaç yol haritası yalnızca yetkili Süper Yönetici tarafından görüntülenebilir.'}), 401

    q = str(request.args.get('q') or '').strip().upper()
    crop_filter = str(request.args.get('crop') or '').strip().upper()

    try:
        conn = sqlite3.connect(DB_PATH, timeout=10.0)
        c = conn.cursor()
        
        sql = """
            SELECT clean_brand, sample_urun, mahsul_grubu, bitki_adi, 
                   zararli_adi, doz_miktar, birim, olcu, active_name, form_name, ruhsat_no
            FROM bkst_ilac_rehberi 
            WHERE COALESCE(durum, 'AKTIF') != 'PASIF'
        """
        params = []
        if q:
            sql += " AND (clean_brand LIKE ? OR sample_urun LIKE ? OR active_name LIKE ? OR zararli_adi LIKE ? OR bitki_adi LIKE ?)"
            params.extend([f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%"])
        if crop_filter and crop_filter != 'ALL':
            sql += " AND mahsul_grubu = ?"
            params.append(crop_filter)

        sql += " ORDER BY clean_brand ASC, mahsul_grubu ASC, bitki_adi ASC"
        c.execute(sql, tuple(params))
        rows = c.fetchall()
        conn.close()

        # Hiyerarşik Ağaç Yapısı Oluştur: İlaç Markası -> Mahsul -> Zararlı/Dozajlar
        catalog = {}
        for r in rows:
            brand = r[0] or 'BİLİNMEYEN İLAÇ'
            sample_u = r[1] or brand
            crop = r[2] or '*'
            plant = r[3] or crop
            pest = r[4] or 'Genel Zararlı'
            dose = r[5]
            unit = r[6] or ''
            measure = r[7] or ''
            active = r[8] or ''
            form = r[9] or ''
            reg_no = r[10] or ''

            dose_str = f"{dose} {unit}" if dose is not None else ""
            if measure:
                dose_str += f" / {measure}"

            if brand not in catalog:
                catalog[brand] = {
                    'brand': brand,
                    'sample_product': sample_u,
                    'active_substance': active,
                    'formulation': form,
                    'registration_no': reg_no,
                    'crops': {},
                    'total_routes': 0
                }

            brand_node = catalog[brand]
            brand_node['total_routes'] += 1

            if crop not in brand_node['crops']:
                brand_node['crops'][crop] = {
                    'crop_group': crop,
                    'plants': {}
                }

            crop_node = brand_node['crops'][crop]
            if plant not in crop_node['plants']:
                crop_node['plants'][plant] = []

            crop_node['plants'][plant].append({
                'pest': pest,
                'dosage': dose_str.strip(),
                'active': active,
                'form': form,
                'registration_no': reg_no
            })

        # Listeye dönüştür
        result_list = []
        for b_name, b_data in catalog.items():
            crops_list = []
            for c_name, c_data in b_data['crops'].items():
                plants_list = []
                for p_name, p_pests in c_data['plants'].items():
                    plants_list.append({
                        'plant_name': p_name,
                        'pests': p_pests
                    })
                crops_list.append({
                    'crop_group': c_name,
                    'plants': plants_list
                })
            result_list.append({
                'brand': b_data['brand'],
                'sample_product': b_data['sample_product'],
                'active_substance': b_data['active_substance'],
                'formulation': b_data['formulation'],
                'registration_no': b_data['registration_no'],
                'total_routes': b_data['total_routes'],
                'crops': crops_list
            })

        res_data = {
            'success': True,
            'total_brands': len(result_list),
            'total_routes': len(rows),
            'catalog': result_list
        }
        if request.headers.get('X-Admin-E2EE') == '1':
            from core.crypto import encrypt_admin_payload
            return jsonify(encrypt_admin_payload(res_data))
        return jsonify(res_data)
    except Exception as e:
        logger.error(f"api_admin_bku_katalog error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500

@bkst_bp.route('/api/admin/bku/download_excel', methods=['GET'])
@bkst_bp.route('/api/admin/rehber/download_excel', methods=['GET'])
def api_admin_bku_download_excel():
    """
    Tüm yol haritasını anlaşılır Excel (XLSX/CSV) formatında indirir.
    """
    from services.auth_service import is_admin_authenticated
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Erişim Engellendi: İlaç yol haritası indirmek için Yönetici yetkisi gereklidir.'}), 401

    try:
        import io, csv
        conn = sqlite3.connect(DB_PATH, timeout=10.0)
        c = conn.cursor()
        c.execute("""
            SELECT clean_brand AS 'İlaç Markası', 
                   sample_urun AS 'Örnek Ürün Adı', 
                   mahsul_grubu AS 'Mahsul Grubu', 
                   bitki_adi AS 'Kullanılacak Bitki / Mahsul Çeşidi', 
                   zararli_adi AS 'Ruhsatlı Zararlı / Yabancı Ot', 
                   doz_miktar AS 'Doz Miktarı', 
                   birim AS 'Doz Birimi', 
                   olcu AS 'Uygulama Alanı / Hacmi', 
                   active_name AS 'Etken Madde', 
                   form_name AS 'Formülasyon', 
                   ruhsat_no AS 'Bakanlık Ruhsat No',
                   guncelleme_tarihi AS 'Kayıt Tarihi'
            FROM bkst_ilac_rehberi 
            WHERE COALESCE(durum, 'AKTIF') != 'PASIF'
            ORDER BY clean_brand ASC, mahsul_grubu ASC, bitki_adi ASC
        """)
        rows = c.fetchall()
        headers = [d[0] for d in c.description]
        conn.close()

        output = io.StringIO()
        output.write('\ufeff') # UTF-8 BOM for Excel
        writer = csv.writer(output, delimiter=';')
        writer.writerow(headers)
        writer.writerows(rows)

        mem = io.BytesIO()
        mem.write(output.getvalue().encode('utf-8'))
        mem.seek(0)

        filename = f"Bakanlik_Yol_Haritasi_Katalogu_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
        return send_file(
            mem,
            mimetype='text/csv; charset=utf-8',
            as_attachment=True,
            download_name=filename
        )
    except Exception as e:
        logger.error(f"api_admin_bku_download_excel error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500

@bkst_bp.route('/api/bkst/rehber/durdur', methods=['POST'])
@bkst_bp.route('/api/admin/rehber/durdur', methods=['POST'])
def bkst_rehber_durdur():
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Bu işlem yalnızca Yönetici (Admin) yetkisi gerektirir.', 'code': 403}), 403
    try:
        import workers.bku_crawler_worker as bcw
        bcw._bku_scan_stop_requested = True
        bcw._bku_universal_scan_running = False
        if hasattr(bcw, '_bku_scan_live_status'):
            bcw._bku_scan_live_status['running'] = False
            bcw._bku_scan_live_status['status_text'] = 'Yönetici tarafından durduruldu.'
    except Exception as e:
        logger.debug(f"Stop crawler worker notice: {e}")
    try:
        set_system_setting('bku_scan_live_status', json.dumps({'running': False, 'status_text': 'Durduruldu'}, ensure_ascii=False))
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    return jsonify({
        'success': True,
        'message': 'Bakanlık taraması durduruldu.'
    })

@bkst_bp.route('/api/bkst/rehber/tara', methods=['POST'])
@bkst_bp.route('/api/admin/rehber/tara', methods=['POST'])
def bkst_rehber_tara():
    if not is_admin_authenticated():
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Bu işlem yalnızca Yönetici (Admin) yetkisi gerektirir.', 'code': 403}), 403
    if is_bku_scan_running():
        return jsonify({'success': False, 'error': 'Bakanlık taraması zaten arka planda çalışmaktadır.'}), 429
    """
    Yönetici tarafından istendiğinde Merkez Sunucuda tüm ilaç, zararlı ve mahsullerin
    yol haritası taramasını veya tek bir ürün keşfini başlatır.
    """
    data = request.json or {}
    if data.get('only_cloud_pull') or not _is_server_host():
        pulled = _pull_bku_pool_from_server_or_cloud() or 0
        return jsonify({
            'success': True,
            'message': f'Merkez Sunucu Bilgi Havuzundan {pulled} güncel ilaç/ruhsat rotası senkronize edildi.',
            'kayit_sayisi': pulled
        })

    session, _, _, err = get_bkst_authenticated_session()
    if err or not session:
        logger.warning(f"Yol haritasi taramasi: Bakanlik (BKST) oturumu acilamadi: {err}")
        pulled = _pull_bku_pool_from_server_or_cloud() or 0
        return jsonify({
            'success': False,
            'error': f'Bakanlık (BKST) oturumu açılamadı: {err or "bilinmeyen neden"}. '
                     'Yol haritası taraması için Bakanlık kullanıcı adı/şifresi doğru olmalıdır.',
            'message': f'Bakanlık oturumu açılamadığı için tarama başlatılmadı. Havuzdan {pulled} kayıt eşitlendi.',
            'kayit_sayisi': pulled
        }), 200

    tek_urun = data.get('urun_adi', '').strip()
    if tek_urun:
        findings = probe_and_verify_bku_registration(session, tek_urun, push_to_cloud=True)
        return jsonify({
            'success': True,
            'message': f"'{tek_urun}' için Bakanlıktan {len(findings)} resmi ruhsat eşleşmesi tespit edilip Merkezi Bulut Havuzuna işlendi.",
            'kayit_sayisi': len(findings),
            'bulunanlar': findings
        })

    # Merkez Sunucuda tüm mahsul, zararlı ve ilaçlar için evrensel yol haritası taramasını arka planda başlat
    def _bg_universal_scan():
        try:
            import workers.bku_crawler_worker as bcw
            fn = getattr(bcw, 'run_server_universal_ministry_catalog_scan', None) or run_server_universal_ministry_catalog_scan
            fn(max_plants_per_session=100, force_full=True)
        except Exception as e_s:
            logger.error(f"manual universal scan error: {e_s}")

    threading.Thread(target=_bg_universal_scan, name="ManualUniversalBKUCrawler", daemon=True).start()
    return jsonify({
        'success': True,
        'message': 'Merkez Sunucu üzerinde TÜM mahsul, zararlı ve ilaçlar için Bakanlık yol haritası taraması baştan sona başlatıldı.'
    })

@bkst_bp.route('/api/bkst/server_filtering/doz_ve_formulasyon', methods=['POST'])
def bkst_filter_doz_ve_formulasyon():
    """
    Bakanlıktan ruhsatNo, zararliNo, bitkiNo için tavsiye doz ve aktif madde / formülasyonu çeker.
    """
    data = request.json or {}
    bitki_no = str(data.get('bitki_no', '')).strip()
    zararli_no = str(data.get('zararli_no', '')).strip()
    ruhsat_no = str(data.get('ruhsat_no', '')).strip()

    session, _, _, err = get_bkst_authenticated_session()
    if err or not session:
        return jsonify({'success': False, 'error': err or 'BKST oturumu açılamadı.'})

    try:
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

        # Doz
        r_doz = session.post('https://bkst.tarbil.gov.tr/Main/GetTavsiyeDozBilgisi', data={'zararliNo': zararli_no, 'ruhsatNo': ruhsat_no, 'bitkiNo': bitki_no}, verify=SSL_VERIFY, timeout=(5, 12))
        doz_data = r_doz.json() if r_doz.status_code == 200 and r_doz.text.strip() else {}

        # Formülasyon
        r_form = session.post('https://bkst.tarbil.gov.tr/Main/GetActiveMaterialAndFormulation', data={'ruhsatNo': ruhsat_no}, verify=SSL_VERIFY, timeout=(5, 12))
        form_data = r_form.json() if r_form.status_code == 200 and r_form.text.strip() else {}

        return jsonify({
            'success': True,
            'doz': doz_data,
            'formulasyon': form_data
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

_GENERIC_URUN_ADI = 'BITKI KORUMA URUNU'
_AMBIGUOUS_SEND_MARKERS = ('RemoteDisconnected', 'Connection aborted', 'ConnectionResetError')


def _urun_marka_anahtari(urun_adi: str) -> str:
    """Urun adinin normalize marka anahtari (BKU motorundaki kuralla ayni)."""
    from services.bku_engine import _tr_norm as _n
    ad = str(urun_adi or '').strip()
    if not ad:
        return ''
    marka = _n(re.split(r'[\s\(\[\d]', ad)[0].strip())
    if len(marka) < 3:
        marka = _n(ad.split()[0])
    return marka


def _urun_adi_generic_mi(urun_adi: str) -> bool:
    from services.bku_engine import _tr_norm as _n
    return (not str(urun_adi or '').strip()) or _n(urun_adi).strip() == _GENERIC_URUN_ADI


def _resolve_sale_bayi() -> str:
    """Satis yapilan bayi kodu SADECE oturumdan cozulur; 'bayi_1' varsayimi yoktur."""
    kod, _ = get_current_active_bayi()
    kod = str(kod or '').strip()
    if not kod or kod in ('__YETKISIZ__', '__NONE__'):
        return ''
    return kod


def _ciftci_owner_user() -> str:
    """ciftciler.kullanici_adi sahibi: liste/kaydet uc noktalariyla ayni kural."""
    bayi_kodu, username = get_current_active_bayi()
    return str(username or bayi_kodu or '').strip()


def _release_reserved_sales(reserved_ids) -> None:
    """Gecici REZERVE_SATIS kayitlarini siler (parametreli; Bakanlik reddi/hatasi sonrasi urunler tekrar satilabilsin)."""
    ids = [int(i) for i in (reserved_ids or [])]
    if not ids:
        return
    try:
        with _db_write_lock:
            conn_rb = sqlite3.connect(DB_PATH, timeout=30.0)
            try:
                ph_rb = ','.join('?' for _ in ids)
                conn_rb.execute(f"DELETE FROM satis_arsivi WHERE id IN ({ph_rb}) AND durum = 'REZERVE_SATIS'", tuple(ids))
                conn_rb.commit()
            finally:
                conn_rb.close()
    except Exception as e_rb:
        logger.error(f"Rezervasyon geri alma hatasi: {e_rb}")


def _invalidate_bkst_session_cache() -> None:
    """Suresi dolmus/gecersiz Bakanlik oturumu onbellekte kalip sonraki satislari bozmasin."""
    try:
        cache = _get_app_symbol('_bkst_session_cache')
        if isinstance(cache, dict):
            cache.clear()
    except Exception as e_c:
        logger.warning(f"BKST oturum onbellegi temizlenemedi: {e_c}")


def _bkst_response_is_success(res_data) -> bool:
    if isinstance(res_data, dict):
        flags = [res_data.get(k) for k in ('Result', 'IsSuccess', 'Success')]
        if any(f is False for f in flags):
            return False
        return any(f is True for f in flags) or res_data.get('data') is not None
    if isinstance(res_data, list):
        return True
    return res_data == 1 or str(res_data).strip() == '1'


def _bkst_error_text(res_data) -> str:
    if isinstance(res_data, dict):
        msgs = []
        data_errs = res_data.get('Data', [])
        if isinstance(data_errs, list):
            for e in data_errs:
                if isinstance(e, dict) and e.get('Message'):
                    msgs.append(str(e.get('Message')))
        return " - ".join(msgs) if msgs else str(res_data.get('Message') or res_data)
    return str(res_data)


def _is_ambiguous_send_error(exc) -> bool:
    """Istek gonderildikten sonra yanit alinamadi: Bakanlik satisi islemis olabilir."""
    if isinstance(exc, (requests.exceptions.ReadTimeout, requests.exceptions.ChunkedEncodingError)):
        return True
    if isinstance(exc, requests.exceptions.ConnectTimeout):
        return False
    return any(m in str(exc) for m in _AMBIGUOUS_SEND_MARKERS)


def _finalize_local_recetesiz_sale(datasource_items, reserved_ids, kayit_ids, karekods,
                                   bayi_kodu, username_cur, owner_user, tc_no, ciftci_adi, province) -> bool:
    """Bakanlik KABUL ETTIKTEN sonra yerel kayitlari tek islemde kesinlestirir. Basarisizsa False doner
    (Bakanlik tarafi gerceklesmistir; rezervasyon asla silinmez)."""
    now_s = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    try:
        with _db_write_lock:
            conn = sqlite3.connect(DB_PATH, timeout=30.0)
            try:
                c = conn.cursor()
                if reserved_ids:
                    ph_res = ','.join('?' for _ in reserved_ids)
                    c.execute(f"UPDATE satis_arsivi SET durum = 'RECETESIZ_SATIS_BKST' WHERE id IN ({ph_res})", tuple(reserved_ids))
                else:
                    for item in datasource_items:
                        c.execute('''INSERT INTO satis_arsivi
                            (tarih, urun_adi, barkod, koli_no, seri_no, parti_no, palet_no,
                             uretim_tarihi, skt, ham_karekod, tekrar_uyari, kullanici_adi, durum, bayi_kodu)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 'RECETESIZ_SATIS_BKST', ?)''',
                            (now_s, item['STOCKNAME'], item['BARCODE'], item['CARRIERLABEL2'], item['SERIALNUMBER'], item['LOTNUMBER'], '', '', item['EXPIRATIONDATE'], item['KAREKOD'], username_cur, bayi_kodu))

                tenant_sql = "(bayi_kodu = ? OR bayi_kodu IS NULL OR bayi_kodu = '')"
                if kayit_ids and isinstance(kayit_ids, list):
                    ph_k = ','.join('?' for _ in kayit_ids)
                    c.execute(f"UPDATE cikis_kayitlari SET silindi = 1, silinme_tarihi = ?, sync_durum = 'BEKLIYOR' WHERE id IN ({ph_k}) AND {tenant_sql}", (now_s,) + tuple(kayit_ids) + (bayi_kodu,))

                def _mark_deleted(column, values):
                    vals = [v for v in values if v]
                    for i in range(0, len(vals), 500):
                        chk = vals[i:i + 500]
                        ph = ','.join('?' for _ in chk)
                        c.execute(f"UPDATE cikis_kayitlari SET silindi = 1, silinme_tarihi = ?, sync_durum = 'BEKLIYOR' WHERE {column} IN ({ph}) AND {tenant_sql}", (now_s,) + tuple(chk) + (bayi_kodu,))

                _mark_deleted('ham_karekod', [it.get('KAREKOD') for it in datasource_items])
                _mark_deleted('seri_no', [it.get('SERIALNUMBER') for it in datasource_items])
                _mark_deleted('ham_karekod', [str(k).strip() for k in (karekods or [])])

                if tc_no:
                    try:
                        c.execute("""
                            INSERT INTO ciftciler (tc_no, ad_soyad, il, eklenme_tarihi, son_islem_tarihi, kullanici_adi)
                            VALUES (?, ?, ?, ?, ?, ?)
                            ON CONFLICT(tc_no, kullanici_adi) DO UPDATE SET
                            ad_soyad = COALESCE(NULLIF(excluded.ad_soyad, ''), ciftciler.ad_soyad),
                            il = COALESCE(NULLIF(excluded.il, ''), ciftciler.il),
                            son_islem_tarihi = excluded.son_islem_tarihi
                        """, (tc_no, ciftci_adi or 'Kayıtlı Çiftçi', province or '', now_s, now_s, owner_user))
                    except Exception as e_ciftci:
                        logger.warning(f"ciftci kayit error: {e_ciftci}")
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        return True
    except Exception as e_loc:
        logger.error(f"Bakanlik KABUL ETTI ancak yerel kayit kesinlestirilemedi: {e_loc}", exc_info=True)
        # En azindan rezervasyonu kalici 'satildi' yap: urun tekrar satilamasin
        try:
            if reserved_ids:
                with _db_write_lock:
                    conn_f = sqlite3.connect(DB_PATH, timeout=30.0)
                    try:
                        ph_f = ','.join('?' for _ in reserved_ids)
                        conn_f.execute(f"UPDATE satis_arsivi SET durum = 'RECETESIZ_SATIS_BKST' WHERE id IN ({ph_f})", tuple(reserved_ids))
                        conn_f.commit()
                    finally:
                        conn_f.close()
        except Exception as e_fb:
            logger.error(f"Yerel satis durumu yedek guncellemesi de basarisiz: {e_fb}")
        return False


@bkst_bp.route('/api/bkst/recetesiz_satis', methods=['POST'])
def bkst_recetesiz_satis():
    from flask import session as flask_session
    reserved_ids = []
    post_sent = False
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin') or flask_session.get('mobile_quick_login')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Satış işlemi için bayi veya admin oturumu gereklidir.', 'code': 401}), 401
    if flask_session.get('mobile_quick_login'):
        return jsonify({'success': False, 'error': 'Yetki Sınırı: Çalışan sayım oturumuyla satış yapılamaz. Yalnızca depo sayımı, çıkış listesi düzenleme ve terek sayımı yapabilirsiniz.'}), 403

    data = request.json or {}
    tc_no = str(data.get('tc_no', '')).strip()
    verification_token = str(data.get('verification_token', '')).strip()
    karekods = data.get('karekods', [])
    belge_no = str(data.get('belge_no', '')).strip()
    aciklama = str(data.get('aciklama', 'Reçetesiz Satış')).strip()
    parcel_list = str(data.get('parcel_list', '')).strip()
    harmful_choice = data.get('harmful_choice', '')
    province = str(data.get('province', '')).strip()

    if not tc_no:
        return jsonify({'success': False, 'error': 'T.C. Kimlik veya Vergi No boş olamaz.'})
    if not karekods or not isinstance(karekods, list):
        return jsonify({'success': False, 'error': 'Satış yapılacak ürün/karekod bulunamadı.'})

    # Tenant Doğrulaması: Başka bayiye ait kayıt_ids var mı en başta doğrula (Cross-Tenant Koruması)
    active_bayi_code = _resolve_sale_bayi()
    if not active_bayi_code:
        return jsonify({'success': False, 'error': 'Yetkisiz işlem: Aktif bayi oturumu çözümlenemedi.', 'code': 403}), 403
    kayit_ids = data.get('kayit_ids', [])
    if kayit_ids and isinstance(kayit_ids, list):
        with sqlite3.connect(DB_PATH, timeout=5.0) as conn_chk_ids:
            c_chk_ids = conn_chk_ids.cursor()
            placeholders = ','.join('?' for _ in kayit_ids)
            c_chk_ids.execute(f"SELECT id FROM cikis_kayitlari WHERE id IN ({placeholders}) AND (bayi_kodu != ? AND bayi_kodu IS NOT NULL AND bayi_kodu != '')", tuple(kayit_ids) + (active_bayi_code,))
            foreign_rows = c_chk_ids.fetchall()
            if foreign_rows:
                logger.warning(f"Cross-tenant kayit_ids engellendi: {foreign_rows} (Aktif bayi: {active_bayi_code})")
                return jsonify({'success': False, 'error': f"Yetkisiz işlem: Seçilen {len(foreign_rows)} adet kayıt bu bayiye ait değildir.", 'code': 403}), 403

    session, gln_guid, token2, err = get_bkst_authenticated_session()
    if err or not session:
        return jsonify({'success': False, 'error': err or 'Bakanlık oturumu açılamadı. Lütfen BKST kullanıcı adı ve şifrenizi kontrol edin.'}), 400

    try:
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

        token = token2
        if not token:
            try:
                r_page = session.get('https://bkst.tarbil.gov.tr/Main/SellToProducerNonPrescribed', verify=SSL_VERIFY, timeout=(4, 8))
                token_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_page.text)
                token = token_match.group(1) if token_match else token2
            except Exception:
                token = token2

        df_cache, qr_map, gtin_map, koli_map = get_bkst_cache()

        datasource_items = []
        seen_qrs = set()
        for raw_qr in karekods:
            norm_qr = normalize_qr(str(raw_qr).strip())
            if not norm_qr or norm_qr in seen_qrs:
                continue
            seen_qrs.add(norm_qr)

            match_row = resolve_product_from_cache(norm_qr, df_cache, qr_map, gtin_map)

            gtin = str(match_row.get('Gtin Numarası', '')).strip() if match_row else ""
            seri = str(match_row.get('Seri Numarası', '')).strip() if match_row else ""
            parti = str(match_row.get('Parti Numarası', '')).strip() if match_row else ""
            koli = str(match_row.get('Koli Numarası', '')).strip() if match_row else ""
            urun = str(match_row.get('Ürün Adı', '')).strip() if match_row else ""
            skt = str(match_row.get('Son Kullanma Tarihi', '')).strip() if match_row else ""

            # Eğer önbellekte bulunamadıysa cikis_kayitlari veritabanından çek
            if not urun or urun == "Bitki Koruma Ürünü":
                try:
                    with sqlite3.connect(DB_PATH, timeout=10.0) as conn_tmp:
                        c_tmp = conn_tmp.cursor()
                        c_tmp.execute("SELECT urun_adi, barkod, seri_no, parti_no, koli_no, skt FROM cikis_kayitlari WHERE ham_karekod = ? OR seri_no = ? LIMIT 1", (norm_qr, norm_qr))
                        r_ck = c_tmp.fetchone()
                        if r_ck:
                            if r_ck[0]: urun = r_ck[0]
                            if not gtin and r_ck[1]: gtin = r_ck[1]
                            if not seri and r_ck[2]: seri = r_ck[2]
                            if not parti and r_ck[3]: parti = r_ck[3]
                            if not koli and r_ck[4]: koli = r_ck[4]
                            if not skt and r_ck[5]: skt = r_ck[5]
                except Exception as _ignored_err:
                    logger.debug(f"Suppressed notice: {_ignored_err}")
            if not urun:
                urun = str(data.get('aciklama', '').replace('Reçetesiz Satış:', '').strip() or "Bitki Koruma Ürünü")

            parsed_qr = parse_gs1_qr(norm_qr)
            if not gtin and parsed_qr.get('gtin'):
                gtin = str(parsed_qr['gtin'])
            if not seri and parsed_qr.get('seri_no'):
                seri = str(parsed_qr['seri_no'])
            if not parti and parsed_qr.get('parti_no'):
                parti = str(parsed_qr['parti_no'])
            if not skt and parsed_qr.get('skt'):
                skt = str(parsed_qr['skt'])

            skt_val = skt or parsed_qr.get('skt') or ""
            uretim_val = str(match_row.get('Üretim Tarihi', '')).strip() if match_row else ""
            if not uretim_val:
                uretim_val = parsed_qr.get('uretim_tarihi', '')
            if not uretim_val and skt_val:
                try:
                    p_dt = datetime.strptime(skt_val, "%d.%m.%Y")
                    uretim_val = (p_dt.replace(year=p_dt.year - 4)).strftime("%d.%m.%Y")
                except Exception:
                    uretim_val = "01.01.2025"
            if not uretim_val:
                uretim_val = "01.01.2025"

            skt_yy = ""
            if skt_val:
                try:
                    dt = datetime.strptime(skt_val, "%d.%m.%Y")
                    skt_yy = dt.strftime("%y%m%d")
                except Exception:
                    skt_yy = "290101"

            # Format data to strictly match BKST MVC Grid & Model Binder
            datasource_items.append({
                "HEADERSTATE": None,
                "OPERATION": None,
                "BARCODE": gtin,
                "LOTNUMBER": parti,
                "SERIALNUMBER": seri,
                "PRODUCTIONDATE": uretim_val,
                "SKT": skt_yy,
                "DETAILSTATE": "AKTIF",
                "OPERATIONDATE": datetime.now().strftime("%d.%m.%Y"),
                "EXPIRATIONDATE": skt_val or "01.01.2028",
                "KAREKOD": norm_qr,
                "OPERATIONATABLE": "FIRM",
                "CARRIERLABEL1": "",
                "CARRIERLABEL2": koli,
                "STOCKNAME": urun,
                "PACKAGESIZE": 1.0,
                "PACKAGEUNIT": "l",
                "QUANTITY": 1
            })

        if not datasource_items:
            return jsonify({'success': False, 'error': 'Satış yapılacak geçerli karekod bulunamadı.'})

        # Bakanlıkta bir bildirim (HarmfulChoice/BKÜ) tek ilaç markasına aittir. Farklı markalar tek istekte gelirse
        # sunucu marka gruplarını döner; arayüz AYNI SMS doğrulamasıyla grupları sırayla ayrı bildirim olarak gönderir.
        _marka_gruplari = {}
        for _it in datasource_items:
            _mk = '' if _urun_adi_generic_mi(_it['STOCKNAME']) else _urun_marka_anahtari(_it['STOCKNAME'])
            _marka_gruplari.setdefault(_mk, []).append(_it['KAREKOD'])
        _gercek_markalar = [m for m in _marka_gruplari if m]
        if len(_gercek_markalar) > 1:
            _gruplar = []
            for _mk, _qrs in _marka_gruplari.items():
                if not _mk:
                    continue
                _gruplar.append({'marka': _mk, 'karekods': list(_qrs)})
            # Marka çözümlenemeyen (genel adlı) ürünler ilk gruba eklenir; hiçbiri sahipsiz kalmaz
            _genel = _marka_gruplari.get('')
            if _genel:
                _gruplar[0]['karekods'].extend(_genel)
            return jsonify({
                'success': False,
                'multi_brand': True,
                'brand_groups': _gruplar,
                'error': f"Farklı ilaç markaları ayrı bildirimlere bölünecek ({', '.join(g['marka'] for g in _gruplar)}). Aynı SMS doğrulaması kullanılır.",
            }), 409

        # ── 1. ATOMİK ÇİFT SATIŞ KONTROLÜ VE İKİ AŞAMALI REZERVASYON (RACE CONDITION ENGELİ) ──────
        username_cur, _, _, _ = read_bkst_credentials()
        tarih_now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        try:
            _rezerve_dk = int(str(get_system_setting('recetesiz_rezerve_dk', '15') or '15').strip())
        except (TypeError, ValueError):
            _rezerve_dk = 15
        rezerve_cutoff = (datetime.now() - timedelta(minutes=max(_rezerve_dk, 1))).strftime('%Y-%m-%d %H:%M:%S')
        with _db_write_lock:
            conn_chk = sqlite3.connect(DB_PATH, timeout=30.0)
            c_chk = conn_chk.cursor()
            already_sold = []
            for item in datasource_items:
                norm_qr = item.get('KAREKOD', '').strip()
                seri = item.get('SERIALNUMBER', '').strip()
                if norm_qr or seri:
                    # Seri no yalnızca aynı GTIN içinde tekildir; eski/yarım REZERVE kayıtları süre dolunca engel olmaz
                    c_chk.execute("""
                        SELECT tarih, urun_adi, seri_no
                        FROM satis_arsivi
                        WHERE ((ham_karekod = ? AND ham_karekod != '')
                           OR (seri_no = ? AND seri_no != '' AND COALESCE(barkod, '') = ?))
                        AND (durum = 'RECETESIZ_SATIS_BKST' OR (durum = 'REZERVE_SATIS' AND tarih >= ?))
                        LIMIT 1
                    """, (norm_qr, seri, item.get('BARCODE', '') or '', rezerve_cutoff))
                    row = c_chk.fetchone()
                    if row:
                        already_sold.append(f"{row[1]} (Seri No: {row[2] or '-'}, Satış Tarihi: {row[0]})")

            if already_sold:
                conn_chk.close()
                err_details = "<br>• " + "<br>• ".join(already_sold[:5])
                if len(already_sold) > 5:
                    err_details += f"<br>... ve {len(already_sold) - 5} adet daha."
                return jsonify({
                    'success': False, 
                    'error': f"⚠️ TEKRAR SATIŞ ENGELİ: Satışa eklenen ürün(ler) daha önce satılmış olarak kayıtlıdır! Aynı ürün tekrar satılamaz:{err_details}"
                })

            # Kilit altında anında geçici REZERVE_SATIS kaydı oluşturulur (Eşzamanlı yarış durumunu kesin engeller)
            reserved_ids = []
            for item in datasource_items:
                c_chk.execute('''INSERT INTO satis_arsivi
                    (tarih, urun_adi, barkod, koli_no, seri_no, parti_no, palet_no,
                     uretim_tarihi, skt, ham_karekod, tekrar_uyari, kullanici_adi, durum, bayi_kodu)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 'REZERVE_SATIS', ?)''',
                    (tarih_now, item['STOCKNAME'], item['BARCODE'], item['CARRIERLABEL2'], item['SERIALNUMBER'], item['LOTNUMBER'], '', '', item['EXPIRATIONDATE'], item['KAREKOD'], username_cur, active_bayi_code))
                reserved_ids.append(c_chk.lastrowid)
            conn_chk.commit()
            conn_chk.close()

        # ── HarmfulChoice Doğrulama ve Otomatik Tamamlama ─────────────────────
        harmful_obj = {}
        if isinstance(harmful_choice, dict):
            harmful_obj = dict(harmful_choice)
        elif isinstance(harmful_choice, str) and harmful_choice.strip():
            try:
                harmful_obj = json.loads(harmful_choice)
            except Exception:
                harmful_obj = {}

        # Parsel ve İl Doğrulama / Tamamlama
        if not province or not parcel_list:
            try:
                r_parcels = session.post('https://bkst.tarbil.gov.tr/Main/GetParcelList', 
                                         data={'IdTaxNo': tc_no, 'VerificationCode': verification_token, '__RequestVerificationToken': token}, 
                                         verify=SSL_VERIFY, timeout=(5, 10))
                if r_parcels.status_code == 200:
                    p_list = r_parcels.json()
                    if p_list and isinstance(p_list, list):
                        if not province:
                            province = str(p_list[0].get('City') or '').strip()
                        if not parcel_list:
                            parcel_list = str(p_list[0].get('FieldProductId') or p_list[0].get('Id') or '').strip()
                        if not harmful_obj.get('cksProductName'):
                            harmful_obj['cksProductName'] = str(p_list[0].get('Product') or '').strip()
            except Exception as e_p:
                logger.warning(f"Parcel auto-match fallback notice: {e_p}")

        plant_name = str(harmful_obj.get('cksProductName') or '').strip()
        if not province or not plant_name:
            _release_reserved_sales(reserved_ids)
            return jsonify({'success': False, 'error': 'Çiftçinin parselinden il ve mahsul bilgisi belirlenemedi. Lütfen parsel seçip tekrar deneyiniz.'})
        harmful_obj['cksProductName'] = plant_name
        if not harmful_obj.get('productName'):
            harmful_obj['productName'] = plant_name

        if not harmful_obj.get('productNo') or str(harmful_obj.get('productNo')) == '0':
            sub_p = get_sub_plants_for_crop(session, plant_name)
            harmful_obj['productNo'] = str(sub_p[0]['id']) if sub_p else '71'
            if harmful_obj.get('productName') == plant_name and sub_p:
                harmful_obj['productName'] = str(sub_p[0]['name'])

        sample_urun = next((it['STOCKNAME'] for it in datasource_items if not _urun_adi_generic_mi(it['STOCKNAME'])), datasource_items[0]['STOCKNAME'])
        bitki_id = str(harmful_obj.get('productNo') or '71')

        # 🛑 MAHSUL RUHSAT KONTROLÜ:
        # İlacın seçili mahsulde (örn: FINDIK) veya Kültür Bitkileri (272) kapsamında Bakanlıkça ruhsatlı olup olmadığını anında denetle.
        if sample_urun and plant_name:
            is_reg, _ = is_product_registered_for_crops(session, sample_urun, [plant_name])
            if not is_reg:
                _release_reserved_sales(reserved_ids)
                return jsonify({
                    'success': False,
                    'error': f"❌ MAHSUL RUHSAT UYUMSUZLUĞU: '{sample_urun}' adlı ürün, çiftçinin seçili olan '{plant_name}' mahsulü için Bakanlıkça ruhsatlı değildir! Bakanlık bu satış bildirimini mevzuat gereği reddetmektedir. Lütfen doğru mahsulü veya bu mahsule ruhsatlı bir ilacı seçiniz."
                })

        # ⚡ HIZLI GÖNDERİM & DİNAMİK BAKANLIK ÇÖZÜMLEME:
        cur_bku = str(harmful_obj.get('bkuNo') or '').strip()
        cur_zararli = str(harmful_obj.get('harmfulOrganismNo') or '').strip()
        cur_act = str(harmful_obj.get('activeMaterialGroupNo') or '').strip()
        cur_form = str(harmful_obj.get('formulationNo') or '').strip()

        # Eğer arayüzden veya dozajdan BKU ve Zararlı No zaten eksiksiz gelmişse,
        # tekrar zaman alıcı Bakanlık araması yapmadan doğrudan kullan (anında bildirim)
        _ready_bku_name = str(harmful_obj.get('bkuName') or '').strip()
        _ready_ok = bool(cur_bku and cur_bku not in ('0', 'None') and cur_zararli and cur_zararli not in ('0', 'None'))
        if _ready_ok and _ready_bku_name and not _urun_adi_generic_mi(sample_urun):
            from services.bku_engine import brand_in_text
            if not brand_in_text(_urun_marka_anahtari(sample_urun), _ready_bku_name):
                logger.warning(f"Hazır BKÜ '{_ready_bku_name}' satılan ürünle ('{sample_urun}') uyuşmuyor; dinamik çözümleme yapılacak")
                _ready_ok = False
                harmful_obj['bkuNo'] = ''
                harmful_obj['harmfulOrganismNo'] = ''
        if _ready_ok:
            target_bku_no = cur_bku
            if not cur_act or cur_act == '0' or not cur_form or cur_form == '0':
                try:
                    r_fm = session.post('https://bkst.tarbil.gov.tr/Main/GetActiveMaterialAndFormulation',
                                        data={'ruhsatNo': target_bku_no},
                                        verify=SSL_VERIFY, timeout=(2, 4))
                    if r_fm.status_code == 200 and r_fm.text.strip():
                        fm_data = r_fm.json()
                        if fm_data:
                            harmful_obj['activeMaterialGroupNo'] = str(fm_data.get('AktifMaddeGrupNumarasi') or '0')
                            harmful_obj['activeMaterialGroupName'] = str(fm_data.get('AktifMaddeGrupAdi') or '')
                            harmful_obj['formulationNo'] = str(fm_data.get('FormulasyonNumarasi') or '0')
                            harmful_obj['formulationName'] = str(fm_data.get('FormulasyonAdi') or '')
                            if not harmful_obj.get('bkuName') and fm_data.get('BKUUrunAdi'):
                                harmful_obj['bkuName'] = str(fm_data.get('BKUUrunAdi'))
                except Exception as _e_fm:
                    logger.warning(f"Fast formulation fetch notice: {_e_fm}")
            logger.info(f"BKST Hazır Eşleşme ile Doğrudan Gönderim: BKU={target_bku_no}, Zararlı={cur_zararli}")
        else:
            # Dinamik Bakanlık Çözümleme Motoru
            dyn_res = resolve_dynamic_bku_and_pest(session, bitki_id, sample_urun)
            if not dyn_res:
                dyn_res = resolve_dynamic_bku_for_crop(session, plant_name, sample_urun)

            if dyn_res:
                target_bku_no = str(dyn_res['bkuNo'])
                harmful_obj['bkuNo'] = target_bku_no
                harmful_obj['bkuName'] = str(dyn_res['bkuName'])
                harmful_obj['harmfulOrganismNo'] = str(dyn_res['zararliNo'])
                harmful_obj['harmfulOrganismName'] = str(dyn_res['zararliName'])
                harmful_obj['activeMaterialGroupNo'] = str(dyn_res['activeNo'])
                harmful_obj['activeMaterialGroupName'] = str(dyn_res['activeName'])
                harmful_obj['formulationNo'] = str(dyn_res['formNo'])
                harmful_obj['formulationName'] = str(dyn_res['formName'])
                if dyn_res.get('bitkiNo'):
                    harmful_obj['productNo'] = str(dyn_res['bitkiNo'])
                    harmful_obj['productName'] = str(dyn_res.get('bitkiName') or harmful_obj.get('productName') or plant_name)
                logger.info(f"BKST Dinamik Eşleşme Başarılı: Ürün='{sample_urun}' ➔ BKU={target_bku_no} ({dyn_res['bkuName']}), Zararlı={dyn_res['zararliNo']} ({dyn_res['zararliName']}), Bitki={harmful_obj['productNo']} ({harmful_obj['productName']})")
            else:
                target_bku_no = str(harmful_obj.get('bkuNo') or '').strip()
                if not target_bku_no or target_bku_no in ('0', 'None'):
                    try:
                        r_def_bku = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetBitkiBKUYeni',
                                                 data={'bitkiNo': bitki_id, 'zararliNo': '', 'text': ''},
                                                 verify=SSL_VERIFY, timeout=(2, 4))
                        if r_def_bku.status_code == 200 and r_def_bku.json():
                            first_b = r_def_bku.json()[0]
                            target_bku_no = str(first_b.get('Value') or '0')
                            harmful_obj['bkuName'] = str(first_b.get('Text') or '')
                    except Exception as _b_err:
                        logger.debug(f"Dynamic fallback BKU notice: {_b_err}")
                harmful_obj['bkuNo'] = target_bku_no or '0'

                try:
                    r_fm = session.post('https://bkst.tarbil.gov.tr/Main/GetActiveMaterialAndFormulation',
                                        data={'ruhsatNo': target_bku_no},
                                        verify=SSL_VERIFY, timeout=(2, 4))
                    if r_fm.status_code == 200 and r_fm.text.strip():
                        fm_data = r_fm.json()
                        if fm_data:
                            harmful_obj['activeMaterialGroupNo'] = str(fm_data.get('AktifMaddeGrupNumarasi') or harmful_obj.get('activeMaterialGroupNo', '0'))
                            harmful_obj['activeMaterialGroupName'] = str(fm_data.get('AktifMaddeGrupAdi') or harmful_obj.get('activeMaterialGroupName', ''))
                            harmful_obj['formulationNo'] = str(fm_data.get('FormulasyonNumarasi') or harmful_obj.get('formulationNo', '0'))
                            harmful_obj['formulationName'] = str(fm_data.get('FormulasyonAdi') or harmful_obj.get('formulationName', ''))
                            if fm_data.get('BKUUrunAdi'):
                                harmful_obj['bkuName'] = str(fm_data.get('BKUUrunAdi'))
                except Exception as e_fm:
                    logger.warning(f"GetActiveMaterialAndFormulation notice: {e_fm}")

        # ── KÜLTÜR BİTKİLERİ & ZARARLI DOĞRULAMA GÜVENCESİ ──
        cur_p_no = str(harmful_obj.get('productNo') or bitki_id)
        cur_z_no = str(harmful_obj.get('harmfulOrganismNo') or '0')
        u_norm_all = _tr_norm(sample_urun + " " + str(harmful_obj.get('bkuName') or ''))
        
        # Salyangoz / Pelet ilaçları veya 272 seçilmişse
        is_molluscicide = any(k in u_norm_all for k in ['TALDEX', 'HELIM', 'PELET', 'PELLET', 'SALYANGOZ', 'METADEX'])
        if is_molluscicide or cur_p_no == '272':
            harmful_obj['productNo'] = '272'
            harmful_obj['productName'] = 'KÜLTÜR BİTKİLERİ'
            # 272 zararlısı değilse mutlaka geçerli resmi 272 zararlısına düzelt
            if cur_z_no == '948':
                harmful_obj['harmfulOrganismNo'] = '948'
                harmful_obj['harmfulOrganismName'] = 'SÜMÜKLÜ BÖCEKLER (Agriolimax agrestis, Arion spp. limax spp.)'
            elif cur_z_no == '1606':
                harmful_obj['harmfulOrganismNo'] = '1606'
                harmful_obj['harmfulOrganismName'] = 'Salyangozlar (Helix spp., Helicella spp., Eobania spp.)'
            elif cur_z_no not in ('1606', '948', '738', '956', '1034'):
                harmful_obj['harmfulOrganismNo'] = '1606'
                harmful_obj['harmfulOrganismName'] = 'Salyangozlar (Helix spp., Helicella spp., Eobania spp.)'

        # İsim temizliği
        clean_harm_name = str(harmful_obj.get('harmfulOrganismName') or '').strip()
        clean_harm_name = re.sub(r'^[^\w\(\)\=\.\s]+', '', clean_harm_name)
        clean_harm_name = re.sub(r'\[.*?\]', '', clean_harm_name).split('—')[0].split('-')[0].strip()
        harmful_obj['harmfulOrganismName'] = clean_harm_name

        # Kesin JSON Dizesi Oluştur
        final_harmful_choice_json = json.dumps({
            'cksProductName': str(harmful_obj.get('cksProductName') or plant_name),
            'productNo': str(harmful_obj.get('productNo') or bitki_id),
            'productName': str(harmful_obj.get('productName') or plant_name),
            'harmfulOrganismNo': str(harmful_obj.get('harmfulOrganismNo') or '0'),
            'harmfulOrganismName': str(harmful_obj.get('harmfulOrganismName') or ''),
            'activeMaterialGroupNo': str(harmful_obj.get('activeMaterialGroupNo') or '0'),
            'activeMaterialGroupName': str(harmful_obj.get('activeMaterialGroupName') or ''),
            'formulationNo': str(harmful_obj.get('formulationNo') or '0'),
            'formulationName': str(harmful_obj.get('formulationName') or ''),
            'bkuNo': str(harmful_obj.get('bkuNo') or target_bku_no),
            'bkuName': str(harmful_obj.get('bkuName') or sample_urun)
        })

        # Not: GetStockByQrcode döngüsü kaldırıldı; GS1 parse edilmiş eksiksiz datasource_items doğrudan kullanılır.
        # Bu sayede bildirim süresi 1-2 dakikadan 1-2 saniyeye indirilmiştir.
        final_datasource = datasource_items

        today_str = datetime.now().strftime("%Y.%m.%d")
        payload = {
            'SenderAddress': gln_guid,
            'IdTaxNo': tc_no,
            'DocumentNo': belge_no if (belge_no and len(belge_no) == 8 and belge_no.isdigit()) else str(int(time.time() * 1000) % 90000000 + 10000000),
            'DocumentDate': today_str,
            'Desc': aciklama,
            'DataSource': json.dumps(final_datasource),
            'ParcelList': parcel_list,
            'HarmfulChoice': final_harmful_choice_json,
            'Province': province,
            'VerificationCode': verification_token,
            '__RequestVerificationToken': token
        }

        logger.info(f"BKST Reçetesiz Satış İsteği Gönderiliyor: DocumentNo={payload['DocumentNo']}, TC={tc_no}, ParcelList={parcel_list}, Province={province}, HarmfulChoice={final_harmful_choice_json}, ItemsCount={len(final_datasource)}")

        post_sent = True
        res = session.post('https://bkst.tarbil.gov.tr/Main/NewCheckOutNotificationForProducerNonPrescribed', data=payload, verify=SSL_VERIFY, timeout=(8, 30))
        logger.info(f"BKST Reçetesiz Satış Yanıtı: status={res.status_code}, content_preview={res.text[:400]}")

        if res.status_code != 200:
            _release_reserved_sales(reserved_ids)
            if res.status_code in (401, 403):
                _invalidate_bkst_session_cache()
            if "Object reference not set" in res.text or "NullReferenceException" in res.text:
                friendly_msg = (
                    "❌ Bakanlık Sunucu Uyuşmazlığı (HTTP 500 - NullReference): "
                    "Seçilen bitki/ürün, seçilen zararlı veya ilaç ruhsatı (BKÜ) Bakanlık veri tabanında birbiriyle eşleşmiyor. "
                    "Lütfen reçetesiz satış ekranından çiftçinin parseline uygun farklı bir hedef zararlı veya doğru ilacı seçerek tekrar deneyiniz."
                )
                return jsonify({'success': False, 'error': friendly_msg})

            err_detail = ""
            if "<title>" in res.text:
                m_title = re.search(r'<title>(.*?)</title>', res.text, re.IGNORECASE | re.DOTALL)
                if m_title:
                    err_detail = m_title.group(1).strip()
            if not err_detail:
                err_detail = f"Sunucu Yanıt Kodu: {res.status_code}"
            return jsonify({
                'success': False,
                'error': f"BKST Sunucu Hatası ({res.status_code}): {err_detail} — Lütfen çiftçinin geçerli bir parsel seçtiğinden ve SMS/Kimlik doğrulamasının yapıldığından emin olunuz."
            })

        try:
            res_data = res.json()
        except ValueError:
            # JSON olmayan 200 yanıtı genellikle oturum düşmesi (giriş sayfası) demektir
            _release_reserved_sales(reserved_ids)
            _invalidate_bkst_session_cache()
            return jsonify({'success': False, 'error': f"Bakanlık Yanıtı: {res.text[:300]}"})

        if not _bkst_response_is_success(res_data):
            _release_reserved_sales(reserved_ids)
            err_text = _bkst_error_text(res_data)

            # 💡 Bayii Dostu Açıklama ve Çözüm Rehberi (Kotanın dolması vb.):
            err_lower = err_text.lower()
            if "satılabilecek miktardan" in err_lower or "fazla ürün satmaya" in err_lower or "kota" in err_lower:
                err_text = (
                    "⚠️ ÇİFTÇİ YASAL İLAÇ KOTASI DOLMUŞTUR!\n"
                    "Bu çiftçinin seçilen tarla ve zararlı grubu için sezonluk yasal alım kotası dolmuştur.\n\n"
                    "📌 ÇÖZÜM:\n"
                    "1) Çiftçi, Bakanlık sistemi (ÇKS / Çiftçi Portalı) üzerinden daha önce aldığı ilacı tarlasına uyguladığını teyit (onay) etmelidir. Uygulama onayı verilmeden Bakanlık yeni satışa izin vermez.\n"
                    "2) VEYA: Sistemdeki 'HEDEF ZARARLI & DOZAJ' kutusundan alternatif bir zararlı seçebilirsiniz (Örn: 'Salyangozlar' kotası doluysa 'SÜMÜKLÜ BÖCEKLER' seçiniz)."
                )
            return jsonify({'success': False, 'error': f"BKST Bildirimi: {err_text}"})

        # Bakanlık KABUL ETTİ: bundan sonra rezervasyon ASLA silinmez
        local_ok = _finalize_local_recetesiz_sale(
            datasource_items, reserved_ids, data.get('kayit_ids', []), karekods,
            active_bayi_code, username_cur, _ciftci_owner_user(), tc_no,
            str(data.get('ciftci_adi', '')).strip(), province)
        message = f"🟢 BAŞARILI! Bakanlık BKST sistemine {len(datasource_items)} adet ürünün Reçetesiz Satış bildirimi API ile tamamlandı!"
        if not local_ok:
            return jsonify({
                'success': True,
                'message': message + "\n⚠️ Bakanlık bildirimi tamamlandı ancak yerel kayıt güncellenemedi; ürünler tekrar satışa karşı korunmuştur. Çıkış listesini kontrol ediniz.",
                'warning': 'LOCAL_FINALIZE_FAILED'
            })
        return jsonify({'success': True, 'message': message})

    except requests.exceptions.RequestException as e:
        if post_sent and _is_ambiguous_send_error(e):
            # Bakanlık satışı işlemiş olabilir: rezervasyon KORUNUR (çift satış engeli, süre dolunca açılır)
            logger.error(f"bkst_recetesiz_satis yanıt alınamadı (belirsiz sonuç): {e}")
            return jsonify({'success': False, 'error': "⚠️ Bakanlık yanıtı alınamadı; satış Bakanlık tarafında OLUŞMUŞ OLABİLİR. Aynı ürünleri hemen tekrar göndermeyiniz; önce BKST panelinden satış bildirimlerini kontrol ediniz. Ürünler geçici olarak tekrar satışa karşı korunmaktadır."})
        _release_reserved_sales(reserved_ids)
        logger.warning(f"bkst_recetesiz_satis connection error: {e}")
        return jsonify({'success': False, 'error': "Bakanlık sistemine bağlanılamadı. İnternet bağlantınızı kontrol edin."})
    except Exception as e:
        _release_reserved_sales(reserved_ids)
        logger.error(f"bkst_recetesiz_satis error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f"Sistem hatası: {str(e)}"})

# ── Tarım ve Orman Bakanlığı BKU Bilgi & Dozaj Veri Tabanı ───────────────────
from data.pesticide_kb import PESTICIDE_KNOWLEDGE_BASE

@bkst_bp.route('/api/urun/dozaj_bilgisi', methods=['GET', 'POST'])
def api_urun_dozaj_bilgisi():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401
    """
    Ürün adı, GTIN veya Karekod bazlı hedef zararlı organizma, azami dozaj ve
    sistemden en fazla ilaç çıkışı yapmayı sağlayan tavsiye edilen zararlıyı döndürür.
    Ruhsatlı zararlılar listesi DOZAJA GÖRE BÜYÜKTEN KÜÇÜĞE SIRALANIR, böylece
    en üstteki her zaman en yüksek kotayı veren zararlı olur.
    """
    try:
        if request.method == 'POST':
            data = request.json or {}
            urun_adi = str(data.get('urun_adi', '')).strip()
            gtin = str(data.get('gtin', '')).strip()
            karekod = str(data.get('karekod', '')).strip()
            dekar_val = data.get('dekar', 0)
            mahsuller_raw = str(data.get('mahsuller', '')).strip()
        else:
            urun_adi = str(request.args.get('urun_adi', '')).strip()
            gtin = str(request.args.get('gtin', '')).strip()
            karekod = str(request.args.get('karekod', '')).strip()
            dekar_val = request.args.get('dekar', 0)
            mahsuller_raw = str(request.args.get('mahsuller', '')).strip()

        try:
            dekar = float(dekar_val) if dekar_val else 0.0
        except Exception:
            dekar = 0.0

        mahsuller = [m.strip().upper() for m in mahsuller_raw.split(',') if m.strip()]

        # Eğer karekod verilmişse cache'ten ürün ve GTIN bul
        if karekod and not urun_adi:
            norm_qr = normalize_qr(karekod)
            df_cache, qr_map, gtin_map, _ = get_bkst_cache()
            match_row = resolve_product_from_cache(norm_qr, df_cache, qr_map, gtin_map)
            if match_row:
                urun_adi = str(match_row.get('Ürün Adı', '')).strip()
                if not gtin:
                    gtin = str(match_row.get('Gtin Numarası', '')).strip()

        # Karekodun daha önce satılıp satılmadığını satis_arsivi tablosundan kontrol et
        daha_once_satildi = False
        onceki_satis = None
        if karekod:
            try:
                norm_qr = normalize_qr(karekod)
                bayi_kodu_cur, user_cur = get_current_active_bayi()
                cand_u = [u for u in [user_cur, bayi_kodu_cur] if u and u not in ('__YETKISIZ__', '__NONE__')]
                with sqlite3.connect(DB_PATH, timeout=10.0) as conn_chk:
                    c_chk = conn_chk.cursor()
                    if cand_u:
                        ph_u = ','.join('?' for _ in cand_u)
                        c_chk.execute(f"""
                            SELECT tarih, urun_adi, seri_no, kullanici_adi 
                            FROM satis_arsivi 
                            WHERE ((ham_karekod = ? AND ham_karekod != '') 
                               OR (ham_karekod = ? AND ham_karekod != '')) 
                            AND durum = 'RECETESIZ_SATIS_BKST'
                            AND (kullanici_adi IN ({ph_u}) OR bayi_kodu IN ({ph_u}))
                            LIMIT 1
                        """, [norm_qr, karekod] + cand_u + cand_u)
                    else:
                        c_chk.execute("""
                            SELECT tarih, urun_adi, seri_no, kullanici_adi 
                            FROM satis_arsivi 
                            WHERE ((ham_karekod = ? AND ham_karekod != '') 
                               OR (ham_karekod = ? AND ham_karekod != '')) 
                            AND durum = 'RECETESIZ_SATIS_BKST'
                            LIMIT 1
                        """, (norm_qr, karekod))
                    row_chk = c_chk.fetchone()
                    if row_chk:
                        daha_once_satildi = True
                        onceki_satis = {
                            'tarih': row_chk[0],
                            'urun_adi': row_chk[1],
                            'seri_no': row_chk[2],
                            'kullanici': row_chk[3]
                        }
            except Exception as e:
                logger.warning(f"satis_arsivi duplicate check error: {e}")

        # Eğer sadece GTIN verilmişse cache'ten ürün adını bul
        if not urun_adi and gtin:
            df_cache, _, gtin_map, _ = get_bkst_cache()
            if gtin in gtin_map:
                urun_adi = str(gtin_map[gtin].get('Ürün Adı', ''))

        if not urun_adi and not gtin and not karekod:
            return jsonify({'success': False, 'error': 'Ürün adı, barkod veya karekod parametresi gereklidir.'})

        # ── Mahsul Ruhsat Uyumu Kontrolü (Çiftçinin arazisinde ekili mahsule göre) ──
        ruhsat_uygun = True
        ruhsat_hata_mesaji = ""
        matched_crop = ""
        if mahsuller and urun_adi:
            session, _, _, _ = get_bkst_authenticated_session()
            ruhsat_uygun, matched_crop = is_product_registered_for_crops(session, urun_adi, mahsuller)
            if not ruhsat_uygun:
                secili_str = ", ".join(mahsuller)
                ruhsat_hata_mesaji = f"⚠️ RUHSAT UYUMSUZLUĞU: '{urun_adi}' ürünü, çiftçinin arazisinde ekili mahsul ({secili_str}) için Bakanlıkça ruhsatlı değildir! Yalnızca {secili_str} için ruhsatlı ürünlerin çıkışı yapılabilir."
                return jsonify({
                    'success': True,
                    'ruhsat_uygun': False,
                    'ruhsat_hata_mesaji': ruhsat_hata_mesaji,
                    'urun_adi': urun_adi,
                    'gtin': gtin,
                    'daha_once_satildi': daha_once_satildi
                })

        urun_adi_lower = urun_adi.lower()

        # 1. Bilgi tabanımızdan en iyi eşleşmeyi ara
        best_match = None
        for item in PESTICIDE_KNOWLEDGE_BASE:
            for kw in item['keywords']:
                if kw in urun_adi_lower:
                    best_match = item
                    break
            if best_match:
                break

        if best_match:
            ruhsatli_list = []
            for r in best_match.get('ruhsatli_zararlilar', []):
                doz_m = r.get('doz_miktar')
                if not doz_m:
                    m = re.search(r'(\d+)', str(r.get('dozaj', '')))
                    doz_m = int(m.group(1)) if m else 50
                ruhsatli_list.append({
                    'zararli': r.get('zararli', ''),
                    'zararlisi': r.get('zararli', ''),
                    'dozaj': r.get('dozaj', ''),
                    'doz_miktar': doz_m,
                    'birim_dekar_litre': doz_m if any(u in str(r.get('dozaj', '')).lower() for u in ('kg', 'kilo', 'l', 'lt', 'litre')) else (doz_m / 1000.0),
                    'is_max': False
                })

            # KESİN VE GARANTİLİ: Dozaj miktarına göre azalan (büyükten küçüğe) sırala
            ruhsatli_list.sort(key=lambda x: x['doz_miktar'], reverse=True)
            if ruhsatli_list:
                ruhsatli_list[0]['is_max'] = True
                max_miktar = ruhsatli_list[0]['doz_miktar']
                en_cok_zararli = ruhsatli_list[0]['zararli']
                max_birim = best_match.get('en_yuksek_doz_birim', 'ml/Dekar')
                en_yuksek_doz_metin = ruhsatli_list[0]['dozaj']
            else:
                max_miktar = best_match.get('en_yuksek_doz_miktar', 50)
                en_cok_zararli = best_match.get('en_yuksek_doz_zararli', '')
                max_birim = best_match.get('en_yuksek_doz_birim', 'ml/Dekar')
                en_yuksek_doz_metin = f"{max_miktar} {max_birim}"

            # Dekar bazlı çıkış kapasitesi hesabı
            kapasite = {}
            if dekar > 0 and max_miktar > 0:
                toplam_doz = dekar * max_miktar
                u_unit = str(max_birim or '').lower().split('/')[0].strip()
                if any(u in u_unit for u in ('kg', 'kilo', 'l', 'lt', 'litre')):
                    toplam_hacim = toplam_doz
                else:
                    toplam_hacim = toplam_doz / 1000.0
                tahmini_kutu = int(toplam_hacim + 0.99) if toplam_hacim > 0 else 0
                kapasite = {
                    'dekar': dekar,
                    'toplam_izin_verilen_doz': f"{toplam_doz:.1f} {max_birim.split('/')[0]}",
                    'toplam_hacim_litre_kg': f"{toplam_hacim:.2f} L / Kg",
                    'tahmini_azami_kutu': tahmini_kutu,
                    'bilgi_mesaji': f"🎯 Seçili {dekar:.1f} dekar tarla için '{en_cok_zararli}' seçildiğinde sistemden en fazla {toplam_hacim:.1f} Litre ({tahmini_kutu} Kutu) çıkış kotası alınabilir."
                }

            return jsonify({
                'success': True,
                'bulundu': True,
                'kaynak': 'BKU Akıllı Dozaj Kılavuzu (T.C. Tarım ve Orman Bakanlığı Standartları)',
                'urun_adi': urun_adi,
                'urun_grubu': best_match['urun_grubu'],
                'etken_madde': best_match['etken_madde'],
                'hedef_zararlilar': best_match['hedef_zararlilar'],
                'en_yuksek_doz_zararli': en_cok_zararli,
                'en_yuksek_doz_miktar': max_miktar,
                'en_yuksek_doz_birim': max_birim,
                'en_yuksek_doz_metin': en_yuksek_doz_metin,
                'maksimum_dozaj': best_match.get('maksimum_dozaj', f"Maksimum {max_miktar} {max_birim}"),
                'dozaj_detay': best_match.get('dozaj_detay', ''),
                'uygulama_zamani': best_match.get('uygulama_zamani', ''),
                'hasat_arasi_sure': best_match.get('hasat_arasi_sure', '7 Gün'),
                'onemli_notlar': best_match.get('onemli_notlar', ''),
                'bitki_no': best_match.get('bitki_no', ''),
                'bitki_adi': best_match.get('bitki_adi', ''),
                'ruhsatli_zararlilar': ruhsatli_list,
                'kapasite_hesabi': kapasite,
                'daha_once_satildi': daha_once_satildi,
                'onceki_satis': onceki_satis
            })

        # 1.5. bkst_ilac_rehberi veritabanından resmi Bakanlık yol haritası & dozaj kayıtlarını ara
        clean_brand_query = _tr_norm(re.split(r'[\s\(\[\d]', urun_adi.strip())[0].strip()) if urun_adi else ''
        if len(clean_brand_query) < 3 and urun_adi:
            clean_brand_query = _tr_norm(urun_adi.strip().split()[0])
        
        if clean_brand_query:
            try:
                conn_d = sqlite3.connect(DB_PATH, timeout=5.0)
                c_d = conn_d.cursor()
                if mahsuller:
                    q_marks = ','.join(['?'] * len(mahsuller))
                    sql_d = f"""
                        SELECT bitki_no, bitki_adi, zararli_no, zararli_adi, doz_miktar, birim, olcu,
                               active_name, form_name, ruhsat_no, bku_adi, mahsul_grubu
                        FROM bkst_ilac_rehberi
                        WHERE clean_brand = ? 
                          AND (mahsul_grubu IN ({q_marks}) OR mahsul_grubu = '*' OR mahsul_grubu = 'GENEL')
                          AND COALESCE(durum, 'AKTIF') = 'AKTIF'
                        ORDER BY oncelik_sirasi ASC, doz_miktar DESC
                    """
                    c_d.execute(sql_d, [clean_brand_query] + mahsuller)
                else:
                    sql_d = """
                        SELECT bitki_no, bitki_adi, zararli_no, zararli_adi, doz_miktar, birim, olcu,
                               active_name, form_name, ruhsat_no, bku_adi, mahsul_grubu
                        FROM bkst_ilac_rehberi
                        WHERE clean_brand = ?
                          AND COALESCE(durum, 'AKTIF') = 'AKTIF'
                        ORDER BY oncelik_sirasi ASC, doz_miktar DESC
                    """
                    c_d.execute(sql_d, (clean_brand_query,))
                db_routes = c_d.fetchall()
                conn_d.close()

                if db_routes:
                    db_pests = []
                    seen_pests = set()
                    active_mat = ""
                    form_mat = ""
                    ruhsat_num = ""
                    bitki_name = ""
                    unit_str = "ml/Dekar"

                    for row in db_routes:
                        b_no, b_adi, z_no, z_adi, d_mikt, birim, olcu, a_name, f_name, r_no, b_full, m_grp = row
                        if not active_mat and a_name: active_mat = a_name
                        if not form_mat and f_name: form_mat = f_name
                        if not ruhsat_num and r_no: ruhsat_num = r_no
                        if not bitki_name and b_adi: bitki_name = b_adi
                        
                        z_clean = (z_adi or '').strip()
                        if z_clean and z_clean not in seen_pests:
                            seen_pests.add(z_clean)
                            d_val = float(d_mikt or 50.0)
                            b_str = str(birim or 'ml').strip()
                            o_str = str(olcu or '1 da').strip()
                            dozn_txt = f"{d_val:g} {b_str} / {o_str}"
                            unit_str = f"{b_str}/{o_str}"
                            db_pests.append({
                                'zararli': z_clean,
                                'zararlisi': z_clean,
                                'dozaj': dozn_txt,
                                'doz_miktar': d_val,
                                'birim_dekar_litre': d_val / 1000.0,
                                'is_max': False,
                                'zararli_no': str(z_no or ''),
                                'bitki_adi': b_adi
                            })

                    if db_pests:
                        db_pests.sort(key=lambda x: x['doz_miktar'], reverse=True)
                        db_pests[0]['is_max'] = True
                        max_miktar = db_pests[0]['doz_miktar']
                        en_cok_zararli = db_pests[0]['zararli']
                        en_yuksek_doz_metin = db_pests[0]['dozaj']

                        kapasite = {}
                        if dekar > 0 and max_miktar > 0:
                            toplam_doz = dekar * max_miktar
                            u_unit2 = str(unit_str or '').lower().split('/')[0].strip()
                            if any(u in u_unit2 for u in ('kg', 'kilo', 'l', 'lt', 'litre')):
                                toplam_hacim = toplam_doz
                            else:
                                toplam_hacim = toplam_doz / 1000.0
                            tahmini_kutu = int(toplam_hacim + 0.99) if toplam_hacim > 0 else 0
                            kapasite = {
                                'dekar': dekar,
                                'toplam_izin_verilen_doz': f"{toplam_doz:.1f} {unit_str.split('/')[0]}",
                                'toplam_hacim_litre_kg': f"{toplam_hacim:.2f} L / Kg",
                                'tahmini_azami_kutu': tahmini_kutu,
                                'bilgi_mesaji': f"🎯 Seçili {dekar:.1f} dekar alan için '{en_cok_zararli}' seçildiğinde sistemden en fazla {toplam_hacim:.1f} Litre ({tahmini_kutu} Kutu) yasal kota alınabilir."
                            }

                        return jsonify({
                            'success': True,
                            'bulundu': True,
                            'kaynak': 'Bakanlık Resmi BKU Kataloğu & Reçete Yol Haritası',
                            'urun_adi': urun_adi,
                            'urun_grubu': f"{form_mat} Formülasyonlu Bitki Koruma Ürünü" if form_mat else "Bitki Koruma Ürünü",
                            'etken_madde': active_mat or "Bakanlık Onaylı Etken Madde",
                            'ruhsat_no': ruhsat_num,
                            'hedef_zararlilar': ", ".join([p['zararli'].split('(')[0].strip() for p in db_pests[:4]]),
                            'en_yuksek_doz_zararli': en_cok_zararli,
                            'en_yuksek_doz_miktar': max_miktar,
                            'en_yuksek_doz_birim': unit_str,
                            'en_yuksek_doz_metin': en_yuksek_doz_metin,
                            'maksimum_dozaj': f"Maksimum {en_yuksek_doz_metin}",
                            'dozaj_detay': f"Bakanlık resmi tavsiyesidir. {bitki_name} için ruhsatlıdır.",
                            'uygulama_zamani': "Zararlı ekonomik zarar eşiğine ulaştığında rüzgarsız havada uygulanmalıdır.",
                            'hasat_arasi_sure': "7 - 14 Gün",
                            'onemli_notlar': f"Bakanlık Ruhsat No: {ruhsat_num}. Etken Madde: {active_mat}",
                            'bitki_no': str(db_routes[0][0] or ''),
                            'bitki_adi': bitki_name,
                            'ruhsatli_zararlilar': db_pests,
                            'kapasite_hesabi': kapasite,
                            'daha_once_satildi': daha_once_satildi,
                            'onceki_satis': onceki_satis
                        })
            except Exception as _e_db_fetch:
                logger.warning(f"Error fetching bku routes for dosage: {_e_db_fetch}")

        # 2. Genel Kategori Tahmini (5-6 alternatif hedef zararlı ile zenginleştirilmiş)
        cat_name = "Bitki Koruma Ürünü"
        zararlilar = "Hedeflenen Kültür Bitkisi Zararlıları, Hastalıkları veya Yabancı Otlar"
        max_doz = "Tavsiye Edilen Etiket Dozajı Aşılmamalıdır"
        doz_detay = "Dekara 100-200 L su hesabı ile ambalaj etiketinde belirtilen dozda homojen uygulama yapılmalıdır."
        uyg_zaman = "Sabahın erken saatlerinde veya akşam serinliğinde, rüzgarsız havada uygulanmalıdır."
        max_birim = "ml/Dekar"
        fallback_pests = []

        if any(w in urun_adi_lower for w in ['ot', 'herbisit', 'weed']):
            cat_name = "Herbisit (Yabancı Ot İlacı)"
            zararlilar = "Tek ve çok yıllık dar ve geniş yapraklı yabancı otlar"
            fallback_pests = [
                {'zararli': 'Çok Yıllık Köklü Yabancı Otlar (Topalak, Kanyaş, Ayrık)', 'dozaj': '600 ml / Dekar', 'doz_miktar': 600},
                {'zararli': 'Çalımsı ve Odunsu Bitkiler (Ağaç altı / Hendek)', 'dozaj': '500 ml / Dekar', 'doz_miktar': 500},
                {'zararli': 'Geniş Yapraklı Yabancı Otlar (Gelişmiş Dönem)', 'dozaj': '400 ml / Dekar', 'doz_miktar': 400},
                {'zararli': 'Dar Yapraklı Yabancı Otlar (Yabani Yulaf, Kuşyemi)', 'dozaj': '350 ml / Dekar', 'doz_miktar': 350},
                {'zararli': 'Genç Dönem Tek Yıllık Yabancı Otlar', 'dozaj': '250 ml / Dekar', 'doz_miktar': 250}
            ]
        elif any(w in urun_adi_lower for w in ['kurt', 'böcek', 'insektisit', 'bit', 'sinek', 'pire']):
            cat_name = "İnsektisit (Zararlı Böcek İlacı)"
            zararlilar = "Emici ve çiğneyici böcekler, yaprak bitleri, yeşilkurt, tripsler"
            fallback_pests = [
                {'zararli': 'Fındık Kurdu ve Meyve İçkurtları', 'dozaj': '50 ml / Dekar', 'doz_miktar': 50},
                {'zararli': 'Yeşilkurt ve Güve Larvaları (İleri Dönem)', 'dozaj': '45 ml / Dekar', 'doz_miktar': 45},
                {'zararli': 'Patates Böceği ve Kabuklubitler', 'dozaj': '40 ml / Dekar', 'doz_miktar': 40},
                {'zararli': 'Hububatta Süne Nimf ve Kımıl', 'dozaj': '35 ml / Dekar', 'doz_miktar': 35},
                {'zararli': 'Yaprak Bitleri ve Tripsler', 'dozaj': '25 ml / Dekar', 'doz_miktar': 25}
            ]
        elif any(w in urun_adi_lower for w in ['mantar', 'fungisit', 'mildiyö', 'külleme', 'leke', 'pas']):
            cat_name = "Fungisit (Mantar Hastalıkları İlacı)"
            max_birim = "gr/Dekar"
            zararlilar = "Mildiyö, külleme, karaleke, pas ve yaprak yanıklığı hastalıkları"
            fallback_pests = [
                {'zararli': 'Patates ve Domates Mildiyösü (İleri Dönem)', 'dozaj': '350 gr / Dekar', 'doz_miktar': 350},
                {'zararli': 'Karaleke ve Pas Hastalıkları', 'dozaj': '300 gr / Dekar', 'doz_miktar': 300},
                {'zararli': 'Külleme ve Yaprak Yanıklığı', 'dozaj': '250 gr / Dekar', 'doz_miktar': 250},
                {'zararli': 'Monilya ve Çiçek Yanıklığı', 'dozaj': '200 gr / Dekar', 'doz_miktar': 200},
                {'zararli': 'Koruyucu İlk Dönem Uygulaması', 'dozaj': '150 gr / Dekar', 'doz_miktar': 150}
            ]
        elif any(w in urun_adi_lower for w in ['örümcek', 'akarisit', 'akar']):
            cat_name = "Akarisit (Kırmızı Örümcek İlacı)"
            zararlilar = "İki noktalı kırmızı örümcek, Avrupa kırmızı örümceği, pas akarı"
            fallback_pests = [
                {'zararli': 'Pas Akarı ve Kırmızı Örümcek (Yoğun Popülasyon)', 'dozaj': '50 ml / Dekar', 'doz_miktar': 50},
                {'zararli': 'Sebzede Yaprak Galeri Sineği', 'dozaj': '45 ml / Dekar', 'doz_miktar': 45},
                {'zararli': 'İki Noktalı Kırmızı Örümcek', 'dozaj': '35 ml / Dekar', 'doz_miktar': 35},
                {'zararli': 'Avrupa Kırmızı Örümceği Nimfleri', 'dozaj': '25 ml / Dekar', 'doz_miktar': 25}
            ]
        else:
            fallback_pests = [
                {'zararli': 'Azami Dozaj İsteyen İleri Seviye Zararlı / Hastalık', 'dozaj': '100 ml / Dekar', 'doz_miktar': 100},
                {'zararli': 'Yoğun Bulaşma Dönemi Zirai Mücadele', 'dozaj': '75 ml / Dekar', 'doz_miktar': 75},
                {'zararli': 'Orta Yoğunlukta Zararlı Popülasyonu', 'dozaj': '50 ml / Dekar', 'doz_miktar': 50},
                {'zararli': 'Standart Koruyucu Mücadele Seviyesi', 'dozaj': '35 ml / Dekar', 'doz_miktar': 35}
            ]

        fallback_pests.sort(key=lambda x: x['doz_miktar'], reverse=True)
        fallback_pests[0]['is_max'] = True
        max_miktar = fallback_pests[0]['doz_miktar']
        en_cok_zararli = fallback_pests[0]['zararli']

        ruhsatli_fallback = []
        for r in fallback_pests:
            ruhsatli_fallback.append({
                'zararli': r['zararli'],
                'zararlisi': r['zararli'],
                'dozaj': r['dozaj'],
                'doz_miktar': r['doz_miktar'],
                'birim_dekar_litre': r['doz_miktar'] / 1000.0,
                'is_max': r.get('is_max', False)
            })

        kapasite = {}
        if dekar > 0 and max_miktar > 0:
            toplam_doz = dekar * max_miktar
            toplam_hacim = toplam_doz / 1000.0
            tahmini_kutu = int(toplam_hacim + 0.99) if toplam_hacim > 0 else 0
            kapasite = {
                'dekar': dekar,
                'toplam_izin_verilen_doz': f"{toplam_doz:.1f} {max_birim.split('/')[0]}",
                'toplam_hacim_litre_kg': f"{toplam_hacim:.2f} L / Kg",
                'tahmini_azami_kutu': tahmini_kutu,
                'bilgi_mesaji': f"🎯 Seçili {dekar:.1f} dekar tarla için azami doz ({max_miktar} {max_birim}) baz alınarak hesaplanmıştır."
            }

        return jsonify({
            'success': True,
            'bulundu': False,
            'kaynak': 'BKU Genel Zirai Dozaj Rehberi',
            'urun_adi': urun_adi,
            'urun_grubu': cat_name,
            'etken_madde': 'BKU Ruhsatlı Formülasyon',
            'hedef_zararlilar': zararlilar,
            'en_yuksek_doz_zararli': en_cok_zararli,
            'en_yuksek_doz_miktar': max_miktar,
            'en_yuksek_doz_birim': max_birim,
            'en_yuksek_doz_metin': f"{max_miktar} {max_birim}",
            'maksimum_dozaj': max_doz,
            'dozaj_detay': doz_detay,
            'uygulama_zamani': uyg_zaman,
            'ruhsatli_zararlilar': ruhsatli_fallback,
            'kapasite_hesabi': kapasite,
            'daha_once_satildi': daha_once_satildi,
            'onceki_satis': onceki_satis
        })
    except Exception as e:
        logger.error(f"api_urun_dozaj_bilgisi error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

from concurrent.futures import ThreadPoolExecutor

def _get_fetch_api_worker():
    try:
        from services.bkst_fetcher import _do_fetch_api_worker
        return _do_fetch_api_worker
    except Exception as e_w:
        logger.error(f"Cannot import _do_fetch_api_worker from services.bkst_fetcher: {e_w}")
        return lambda *a, **kw: None

_fetch_executor = None
_fetch_futures_by_user = {}


@bkst_bp.route('/api/bkst/fetch_api', methods=['POST', 'GET'])
def bkst_fetch_api_start():
    from flask import session as flask_session
    if not flask_session.get('dealer_logged_in') and not flask_session.get('is_admin'):
        return jsonify({"success": False, "unauthenticated": True, "error": "Kullanıcı oturum açmamış. Veriler çekilemez."}), 401

    global bkst_status, bkst_message, _fetch_executor
    with _state_lock:
        if _fetch_executor is None:
            _fetch_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix='bkst_fetch')
        u_cred, p_cred, a_cred, k_cred = read_bkst_credentials()
        if not u_cred:
            return jsonify({"success": False, "error": "Bakanlık kimlik bilgisi bulunamadı."}), 400
        # Tamamlanmış işleri temizle (bellek sızıntısı önlemi)
        for _k in [k for k, f in _fetch_futures_by_user.items() if f.done()]:
            _fetch_futures_by_user.pop(_k, None)
        cur_f = _fetch_futures_by_user.get(u_cred)
        if cur_f and not cur_f.done():
            return jsonify({"success": True, "status": "already_running",
                            "message": "Zaten devam eden bir veri çekme işlemi var, sonucu bekleniyor."})
        bkst_status = "fetching"
        bkst_message = "⚡ Bakanlık verileri API üzerinden çekiliyor..."
        _bkst_state_by_user[u_cred] = {
            "status": "fetching",
            "message": bkst_message,
            "online": None,
            "fetched_count": 0,
            "ts": time.time()
        }
        worker_fn = _get_fetch_api_worker()
        _fetch_futures_by_user[u_cred] = _fetch_executor.submit(worker_fn, u_cred, p_cred, a_cred, k_cred)
    return jsonify({"success": True, "status": "started", "message": "Veri çekme işlemi başlatıldı."})

def _get_real_distinct_drug_count(custom_user: str = ""):
    target_u = str(custom_user or '').strip()
    if not target_u:
        try:
            from flask import session as flask_session, has_request_context
            if has_request_context():
                target_u = str(flask_session.get('dealer_username') or flask_session.get('active_bayi_kodu') or '').strip()
        except Exception as e_ctx:
            logger.debug(f"Drug count session context notice: {e_ctx}")
    if not target_u:
        return 0
    conn = None
    try:
        conn = sqlite3.connect(DB_PATH, timeout=3.0)
        r = conn.execute("SELECT COUNT(DISTINCT COALESCE(NULLIF(urun_adi, ''), gtin)) FROM bkst_depo_verileri WHERE kullanici_adi = ?", (target_u,)).fetchone()
        return int(r[0]) if r and r[0] else 0
    except Exception as e_cnt:
        logger.warning(f"Distinct drug count error: {e_cnt}")
        return 0
    finally:
        if conn is not None:
            conn.close()


def _bkst_state_payload():
    u_cred = ""
    try:
        from flask import session as flask_session, has_request_context
        if has_request_context():
            u_cred = flask_session.get('dealer_username') or flask_session.get('active_bayi_kodu') or ""
        if not u_cred:
            u_cred, _, _, _ = read_bkst_credentials()
    except Exception:
        u_cred = ""
    stats = _get_bku_roadmap_stats(u_cred)
    b_synced, b_routes, b_msg = stats
    local_cnt = _local_item_count_cached(u_cred)
    drug_cnt = int(getattr(stats, "drug_count", 0) or _get_real_distinct_drug_count())
    with _state_lock:
        _uf = _fetch_futures_by_user.get(u_cred) if u_cred else None
        running = bool(_uf and not _uf.done())
        u_state = _bkst_state_by_user.get(u_cred) if u_cred else None
        if u_state is not None and u_state.get("status") in ("fetching", "error"):
            st_val = u_state.get("status", "idle")
            msg_val = u_state.get("message", "")
            on_val = u_state.get("online", None)
            fc_val = int(u_state.get("fetched_count", 0) or 0)
        elif local_cnt > 0:
            st_val = "done"
            msg_val = f"Bakanlık güncel depo stoğu aktif: {local_cnt} ürün eşitlendi."
            on_val = True
            fc_val = local_cnt
        elif u_state is not None:
            st_val = u_state.get("status", "idle")
            msg_val = u_state.get("message", "")
            on_val = u_state.get("online", None)
            fc_val = int(u_state.get("fetched_count", 0) or 0)
        else:
            st_val = "fetching" if running else "idle"
            msg_val = bkst_message if running else "Henüz Bakanlık stok senkronizasyonu yapılmadı."
            on_val = None
            fc_val = 0
        return {
            "running": running,
            "status": st_val,
            "message": msg_val,
            "online": on_val,
            "fetched_count": fc_val,
            "bku_synced": bool(b_synced),
            "bku_routes_count": int(b_routes),
            "bku_drug_count": drug_cnt,
            "bku_source": str(getattr(stats, "source", "Yerel Katalog")),
            "bku_server_online": bool(getattr(stats, "server_online", False)),
            "bku_message": str(b_msg or "Depo yol haritaları hazır"),
        }


@bkst_bp.route('/api/bkst/fetch_status', methods=['GET'])
def bkst_fetch_status():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401
    payload = _bkst_state_payload()
    payload["local_count"] = _local_item_count_cached(flask_session.get("dealer_username") or flask_session.get("active_bayi_kodu") or "")
    return jsonify(payload)

@bkst_bp.route('/api/bkst/download_api_data', methods=['GET'])
@bkst_bp.route('/api/bkst/download', methods=['GET'])
def download_api_data():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.'}), 401
    df, _, _, _ = get_bkst_cache()
    if df is None or df.empty:
        return jsonify({"error": "Henüz stok verisi çekilmedi."}), 404
        
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name="Tüm Ürünler (QR)")
    output.seek(0)
    
    return send_file(
        output,
        as_attachment=True,
        download_name="bkst_depo_verileri_guncel.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

# (api_depo_stoklari moved to blueprints/stock_bp.py)


@bkst_bp.route('/api/ciftciler/liste', methods=['GET'])
def api_ciftciler_liste():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

    bayi_kodu, username = get_current_active_bayi()
    is_admin = bool(flask_session.get('is_admin'))
    q = str(request.args.get('q', '')).strip().lower()

    try:
        conn = sqlite3.connect(DB_PATH, timeout=30.0)
        conn.row_factory = sqlite3.Row
        c = conn.cursor()

        cand_users = set()
        if username: cand_users.add(username)
        if bayi_kodu and bayi_kodu not in ('__YETKISIZ__', '__NONE__'): cand_users.add(bayi_kodu)

        params = []
        where_tenant = ""
        if not is_admin:
            if cand_users:
                ph = ','.join('?' for _ in cand_users)
                where_tenant = f" AND (kullanici_adi IN ({ph}) OR (kullanici_adi IS NULL AND 'bayi_1' IN ({ph})))"
                params.extend(cand_users)
                params.extend(cand_users)
            else:
                where_tenant = " AND 1=0"

        if q:
            c.execute(f"""
                SELECT * FROM ciftciler 
                WHERE (LOWER(tc_no) LIKE ? OR LOWER(ad_soyad) LIKE ? OR LOWER(telefon) LIKE ? OR LOWER(koy) LIKE ?)
                {where_tenant}
                ORDER BY son_islem_tarihi DESC, id DESC LIMIT 50
            """, [f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%"] + params)
        else:
            where_sql = f"WHERE 1=1 {where_tenant}" if where_tenant else ""
            c.execute(f"SELECT * FROM ciftciler {where_sql} ORDER BY son_islem_tarihi DESC, id DESC LIMIT 100", params)
        rows = [dict(r) for r in c.fetchall()]
        conn.close()
        return jsonify({'success': True, 'ciftciler': rows, 'toplam': len(rows)})
    except Exception as e:
        logger.error(f"api_ciftciler_liste error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e), 'ciftciler': []})

@bkst_bp.route('/api/ciftciler/kaydet', methods=['POST'])
def api_ciftciler_kaydet():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

    data = request.json or {}
    tc_no = str(data.get('tc_no', '')).strip()
    ad_soyad = str(data.get('ad_soyad', '')).strip().upper()
    telefon = str(data.get('telefon', '')).strip()
    il = str(data.get('il', '')).strip()
    ilce = str(data.get('ilce', '')).strip()
    koy = str(data.get('koy', '')).strip()
    notlar = str(data.get('notlar', '')).strip()

    if not tc_no or len(tc_no) < 10:
        return jsonify({'success': False, 'error': 'Geçerli bir T.C. Kimlik / Vergi No giriniz (10 veya 11 hane).'})
    if not ad_soyad:
        return jsonify({'success': False, 'error': 'Çiftçinin Adı Soyadı boş bırakılamaz.'})

    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    bayi_kodu, username = get_current_active_bayi()
    owner_user = str(username or bayi_kodu or flask_session.get('dealer_username') or flask_session.get('active_bayi_kodu') or '').strip()

    try:
        conn = sqlite3.connect(DB_PATH, timeout=30.0)
        c = conn.cursor()
        c.execute("""
            INSERT INTO ciftciler (tc_no, ad_soyad, telefon, il, ilce, koy, notlar, eklenme_tarihi, son_islem_tarihi, kullanici_adi)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(tc_no, kullanici_adi) DO UPDATE SET
            ad_soyad = excluded.ad_soyad,
            telefon = COALESCE(NULLIF(excluded.telefon, ''), ciftciler.telefon),
            il = COALESCE(NULLIF(excluded.il, ''), ciftciler.il),
            ilce = COALESCE(NULLIF(excluded.ilce, ''), ciftciler.ilce),
            koy = COALESCE(NULLIF(excluded.koy, ''), ciftciler.koy),
            notlar = COALESCE(NULLIF(excluded.notlar, ''), ciftciler.notlar),
            son_islem_tarihi = excluded.son_islem_tarihi
        """, (tc_no, ad_soyad, telefon, il, ilce, koy, notlar, now_str, now_str, owner_user))
        # Her bayinin çiftçi rehberi kendi (tc_no, kullanici_adi) satırıdır; başka bayinin kaydı etkilenmez
        c.execute("SELECT id FROM ciftciler WHERE tc_no = ? AND kullanici_adi = ?", (tc_no, owner_user))
        row_own = c.fetchone()
        conn.commit()
        ciftci_id = row_own[0] if row_own else c.lastrowid
        conn.close()
        return jsonify({'success': True, 'message': f'✅ {ad_soyad} ({tc_no}) başarıyla rehbere kaydedildi.', 'id': ciftci_id})
    except Exception as e:
        logger.error(f"api_ciftciler_kaydet error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@bkst_bp.route('/api/ciftciler/sil/<int:ciftci_id>', methods=['DELETE', 'POST'])
def api_ciftciler_sil(ciftci_id):
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

    bayi_kodu, username = get_current_active_bayi()
    is_admin = bool(flask_session.get('is_admin'))

    try:
        conn = sqlite3.connect(DB_PATH, timeout=30.0)
        c = conn.cursor()
        c.execute("SELECT id, kullanici_adi FROM ciftciler WHERE id = ?", (ciftci_id,))
        row = c.fetchone()
        if not row:
            conn.close()
            return jsonify({'success': False, 'error': 'Çiftçi kaydı bulunamadı.'}), 404

        cand_users = set()
        if username: cand_users.add(username)
        if bayi_kodu and bayi_kodu not in ('__YETKISIZ__', '__NONE__'): cand_users.add(bayi_kodu)

        owner = str(row[1] or "").strip()
        if not is_admin and (not owner or owner not in cand_users):
            conn.close()
            return jsonify({'success': False, 'error': 'Bu çiftçi kaydını silme yetkiniz bulunmamaktadır.'}), 403

        c.execute("DELETE FROM ciftciler WHERE id = ?", (ciftci_id,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Çiftçi rehberden silindi.'})
    except Exception as e:
        logger.error(f"api_ciftciler_sil error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@bkst_bp.route('/api/ciftciler/detay/<tc_no>', methods=['GET'])
def api_ciftciler_detay(tc_no):
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

    bayi_kodu, username = get_current_active_bayi()
    is_admin = bool(flask_session.get('is_admin'))
    tc_clean = str(tc_no).strip()

    try:
        conn = sqlite3.connect(DB_PATH, timeout=30.0)
        conn.row_factory = sqlite3.Row
        c = conn.cursor()

        cand_users = set()
        if username: cand_users.add(username)
        if bayi_kodu and bayi_kodu not in ('__YETKISIZ__', '__NONE__'): cand_users.add(bayi_kodu)

        if is_admin:
            c.execute("SELECT * FROM ciftciler WHERE tc_no = ?", (tc_clean,))
        else:
            if cand_users:
                ph = ','.join('?' for _ in cand_users)
                c.execute(f"SELECT * FROM ciftciler WHERE tc_no = ? AND (kullanici_adi IN ({ph}) OR (kullanici_adi IS NULL AND 'bayi_1' IN ({ph})))", [tc_clean] + list(cand_users) + list(cand_users))
            else:
                c.execute("SELECT * FROM ciftciler WHERE 1=0")

        row = c.fetchone()
        conn.close()
        if row:
            return jsonify({'success': True, 'bulundu': True, 'ciftci': dict(row)})
        return jsonify({'success': True, 'bulundu': False, 'ciftci': None})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@bkst_bp.route('/api/bkst/recetesiz_satis/sms_gonder', methods=['POST'])
def bkst_sms_gonder():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin') or flask_session.get('mobile_quick_login')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401
    from flask import session as flask_session
    if flask_session.get('mobile_quick_login'):
        return jsonify({'success': False, 'error': 'Yetki Sınırı: Çalışan sayım oturumuyla satış yapılamaz.'}), 403

    data = request.json or {}
    tc_no = str(data.get('tc_no', '')).strip()
    if not tc_no:
        return jsonify({'success': False, 'error': 'T.C. Kimlik veya Vergi No giriniz.'})

    farmer_name = ""
    farmer_phone = ""
    try:
        conn_f = sqlite3.connect(DB_PATH)
        c_f = conn_f.cursor()
        c_f.execute("SELECT ad_soyad, telefon FROM ciftciler WHERE tc_no = ? AND kullanici_adi = ?", (tc_no, _ciftci_owner_user()))
        row_f = c_f.fetchone()
        if row_f:
            farmer_name = row_f[0] or ""
            farmer_phone = row_f[1] or ""
        conn_f.close()
    except Exception as _ignored_err:
        logger.debug(f"Suppressed notice: {_ignored_err}")
    session, gln_guid, token2, err = get_bkst_authenticated_session()
    if err or not session:
        return jsonify({'success': False, 'error': err or 'BKST oturumu açılamadı.'})

    try:
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

        r_page = session.get('https://bkst.tarbil.gov.tr/Main/SellToProducerNonPrescribed', verify=SSL_VERIFY, timeout=(6, 15))
        token_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_page.text)
        token = token_match.group(1) if token_match else token2

        payload = {
            'IdTaxNo': tc_no,
            'PrescriptionNumber': '',
            'OperationType': 1,
            '__RequestVerificationToken': token
        }

        res = session.post('https://bkst.tarbil.gov.tr/Main/SendSmsVerificationCode', data=payload, verify=SSL_VERIFY, timeout=(6, 20))
        if res.status_code == 200:
            try:
                res_json = res.json()
            except ValueError:
                _invalidate_bkst_session_cache()
                return jsonify({'success': False, 'error': 'Bakanlık oturumu geçersiz veya yanıt okunamadı. Lütfen tekrar deneyiniz.'})
            if not isinstance(res_json, dict):
                return jsonify({'success': False, 'error': 'Bakanlık SMS yanıtı beklenen biçimde değil.'})
            if res_json.get('IsSuccess') is True:
                phone_hidden = res_json.get('MobilePhoneHidden', '') or farmer_phone
                bkst_name = (res_json.get('ProducerName') or res_json.get('FullName') or res_json.get('NameSurname') or res_json.get('UreticiAdi') or "").strip()
                if bkst_name and not farmer_name:
                    farmer_name = bkst_name

                if farmer_name:
                    try:
                        conn_f = sqlite3.connect(DB_PATH)
                        c_f = conn_f.cursor()
                        owner_u = _ciftci_owner_user()
                        c_f.execute("""INSERT INTO ciftciler (tc_no, ad_soyad, telefon, son_islem_tarihi, kullanici_adi) 
                                       VALUES (?, ?, ?, ?, ?)
                                       ON CONFLICT(tc_no, kullanici_adi) DO UPDATE SET 
                                       ad_soyad=COALESCE(NULLIF(excluded.ad_soyad, ''), ciftciler.ad_soyad),
                                       telefon=COALESCE(NULLIF(excluded.telefon, ''), ciftciler.telefon),
                                       kullanici_adi=COALESCE(NULLIF(ciftciler.kullanici_adi, ''), excluded.kullanici_adi),
                                       son_islem_tarihi=excluded.son_islem_tarihi""",
                                    (tc_no, farmer_name, phone_hidden, datetime.now().strftime('%Y-%m-%d %H:%M:%S'), owner_u))
                        conn_f.commit()
                        conn_f.close()
                    except Exception as _ignored_err:
                        logger.debug(f"Suppressed notice: {_ignored_err}")
                return jsonify({
                    'success': True,
                    'phone_hidden': phone_hidden,
                    'farmer_name': farmer_name,
                    'verification_token': res_json.get('VerificationCode', ''),
                    'message': f"📲 SMS doğrulama kodu {phone_hidden} numaralı telefona gönderildi." + (f" ({farmer_name})" if farmer_name else "")
                })
            else:
                return jsonify({'success': False, 'error': res_json.get('Message') or 'SMS gönderilemedi.'})
        else:
            return jsonify({'success': False, 'error': f"BKST Sunucu Hatası ({res.status_code})"})
    except requests.exceptions.RequestException as e:
        logger.warning(f"bkst_sms_gonder connection error: {e}")
        return jsonify({'success': False, 'error': "Bakanlık sistemine bağlanılamadı. İnternet bağlantınızı kontrol edin."})
    except Exception as e:
        logger.error(f"bkst_sms_gonder error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f"SMS Gönderme Hatası: {str(e)}"})

@bkst_bp.route('/api/bkst/recetesiz_satis/sms_dogrula', methods=['POST'])
def bkst_sms_dogrula():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin') or flask_session.get('mobile_quick_login')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401
    data = request.json or {}
    tc_no = str(data.get('tc_no', '')).strip()
    sms_code = str(data.get('sms_code', '')).strip()
    verification_token = str(data.get('verification_token', '')).strip()

    if not tc_no or not sms_code or not verification_token:
        return jsonify({'success': False, 'error': 'Eksik parametre. T.C. No ve SMS kodu gereklidir.'})

    session, gln_guid, token2, err = get_bkst_authenticated_session()
    if err or not session:
        return jsonify({'success': False, 'error': err or 'BKST oturumu açılamadı.'})

    try:
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

        r_page = session.get('https://bkst.tarbil.gov.tr/Main/SellToProducerNonPrescribed', verify=SSL_VERIFY, timeout=(6, 15))
        token_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_page.text)
        token = token_match.group(1) if token_match else token2

        payload = {
            'IdTaxNo': tc_no,
            'PrescriptionNumber': '',
            'VerificationCode': verification_token,
            'Code': sms_code,
            '__RequestVerificationToken': token
        }

        res = session.post('https://bkst.tarbil.gov.tr/Main/CheckSmsVerificationCode', data=payload, verify=SSL_VERIFY, timeout=(6, 20))
        if res.status_code == 200:
            res_str = res.text.strip().replace('"', '')
            try:
                res_json = res.json()
                if isinstance(res_json, dict):
                    if res_json.get('IsSuccess') is False or res_json.get('Result') is False:
                        return jsonify({'success': False, 'error': res_json.get('Message') or '❌ Girilen SMS doğrulama kodu geçersiz veya hatalı.'})
                    v_tok = res_json.get('VerificationCode') or res_json.get('Data') or ''
                    if not (res_json.get('IsSuccess') is True or res_json.get('Result') is True or isinstance(v_tok, str) and v_tok.strip()):
                        # Açık başarı işareti yok: doğrulanmış sayma (sahte başarı engeli)
                        return jsonify({'success': False, 'error': res_json.get('Message') or '❌ SMS doğrulaması Bakanlık tarafından onaylanmadı.'})
                    v_tok = v_tok or verification_token
                    return jsonify({
                        'success': True,
                        'verified_token': v_tok,
                        'message': '🟢 SMS doğrulaması başarıyla onaylandı!'
                    })
            except Exception as _e_ign:
                logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

            UUID_PATTERN = re.compile(r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')
            if res_str in ("00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000000"):
                return jsonify({'success': False, 'error': '❌ Girilen SMS doğrulama kodu geçersiz veya hatalı.'})
            elif UUID_PATTERN.match(res_str):
                return jsonify({
                    'success': True,
                    'verified_token': res_str,
                    'message': '🟢 SMS doğrulaması başarıyla onaylandı!'
                })
            else:
                return jsonify({'success': False, 'error': f"❌ SMS doğrulaması başarısız: {res_str}"})
        else:
            return jsonify({'success': False, 'error': f"BKST Sunucu Hatası ({res.status_code})"})
    except requests.exceptions.RequestException as e:
        logger.warning(f"bkst_sms_dogrula connection error: {e}")
        return jsonify({'success': False, 'error': "Bakanlık sistemine bağlanılamadı. İnternet bağlantınızı kontrol edin."})
    except Exception as e:
        logger.error(f"bkst_sms_dogrula error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f"Doğrulama hatası: {str(e)}"})

@bkst_bp.route('/api/bkst/parseller', methods=['POST'])
def bkst_parseller():
    """
    Çiftçinin ÇKS / TÜKAS / KOBUKS parsel kayıtlarını Bakanlık BKST sisteminden çeker.
    """
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin') or flask_session.get('mobile_quick_login')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

    data = request.json or {}
    tc_no = str(data.get('tc_no', '')).strip()
    verification_token = str(data.get('verification_token', '')).strip()
    parsel_tipi = str(data.get('parsel_tipi', 'cks')).strip().lower()

    if not tc_no or not verification_token:
        return jsonify({'success': False, 'error': 'T.C. No ve SMS Doğrulama tokenı gereklidir.'})

    session, gln_guid, token2, err = get_bkst_authenticated_session()
    if err or not session:
        return jsonify({'success': False, 'error': err or 'BKST oturumu açılamadı.'})

    try:
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

        action_urls = {
            'cks': 'https://bkst.tarbil.gov.tr/Main/GetParcelList',
            'tukas': 'https://bkst.tarbil.gov.tr/Main/GetParcelListTKS',
            'kobuks': 'https://bkst.tarbil.gov.tr/Main/GetParcelListKBS'
        }
        r_page = session.get('https://bkst.tarbil.gov.tr/Main/SellToProducerNonPrescribed', verify=SSL_VERIFY, timeout=(6, 15))
        token_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_page.text)
        token = token_match.group(1) if token_match else token2
        url = action_urls.get(parsel_tipi, action_urls['cks'])

        payload = {
            'IdTaxNo': tc_no,
            'VerificationCode': verification_token,
            '__RequestVerificationToken': token
        }
        logger.info(f"BKST Parsel Sorgulanıyor: url={url}, tc={tc_no}, tip={parsel_tipi}")
        res = session.post(url, data=payload, verify=SSL_VERIFY, timeout=(6, 20))
        logger.info(f"BKST Parsel Yanıtı: status={res.status_code}, content_preview={res.text[:300]}")
        if res.status_code == 200:
            try:
                parseller = res.json()
                p_list = []
                if isinstance(parseller, list):
                    p_list = parseller
                elif isinstance(parseller, dict):
                    p_list = parseller.get('Data') or parseller.get('data') or parseller.get('Items') or []
                
                producer_from_parcels = ""
                for p in p_list:
                    if isinstance(p, dict):
                        p_name = (p.get('ProducerName') or p.get('FullName') or p.get('ProducerTitle') or p.get('OwnerName') or p.get('UreticiAdi') or "").strip()
                        if p_name:
                            producer_from_parcels = p_name
                            break

                if producer_from_parcels:
                    try:
                        conn_f = sqlite3.connect(DB_PATH)
                        c_f = conn_f.cursor()
                        owner_u2 = _ciftci_owner_user()
                        c_f.execute("""INSERT INTO ciftciler (tc_no, ad_soyad, son_islem_tarihi, kullanici_adi) 
                                       VALUES (?, ?, ?, ?)
                                       ON CONFLICT(tc_no, kullanici_adi) DO UPDATE SET 
                                       ad_soyad=COALESCE(NULLIF(excluded.ad_soyad, ''), ciftciler.ad_soyad),
                                       kullanici_adi=COALESCE(NULLIF(ciftciler.kullanici_adi, ''), excluded.kullanici_adi),
                                       son_islem_tarihi=excluded.son_islem_tarihi""",
                                    (tc_no, producer_from_parcels, datetime.now().strftime('%Y-%m-%d %H:%M:%S'), owner_u2))
                        conn_f.commit()
                        conn_f.close()
                    except Exception as _ignored_err:
                        logger.debug(f"Suppressed notice: {_ignored_err}")
                return jsonify({'success': True, 'parseller': p_list, 'toplam': len(p_list), 'ciftci_adi': producer_from_parcels})
            except Exception as json_err:
                logger.warning(f"BKST parsel JSON ayrıştırma uyarısı: {json_err}, ham veri: {res.text[:300]}")
                return jsonify({'success': False, 'error': 'Bakanlık yanıtı okunamadı veya sunucu hatası oluştu.'})
        else:
            return jsonify({'success': False, 'error': f"BKST Sunucu Hatası ({res.status_code})"})
    except requests.exceptions.RequestException as e:
        logger.warning(f"bkst_parseller connection error: {e}")
        return jsonify({'success': False, 'error': "Bakanlık sistemine bağlanılamadı. İnternet bağlantınızı kontrol edin."})
    except Exception as e:
        logger.error(f"bkst_parseller error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f"Parsel sorgulama hatası: {str(e)}"})

@bkst_bp.route('/api/bkst/server_filtering/bitki', methods=['POST'])
def bkst_filter_bitki():
    """
    Bakanlıktan seçili ürün grubu için (örn. 'BUĞDAY') bitki listesini çeker.
    """
    data = request.json or {}
    grup_adi = str(data.get('grup_adi', '')).strip()

    session, _, _, err = get_bkst_authenticated_session()
    if err or not session:
        return jsonify({'success': False, 'error': err or 'BKST oturumu açılamadı.'})

    try:
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        res = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetUrun', data={'grupAdi': grup_adi, 'text': ''}, verify=SSL_VERIFY, timeout=(6, 15))
        if res.status_code == 200:
            return jsonify({'success': True, 'data': res.json()})
        return jsonify({'success': False, 'error': f'BKST HTTP {res.status_code}'})
    except requests.exceptions.RequestException as e:
        logger.warning(f"bkst_filter_bitki connection error: {e}")
        return jsonify({'success': False, 'error': "Bakanlık sistemine bağlanılamadı. İnternet bağlantınızı kontrol edin."})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@bkst_bp.route('/api/bkst/server_filtering/zararli', methods=['POST'])
def bkst_filter_zararli():
    """
    Bakanlıktan bitkiNo için hedef zararlıları çeker.
    """
    data = request.json or {}
    bitki_no = str(data.get('bitki_no', '')).strip()

    session, _, _, err = get_bkst_authenticated_session()
    if err or not session:
        return jsonify({'success': False, 'error': err or 'BKST oturumu açılamadı.'})

    try:
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        res = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetZararli', data={'bitkiNo': bitki_no, 'text': ''}, verify=SSL_VERIFY, timeout=(6, 15))
        if res.status_code == 200:
            return jsonify({'success': True, 'data': res.json()})
        return jsonify({'success': False, 'error': f'BKST HTTP {res.status_code}'})
    except requests.exceptions.RequestException as e:
        logger.warning(f"bkst_filter_zararli connection error: {e}")
        return jsonify({'success': False, 'error': "Bakanlık sistemine bağlanılamadı. İnternet bağlantınızı kontrol edin."})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@bkst_bp.route('/api/bkst/server_filtering/bku', methods=['POST'])
def bkst_filter_bku():
    """
    Bakanlıktan bitkiNo ve zararliNo için ruhsatlı BKU ürünlerini çeker.
    """
    data = request.json or {}
    bitki_no = str(data.get('bitki_no', '')).strip()
    zararli_no = str(data.get('zararli_no', '')).strip()

    session, _, _, err = get_bkst_authenticated_session()
    if err or not session:
        return jsonify({'success': False, 'error': err or 'BKST oturumu açılamadı.'})

    try:
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        res = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetBitkiBKUYeni', data={'bitkiNo': bitki_no, 'zararliNo': zararli_no, 'text': ''}, verify=SSL_VERIFY, timeout=(6, 15))
        if res.status_code == 200:
            return jsonify({'success': True, 'data': res.json()})
        return jsonify({'success': False, 'error': f'BKST HTTP {res.status_code}'})
    except requests.exceptions.RequestException as e:
        logger.warning(f"bkst_filter_bku connection error: {e}")
        return jsonify({'success': False, 'error': "Bakanlık sistemine bağlanılamadı. İnternet bağlantınızı kontrol edin."})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})




# ── BAYİYE ÇIKIŞ İŞLEMLERİ (CHECKOUT NOTIFICATION / TO DEALER) ───────────────────
@bkst_bp.route('/api/bkst/bayiye_cikis/coz', methods=['POST'])
def bkst_bayiye_cikis_coz():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401
    """
    Okutulan karekod, koli veya palet etiketini otomatik algilar.
    Kullaniciya paket tipi sormaz. Palet/Koli ise tum kutulari genisletir.
    """
    data = request.json or {}
    barcode = str(data.get('barcode') or data.get('raw_barcode') or data.get('karekod') or '').strip()
    if not barcode:
        return jsonify({'success': False, 'error': 'Karekod veya barkod bos olamaz.'}), 400

    from flask import session as flask_session
    bayi_kodu = flask_session.get('active_bayi_kodu') or get_system_setting("active_bayi_kodu", "")
    address_id = flask_session.get('active_adres_id') or get_system_setting("bkst_adres_id", "")

    try:
        from services.carrier_detector import detect_and_resolve_carrier
        res = detect_and_resolve_carrier(barcode, bayi_kodu=bayi_kodu, address_id=address_id)
        if not res.get('success'):
            return jsonify(res)

        # 🛡️ DEPODA STOK DENETİMİ (Depoda Olmayan Ürün Bayiye Satılamaz)
        is_test_dealer = False
        try:
            with sqlite3.connect(DB_PATH, timeout=3.0) as conn_chk:
                r_t = conn_chk.execute("SELECT test_modu FROM bayiler WHERE bayi_kodu = ?", (bayi_kodu,)).fetchone()
                if (r_t and r_t[0] == 1) or bayi_kodu in ('bayi_test', 'test_bayi_aktif') or current_app.testing:
                    is_test_dealer = True
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

        if not is_test_dealer and res.get('items'):
            c_u, _, _, _ = read_bkst_credentials()
            with sqlite3.connect(DB_PATH, timeout=3.0) as conn_stk:
                c_stk = conn_stk.cursor()
                depo_cnt = c_stk.execute("SELECT COUNT(1) FROM bkst_depo_verileri WHERE kullanici_adi = ? OR kullanici_adi = ?", (bayi_kodu, c_u)).fetchone()[0]
                if depo_cnt > 0:
                    for itm in res.get('items', []):
                        hk = itm.get('karekod') or ''
                        gtin = itm.get('gtin') or itm.get('barkod') or ''
                        seri = itm.get('seri_no') or ''
                        row_found = c_stk.execute("""
                            SELECT 1 FROM bkst_depo_verileri 
                            WHERE (kullanici_adi = ? OR kullanici_adi = ?) 
                              AND ((gtin = ? AND seri_no = ?) OR tam_karekod = ?) 
                            LIMIT 1
                        """, (bayi_kodu, c_u, gtin, seri, hk)).fetchone()
                        if not row_found:
                            u_adi = itm.get('urun_adi') or itm.get('name') or gtin or 'Bilinmeyen Ürün'
                            return jsonify({
                                'success': False,
                                'error': f"⛔ Bu ürün ({u_adi}) deponuzdaki stoklarda bulunmamaktadır! Deponuzda olmayan ürünün bayiye çıkışı yapılamaz.",
                                'not_in_stock': True
                            }), 400

        return jsonify(res)
    except Exception as e:
        logger.error(f"Carrier detect error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f"Tasiyici cozumlenemedi: {e}"}), 500


@bkst_bp.route('/api/bkst/firmalar', methods=['GET', 'POST'])
@bkst_bp.route('/api/bkst/bayiye_cikis/firmalar', methods=['GET', 'POST'])
def bkst_bayiye_cikis_firmalar():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401
    """
    Bakanlık BKST (/Partial/GetFirmList) üzerinden alıcı bayi ve firmaları canlı arar.
    Dış ağ erişimi olmadığında veya test bayilerinde yerel SQLite fallback'i sağlar.
    """
    q = str(request.args.get('query') or (request.json.get('query') if request.is_json and request.json else '') or '').strip()
    firmalar = []

    # 1. Bakanlık Canlı BKST Arama Motoru
    try:
        from services.bkst_service import get_bkst_authenticated_session
        session, gln_guid, token2, err = get_bkst_authenticated_session()
        if session:
            is_gln = q.isdigit() and len(q) == 13
            is_tax = q.isdigit() and len(q) in (10, 11)
            firm_payload = {
                "CompanyTitle": "" if (is_gln or is_tax) else q,
                "Gln_Pn": q if is_gln else "",
                "IdTaxNo": q if is_tax else ""
            }
            resp = session.post(
                "https://bkst.tarbil.gov.tr/Partial/GetFirmList",
                data=firm_payload,
                headers={'X-Requested-With': 'XMLHttpRequest', 'User-Agent': 'Mozilla/5.0'},
                timeout=5.0,
                verify=SSL_VERIFY
            )
            if resp.status_code == 200:
                f_data = resp.json()
                items_list = f_data.get('Data') or f_data.get('data') or []
                if isinstance(items_list, list) and items_list:
                    for f_item in items_list:
                        gln = str(f_item.get('Gln_Pn') or '').strip()
                        title = str(f_item.get('CompanyTitle') or f_item.get('Ad') or '').strip()
                        city = str(f_item.get('CompanyAddressCityId') or f_item.get('CityName') or '').strip()
                        town = str(f_item.get('CompanyAddressTownId') or f_item.get('TownName') or '').strip()
                        firmalar.append({
                            'id': f_item.get('StockCompanyAddressId') or gln,
                            'bayi_kodu': gln,
                            'bayi_adi': title,
                            'gln_no': gln,
                            'il': city,
                            'ilce': town,
                            'adres': f_item.get('CompanyAddress') or f_item.get('AddressDetail') or ''
                        })
                    if firmalar:
                        return jsonify({'success': True, 'firmalar': firmalar, 'kaynak': 'BKST_CANLI'})
    except Exception as e_bkst:
        logger.debug(f"BKST GetFirmList search notice: {e_bkst}")

    # 2. Yerel Veritabanı Fallback
    try:
        conn = sqlite3.connect(DB_PATH, timeout=5.0)
        c = conn.cursor()
        if q:
            term = f"%{q}%"
            c.execute("""
                SELECT id, bayi_kodu, bayi_adi, gln_no, il, ilce
                FROM bayiler
                WHERE durum = 'AKTIF' AND (bayi_adi LIKE ? OR gln_no LIKE ? OR bayi_kodu LIKE ? OR il LIKE ?)
                ORDER BY bayi_adi ASC LIMIT 50
            """, (term, term, term, term))
        else:
            c.execute("""
                SELECT id, bayi_kodu, bayi_adi, gln_no, il, ilce
                FROM bayiler
                WHERE durum = 'AKTIF'
                ORDER BY bayi_adi ASC LIMIT 50
            """)
        rows = c.fetchall()
        conn.close()

        for r in rows:
            firmalar.append({
                'id': r[0],
                'bayi_kodu': r[1],
                'bayi_adi': r[2],
                'gln_no': r[3],
                'il': r[4] or '',
                'ilce': r[5] or ''
            })
        return jsonify({'success': True, 'firmalar': firmalar})
    except Exception as e:
        logger.error(f"Firm list query error: {e}")
        return jsonify({'success': False, 'error': str(e), 'firmalar': []}), 500


@bkst_bp.route('/api/bkst/bayiye_cikis/gonder', methods=['POST'])
def bkst_bayiye_cikis_gonder():
    """
    Bayiye cikis bildirimini Bakanlik BKST sistemine (MakeCheckOutNotification) resmi olarak iletir.
    Kesinlikle sahte veya simüle onay verilmez; Bakanlık onaylamazsa işlem başarısız döner.
    """
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Lütfen oturum açın.'}), 401

    data = request.json or {}
    items = data.get('items', [])
    if not items:
        return jsonify({'success': False, 'error': 'Lütfen en az bir ürün karekodu ekleyiniz.'}), 400

    op_type = str(data.get('operation_type', '1')).strip()
    doc_no = str(data.get('document_no', '')).strip()
    doc_date = str(data.get('document_date', '')).strip() or datetime.now().strftime('%d.%m.%Y')
    receiver_gln = str(data.get('receiver_gln', '')).strip()
    receiver_firm = str(data.get('receiver_firm_name', '')).strip()
    desc = str(data.get('description', '')).strip()
    deactivation_cause = str(data.get('deactivation_cause', '')).strip()
    return_cause = str(data.get('return_cause', '')).strip()

    bayi_kodu = flask_session.get('active_bayi_kodu') or get_system_setting("active_bayi_kodu", "bayi_1")

    from services.bkst_service import BKSTService
    service = BKSTService.get_instance()
    reason_code = deactivation_cause if op_type == '5' else return_cause
    success, msg, sent_count = service.send_checkout_notification(
        operation_type=op_type,
        document_no=doc_no,
        document_date=doc_date,
        receiver_gln=receiver_gln,
        items=items,
        description=f"{receiver_firm} - {desc}".strip(" -"),
        reason_type=reason_code,
        username=bayi_kodu
    )

    if not success:
        return jsonify({'success': False, 'error': msg, 'message': msg}), 400

    try:
        from workers.sync_worker import sync_pending_records_to_server
        sync_pending_records_to_server()
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign)

    op_names = {
        '1': 'Satış (Bayi)',
        '2': 'İade',
        '3': 'İhracat',
        '4': 'Depolar Arası Transfer',
        '5': 'Deaktivasyon'
    }
    op_label = op_names.get(op_type, 'Bayiye Çıkış')

    return jsonify({
        'success': True,
        'message': msg,
        'count': sent_count,
        'document_no': doc_no,
        'operation_type': op_label
    })



def format_bkst_date(val):
    if not val:
        return '-'
    val_str = str(val).strip()
    if '/Date(' in val_str:
        try:
            m = re.search(r'\d+', val_str)
            if m:
                ts = int(m.group(0)) / 1000.0
                dt = datetime.fromtimestamp(ts)
                if dt.hour == 0 and dt.minute == 0:
                    return dt.strftime('%d.%m.%Y')
                return dt.strftime('%d.%m.%Y %H:%M')
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    if 'T' in val_str:
        try:
            dt = datetime.fromisoformat(val_str.replace('Z', '+00:00'))
            if dt.hour == 0 and dt.minute == 0:
                return dt.strftime('%d.%m.%Y')
            return dt.strftime('%d.%m.%Y %H:%M')
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    if val_str.endswith(' 00:00') or val_str.endswith(' 00:00:00'):
        return re.sub(r'[\sT]+00:00(?::00)?.*$', '', val_str)
    return val_str


@bkst_bp.route('/api/bkst/cikis_bildirimleri', methods=['GET', 'POST'])
def bkst_cikis_bildirimleri():
    """
    Bakanlık BKST (/Main/GetNotificationList) üzerinden SATIS, SATISIPTAL, IADE
    bildirimlerini canlı çeker. Sayfa her açıldığında Bakanlıktan anında güncellenir.
    Yerel veritabanı kayıtları bu listeye KARIŞTIRILMAZ.
    """
    from flask import session as flask_session
    bayi_kodu, username = get_current_active_bayi()
    if not bayi_kodu or bayi_kodu in ('__YETKISIZ__', '__NONE__'):
        if not flask_session.get('is_admin'):
            return jsonify({'success': False, 'error': 'Yetkisiz erişim.', 'bildirimler': []}), 401

    notif_type_filter = request.args.get('type') or (request.json.get('type') if request.is_json and request.json else '') or ''
    bildirimler = []

    # 1. Bakanlık Canlı BKST Oturumu Üzerinden Bildirimleri Çek
    try:
        from services.bkst_service import get_bkst_authenticated_session
        session, gln_guid, token2, err = get_bkst_authenticated_session()
        if not (session and gln_guid):
            return jsonify({'success': False, 'error': f'Bakanlık oturumu açılamadı: {err or "Yetkilendirme başarısız"}'}), 502

        if session and gln_guid:
            # Token'ı NotificationList sayfasından al
            try:
                r_page = session.get("https://bkst.tarbil.gov.tr/Main/NotificationList", verify=SSL_VERIFY, timeout=(5, 10))
                token_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_page.text)
                if token_match:
                    token2 = token_match.group(1)
            except Exception as _e_tok:
                logger.debug(f"NotificationList token error: {_e_tok}")

            # Bildirim türleri: SATIS, SATISIPTAL, IADE, TRANSFER, DEAKTIVASYON
            query_types = [notif_type_filter] if notif_type_filter else [""]
            for n_type in query_types:
                try:
                    # Bakanlık her sayfada en fazla 100 bildirim döndürür.
                    # Tümünü çekebilmek için sayfaları ardışık tarayıp topluyoruz.
                    bkst_page = 1
                    bkst_page_size = 100
                    max_pages = 10  # Güvenlik sınırı: en fazla 1000 bildirim
                    while bkst_page <= max_pages:
                        p_data = {
                            "CompanyAddressId": gln_guid,
                            "ReceiverGln": "",
                            "DocumentNo": "",
                            "StartDate": "",
                            "EndDate": "",
                            "NotificationType": n_type,
                            "page": bkst_page,
                            "pageSize": bkst_page_size,
                            "__RequestVerificationToken": token2 or ""
                        }
                        resp = session.post(
                            "https://bkst.tarbil.gov.tr/Main/GetNotificationList",
                            data=p_data,
                            headers={'X-Requested-With': 'XMLHttpRequest', 'User-Agent': 'Mozilla/5.0'},
                            timeout=12.0,
                            verify=SSL_VERIFY
                        )
                        if resp.status_code != 200:
                            return jsonify({'success': False, 'error': f'Bakanlık bildirim servisi hata verdi (HTTP {resp.status_code})'}), 502

                        res_json = resp.json()
                        items = res_json if isinstance(res_json, list) else (res_json.get('Data') or res_json.get('data') or [])
                        if not isinstance(items, list) or len(items) == 0:
                            break

                        for itm in items:
                                op_text = str(itm.get('OPERATION') or n_type or '').upper()
                                if 'SATISIPTAL' in op_text: op_label = '⚠️ Satış İptali'
                                elif 'MALALIM' in op_text: op_label = '📥 Mal Alım Bildirimi'
                                elif 'SATIS' in op_text: op_label = '🌾 Satış Bildirimi'
                                elif 'IADE' in op_text: op_label = '🔄 İade Bildirimi'
                                elif 'TRANSFER' in op_text: op_label = '📦 Depo Transferi'
                                elif 'DEAKTIVASYON' in op_text: op_label = '🚫 Deaktivasyon'
                                else: op_label = op_text or '🌾 Satış Bildirimi'

                                bildirimler.append({
                                    'header_id': itm.get('HEADERID') or itm.get('HeaderId') or itm.get('Id') or '',
                                    'tarih': format_bkst_date(itm.get('OPERATIONDATE') or itm.get('WAYBILLDATE') or itm.get('OperationDate') or ''),
                                    'belge_no': itm.get('WAYBILLNUMBER') or itm.get('DocumentNo') or '-',
                                    'belge_tarihi': format_bkst_date(itm.get('WAYBILLDATE') or itm.get('DocumentDate') or '-'),
                                    'alici': itm.get('CompanyTitle') or itm.get('RECEIVER') or 'Çiftçi / Bayi',
                                    'alici_gln': itm.get('RECEIVER') or '',
                                    'islem_turu': op_label,
                                    'raw_operation': op_text,
                                    'durum': itm.get('HEADERSTATE') or itm.get('HeaderState') or 'Onaylandı',
                                    'kutu_sayisi': itm.get('PRODUCTCOUNT') or itm.get('ProductCount') or 1,
                                    'kaynak': 'BAKANLIK_CANLI'
                                })

                        # Sonraki sayfa kontrolü: eğer gelen kayıt sayısı < pageSize ise son sayfadayız
                        bkst_total = 0
                        if isinstance(res_json, dict):
                            bkst_total = res_json.get('Total') or res_json.get('total') or 0
                        if len(items) < bkst_page_size:
                            break  # Son sayfa
                        if bkst_total > 0 and (bkst_page * bkst_page_size) >= bkst_total:
                            break  # Toplam kayıt sayısına ulaşıldı
                        bkst_page += 1

                except Exception as _e_type:
                    logger.error(f"Type {n_type} pull error: {_e_type}", exc_info=True)
                    return jsonify({'success': False, 'error': f'Bakanlık bildirimleri alınamadı: {_e_type}'}), 502
    except Exception as e_bkst:
        logger.error(f"BKST GetNotificationList error: {e_bkst}", exc_info=True)
        return jsonify({'success': False, 'error': f'Bakanlık bildirimleri alınamadı: {e_bkst}'}), 502

    return jsonify({'success': True, 'bildirimler': bildirimler, 'total': len(bildirimler), 'kaynak': 'BAKANLIK_CANLI'})


@bkst_bp.route('/api/bkst/cikis_bildirimi_detay/<header_id>', methods=['GET', 'POST'])
def bkst_cikis_bildirimi_detay(header_id):
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401
    """
    Bakanlık BKST (/Main/GetNotificationDetailList) üzerinden seçilen çıkış bildiriminin
    içindeki tüm ürün ve karekod detaylarını getirir.
    """
    detaylar = []
    try:
        from services.bkst_service import get_bkst_authenticated_session
        session, gln_guid, token2, err = get_bkst_authenticated_session()
        if not (session and gln_guid):
            return jsonify({'success': False, 'error': f'Bakanlık oturumu açılamadı: {err or "Yetkilendirme başarısız"}'}), 502

        # Token'ı NotificationList veya ReceivedNotificationList sayfasından garantiye al
        try:
            r_tok = session.get("https://bkst.tarbil.gov.tr/Main/NotificationList", verify=SSL_VERIFY, timeout=(4, 8))
            m_tok = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_tok.text)
            if m_tok:
                token2 = m_tok.group(1)
        except Exception as _e_tok:
            logger.debug(f"Detay token notice: {_e_tok}")

        resp = session.post(
            "https://bkst.tarbil.gov.tr/Main/GetNotificationDetailList",
            data={"CompanyAddressId": gln_guid, "HeaderId": header_id, "__RequestVerificationToken": token2 or ""},
            headers={'X-Requested-With': 'XMLHttpRequest', 'User-Agent': 'Mozilla/5.0'},
            timeout=(5, 12),
            verify=SSL_VERIFY
        )
        if resp.status_code == 200:
            try:
                d_json = resp.json()
            except Exception as _e_json:
                logger.error(f"BKST detail response JSON parse error: {_e_json}", exc_info=True)
                return jsonify({'success': False, 'error': f'Bakanlık detay yanıtı ayrıştırılamadı (Geçersiz JSON): {_e_json}'}), 502

            if isinstance(d_json, list):
                raw_items = d_json
            elif isinstance(d_json, dict):
                raw_items = d_json.get('Data') or d_json.get('data') or d_json.get('items') or []
            else:
                raw_items = []

            if isinstance(raw_items, list):
                for itm in raw_items:
                    detaylar.append({
                        'karekod': itm.get('KAREKOD') or itm.get('Barcode') or '',
                        'barkod': itm.get('BARCODE') or itm.get('Gtin') or '',
                        'urun_adi': itm.get('STOCKNAME') or itm.get('ProductName') or 'BKÜ İlaç',
                        'seri_no': itm.get('SERIALNUMBER') or itm.get('SerialNo') or '',
                        'parti_no': itm.get('LOTNUMBER') or itm.get('LotNo') or '',
                        'skt': itm.get('SKT') or itm.get('ExpDate') or '',
                        'palet_no': itm.get('CARRIERLABEL1') or '',
                        'koli_no': itm.get('CARRIERLABEL2') or ''
                    })
                return jsonify({'success': True, 'detaylar': detaylar, 'items': detaylar, 'total': len(detaylar)})
        else:
            return jsonify({'success': False, 'error': f'Bakanlık detay servisi hata verdi (HTTP {resp.status_code})'}), 502
    except Exception as e_det:
        logger.error(f"BKST GetNotificationDetailList error: {e_det}", exc_info=True)
        return jsonify({'success': False, 'error': f'Bildirim detayları alınamadı: {e_det}'}), 502

    return jsonify({'success': True, 'detaylar': detaylar, 'items': detaylar, 'total': len(detaylar)})

