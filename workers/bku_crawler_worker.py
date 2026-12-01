# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - BKU TARAMA VE ESLESTIRME ISCISI (BKU CRAWLER WORKER)
Bakanlik universel katalog taramasi ve on bellek olusturma.
"""
import os
import sys
import time
import json
import re
from datetime import datetime
import logging
import threading
import sqlite3
import requests

from core.constants import DB_PATH
from data.crop_plants import PREDEFINED_CROP_SUB_PLANTS
from services.bkst_service import get_bkst_authenticated_session
from services.bku_engine import (
    _infer_crop_group_from_plant_name,
    resolve_dynamic_bku_and_pest,
    probe_and_verify_bku_registration,
    save_bku_route_to_db,
    _merge_bku_rehber_rows,
    _push_bku_route_to_central_pool_async,
    _tr_norm,
    get_sub_plants_for_crop,
    _pull_bku_pool_from_server_or_cloud,
    seed_bku_knowledge_base
)

logger = logging.getLogger("qr_compare.bku_crawler")

def _get_app_symbol(name, fallback=None):
    app_m = sys.modules.get('app')
    if app_m and hasattr(app_m, name):
        return getattr(app_m, name)
    try:
        import app
        return getattr(app, name, fallback)
    except Exception:
        return fallback

get_system_setting = lambda *a, **kw: _get_app_symbol('get_system_setting')(*a, **kw)
set_system_setting = lambda *a, **kw: _get_app_symbol('set_system_setting')(*a, **kw)
_is_server_host = lambda *a, **kw: _get_app_symbol('_is_server_host')(*a, **kw)
ensure_db_schema = lambda *a, **kw: _get_app_symbol('ensure_db_schema')(*a, **kw)

SSL_VERIFY = True
_bku_universal_scan_lock = threading.Lock()
_bku_universal_scan_running = False
_bku_scan_stop_requested = False
_bku_scan_live_status = {
    'running': False,
    'current_plant': '',
    'current_plant_no': '',
    'current_index': 0,
    'total_plants': 0,
    'current_pest': '',
    'current_pest_index': 0,
    'total_pests': 0,
    'found_routes': 0,
    'percent': 0,
    'status_text': 'Hazır'
}

def is_bku_scan_running() -> bool:
    global _bku_universal_scan_running
    if _bku_universal_scan_running:
        return True
    try:
        import threading
        for t in threading.enumerate():
            if t.name in ("ManualUniversalBKUCrawler", "ActiveUniversalCrawler") and t.is_alive():
                return True
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    return False

def run_server_universal_ministry_catalog_scan(max_plants_per_session=45, force_full=False):
    """
    MERKEZ SUNUCU EVRENSEL BAKANLIK YOL HARİTASI TARAYICISI:
    Tek bir bayinin deposuna (bkst_depo_verileri) bağlı KALMADAN, doğrudan Bakanlığın (BKST)
    canlı sistemindeki TÜM MAHSULLERİ (Bitkileri), her mahsulün TÜM ZARARLILARINI ve o zararlılara
    ruhsatlı TÜM İLAÇLARI (BKU), resmi dozajlarını ve etken maddelerini tarayıp merkezi yol haritasını çıkarır.
    """
    global _bku_universal_scan_running, _bku_scan_stop_requested, _bku_scan_live_status
    if not _is_server_host() and not force_full:
        return 0

    with _bku_universal_scan_lock:
        if _bku_universal_scan_running:
            logger.info("🌙 [Merkez Evrensel Bakanlık Tarayıcısı] Tarama zaten arka planda aktif olarak çalışıyor.")
            return 0
        _bku_universal_scan_running = True
        _bku_scan_stop_requested = False

    try:
        session, _, _, err = get_bkst_authenticated_session()
        if err or not session:
            err_msg = str(err or 'Aktif BKST oturumu bulunamadı')
            logger.warning(f"🌙 [Merkez Evrensel Bakanlık Tarayıcısı] BKST oturumu açılamadı: {err_msg}")
            _bku_scan_live_status['running'] = False
            _bku_scan_live_status['status_text'] = f"Bakanlık oturumu açılamadı: {err_msg}"
            _bku_scan_live_status['error'] = err_msg
            set_system_setting('bku_scan_live_status', json.dumps(_bku_scan_live_status, ensure_ascii=False))
            return 0

        logger.info("🌙 [Merkez Evrensel Bakanlık Tarayıcısı] Tüm mahsul, zararlı ve ilaçlar için Bakanlık yol haritası taraması başlatıldı...")
        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        set_system_setting('last_nightly_bku_scan_ts', now_str)

        _bku_scan_live_status['running'] = True
        _bku_scan_live_status['error'] = ''
        _bku_scan_live_status['status_text'] = 'Bakanlıktan tüm mahsuller ve bitkiler çekiliyor...'
        set_system_setting('bku_scan_live_status', json.dumps(_bku_scan_live_status, ensure_ascii=False))

        # 1. Bakanlıktan TÜM BİTKİLERİ (Mahsulleri) çek
        all_plants_dict = {}
        try:
            r_b = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetBitki',
                               data={'text': ''}, verify=SSL_VERIFY, timeout=(6, 20))
            if r_b.status_code == 200 and isinstance(r_b.json(), list):
                for item in r_b.json():
                    val = str(item.get('Value') or '').strip()
                    txt = str(item.get('Text') or '').strip()
                    if val and val not in ('-2', '0', '') and txt:
                        all_plants_dict[val] = txt
        except Exception as e_gb:
            logger.debug(f"Universal scan GetBitki notice: {e_gb}")

        # Eğer boş arama Bakanlık tarafından sayfalanmışsa (tüm listeyi döndürmediyse) Türkçe harflerle tamamla
        if len(all_plants_dict) < 150:
            for ch in ('A', 'E', 'I', 'İ', 'O', 'Ö', 'U', 'Ü', 'B', 'C', 'D', 'F', 'K', 'M', 'P', 'S', 'T', 'Y', 'Z'):
                try:
                    r_ch = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetBitki',
                                        data={'text': ch}, verify=SSL_VERIFY, timeout=(4, 12))
                    if r_ch.status_code == 200 and isinstance(r_ch.json(), list):
                        for item in r_ch.json():
                            val = str(item.get('Value') or '').strip()
                            txt = str(item.get('Text') or '').strip()
                            if val and val not in ('-2', '0', '') and txt:
                                all_plants_dict[val] = txt
                except Exception as e_scan_ch:
                    logger.debug(f"BKST harf filtreleme sorgusu bildirimi ({ch}): {e_scan_ch}")

        # Bilinen tüm alt bitki tanımlarını ekle
        for _, sp_list in PREDEFINED_CROP_SUB_PLANTS.items():
            for sp in sp_list:
                sp_id = str(sp.get('id') or '').strip()
                sp_name = str(sp.get('name') or '').strip()
                if sp_id and sp_name and sp_id not in all_plants_dict:
                    all_plants_dict[sp_id] = sp_name

        # Yerel veritabanında daha önce kaydedilmiş olan bitkileri de ekle
        try:
            with sqlite3.connect(DB_PATH, timeout=5.0) as conn_p:
                cp = conn_p.cursor()
                cp.execute("SELECT DISTINCT bitki_no, bitki_adi FROM bkst_ilac_rehberi WHERE bitki_no IS NOT NULL AND bitki_no != ''")
                for r_p in cp.fetchall():
                    p_id = str(r_p[0] or '').strip()
                    p_txt = str(r_p[1] or '').strip()
                    if p_id and p_txt and p_id not in all_plants_dict:
                        all_plants_dict[p_id] = p_txt
        except Exception as e_p_db:
            logger.debug(f"BKST local plants db fallback notice: {e_p_db}")

        if not all_plants_dict:
            _bku_scan_live_status['running'] = False
            _bku_scan_live_status['status_text'] = 'Bitki listesi alınamadı'
            _bku_scan_live_status['error'] = 'Bakanlıktan veya yerel veritabanından bitki listesi alınamadı.'
            set_system_setting('bku_scan_live_status', json.dumps(_bku_scan_live_status, ensure_ascii=False))
            return 0

        # Öncelikli Bitkiler: Kültür Bitkileri (272), Fındık (71, 473), Ekili Olmayan Alanlar (288), Buğday (1), Arpa (2), Mısır (8), Domates (25), Elma (28) vb.
        PRIORITY_PLANTS = ['272', '71', '473', '288', '1', '2', '8', '25', '28', '10', '11', '12', '14', '15', '21', '24', '30', '32', '35', '38', '40']

        def _plant_sort_prio(pid):
            pid_s = str(pid).strip()
            if pid_s in PRIORITY_PLANTS:
                return (0, PRIORITY_PLANTS.index(pid_s))
            return (1, int(pid_s) if pid_s.isdigit() else 999999)

        sorted_plant_ids = sorted(all_plants_dict.keys(), key=_plant_sort_prio)
        total_all_plants = len(sorted_plant_ids)
        cursor_idx = int(get_system_setting('bku_universal_scan_cursor', '0') or 0)
        if cursor_idx >= total_all_plants or cursor_idx < 0:
            cursor_idx = 0
            set_system_setting('bku_universal_scan_cursor', '0')

        if force_full:
            plants_to_scan = sorted_plant_ids
        else:
            plants_to_scan = sorted_plant_ids[cursor_idx : cursor_idx + max_plants_per_session]

        formulation_memo = {}
        total_saved = 0

        for idx_offset, b_id in enumerate(plants_to_scan):
            if _bku_scan_stop_requested:
                logger.info("⏹️ [Merkez Evrensel Bakanlık Tarayıcısı] Yönetici isteği üzerine tarama güvenle durduruldu.")
                _bku_scan_live_status['running'] = False
                _bku_scan_live_status['status_text'] = f"Duraklatıldı (Bitki {min(cursor_idx + idx_offset + 1, total_all_plants)}/{total_all_plants})"
                set_system_setting('bku_scan_live_status', json.dumps(_bku_scan_live_status, ensure_ascii=False))
                break

            # Gece taraması ise ve saat 06:00'yı geçtiyse mesai saatine sarkmamak için dur
            if not force_full and datetime.now().hour >= 6:
                logger.info("🌙 [Merkez Evrensel Bakanlık Tarayıcısı] Mesai saati (06:00) yaklaştığı için tarama duraklatıldı.")
                break

            b_name = all_plants_dict[b_id]
            assigned_crop = _infer_crop_group_from_plant_name(b_id, b_name)
            prio = 1 if b_id not in ('272', '288') else 5
            curr_plant_num = min(cursor_idx + idx_offset + 1, total_all_plants)
            curr_pct = min(100, max(0, int((curr_plant_num / max(total_all_plants, 1)) * 100)))

            _bku_scan_live_status['running'] = True
            _bku_scan_live_status['current_plant'] = b_name
            _bku_scan_live_status['current_plant_no'] = b_id
            _bku_scan_live_status['current_index'] = curr_plant_num
            _bku_scan_live_status['total_plants'] = total_all_plants
            _bku_scan_live_status['percent'] = curr_pct
            _bku_scan_live_status['status_text'] = f"🌱 {b_name} ({curr_plant_num}/{total_all_plants}) taranıyor..."
            set_system_setting('bku_universal_scan_cursor', str(curr_plant_num if curr_plant_num < total_all_plants else 0))
            set_system_setting('bku_scan_live_status', json.dumps(_bku_scan_live_status, ensure_ascii=False))

            try:
                # 2. Bu bitkiye ait TÜM ZARARLILARI çek
                r_z = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetZararli',
                                   data={'bitkiNo': b_id, 'text': ''}, verify=SSL_VERIFY, timeout=(4, 12))
                pests = [p for p in (r_z.json() if r_z.status_code == 200 and isinstance(r_z.json(), list) else [])
                         if str(p.get('Value', '')) not in ('-2', '0', '')]
                if not pests:
                    continue

                total_pests_count = len(pests)
                _bku_scan_live_status['total_pests'] = total_pests_count
                plant_routes = []

                for p_idx, p in enumerate(pests):
                    if _bku_scan_stop_requested:
                        break

                    z_no = str(p.get('Value') or '').strip()
                    z_name = str(p.get('Text') or '').strip()
                    if not z_no or not z_name:
                        continue

                    _bku_scan_live_status['current_pest'] = z_name
                    _bku_scan_live_status['current_pest_index'] = p_idx + 1
                    _bku_scan_live_status['status_text'] = f"🌱 {b_name} ({curr_plant_num}/{total_all_plants}) ➔ 🐛 {z_name} ({p_idx + 1}/{total_pests_count})"
                    set_system_setting('bku_scan_live_status', json.dumps(_bku_scan_live_status, ensure_ascii=False))

                    # 3. Bu (Bitki, Zararlı) çiftine ruhsatlı TÜM İLAÇLARI çek
                    try:
                        rb = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetBitkiBKUYeni',
                                          data={'bitkiNo': b_id, 'zararliNo': z_no, 'text': ''},
                                          verify=SSL_VERIFY, timeout=(4, 12))
                        if rb.status_code != 200 or not isinstance(rb.json(), list):
                            continue
                        bku_list = [x for x in rb.json() if str(x.get('Value') or '') not in ('-2', '0', '')]
                    except Exception as e_bku_list:
                        logger.debug(f"BKST BKU listesi sorgu bildirimi: {e_bku_list}")
                        continue

                    for bku in bku_list:
                        ruhsat = str(bku.get('Value') or '').strip()
                        bku_adi = str(bku.get('Text') or '').strip()
                        if not ruhsat or not bku_adi:
                            continue

                        clean_brand = _tr_norm(re.split(r'[\s\(\[\d]', bku_adi)[0].strip())
                        if len(clean_brand) < 2:
                            clean_brand = _tr_norm(bku_adi.split()[0]) if bku_adi.split() else ''
                        if not clean_brand:
                            continue

                        # 4. Resmi Tavsiye Dozunu çek
                        try:
                            r_d = session.post('https://bkst.tarbil.gov.tr/Main/GetTavsiyeDozBilgisi',
                                               data={'zararliNo': z_no, 'ruhsatNo': ruhsat, 'bitkiNo': b_id},
                                               verify=SSL_VERIFY, timeout=(2, 6))
                            dj = r_d.json() if r_d.status_code == 200 and r_d.text.strip() else {}
                            doz = float(dj.get('IlacDozMiktar') or 0)
                            if doz <= 0:
                                continue
                            birim = dj.get('IlacDozMiktarBirimi') or 'ml'
                            olcu = dj.get('IlacDozKullanimOlcusu') or '1 da'
                        except Exception:
                            continue

                        # 5. Aktif Madde ve Formülasyonu çek (Önbellekli)
                        if ruhsat in formulation_memo:
                            act_no, act_name, f_no, f_name = formulation_memo[ruhsat]
                        else:
                            act_no, act_name, f_no, f_name = '0', '', '0', ''
                            try:
                                r_f = session.post('https://bkst.tarbil.gov.tr/Main/GetActiveMaterialAndFormulation',
                                                   data={'ruhsatNo': ruhsat}, verify=SSL_VERIFY, timeout=(2, 5))
                                fm = r_f.json() if r_f.status_code == 200 and r_f.text.strip() else {}
                                act_no = str(fm.get('AktifMaddeGrupNumarasi') or '0')
                                act_name = str(fm.get('AktifMaddeGrupAdi') or '')
                                f_no = str(fm.get('FormulasyonNumarasi') or '0')
                                f_name = str(fm.get('FormulasyonAdi') or '')
                                formulation_memo[ruhsat] = (act_no, act_name, f_no, f_name)
                            except Exception as _e_ign:
                                logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

                        route_item = {
                            'clean_brand': clean_brand,
                            'sample_urun': bku_adi,
                            'mahsul_grubu': assigned_crop,
                            'bitki_no': b_id,
                            'bitki_adi': b_name,
                            'zararli_no': z_no,
                            'zararli_adi': z_name,
                            'doz_miktar': doz,
                            'doz': doz,
                            'birim': birim,
                            'olcu': olcu,
                            'active_no': act_no,
                            'active_name': act_name,
                            'form_no': f_no,
                            'form_name': f_name,
                            'ruhsat_no': ruhsat,
                            'bku_adi': bku_adi,
                            'oncelik_sirasi': prio,
                            'durum': 'AKTIF',
                            'kaynak': 'MERKEZ_EVRENSEL_TARAMA',
                            'dogrulama_sayisi': 3,
                            'guncelleme_tarihi': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                        }
                        plant_routes.append(route_item)

                        if b_id in ('272', '288') or assigned_crop == '*':
                            if assigned_crop != '*':
                                alt_genel = dict(route_item)
                                alt_genel['mahsul_grubu'] = '*'
                                alt_genel['oncelik_sirasi'] = 3
                                plant_routes.append(alt_genel)
                            if assigned_crop != 'FINDIK':
                                alt_findik = dict(route_item)
                                alt_findik['mahsul_grubu'] = 'FINDIK'
                                alt_findik['oncelik_sirasi'] = 4
                                plant_routes.append(alt_findik)

                    time.sleep(0.05)

                if plant_routes:
                    merged_cnt = _merge_bku_rehber_rows(plant_routes, source_label='MERKEZ_EVRENSEL_TARAMA')
                    set_system_setting('bku_pool_rev', datetime.now().strftime('%Y%m%d%H%M%S'))
                    _push_bku_route_to_central_pool_async(plant_routes)
                    total_saved += merged_cnt
                    _bku_scan_live_status['found_routes'] = total_saved
                    set_system_setting('bku_scan_live_status', json.dumps(_bku_scan_live_status, ensure_ascii=False))
                    logger.info(f"🌙 [Evrensel Yol Haritası] Bitki '{b_name}' ({b_id}) için {len(plant_routes)} ilaç-zararlı rotası kaydedildi. (Toplam: {total_saved})")

                if curr_plant_num >= total_all_plants:
                    set_system_setting('bku_universal_scan_cursor', '0')
                    set_system_setting('last_universal_bku_cycle_completed_ts', str(int(time.time())))
                    set_system_setting('bku_pool_rev', datetime.now().strftime('%Y%m%d%H%M%S'))
                    _bku_scan_live_status['running'] = False
                    _bku_scan_live_status['percent'] = 100
                    _bku_scan_live_status['status_text'] = f'Tüm Türkiye Kataloğu Tamamlandı! ({total_saved} rota)'
                    set_system_setting('bku_scan_live_status', json.dumps(_bku_scan_live_status, ensure_ascii=False))
                    logger.info("🎉 [Merkez Evrensel Bakanlık Tarayıcısı] Tüm Türkiye bitki, zararlı ve ilaç yol haritası taraması %100 tamamlandı!")
                time.sleep(0.2)
            except Exception as e_pl:
                logger.debug(f"Universal scan plant {b_id} notice: {e_pl}")

        try:
            conn_opt = sqlite3.connect(DB_PATH, timeout=15.0)
            conn_opt.execute("PRAGMA wal_checkpoint(PASSIVE)")
            conn_opt.execute("PRAGMA optimize")
            conn_opt.close()
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

        return total_saved
    finally:
        with _bku_universal_scan_lock:
            _bku_universal_scan_running = False
            _bku_scan_live_status['running'] = False
            set_system_setting('bku_scan_live_status', json.dumps(_bku_scan_live_status, ensure_ascii=False))

def start_bku_ministry_crawler_worker():
    """
    3. Katman: Merkezi Bulut Bilgi Havuzu & Sunucu Evrensel İlaç/Zararlı/Mahsul Yol Haritası Motoru
    - İSTEMCİ (BAYİ) BİLGİSAYARLARI: Asla Bakanlık taraması yapmaz; yalnızca Merkez Sunucunun
      hazırladığı yol haritasını (bkst_ilac_rehberi) senkronize eder.
    - MERKEZ SUNUCU: Haftada / Ayda bir (en boş saat olan gece 03:00'te) Bakanlıktaki tüm mahsul,
      zararlı ve ilaçları tarayarak evrensel yol haritasını günceller ve tüm bayilere dağıtır.
    """
    def _bg_crawler():
        global _bku_universal_scan_running
        time.sleep(8) # Uygulamanın tamamen açılmasını bekle
        try:
            seed_bku_knowledge_base()
        except Exception as _e_seed:
            logger.debug(f"BKST preseed notice: {_e_seed}")

        # Açılışta: Yalnızca veritabanı tamamen boşsa veya son 30 gün dolmuşsa Merkez Sunucudan çek
        try:
            conn_chk = sqlite3.connect(DB_PATH, timeout=5.0)
            local_route_cnt = conn_chk.execute("SELECT COUNT(*) FROM bkst_ilac_rehberi WHERE COALESCE(durum, 'AKTIF') = 'AKTIF'").fetchone()[0]
            conn_chk.close()
            last_pull_ts = float(get_system_setting('last_universal_bku_cycle_completed_ts', '0') or 0)
            days_since = (time.time() - last_pull_ts) / 86400.0 if last_pull_ts > 0 else 999.0

            if local_route_cnt == 0 or days_since >= 30.0:
                pulled_init = _pull_bku_pool_from_server_or_cloud(only_inventory=(not _is_server_host()), force_full=False)
                if pulled_init > 0:
                    logger.info(f"🌿 [Merkez Sunucu Senkronizasyonu] {days_since:.1f} gün sonra Merkez Sunucudan {pulled_init} güncel rota senkronize edildi.")
            else:
                logger.info(f"🌿 [Merkez Sunucu Senkronizasyonu] Yerel veritabanında {local_route_cnt} rota mevcut ve son taramadan bu yana {days_since:.1f} gün geçmiş. (30 gün dolmadığı için otomatik çekilmedi).")
        except Exception as _e_init_pull:
            logger.debug(f"Initial BKU pool pull notice: {_e_init_pull}")

        last_cloud_pull_ts = time.time()

        # Sunucu her açıldığında olası yarım kalmış veya takılı progress durumunu güvenle sıfırla
        with _bku_universal_scan_lock:
            _bku_universal_scan_running = False
            _bku_scan_live_status['running'] = False
            _bku_scan_live_status['status_text'] = 'Hazır (Ayda Bir Gece 03:00 Otomatik Tarama)'
        try:
            set_system_setting('bku_scan_live_status', json.dumps(_bku_scan_live_status, ensure_ascii=False))
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

        # Sunucu açılışında ne olursa olsun (kaç rota olursa olsun) ASLA otomatik tarama başlatılmaz!
        # Otomatik taramanın tek şartı: 30 günün dolmuş olması ve saatin gece 03:00-05:00 olmasıdır.
        if _is_server_host():
            try:
                last_cycle_ts = float(get_system_setting('last_universal_bku_cycle_completed_ts', '0') or 0)
                if last_cycle_ts <= 0:
                    set_system_setting('last_universal_bku_cycle_completed_ts', str(int(time.time())))
                set_system_setting('bku_universal_scan_cursor', '0')
                logger.info("ℹ️ [Merkez Evrensel Tarayıcı] Açılışta otomatik tarama kesin olarak devre dışıdır. (Yalnızca 30 günde bir gece 03:00-05:00 döngüsü geçerlidir veya Admin panelinden manuel başlatılabilir).")
            except Exception as _e_init_scan:
                logger.debug(f"Initial universal scan check notice: {_e_init_scan}")

        while True:
            try:
                now_dt = datetime.now()
                now_ts = time.time()

                # ── 1. SADECE MERKEZ SUNUCUDA: 24/7 ARKA PLAN AYDA BİR (30 GÜNLÜK) EVRENSEL YOL HARİTASI DÖNGÜSÜ ──
                # Sunucu hiç kapatılmasa bile bu döngü (while True) 24 saat çalışır, süreyi sayar ve ayda bir (30 günde bir) otomatik tetikler
                if _is_server_host():
                    last_cycle_ts = float(get_system_setting('last_universal_bku_cycle_completed_ts', '0') or 0)
                    if last_cycle_ts <= 0:
                        last_cycle_ts = now_ts
                        set_system_setting('last_universal_bku_cycle_completed_ts', str(int(now_ts)))

                    cursor_val = int(get_system_setting('bku_universal_scan_cursor', '0') or 0)
                    days_since_full = (now_ts - last_cycle_ts) / 86400.0

                    # Kesin kural: Otomatik periyodik tarama YALNIZCA gece mesai dışı sakin saatte (03:00 - 05:00) çalışabilir!
                    # Gündüz mesai saatinde sunucu yeniden başlatılsa dahi ASLA otomatik tarama başlamaz!
                    is_night_time = (now_dt.hour in (3, 4, 5))
                    should_run = False

                    if days_since_full >= 30.0 and is_night_time:
                        # 30 gün doldu (ayda bir) ve gece saat 03:00 - 05:00 arası
                        should_run = True
                    elif cursor_val > 0 and is_night_time:
                        # Gece saatinde önceki partiden kalan tarama
                        should_run = True

                    if should_run:
                        today_str = now_dt.strftime('%Y-%m-%d')
                        last_scan_date = get_system_setting('last_nightly_bku_scan_date', '')
                        if last_scan_date != today_str:
                            set_system_setting('last_nightly_bku_scan_date', today_str)
                            logger.info(f"🔄 [Merkez Evrensel Bakanlık Tarayıcısı] Ayda bir periyot doldu ({days_since_full:.1f} gün, Gece Saati {now_dt.hour}:00). Gece otomatik tarama başlatılıyor...")
                            run_server_universal_ministry_catalog_scan(max_plants_per_session=45, force_full=False)

                # ── 2. OTOMATİK VERİ ÇEKME YALNIZCA 30 GÜNDE BİR VEYA MANUEL BUTONLA ÇALIŞIR ──
                # Kullanıcı talimatı: Son 30 gün içinde çekilmişse veya butona basılmadıysa asla arka planda çekilmez.
            except Exception as _e_loop:
                logger.debug(f"start_bku_ministry_crawler_worker loop notice: {_e_loop}")

            # 10 dakikada bir uyanıp kontrol et (Sıfır CPU / RAM yükü)
            time.sleep(600)

    threading.Thread(target=_bg_crawler, name="BKUMinistryCrawlerWorker", daemon=True).start()

# Başlatıcı için fonksiyon adı
start_bku_preseed_worker = start_bku_ministry_crawler_worker

