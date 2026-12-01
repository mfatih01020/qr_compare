# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - ÇIKIŞ LİSTESİ VE KAREKOD OKUTMA BLUEPRINT (CIKIS BP)
Tüm tekli, toplu ve Excel tabanlı çıkış kayıtlarını yönetir.
"""
from services.cikis_excel_service import extract_raw_items_from_request, clean_cell_str, map_table_headers
from flask import Blueprint, request, jsonify, send_file, session as flask_session
import sqlite3
import os
import io
import re
import csv
import json
import socket
import logging
from datetime import datetime

logger = logging.getLogger("qr_compare.cikis_bp")
cikis_bp = Blueprint('cikis_bp', __name__)

import sys
import threading
import time
import requests
import pandas as pd
from core.constants import DB_PATH
from core.database import get_sqlite_connection, DatabaseManager
from core.crypto import decrypt_credential, encrypt_credential
from services.exit_service import unmark_locally_deleted, unmark_locally_deleted_bulk, mark_locally_deleted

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

_db_write_lock = _LockProxy('_db_write_lock')
get_dealer_write_lock = lambda *a, **kw: _get_app_symbol('get_dealer_write_lock', lambda b=None: _db_write_lock)(*a, **kw)
log_debug = lambda *a, **kw: _get_app_symbol('log_debug', lambda *args, **kwargs: None)(*a, **kw)
normalize_qr = lambda *a, **kw: _get_app_symbol('normalize_qr')(*a, **kw)
parse_gs1_qr = lambda *a, **kw: _get_app_symbol('parse_gs1_qr')(*a, **kw)
extract_gtin = lambda *a, **kw: _get_app_symbol('extract_gtin')(*a, **kw)
extract_sn = lambda *a, **kw: _get_app_symbol('extract_sn')(*a, **kw)
extract_lot = lambda *a, **kw: _get_app_symbol('extract_lot')(*a, **kw)
check_is_gtin_no = lambda *a, **kw: _get_app_symbol('check_is_gtin_no')(*a, **kw)
check_is_parti_no = lambda *a, **kw: _get_app_symbol('check_is_parti_no')(*a, **kw)
find_koli_column = lambda *a, **kw: _get_app_symbol('find_koli_column')(*a, **kw)
build_gtin_name_map = lambda *a, **kw: _get_app_symbol('build_gtin_name_map')(*a, **kw)
get_current_active_bayi = lambda *a, **kw: _get_app_symbol('get_current_active_bayi')(*a, **kw)
get_bayi_by_code = lambda *a, **kw: _get_app_symbol('get_bayi_by_code')(*a, **kw)
read_bkst_credentials = lambda *a, **kw: _get_app_symbol('read_bkst_credentials')(*a, **kw)
get_bkst_cache = lambda *a, **kw: _get_app_symbol('get_bkst_cache')(*a, **kw)
resolve_product_from_cache = lambda *a, **kw: _get_app_symbol('resolve_product_from_cache')(*a, **kw)
get_merkez_sunucu_url = lambda *a, **kw: _get_app_symbol('get_merkez_sunucu_url')(*a, **kw)
_is_server_host = lambda *a, **kw: _get_app_symbol('_is_server_host')(*a, **kw)
is_internet_available = lambda *a, **kw: _get_app_symbol('is_internet_available')(*a, **kw)
set_system_setting = lambda *a, **kw: _get_app_symbol('set_system_setting')(*a, **kw)
_flush_pending_deletes = lambda *a, **kw: _get_app_symbol('_flush_pending_deletes')(*a, **kw)
sync_pending_records_to_server = lambda *a, **kw: _get_app_symbol('sync_pending_records_to_server', lambda *args, **kwargs: None)(*a, **kw)
is_product_registered_for_crops = lambda *a, **kw: _get_app_symbol('is_product_registered_for_crops')(*a, **kw)
get_bkst_authenticated_session = lambda *a, **kw: _get_app_symbol('get_bkst_authenticated_session')(*a, **kw)


@cikis_bp.route('/api/cikis/okut', methods=['POST'])
def cikis_okut():
    try:
        data = request.json or {}
        barkod_raw = data.get('barkod', '').strip()
        if not barkod_raw:
            return jsonify({'success': False, 'error': 'Barkod boş olamaz.'})

        barkod_norm = normalize_qr(barkod_raw)
        bayi_kodu, username = get_current_active_bayi()
        c_user, c_pass, c_gln, c_name = read_bkst_credentials()
        if c_user:
            username = c_user

        df, qr_map, gtin_map, koli_map = get_bkst_cache()

        # Koli / Palet toplu okutma kontrolü
        koli_key = barkod_norm.upper()
        if koli_map and (koli_key in koli_map or barkod_norm in koli_map):
            koli_items = koli_map.get(koli_key) or koli_map.get(barkod_norm) or []
            if koli_items:
                conn = get_sqlite_connection(DB_PATH, timeout=30.0)
                c = conn.cursor()
                try:
                    c.execute('SELECT ham_karekod FROM cikis_kayitlari WHERE (bayi_kodu = ?)', (bayi_kodu,))
                    existing_set = set((row[0] or "").casefold() for row in c.fetchall() if row[0])
    
                    tarih = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    dev_id = str(data.get('cihaz_id') or request.cookies.get('bkst_device_id') or '').strip()
                    dev_name = str(data.get('cihaz_adi') or '').strip()
                    if not dev_name:
                        dev_name = "Windows PC" if "Windows" in request.headers.get('User-Agent', '') else "Terminal"
    
                    insert_rows = []
                    inserted_records = []
                    last_inserted = None
                    has_any_tekrar = False
                    has_restored = False
    
                    for r_item in koli_items:
                        item_qr = normalize_qr(str(r_item.get("Karekod", "")))
                        if not item_qr:
                            continue
    
                        u_adi = str(r_item.get('Ürün Adı', '')).strip()
                        b_col = str(r_item.get('Gtin Numarası') or r_item.get('Gtin / Barkod') or r_item.get('gtin') or '').strip()
                        k_no  = str(r_item.get('Koli Numarası', '')).strip()
                        s_no  = str(r_item.get('Seri Numarası', '')).strip()
                        p_no  = str(r_item.get('Parti Numarası', '')).strip()
                        pal_no = str(r_item.get('Palet Numarası', '')).strip()
                        ur_t  = str(r_item.get('Üretim Tarihi', '')).strip()
                        sk_t  = str(r_item.get('Son Kullanma Tarihi', '')).strip()
    
                        # Bu kutu bu bayide zaten cikis_kayitlari tablosunda var mı?
                        c.execute("SELECT id, COALESCE(silindi, 0) FROM cikis_kayitlari WHERE ham_karekod = ? AND (bayi_kodu = ?) LIMIT 1", (item_qr, bayi_kodu))
                        row_k = c.fetchone()
                        if row_k:
                            k_id, k_sil = row_k
                            if k_sil == 0:
                                # Zaten aktif ekli, ASLA mükerrer satır ekleme!
                                has_any_tekrar = True
                                continue
                            else:
                                # Daha önce silinmiş: Canlandır (Restore)
                                c.execute("UPDATE cikis_kayitlari SET silindi = 0, silinme_tarihi = NULL, tarih = ?, sync_durum = 'BEKLIYOR', cihaz_adi = ?, cihaz_id = ?, bayi_kodu = ? WHERE id = ?", (tarih, dev_name, dev_id, bayi_kodu, k_id))
                                c.execute("DELETE FROM senkron_silme_kuyrugu WHERE ham_karekod = ? AND (bayi_kodu = ?)", (item_qr, bayi_kodu))
                                unmark_locally_deleted(item_qr)
                                has_restored = True
                                rec = {
                                    'id': k_id, 'tarih': tarih, 'urun_adi': u_adi, 'barkod': b_col, 'koli_no': k_no,
                                    'seri_no': s_no, 'parti_no': p_no, 'palet_no': pal_no, 'uretim_tarihi': ur_t,
                                    'skt': sk_t, 'ham_karekod': item_qr, 'tekrar_uyari': 0,
                                    'cihaz_adi': dev_name, 'cihaz_id': dev_id, 'bayi_kodu': bayi_kodu,
                                    'silindi': 0, 'restored': True
                                }
                                inserted_records.append(rec)
                                last_inserted = rec
                                continue
    
                        insert_rows.append((tarih, u_adi, b_col, k_no, s_no, p_no, pal_no, ur_t, sk_t, item_qr, 0, username, dev_name, dev_id, bayi_kodu))
                        rec = {
                            'tarih': tarih, 'urun_adi': u_adi, 'barkod': b_col, 'koli_no': k_no,
                            'seri_no': s_no, 'parti_no': p_no, 'palet_no': pal_no, 'uretim_tarihi': ur_t,
                            'skt': sk_t, 'ham_karekod': item_qr, 'tekrar_uyari': 0,
                            'cihaz_adi': dev_name, 'cihaz_id': dev_id, 'bayi_kodu': bayi_kodu
                        }
                        inserted_records.append(rec)
                        last_inserted = rec
    
                    if insert_rows:
                        # Eşzamanlı okutmada ID çakışmasını (Race Condition) önlemek için atomik rowid ataması
                        unassigned_recs = [r for r in inserted_records if 'id' not in r]
                        for r_rec, row_tuple in zip(unassigned_recs, insert_rows):
                            c.execute('''INSERT INTO cikis_kayitlari
                                (tarih, urun_adi, barkod, koli_no, seri_no, parti_no, palet_no,
                                 uretim_tarihi, skt, ham_karekod, tekrar_uyari, kullanici_adi, cihaz_adi, cihaz_id, sync_durum, bayi_kodu)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'BEKLIYOR', ?)''', row_tuple)
                            r_rec['id'] = c.lastrowid
                            r_rec['silindi'] = 0
                            r_rec['restored'] = True
                            c.execute("DELETE FROM senkron_silme_kuyrugu WHERE ham_karekod = ? AND (bayi_kodu = ?)", (r_rec.get('ham_karekod'), bayi_kodu))
                            unmark_locally_deleted(r_rec.get('ham_karekod'))
    
                    if insert_rows or has_restored:
                        conn.commit()
                except Exception as _koli_err:
                    conn.rollback()
                    raise _koli_err
                finally:
                    conn.close()

                if not inserted_records:
                    log_debug("KAREKOD_OKUTMA", "Koli Zaten Listede", f"{koli_key} kolisindeki ürünlerin tamamı zaten çıkış listesinde ekli.", seviye="UYARI", bayi_kodu=bayi_kodu)
                    return jsonify({
                        'success': True,
                        'is_bulk': True,
                        'already_exists': True,
                        'tekrar_uyari': True,
                        'count': 0,
                        'message': f'{koli_key} kolisindeki ürünlerin tamamı zaten çıkış listesinde ekli!',
                        'kayit': None,
                        'kayitlar': []
                    })

                # Dükkan İstemcisi modu: Koli içindeki tüm ürünleri arka planda ANINDA ve DONMA OLMADAN ana sunucuya ilet
                merkez_url = get_merkez_sunucu_url()
                if merkez_url and not request.headers.get('X-Forwarded-From-Client'):
                    def _fwd_bulk():
                        try:
                            import requests
                            c_pass_enc = encrypt_credential(c_pass) if c_pass else ""
                            c_user_enc = encrypt_credential(c_user or username or "") if (c_user or username) else ""
                            r_bulk = requests.post(
                                f"{merkez_url.rstrip('/')}/api/sync/push",
                                json={
                                    "bayi_kodu": bayi_kodu,
                                    "bkst_kullanici": c_user_enc,
                                    "bkst_sifre": c_pass_enc,
                                    "gln_no": c_gln or "",
                                    "bayi_adi": c_name or "",
                                    "cikis_kayitlari": inserted_records
                                },
                                headers={"X-Forwarded-From-Client": "true", "X-Requested-With": "XMLHttpRequest"},
                                timeout=8.0
                            )
                            if r_bulk.status_code == 200:
                                b_ids = [r['id'] for r in inserted_records if 'id' in r]
                                if b_ids:
                                    with sqlite3.connect(DB_PATH, timeout=10.0) as conn_b_up:
                                        ph_b = ','.join('?' * len(b_ids))
                                        conn_b_up.execute(f"UPDATE cikis_kayitlari SET sync_durum = 'ESITLENDI' WHERE id IN ({ph_b})", b_ids)
                        except Exception as _fwd_err:
                            logger.warning(f"Koli kayitlari sunucuya iletilemedi (BEKLIYOR korundu): {_fwd_err}")
                    threading.Thread(target=_fwd_bulk, daemon=True).start()
                else:
                    try:
                        rev_id = str(int(time.time() * 1000))
                        set_system_setting(f"exit_list_rev_{bayi_kodu}", rev_id)
                    except Exception as _ignored_err:
                        logger.warning("Senkron yan işlemi başarısız (kayıt yerelde bekliyor, sonra tekrar denenecek): %s", _ignored_err, exc_info=True)
                log_debug("KAREKOD_OKUTMA", f"📦 Koli Çıkış Listesine Eklendi: {koli_key}", f"{len(inserted_records)} adet ürün listeye eklendi. Cihaz: {dev_name}", seviye="INFO", bayi_kodu=bayi_kodu)
                return jsonify({
                    'success': True,
                    'is_bulk': True,
                    'tekrar_uyari': has_any_tekrar,
                    'count': len(inserted_records),
                    'message': f'{koli_key} kolisindeki {len(inserted_records)} adet ürün başarıyla çıkış listesine eklendi.',
                    'kayit': last_inserted,
                    'kayitlar': inserted_records
                })

        # Parti Numarası kontrolü: Parti numarası tekil kutuyu değil tüm partiyi temsil eder
        is_parti, p_count, p_urun = check_is_parti_no(barkod_norm, df)
        if is_parti:
            err_msg = f'"{barkod_raw}" bir Parti Numarasıdır ({p_urun} - Depoda bu partiye ait {p_count} adet ürün var). Parti numarası üretimdeki bir grubu temsil eder ve tekil bir kutuya ait değildir. Çıkış yapabilmek için lütfen kutu üzerindeki Karekodu veya Seri Numarasını okutunuz.'
            log_debug("KAREKOD_OKUTMA", "Parti Numarası Okutuldu (Hatalı)", f"Okutulan: '{barkod_raw}', Ürün: {p_urun}, Stok Adedi: {p_count}", seviye="UYARI", bayi_kodu=bayi_kodu)
            return jsonify({
                'success': False,
                'is_parti_no': True,
                'error': err_msg
            })

        # GTIN Barkod kontrolü: GTIN tekil kutuyu değil genel ürün tanımını temsil eder
        is_gtin, g_count, g_urun = check_is_gtin_no(barkod_norm, df, gtin_map)
        if is_gtin:
            err_msg = f'"{barkod_raw}" bir GTIN / Çizgi Barkod numarasıdır ({g_urun} - Depoda bu barkoda ait {g_count} adet ürün var). Bu numara tekil bir kutuya ait karekod değildir. Çıkış yapabilmek için lütfen kutu üzerindeki Karekodu (DataMatrix) veya Seri Numarasını okutunuz.'
            log_debug("KAREKOD_OKUTMA", "GTIN Çizgi Barkod Okutuldu (Hatalı)", f"Okutulan: '{barkod_raw}', Ürün: {g_urun}, Stok Adedi: {g_count}", seviye="UYARI", bayi_kodu=bayi_kodu)
            return jsonify({
                'success': False,
                'is_gtin_no': True,
                'error': err_msg
            })

        # Tekil ürün kontrolü: Önce ürünü Bakanlık deposundan tam eşleştir
        match_row = resolve_product_from_cache(barkod_norm, df, qr_map, gtin_map) if (df is not None and not df.empty) else None
        if match_row is None:
            # 🌐 Sistem Çevrimiçi mi yoksa Çevrimdışı (internetsiz / sunucusuz) mu?
            # KULLANICI KURALI: İnternet VE sunucu bağlantısı VARSA rastgele metin veya depoda olmayan kayıtlar KESİNLİKLE EKLENMEMELİ!
            # YALNIZCA internet veya sunucu bağlantısı YOKKEN çevrimdışı sayım modunda yerel geçici kayıt olarak eklenmeli.
            is_client_offline = bool(data.get('is_offline') or data.get('offline'))
            has_net = is_internet_available(ttl=3.0) if not is_client_offline else False
            has_depo = bool(df is not None and not df.empty)

            server_connected = False
            if not is_client_offline and has_net:
                if _is_server_host():
                    server_connected = True
                else:
                    m_url = get_merkez_sunucu_url()
                    server_connected = bool(m_url)

            # Çevrimiçi doğrulanmış mod: İstemci çevrimdışı değil + İnternet var + Sunucu bağlı + Depo stok listesi mevcut
            is_online_mode = (not is_client_offline) and has_net and server_connected and has_depo

            if is_online_mode:
                logger.warning(f"⚠️ [ONLINE KORUMA] Barkod depoda bulunamadı ve çevrimiçi modda reddedildi: '{barkod_raw}'")
                log_debug("KAREKOD_OKUTMA", "Depoda Kayıtlı Olmayan Karekod Reddedildi", f"Barkod: '{barkod_raw}' deponuzdaki kayıtlı ürünler arasında bulunamadı. Çevrimiçi modda çıkış reddedildi.", seviye="UYARI", bayi_kodu=bayi_kodu)
                return jsonify({
                    'success': False,
                    'not_found': True,
                    'error': f'"{barkod_raw}" deponuzdaki kayıtlı ürünler arasında bulunamadı! Çevrimiçi modda sadece deponuzdaki resmi kayıtlı ürünlerin çıkışı yapılabilir.'
                })

            # 🌐 Yalnızca ÇEVRİMDIŞI MODDA (İnternet veya sunucu bağlantısı yokken) geçici kayıt oluştur:
            parsed = parse_gs1_qr(barkod_norm)
            gtin_val = str(parsed.get('gtin') or extract_gtin(barkod_norm) or '').strip()
            sn_val = str(parsed.get('seri_no') or extract_sn(barkod_norm) or '').strip()
            p_val = str(parsed.get('parti_no') or '').strip()
            ur_val = str(parsed.get('uretim_tarihi') or '').strip()
            sk_val = str(parsed.get('skt') or '').strip()

            g_map = build_gtin_name_map()
            if gtin_val and gtin_val in g_map:
                p_name = g_map[gtin_val]
            elif gtin_val:
                p_name = f"Ürün (GTIN: {gtin_val})"
            else:
                p_name = f"Çevrimdışı Ürün ({barkod_norm[:16]})"

            match_row = {
                'Ürün Adı': p_name,
                'Gtin Numarası': gtin_val,
                'Karekod': barkod_norm,
                'Koli Numarası': '',
                'Palet Numarası': '',
                'Seri Numarası': sn_val,
                'Parti Numarası': p_val,
                'Üretim Tarihi': ur_val,
                'Son Kullanma Tarihi': sk_val,
                '_is_offline_item': True
            }

        tarih         = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        urun_adi      = str(match_row.get('Ürün Adı', '')).strip()
        barkod_col    = str(match_row.get('Gtin Numarası') or match_row.get('Gtin / Barkod') or match_row.get('gtin') or match_row.get('BARKOD') or match_row.get('barkod') or '').strip()
        real_karekod  = str(match_row.get('Karekod') or '').strip() or barkod_norm
        koli_no       = str(match_row.get('Koli Numarası', '')).strip()
        seri_no       = str(match_row.get('Seri Numarası', '')).strip()
        parti_no      = str(match_row.get('Parti Numarası', '')).strip()
        palet_no      = str(match_row.get('Palet Numarası', '')).strip()
        uretim_tarihi = str(match_row.get('Üretim Tarihi', '')).strip()
        skt           = str(match_row.get('Son Kullanma Tarihi', '')).strip()

        if not barkod_col and real_karekod:
            parsed = parse_gs1_qr(real_karekod)
            if parsed and parsed.get('gtin'):
                barkod_col = str(parsed['gtin']).strip()
        if not seri_no and real_karekod:
            parsed = parse_gs1_qr(real_karekod)
            if parsed and parsed.get('seri_no'):
                seri_no = str(parsed['seri_no']).strip()

        conn = get_sqlite_connection(DB_PATH, timeout=30.0)
        c = conn.cursor()

        # Çıkış kayıtlarında bu ürünün daha önce çıkış yapılıp yapılmadığını denetle:
        # 🚀 İndeksli doğrudan sorgu (UNION ALL ve Disk Temp B-Tree donmasını önler)
        existing = None
        for tbl in ('cikis_kayitlari', 'satis_arsivi'):
            if real_karekod or barkod_norm:
                c.execute(f'''
                    SELECT id, tarih, urun_adi, ham_karekod, seri_no
                    FROM {tbl}
                    WHERE (bayi_kodu = ?)
                      AND (ham_karekod = ? OR ham_karekod = ?)
                    LIMIT 1
                ''', (bayi_kodu, real_karekod, barkod_norm))
                existing = c.fetchone()
                if existing:
                    break
            if not existing and seri_no:
                c.execute(f'''
                    SELECT id, tarih, urun_adi, ham_karekod, seri_no
                    FROM {tbl}
                    WHERE (bayi_kodu = ?)
                      AND seri_no = ? AND (? = '' OR barkod = ? OR barkod IS NULL OR barkod = '')
                    LIMIT 1
                ''', (bayi_kodu, seri_no, barkod_col, barkod_col))
                existing = c.fetchone()
                if existing:
                    break

        is_tekrar = False
        ex_tarih = ""
        if existing:
            is_tekrar = True
            ex_tarih = existing[1] or ""

        # 1. Cihaz bilgileri
        dev_id = str(data.get('cihaz_id') or request.cookies.get('bkst_device_id') or '').strip()
        dev_name = str(data.get('cihaz_adi') or '').strip()
        if not dev_name:
            dev_name = "Windows PC" if "Windows" in request.headers.get('User-Agent', '') else "Terminal"

        # 2. Race-Condition Korumasi: Kontrol ve INSERT tek bir _db_write_lock icinde atomik yurutulur
        with _db_write_lock:
            existing_cikis = None
            if real_karekod or barkod_norm:
                c.execute('''
                    SELECT id, COALESCE(silindi, 0), tarih, urun_adi, barkod, koli_no, seri_no, parti_no, palet_no, uretim_tarihi, skt, ham_karekod
                    FROM cikis_kayitlari
                    WHERE (bayi_kodu = ?)
                      AND (ham_karekod = ? OR ham_karekod = ?)
                    ORDER BY id DESC LIMIT 1
                ''', (bayi_kodu, real_karekod, barkod_norm))
                existing_cikis = c.fetchone()
            if not existing_cikis and seri_no:
                c.execute('''
                    SELECT id, COALESCE(silindi, 0), tarih, urun_adi, barkod, koli_no, seri_no, parti_no, palet_no, uretim_tarihi, skt, ham_karekod
                    FROM cikis_kayitlari
                    WHERE (bayi_kodu = ?)
                      AND seri_no = ? AND (? = '' OR barkod = ? OR barkod IS NULL OR barkod = '')
                    ORDER BY id DESC LIMIT 1
                ''', (bayi_kodu, seri_no, barkod_col, barkod_col))
                existing_cikis = c.fetchone()

            if existing_cikis:
                cikis_id, cikis_silindi, c_tar, c_uadi, c_barkod, c_koli, c_seri, c_parti, c_palet, c_uretim, c_skt, c_ham = existing_cikis
                if cikis_silindi == 0:
                    conn.close()
                    log_debug("KAREKOD_OKUTMA", "Ürün Zaten Çıkış Listesinde", f"Ürün: '{c_uadi or urun_adi}', Seri No: '{c_seri or seri_no}' zaten listede mevcut.", seviye="UYARI", bayi_kodu=bayi_kodu)
                    return jsonify({
                        'success': True,
                        'already_exists': True,
                        'tekrar_uyari': True,
                        'warning': f'Bu ürün zaten çıkış listesinde ekli! ({c_uadi or urun_adi} - Seri No: {c_seri or seri_no})',
                        'kayit': {
                            'id': cikis_id,
                            'tarih': c_tar,
                            'urun_adi': c_uadi or urun_adi,
                            'barkod': c_barkod or barkod_col,
                            'koli_no': c_koli or koli_no,
                            'seri_no': c_seri or seri_no,
                            'parti_no': c_parti or parti_no,
                            'palet_no': c_palet or palet_no,
                            'uretim_tarihi': c_uretim or uretim_tarihi,
                            'skt': c_skt or skt,
                            'ham_karekod': c_ham or real_karekod,
                            'tekrar_uyari': 1,
                            'bayi_kodu': bayi_kodu
                        }
                    })
                else:
                    c.execute('''
                        UPDATE cikis_kayitlari
                        SET silindi = 0, silinme_tarihi = NULL, tarih = ?, sync_durum = 'BEKLIYOR', cihaz_adi = ?, cihaz_id = ?, bayi_kodu = ?
                        WHERE id = ?
                    ''', (tarih, dev_name, dev_id, bayi_kodu, cikis_id))
                    c.execute("DELETE FROM senkron_silme_kuyrugu WHERE ham_karekod = ? AND (bayi_kodu = ?)", (real_karekod, bayi_kodu))
                    unmark_locally_deleted(real_karekod)
                    conn.commit()
                    new_id = cikis_id
            else:
                c.execute('''INSERT INTO cikis_kayitlari
                    (tarih, urun_adi, barkod, koli_no, seri_no, parti_no, palet_no,
                     uretim_tarihi, skt, ham_karekod, tekrar_uyari, kullanici_adi, cihaz_adi, cihaz_id, sync_durum, bayi_kodu)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'BEKLIYOR', ?)''',
                    (tarih, urun_adi, barkod_col, koli_no, seri_no, parti_no, palet_no,
                     uretim_tarihi, skt, real_karekod, 1 if is_tekrar else 0, username, dev_name, dev_id, bayi_kodu))
                new_id = c.lastrowid
                c.execute("DELETE FROM senkron_silme_kuyrugu WHERE ham_karekod = ? AND (bayi_kodu = ?)", (real_karekod, bayi_kodu))
                unmark_locally_deleted(real_karekod)

                conn.commit()
        conn.close()

        # Dükkan İstemcisi modu: Okutulan kutuyu arka planda ANINDA ve DONMA OLMADAN ana sunucuya ilet
        merkez_url = get_merkez_sunucu_url()
        if merkez_url and not request.headers.get('X-Forwarded-From-Client'):
            def _fwd_scan():
                try:
                    import requests
                    c_pass_enc = encrypt_credential(c_pass) if c_pass else ""
                    c_user_enc = encrypt_credential(c_user or username or "") if (c_user or username) else ""
                    r_scan = requests.post(
                        f"{merkez_url.rstrip('/')}/api/sync/push",
                        json={
                            "bayi_kodu": bayi_kodu,
                            "bkst_kullanici": c_user_enc,
                            "bkst_sifre": c_pass_enc,
                            "gln_no": c_gln or "",
                            "bayi_adi": c_name or "",
                            "cikis_kayitlari": [{
                                'id': new_id, 'tarih': tarih, 'urun_adi': urun_adi,
                                'barkod': barkod_col, 'koli_no': koli_no, 'seri_no': seri_no,
                                'parti_no': parti_no, 'uretim_tarihi': uretim_tarihi,
                                'skt': skt, 'ham_karekod': real_karekod,
                                'cihaz_adi': dev_name, 'cihaz_id': dev_id,
                                'bayi_kodu': bayi_kodu,
                                'silindi': 0,
                                'silinme_tarihi': '',
                                'restored': True,
                                'has_restored': True
                            }]
                        },
                        headers={"X-Forwarded-From-Client": "true", "X-Requested-With": "XMLHttpRequest"},
                        timeout=5.0
                    )
                    if r_scan.status_code == 200:
                        with sqlite3.connect(DB_PATH, timeout=5.0) as conn_sc_up:
                            conn_sc_up.execute("UPDATE cikis_kayitlari SET sync_durum = 'ESITLENDI' WHERE id = ?", (new_id,))
                except Exception as _ignored_err:
                    logger.warning("Senkron yan işlemi başarısız (kayıt yerelde bekliyor, sonra tekrar denenecek): %s", _ignored_err, exc_info=True)
            threading.Thread(target=_fwd_scan, daemon=True).start()
        else:
            # Doğrudan ana sunucudaysak revizyonu hemen güncelle ki diğer istemciler anında çeksin
            try:
                rev_id = str(int(time.time() * 1000))
                set_system_setting(f"exit_list_rev_{bayi_kodu}", rev_id)
            except Exception as _ignored_err:
                logger.warning("Senkron yan işlemi başarısız (kayıt yerelde bekliyor, sonra tekrar denenecek): %s", _ignored_err, exc_info=True)
        res_obj = {
            'success': True,
            'tekrar_uyari': is_tekrar,
            'kayit': {
                'id': new_id,
                'tarih': tarih,
                'urun_adi': urun_adi,
                'barkod': barkod_col,
                'koli_no': koli_no,
                'seri_no': seri_no,
                'parti_no': parti_no,
                'palet_no': palet_no,
                'uretim_tarihi': uretim_tarihi,
                'skt': skt,
                'ham_karekod': real_karekod,
                'tekrar_uyari': 1 if is_tekrar else 0
            }
        }
        if is_tekrar:
            res_obj['warning'] = f'Bu ürün daha önce depodan çıkarılmış! (Önceki çıkış tarihi: {ex_tarih})'
            log_debug("KAREKOD_OKUTMA", f"⚠️ Mükerrer Ürün Okutuldu: {urun_adi}", f"Seri No: {seri_no}, Daha önceki çıkış: {ex_tarih}, Cihaz: {dev_name}", seviye="UYARI", bayi_kodu=bayi_kodu)
        else:
            log_debug("KAREKOD_OKUTMA", f"✅ Ürün Çıkışa Eklendi: {urun_adi}", f"Seri No: {seri_no}, Barkod: {barkod_col}, Cihaz: {dev_name}", seviye="INFO", bayi_kodu=bayi_kodu)
        return jsonify(res_obj)

    except Exception as e:
        logger.error(f"cikis_okut error: {e}", exc_info=True)
        log_debug("KAREKOD_OKUTMA", "Karekod Okutma İstisnası", f"Hata: {e}", seviye="ERROR", bayi_kodu=locals().get('bayi_kodu', 'bayi_1'))
        return jsonify({'success': False, 'error': f'Kayıt sırasında hata: {str(e)}'})

@cikis_bp.route('/api/cikis/toplu_ekle', methods=['POST'])
def cikis_toplu_ekle():
    try:
        data = request.json or {}
        items = data.get('items', [])
        if not items or not isinstance(items, list):
            return jsonify({'success': False, 'error': 'Aktarılacak karekod listesi bulunamadı.'})

        df, qr_map, gtin_map, koli_map = get_bkst_cache()
        bayi_kodu, username = get_current_active_bayi()
        c_user, _, _, _ = read_bkst_credentials()
        if c_user:
            username = c_user

        conn = get_sqlite_connection(DB_PATH, timeout=30.0)
        c = conn.cursor()

        # Yalnızca aktif (silinmemiş) kayıtları hafızaya al
        c.execute('SELECT ham_karekod, seri_no, barkod FROM cikis_kayitlari WHERE (bayi_kodu = ?) AND COALESCE(silindi, 0) = 0', (bayi_kodu,))
        existing_rows = c.fetchall()
        existing_qr_set = set((row[0] or "").casefold() for row in existing_rows if row[0])
        existing_seri_set = set((row[1] or "").casefold() for row in existing_rows if row[1])

        insert_rows = []
        added_count = 0
        already_count = 0
        tarih = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        is_client_offline = bool(data.get('is_offline') or data.get('offline'))
        has_net = is_internet_available(ttl=3.0) if not is_client_offline else False
        has_depo = bool(df is not None and not df.empty)
        is_online_mode = (not is_client_offline) and has_net and has_depo
        force_import = bool(data.get('force_import'))

        # Ultra-hızlı eşleştirme döngüsü
        for barkod_raw in items:
            raw_str = str(barkod_raw).strip()
            if not raw_str:
                continue

            if not force_import:
                # Parti Numarası tekil ürün olarak listeye eklenmemelidir
                is_parti, _, _ = check_is_parti_no(raw_str, df)
                if is_parti:
                    continue
                # GTIN / Barkod tekil ürün olarak listeye eklenmemelidir
                is_gtin, _, _ = check_is_gtin_no(raw_str, df, gtin_map)
                if is_gtin:
                    continue

            # Önce hızlı O(1) hash map araması
            match_row = None
            if qr_map:
                match_row = qr_map.get(raw_str)
                if not match_row:
                    norm_k = normalize_qr(raw_str)
                    match_row = qr_map.get(norm_k)

            if not match_row and not force_import:
                match_row = resolve_product_from_cache(raw_str, df, qr_map, gtin_map)

            if not match_row and is_online_mode and not force_import:
                continue

            if match_row:
                real_karekod = str(match_row.get('Karekod') or match_row.get('tam_karekod') or match_row.get('QR') or '').strip() or normalize_qr(raw_str)
                urun_adi = str(match_row.get('Ürün Adı') or match_row.get('urun_adi') or match_row.get('Urun Adi') or '').strip()
                barkod_col = str(match_row.get('Gtin Numarası') or match_row.get('gtin') or match_row.get('BARKOD') or '').strip()
                koli_no = str(match_row.get('Koli Numarası') or match_row.get('koli_no') or '').strip()
                seri_no = str(match_row.get('Seri Numarası') or match_row.get('seri_no') or match_row.get('SERINO') or '').strip()
                parti_no = str(match_row.get('Parti Numarası') or match_row.get('parti_no') or match_row.get('SARJNO') or '').strip()
                palet_no = str(match_row.get('Palet Numarası') or match_row.get('palet_no') or match_row.get('PALETNO') or '').strip()
                uretim_tarihi = str(match_row.get('Üretim Tarihi') or match_row.get('uretim_tarihi') or '').strip()
                skt = str(match_row.get('Son Kullanma Tarihi') or match_row.get('skt') or '').strip()
            else:
                real_karekod = normalize_qr(raw_str)
                parsed = parse_gs1_qr(real_karekod)
                urun_adi = "Tanımsız Ürün"
                barkod_col = str(parsed.get('gtin') or '').strip()
                koli_no = ""
                seri_no = str(parsed.get('seri_no') or '').strip()
                parti_no = str(parsed.get('parti_no') or '').strip()
                palet_no = ""
                uretim_tarihi = str(parsed.get('uretim_tarihi') or '').strip()
                skt = str(parsed.get('skt') or '').strip()

            is_tekrar = (real_karekod.casefold() in existing_qr_set) or (seri_no and seri_no.casefold() in existing_seri_set)
            if is_tekrar:
                already_count += 1
                continue

            existing_qr_set.add(real_karekod.casefold())
            if seri_no:
                existing_seri_set.add(seri_no.casefold())

            insert_rows.append((tarih, urun_adi, barkod_col, koli_no, seri_no, parti_no, palet_no,
                                uretim_tarihi, skt, real_karekod, 0, username, bayi_kodu))
            added_count += 1

        if insert_rows:
            all_hks = [r[9] for r in insert_rows if r[9]]
            all_seris = [r[4] for r in insert_rows if r[4]]

            # Yüksek Hızlı Toplu DELETE (Tek tek 800 sorgu yerine 500'lük chunk toplu silme)
            CHUNK_SIZE = 500
            for i in range(0, len(all_hks), CHUNK_SIZE):
                chunk_hks = all_hks[i:i + CHUNK_SIZE]
                ph = ','.join(['?'] * len(chunk_hks))
                c.execute(f"DELETE FROM cikis_kayitlari WHERE bayi_kodu = ? AND ham_karekod IN ({ph}) AND COALESCE(silindi, 0) = 1", (bayi_kodu, *chunk_hks))
                c.execute(f"DELETE FROM senkron_silme_kuyrugu WHERE bayi_kodu = ? AND ham_karekod IN ({ph})", (bayi_kodu, *chunk_hks))

            if all_seris:
                for i in range(0, len(all_seris), CHUNK_SIZE):
                    chunk_seris = all_seris[i:i + CHUNK_SIZE]
                    ph = ','.join(['?'] * len(chunk_seris))
                    c.execute(f"DELETE FROM cikis_kayitlari WHERE bayi_kodu = ? AND seri_no IN ({ph}) AND COALESCE(silindi, 0) = 1", (bayi_kodu, *chunk_seris))

            # Toplu INSERT
            c.executemany('''INSERT INTO cikis_kayitlari
                (tarih, urun_adi, barkod, koli_no, seri_no, parti_no, palet_no,
                 uretim_tarihi, skt, ham_karekod, tekrar_uyari, kullanici_adi, bayi_kodu, sync_durum)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'BEKLIYOR')''', insert_rows)

            conn.commit()

            # Tombstone temizliği (Yüksek Performanslı Toplu Temizlik)
            unmark_locally_deleted_bulk(all_hks)

            try:
                set_system_setting(f"exit_list_rev_{bayi_kodu}", f"{int(time.time() * 1000)}_{added_count}")
                threading.Thread(target=sync_pending_records_to_server, daemon=True).start()
            except Exception as _e_rev_b:
                logger.debug(f"Bulk add rev/sync notice: {_e_rev_b}")

        conn.close()

        # Açık ve anlaşılır kullanıcı mesajı
        if added_count > 0 and already_count == 0:
            msg = f"{added_count} adet eksik ürün Çıkış Listesine aktarıldı."
        elif added_count > 0 and already_count > 0:
            msg = f"{added_count} adet yeni ürün eklendi ({already_count} ürün zaten mevcuttu)."
        else:
            msg = f"Tüm eksik ürünler ({already_count} adet) zaten Çıkış Listenizde hazır bekliyor."

        return jsonify({
            'success': True,
            'added_count': added_count,
            'already_count': already_count,
            'message': msg
        })
    except Exception as e:
        logger.error(f"cikis_toplu_ekle error: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'added_count': 0,
            'already_count': 0,
            'error': f'Toplu ekleme hatası: {str(e)}'
        })

@cikis_bp.route('/api/cikis/listesi', methods=['GET'])
def cikis_listesi_api():
    try:
        bayi_kodu, username = get_current_active_bayi()
        if not bayi_kodu or bayi_kodu in ('__YETKISIZ__', '__NONE__'):
            return jsonify({'success': True, 'kayitlar': [], 'toplam': 0})

        limit = request.args.get('limit', type=int)

        conn = sqlite3.connect(DB_PATH, timeout=10.0)
        conn.execute("PRAGMA busy_timeout=10000")
        c = conn.cursor()

        # Toplam adet sorgusu
        c.execute('SELECT COUNT(*) FROM cikis_kayitlari WHERE (bayi_kodu = ?) AND COALESCE(silindi, 0) = 0', (bayi_kodu,))
        toplam_count = c.fetchone()[0] or 0

        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        if limit and limit > 0:
            c.execute('SELECT * FROM cikis_kayitlari WHERE (bayi_kodu = ?) AND COALESCE(silindi, 0) = 0 ORDER BY id DESC LIMIT ?', (bayi_kodu, limit))
        else:
            c.execute('SELECT * FROM cikis_kayitlari WHERE (bayi_kodu = ?) AND COALESCE(silindi, 0) = 0 ORDER BY id DESC', (bayi_kodu,))
        rows = [dict(r) for r in c.fetchall()]
        conn.close()

        clean_rows = []
        for row in rows:
            clean_row = {}
            for k, v in row.items():
                if k == 'tekrar_uyari':
                    clean_row['tekrar_uyari'] = 1 if (v in (1, '1', True)) else 0
                else:
                    clean_row[k] = "" if v is None else str(v)
            if not clean_row.get('barkod') and clean_row.get('ham_karekod'):
                clean_row['barkod'] = extract_gtin(clean_row['ham_karekod'])
            clean_row['gtin'] = clean_row.get('barkod', '')
            clean_rows.append(clean_row)

        return jsonify({'success': True, 'kayitlar': clean_rows, 'items': clean_rows, 'toplam': toplam_count, 'total': toplam_count})
    except Exception as e:
        logger.error(f"cikis_listesi_api error: {e}", exc_info=True)
        return jsonify({'success': False, 'kayitlar': [], 'items': [], 'toplam': 0, 'total': 0, 'error': str(e)})

@cikis_bp.route('/api/cikis/gruplanmis_urunler', methods=['GET'])
def cikis_gruplanmis_urunler():
    """
    cikis_kayitlari tablosundaki kayıtları ürün adına göre gruplayarak döndürür.
    Kullanıcıya satış ekranındaki 'Çıkış Listesinden Çıkış Yap' modunda kullanılır.
    """
    try:
        bayi_kodu, username = get_current_active_bayi()
        if not bayi_kodu or bayi_kodu in ('__YETKISIZ__', '__NONE__'):
            return jsonify({'success': True, 'toplam_kayit': 0, 'toplam_urun_cesidi': 0, 'gruplar': []})

        conn = get_sqlite_connection(DB_PATH, timeout=30.0)
        conn.execute("PRAGMA busy_timeout=30000")
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute('SELECT * FROM cikis_kayitlari WHERE (bayi_kodu = ?) AND COALESCE(silindi, 0) = 0 ORDER BY id DESC', (bayi_kodu,))
        rows = [dict(r) for r in c.fetchall()]
        conn.close()

        groups = {}
        for r in rows:
            u_adi = (r.get('urun_adi') or 'Tanımsız Ürün').strip()
            if u_adi not in groups:
                groups[u_adi] = {
                    'urun_adi': u_adi,
                    'gtin': r.get('barkod') or '',
                    'toplam_adet': 0,
                    'items': []
                }
            if not groups[u_adi]['gtin'] and r.get('barkod'):
                groups[u_adi]['gtin'] = r.get('barkod')

            groups[u_adi]['toplam_adet'] += 1
            groups[u_adi]['items'].append({
                'id': r.get('id'),
                'seri_no': r.get('seri_no') or '',
                'parti_no': r.get('parti_no') or '',
                'koli_no': r.get('koli_no') or '',
                'skt': r.get('skt') or '',
                'barkod': r.get('barkod') or '',
                'ham_karekod': r.get('ham_karekod') or ''
            })

        grouped_list = list(groups.values())
        grouped_list.sort(key=lambda x: x['urun_adi'])

        # ── Mahsullere Göre Ruhsat Filtreleme ──
        mahsuller_raw = str(request.args.get('mahsuller') or '').strip()
        mahsuller = [m.strip().upper() for m in mahsuller_raw.split(',') if m.strip()]
        if mahsuller:
            session, _, _, _ = get_bkst_authenticated_session()
            filtered_groups = []
            for g in grouped_list:
                is_reg, _ = is_product_registered_for_crops(session, g['urun_adi'], mahsuller)
                if is_reg:
                    filtered_groups.append(g)
            grouped_list = filtered_groups

        return jsonify({
            'success': True,
            'toplam_kayit': len(rows),
            'toplam_urun_cesidi': len(grouped_list),
            'gruplar': grouped_list
        })
    except Exception as e:
        logger.error(f"cikis_gruplanmis_urunler error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e), 'gruplar': []})

@cikis_bp.route('/api/cikis/sil/<int:kayit_id>', methods=['DELETE'])
def cikis_sil(kayit_id):
    try:
        from flask import session as flask_session
        if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
            return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

        bayi_kodu, username = get_current_active_bayi()
        if not bayi_kodu or bayi_kodu in ('__YETKISIZ__', '__NONE__'):
            return jsonify({'success': False, 'error': 'Aktif bayi oturumu bulunamadı.', 'code': 401}), 401

        del_hk = None
        rev_id = str(int(time.time() * 1000))
        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        with get_dealer_write_lock(bayi_kodu):
            conn = sqlite3.connect(DB_PATH, timeout=10.0)
            conn.execute("PRAGMA busy_timeout=10000")
            c = conn.cursor()
            # Kesin Tenant Filtresi: Başka bayilerin veya bilinmeyen kayıtların silinmesi kesinlikle engellenir
            c.execute('SELECT ham_karekod, bayi_kodu FROM cikis_kayitlari WHERE id = ? AND (bayi_kodu = ?) AND COALESCE(silindi, 0) = 0', (kayit_id, bayi_kodu))
            row_del = c.fetchone()
            if not row_del:
                conn.close()
                return jsonify({'success': False, 'error': 'Silinecek kayıt bulunamadı veya bu bayiye ait değil.'}), 404

            del_hk = row_del[0]
            if del_hk:
                # Aynı karekoda ait tüm kopyaları da tek seferde silindi olarak işaretle
                c.execute("UPDATE cikis_kayitlari SET silindi = 1, silinme_tarihi = ?, sync_durum = 'BEKLIYOR' WHERE (id = ? OR ham_karekod = ?) AND (bayi_kodu = ?)", (now_str, kayit_id, del_hk, bayi_kodu))
                c.execute('INSERT OR IGNORE INTO senkron_silme_kuyrugu (bayi_kodu, ham_karekod, ts) VALUES (?, ?, ?)', (bayi_kodu, del_hk, now_str))
                mark_locally_deleted(del_hk)
            else:
                c.execute("UPDATE cikis_kayitlari SET silindi = 1, silinme_tarihi = ?, sync_durum = 'BEKLIYOR' WHERE id = ? AND bayi_kodu = ?", (now_str, kayit_id, bayi_kodu))
            
            # Sistem revizyonunu aynı transaction içinde güncelle
            set_system_setting(f"exit_list_rev_{bayi_kodu}", rev_id, conn=conn)
            conn.commit()
            conn.close()

        # Dükkan İstemcisi modu: Silinen kutuyu ana sunucuya da ilet (Sunucu merkez ise iletmeye gerek yok)
        merkez_url = get_merkez_sunucu_url()
        if not _is_server_host() and merkez_url and not request.headers.get('X-Forwarded-From-Client'):
            def _fwd_delete():
                try:
                    import requests
                    c_user, c_pass, _, _ = read_bkst_credentials()
                    target_u = c_user or username or ""
                    target_p = c_pass or ""
                    requests.post(
                        f"{merkez_url.rstrip('/')}/api/sync/delete",
                        json={
                            "ham_karekodlar": [del_hk] if del_hk else [],
                            "bayi_kodu": bayi_kodu,
                            "bkst_kullanici": target_u,
                            "bkst_sifre": target_p
                        },
                        headers={"X-Forwarded-From-Client": "true", "X-Requested-With": "XMLHttpRequest"},
                        timeout=5.0
                    )
                    _flush_pending_deletes(merkez_url)
                except Exception as _ignored_err:
                    logger.debug(f"Suppressed notice: {_ignored_err}")
            if del_hk:
                threading.Thread(target=_fwd_delete, daemon=True).start()

        return jsonify({'success': True, 'revision': rev_id})
    except Exception as e:
        logger.error(f"cikis_sil error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@cikis_bp.route('/api/cikis/sil_by_hk', methods=['DELETE', 'POST'])
def cikis_sil_by_hk():
    try:
        from flask import session as flask_session
        if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
            return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

        data = request.get_json(silent=True) or {}
        hk = data.get('ham_karekod')
        # Bayi kodu yalnızca oturumdan alınır; admin hariç gövdeden gelen parametre kabul edilmez
        if flask_session.get('is_admin') and data.get('bayi_kodu'):
            bayi_kodu = str(data.get('bayi_kodu')).strip()
        else:
            bayi_kodu, _ = get_current_active_bayi()

        if not bayi_kodu or bayi_kodu in ('__YETKISIZ__', '__NONE__'):
            return jsonify({'success': False, 'error': 'Aktif bayi oturumu bulunamadı.', 'code': 401}), 401
        if not hk:
            return jsonify({'success': False, 'error': 'ham_karekod gerekli'})
        
        rev_id = str(int(time.time() * 1000))
        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        with get_dealer_write_lock(bayi_kodu):
            conn = sqlite3.connect(DB_PATH, timeout=10.0)
            conn.execute("PRAGMA busy_timeout=30000")
            c = conn.cursor()
            c.execute("UPDATE cikis_kayitlari SET silindi = 1, silinme_tarihi = ?, sync_durum = 'BEKLIYOR' WHERE ham_karekod = ? AND (bayi_kodu = ?)", (now_str, hk, bayi_kodu))
            c.execute('INSERT OR IGNORE INTO senkron_silme_kuyrugu (bayi_kodu, ham_karekod, ts) VALUES (?, ?, ?)', (bayi_kodu, hk, now_str))
            mark_locally_deleted(hk)
            set_system_setting(f"exit_list_rev_{bayi_kodu}", rev_id, conn=conn)
            conn.commit()
            conn.close()

        merkez_url = get_merkez_sunucu_url()
        if not _is_server_host() and merkez_url and not request.headers.get('X-Forwarded-From-Client'):
            def _fwd_delete_hk():
                try:
                    import requests
                    c_user, c_pass, _, _ = read_bkst_credentials()
                    requests.post(
                        f"{merkez_url.rstrip('/')}/api/sync/delete",
                        json={
                            "ham_karekodlar": [hk],
                            "bayi_kodu": bayi_kodu,
                            "bkst_kullanici": c_user or "",
                            "bkst_sifre": c_pass or ""
                        },
                        headers={"X-Forwarded-From-Client": "true", "X-Requested-With": "XMLHttpRequest"},
                        timeout=5.0
                    )
                    _flush_pending_deletes(merkez_url)
                except Exception as _ignored_err:
                    logger.warning("Senkron yan işlemi başarısız (kayıt yerelde bekliyor, sonra tekrar denenecek): %s", _ignored_err, exc_info=True)
            threading.Thread(target=_fwd_delete_hk, daemon=True).start()

        return jsonify({'success': True, 'revision': rev_id})
    except Exception as e:
        logger.error("cikis_sil_by_hk error: %s", e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@cikis_bp.route('/api/cikis/temizle', methods=['POST'])
def cikis_temizle():
    try:
        from flask import session as flask_session
        data = request.get_json(silent=True) or {}
        bayi_kodu = None
        if flask_session.get('dealer_logged_in') or flask_session.get('is_admin'):
            if flask_session.get('is_admin') and data.get('bayi_kodu'):
                bayi_kodu = str(data.get('bayi_kodu')).strip()
            else:
                bayi_kodu, _ = get_current_active_bayi()
        else:
            from blueprints.sync_bp import _authenticate_dealer_request
            ok, err, status_code, b_kodu, _ = _authenticate_dealer_request(data)
            if ok and b_kodu:
                bayi_kodu = b_kodu
            else:
                return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

        if not bayi_kodu or bayi_kodu in ('__YETKISIZ__', '__NONE__'):
            return jsonify({'success': False, 'error': 'Aktif bayi oturumu bulunamadı.', 'code': 401}), 401

        rev_id = str(int(time.time() * 1000))
        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        with _db_write_lock:
            conn = get_sqlite_connection(DB_PATH, timeout=30.0)
            conn.execute("PRAGMA busy_timeout=30000")
            c = conn.cursor()

            # Silinecek aktif karekodları al ve kuyruğa ekle (internet olmasa bile sunucuya iletilecek)
            c.execute('SELECT ham_karekod FROM cikis_kayitlari WHERE (bayi_kodu = ?) AND COALESCE(silindi, 0) = 0', (bayi_kodu,))
            hks_cleared = [r[0] for r in c.fetchall() if r[0]]

            c.execute('UPDATE cikis_kayitlari SET silindi = 1, silinme_tarihi = ?, sync_durum = "BEKLIYOR" WHERE (bayi_kodu = ?) AND COALESCE(silindi, 0) = 0', (now_str, bayi_kodu))
            if hks_cleared:
                c.executemany('INSERT OR IGNORE INTO senkron_silme_kuyrugu (bayi_kodu, ham_karekod, ts) VALUES (?, ?, ?)', [(bayi_kodu, hk, now_str) for hk in hks_cleared])

            set_system_setting(f"exit_list_rev_{bayi_kodu}", rev_id, conn=conn)
            conn.commit()
            conn.close()

        merkez_url = get_merkez_sunucu_url()
        if not _is_server_host() and merkez_url and not request.headers.get('X-Forwarded-From-Client'):
            def _fwd_clear():
                try:
                    import requests
                    c_user, c_pass, _, _ = read_bkst_credentials()
                    requests.post(
                        f"{merkez_url.rstrip('/')}/api/cikis/temizle",
                        json={
                            "bayi_kodu": bayi_kodu,
                            "bkst_kullanici": c_user or "",
                            "bkst_sifre": c_pass or ""
                        },
                        headers={"X-Forwarded-From-Client": "true", "X-Requested-With": "XMLHttpRequest"},
                        timeout=6.0
                    )
                    _flush_pending_deletes(merkez_url)
                except Exception as _ignored_err:
                    logger.warning("Senkron yan işlemi başarısız (kayıt yerelde bekliyor, sonra tekrar denenecek): %s", _ignored_err, exc_info=True)
            threading.Thread(target=_fwd_clear, daemon=True).start()

        return jsonify({'success': True, 'revision': rev_id, 'mesaj': 'Tüm çıkış kayıtları temizlendi.'})
    except Exception as e:
        logger.error(f"cikis_temizle error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)})

@cikis_bp.route('/api/cikis/indir', methods=['GET'])
def cikis_indir():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.'}), 401
    bayi_kodu, username = get_current_active_bayi()
    conn = get_sqlite_connection(DB_PATH, timeout=30.0)
    try:
        df = pd.read_sql_query('SELECT * FROM cikis_kayitlari WHERE (bayi_kodu = ?) AND COALESCE(silindi, 0) = 0 ORDER BY id DESC', conn, params=(bayi_kodu,))
    finally:
        conn.close()

    if 'kullanici_adi' in df.columns:
        df = df.drop(columns=['kullanici_adi'])

    if 'barkod' in df.columns and 'ham_karekod' in df.columns:
        for idx, row in df.iterrows():
            b_val = str(row.get('barkod') or '').strip()
            if not b_val and pd.notna(row.get('ham_karekod')):
                parsed = parse_gs1_qr(str(row['ham_karekod']))
                if parsed and parsed.get('gtin'):
                    df.at[idx, 'barkod'] = str(parsed['gtin'])

    df = df.rename(columns={
        'id':            'ID',
        'tarih':         'Tarih/Saat',
        'urun_adi':      'Ürün Adı',
        'barkod':        'Gtin/Barkod',
        'koli_no':       'Koli Numarası',
        'seri_no':       'Seri Numarası',
        'parti_no':      'Parti Numarası',
        'palet_no':      'Palet Numarası',
        'uretim_tarihi': 'Üretim Tarihi',
        'skt':           'Son Kullanma Tarihi',
        'ham_karekod':   'Tam Karekod',
        'tekrar_uyari':  'Tekrar Okutuldu'
    })

    if not df.empty:
        for _col in df.select_dtypes(include=['object', 'string']).columns:
            df[_col] = df[_col].apply(lambda v: re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', str(v)) if pd.notna(v) else v)

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Sistemden Çıkışlar')
    output.seek(0)
    del df
    import gc
    gc.collect()

    fname = f'cikis_listesi_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
    return send_file(output, as_attachment=True, download_name=fname,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

@cikis_bp.route('/api/cikis/excel_yukle', methods=['POST'])
def cikis_excel_yukle():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401
    """
    Excel dosyasından veya kopyalanıp yapıştırılan çoklu karekod listesinden
    ürünleri ayrıştırarak aktif bayinin çıkış listesine ekler.
    """
    conn = None
    try:
        bayi_kodu, username = get_current_active_bayi()
        if not bayi_kodu or bayi_kodu in ('__YETKISIZ__', '__NONE__'):
            return jsonify({'success': False, 'error': 'Yetkisiz işlem. Lütfen giriş yapınız.'}), 403

        b_info = get_bayi_by_code(bayi_kodu)
        if b_info and b_info[3]:
            c_user = decrypt_credential(b_info[3])
            c_pass = decrypt_credential(b_info[4]) if b_info[4] else ""
            c_gln = b_info[5] or ""
            c_name = b_info[2] or ""
        else:
            c_user, c_pass, c_gln, c_name = read_bkst_credentials()
        if c_user:
            username = c_user

        raw_items = extract_raw_items_from_request(request)

        if not raw_items:
            return jsonify({'success': False, 'error': 'Excel dosyasında veya yapıştırılan metinde okunabilir karekod bulunamadı.'})

        # Tekilleştir (Karekod bazında)
        seen_in_batch = set()
        unique_items = []
        for item in raw_items:
            q_clean = item.get('qr', '')
            n_qr = normalize_qr(q_clean)
            if n_qr and n_qr not in seen_in_batch:
                seen_in_batch.add(n_qr)
                item['norm_qr'] = n_qr
                unique_items.append(item)

        df_cache, qr_map, gtin_map, koli_map = get_bkst_cache()
        g_map = build_gtin_name_map()

        is_client_offline = request.cookies.get('offline_mode') == '1' or request.args.get('offline') == '1'
        has_net = is_internet_available(ttl=3.0) if not is_client_offline else False
        has_depo = bool(df_cache is not None and not df_cache.empty)
        is_online_mode = (not is_client_offline) and has_net and has_depo
        data_body = request.get_json(silent=True) or {}
        # Excel dosya yüklemelerinde force_import varsayılan olarak etkindir
        form_force = request.form.get('force_import')
        if form_force is not None:
            force_import = str(form_force).strip().lower() in ('1', 'true')
        else:
            force_import = bool(data_body.get('force_import', True))

        form_temizle = request.form.get('temizle_once')
        if form_temizle is not None:
            temizle_once = str(form_temizle).strip().lower() in ('1', 'true')
        else:
            temizle_once = bool(data_body.get('temizle_once', False))
        stokta_yok_count = 0
        has_cache_data = df_cache is not None and (not df_cache.empty if hasattr(df_cache, 'empty') else len(df_cache) > 0)

        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        dev_id = str(request.cookies.get('bkst_device_id') or 'excel_import').strip()
        dev_name = "Excel Aktarımı"

        conn = get_sqlite_connection(DB_PATH, timeout=30.0)
        c = conn.cursor()

        if temizle_once:
            c.execute("UPDATE cikis_kayitlari SET silindi = 1, silinme_tarihi = ?, sync_durum = 'BEKLIYOR' WHERE (bayi_kodu = ?) AND COALESCE(silindi, 0) = 0", (now_str, bayi_kodu))
            existing_db = {}
        else:
            c.execute("SELECT id, ham_karekod, COALESCE(silindi, 0) FROM cikis_kayitlari WHERE (bayi_kodu = ?)", (bayi_kodu,))
            existing_db = {}
            for r_id, r_hk, r_sil in c.fetchall():
                if r_hk:
                    existing_db[r_hk.lower()] = (r_id, r_sil)

        insert_rows = []
        inserted_records = []
        restored_updates = []
        atlanan_count = 0

        for item in unique_items:
            raw_qr = item['qr']
            n_qr = item['norm_qr']
            hk_low = n_qr.lower()

            if (not temizle_once) and hk_low in existing_db:
                e_id, e_sil = existing_db[hk_low]
                if e_sil == 0:
                    atlanan_count += 1
                    continue

            # Ürün alanlarını zenginleştir
            # Excel'den gelen urun_adi varsa temizle ve önceliklendir
            u_adi = (item.get('urun_adi') or '').strip()
            if u_adi.lower() in ('nan', 'none', 'null', '-'):
                u_adi = ''

            # Barkod / GTIN (Excel'den)
            b_col = (item.get('barkod') or '').strip()
            if b_col.lower() in ('nan', 'none', 'null', '-'):
                b_col = ''

            match_row = resolve_product_from_cache(raw_qr, df_cache, qr_map, gtin_map) if has_cache_data else None

            # Online modda depoda olmayan ürünleri engelle (force_import yoksa)
            if not match_row and is_online_mode and not force_import:
                logger.warning(f"cikis_excel_yukle: Online modda depoda olmayan karekod atlandi: {raw_qr}")
                stokta_yok_count += 1
                continue
            parsed = parse_gs1_qr(raw_qr)

            # Ürün Adı Excel'de yoksa depodan veya parse edilen veriden al
            if not u_adi and match_row:
                u_adi = str(match_row.get('Ürün Adı', '')).strip()

            if not b_col and match_row:
                b_col = str(match_row.get('Gtin Numarası') or match_row.get('Gtin / Barkod') or match_row.get('gtin') or '').strip()
            if not b_col:
                b_col = str(parsed.get('gtin') or extract_gtin(raw_qr) or '').strip()

            # Ürün Adı hala boşsa GTIN haritasından bul
            if not u_adi:
                if b_col and b_col in g_map:
                    u_adi = g_map[b_col]
                elif b_col:
                    u_adi = f"Ürün (GTIN: {b_col})"
                else:
                    u_adi = f"Excel Ürünü ({raw_qr[:16]})"

            # Diğer alanlar (Excel verisi her zaman öncelikli!)
            k_no = (item.get('koli_no') or '').strip()
            if not k_no and match_row:
                k_no = str(match_row.get('Koli Numarası', '')).strip()

            s_no = (item.get('seri_no') or '').strip()
            if not s_no and match_row:
                s_no = str(match_row.get('Seri Numarası', '')).strip()
            if not s_no:
                s_no = str(parsed.get('seri_no') or extract_sn(raw_qr) or '').strip()

            p_no = (item.get('parti_no') or '').strip()
            if not p_no and match_row:
                p_no = str(match_row.get('Parti Numarası', '')).strip()
            if not p_no:
                p_no = str(parsed.get('parti_no') or extract_lot(raw_qr) or '').strip()

            pal_no = (item.get('palet_no') or '').strip()
            if not pal_no and match_row:
                pal_no = str(match_row.get('Palet Numarası', '')).strip()

            ur_t = (item.get('uretim_tarihi') or '').strip()
            if not ur_t and match_row:
                ur_t = str(match_row.get('Üretim Tarihi', '')).strip()
            if not ur_t:
                ur_t = str(parsed.get('uretim_tarihi') or '').strip()

            sk_t = (item.get('skt') or '').strip()
            if not sk_t and match_row:
                sk_t = str(match_row.get('Son Kullanma Tarihi', '')).strip()
            if not sk_t:
                sk_t = str(parsed.get('skt') or '').strip()

            if hk_low in existing_db:
                e_id, e_sil = existing_db[hk_low]
                # Geçmişte silinmiş olan kaydı Excel'deki güncel verilerle canlandır
                restored_updates.append((now_str, u_adi, b_col, k_no, s_no, p_no, pal_no, ur_t, sk_t, raw_qr, dev_name, dev_id, e_id))
                rec = {
                    'id': e_id, 'tarih': now_str, 'urun_adi': u_adi, 'barkod': b_col, 'koli_no': k_no,
                    'seri_no': s_no, 'parti_no': p_no, 'palet_no': pal_no, 'uretim_tarihi': ur_t,
                    'skt': sk_t, 'ham_karekod': raw_qr, 'tekrar_uyari': 0,
                    'cihaz_adi': dev_name, 'cihaz_id': dev_id, 'bayi_kodu': bayi_kodu, 'sync_durum': 'BEKLIYOR'
                }
                inserted_records.append(rec)
            else:
                insert_rows.append((now_str, u_adi, b_col, k_no, s_no, p_no, pal_no, ur_t, sk_t, raw_qr, 0, username, dev_name, dev_id, bayi_kodu))
                rec = {
                    'tarih': now_str, 'urun_adi': u_adi, 'barkod': b_col, 'koli_no': k_no,
                    'seri_no': s_no, 'parti_no': p_no, 'palet_no': pal_no, 'uretim_tarihi': ur_t,
                    'skt': sk_t, 'ham_karekod': raw_qr, 'tekrar_uyari': 0,
                    'cihaz_adi': dev_name, 'cihaz_id': dev_id, 'bayi_kodu': bayi_kodu, 'sync_durum': 'BEKLIYOR'
                }
                inserted_records.append(rec)

        if restored_updates:
            c.executemany("""
                UPDATE cikis_kayitlari SET 
                    silindi = 0, silinme_tarihi = NULL, tarih = ?, urun_adi = ?, barkod = ?, 
                    koli_no = ?, seri_no = ?, parti_no = ?, palet_no = ?, uretim_tarihi = ?, 
                    skt = ?, ham_karekod = ?, cihaz_adi = ?, cihaz_id = ?, sync_durum = 'BEKLIYOR'
                WHERE id = ?
            """, restored_updates)

        if insert_rows:
            # Silinmiş eski kayıtları temizle ki temiz ve taze aktif kayıtlar eklensin
            for r_item in insert_rows:
                c.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu = ? AND (ham_karekod = ? OR (seri_no = ? AND seri_no != '')) AND COALESCE(silindi, 0) = 1", (bayi_kodu, r_item[9], r_item[4]))
            c.executemany('''INSERT INTO cikis_kayitlari
                (tarih, urun_adi, barkod, koli_no, seri_no, parti_no, palet_no,
                 uretim_tarihi, skt, ham_karekod, tekrar_uyari, kullanici_adi, cihaz_adi, cihaz_id, sync_durum, bayi_kodu)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'BEKLIYOR', ?)''', insert_rows)

            pass

        conn.commit()
        conn.close()
        conn = None

        rev_id = str(int(time.time() * 1000))
        set_system_setting(f"exit_list_rev_{bayi_kodu}", rev_id)

        # Arka planda sunucuya aktar
        merkez_url = get_merkez_sunucu_url()
        if merkez_url and not _is_server_host() and inserted_records:
            def _fwd_excel_push():
                try:
                    import requests
                    requests.post(
                        f"{merkez_url.rstrip('/')}/api/sync/push",
                        json={
                            "bayi_kodu": bayi_kodu,
                            "bkst_kullanici": c_user or username or "",
                            "bkst_sifre": (encrypt_credential(c_pass) if c_pass else ""),
                            "gln_no": c_gln or "",
                            "bayi_adi": c_name or "",
                            "temizle_once": temizle_once,
                            "cikis_kayitlari": inserted_records
                        },
                        headers={"X-Forwarded-From-Client": "true", "X-Requested-With": "XMLHttpRequest"},
                        timeout=15.0
                    )
                except Exception as _ignored_err:
                    logger.warning("Senkron yan işlemi başarısız (kayıt yerelde bekliyor, sonra tekrar denenecek): %s", _ignored_err, exc_info=True)
            threading.Thread(target=_fwd_excel_push, daemon=True).start()

        import gc
        gc.collect()

        toplam_eklenen = len(insert_rows) + len(restored_updates)
        return jsonify({
            'success': True,
            'eklenen': toplam_eklenen,
            'atlanan': atlanan_count,
            'toplam': len(unique_items),
            'stokta_yok': stokta_yok_count,
            'message': f"{toplam_eklenen} adet ürün başarıyla çıkış listesine eklendi." + (f" ({atlanan_count} ürün zaten listede olduğu için atlandı)" if atlanan_count > 0 else "") + (f" ({stokta_yok_count} ürün depoda bulunamadığı için atlandı)" if (stokta_yok_count > 0 and not force_import) else "")
        })

    except Exception as e:
        logger.error(f"cikis_excel_yukle error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f"Excel aktarım hatası: {str(e)}"})
    finally:
        if conn:
            try:
                conn.close()
            except Exception as _e_ign:
                logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

