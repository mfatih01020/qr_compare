# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - BKU BILGI VE ZARARLI REHBERI MOTORU (BKU ENGINE)
Bakanlik ruhsatlari, alt bitki cozumleme, dinamik dozaj ve hedef tespit kurallari.
GEMINI.md Anayasasi Kural 3.1 (Isim Sabitligi) ve Kural 9.2 ile tam uyumlu.
"""
import os
import re
import sys
import json
import sqlite3
import logging
import threading
import time
import urllib.parse
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple
import requests

from core.constants import DB_PATH
from core.crypto import decrypt_credential
from data.crop_plants import PREDEFINED_CROP_SUB_PLANTS
from data.bku_seed import INITIAL_BKU_SEED_DATA
from services.bku_variant_matcher import (
    extract_bku_signature, is_variant_compatible, signatures_conflict,
    KNOWN_GTIN_RUHSAT_MAP, get_masnamen_seed_records
)

logger = logging.getLogger("qr_compare.bku_engine")
SSL_VERIFY = True
_REAL_PEST_CACHE = {}
_DYNAMIC_BKU_CACHE = {}
_PLANT_BKU_RUHSAT_CACHE = {}
# Gecici ag hatasinin kalici "ruhsatsiz" sonucuna donusmemesi icin olumsuz sonuc sureli tutulur
_PLANT_BKU_RUHSAT_NEG_TS = {}
_RUHSAT_NEGATIVE_TTL_SEC = 300
_UNIT_SIZE_RE = re.compile(r'^\d+(?:[.,]\d+)?(?:LT|L|KG|GR|G|ML|CC)$')
_CROP_SUB_PLANTS_CACHE = {}
_SMART_ROUTING_RAM_CACHE = {}


def _get_app_symbol(name, fallback=None):
    app_m = sys.modules.get('app')
    if app_m and hasattr(app_m, name):
        return getattr(app_m, name)
    try:
        import app
        return getattr(app, name, fallback)
    except Exception:
        return fallback

get_current_active_bayi = lambda *a, **kw: _get_app_symbol('get_current_active_bayi')(*a, **kw)
get_bayi_by_code = lambda *a, **kw: _get_app_symbol('get_bayi_by_code')(*a, **kw)
read_bkst_credentials = lambda *a, **kw: _get_app_symbol('read_bkst_credentials')(*a, **kw)
get_bkst_authenticated_session = lambda *a, **kw: _get_app_symbol('get_bkst_authenticated_session')(*a, **kw)
get_merkez_sunucu_url = lambda *a, **kw: _get_app_symbol('get_merkez_sunucu_url')(*a, **kw)
_is_server_host = lambda *a, **kw: _get_app_symbol('_is_server_host')(*a, **kw)
_sync_http_post = lambda *a, **kw: _get_app_symbol('_sync_http_post')(*a, **kw)
get_system_setting = lambda *a, **kw: _get_app_symbol('get_system_setting')(*a, **kw)
set_system_setting = lambda *a, **kw: _get_app_symbol('set_system_setting')(*a, **kw)
ensure_db_schema = lambda *a, **kw: _get_app_symbol('ensure_db_schema')(*a, **kw)

_CROP_SUB_PLANTS_CACHE = {}
_SMART_ROUTING_RAM_CACHE = {}

def _tr_norm(s):
    tbl = str.maketrans('İıŞşĞğÜüÖöÇç', 'IiSsGgUuOoCc')
    return str(s or '').translate(tbl).upper()

def brand_in_text(brand, text):
    """Marka, metinde bir kelimenin BASINDA geciyor mu? (SALTO icinde ALTO eslesmez)"""
    b = _tr_norm(brand).strip()
    if not b:
        return False
    return re.search(r'(?<![A-Z0-9])' + re.escape(b), _tr_norm(text)) is not None

def _name_words(sample_urun):
    """Ambalaj boyutu olmayan anlamli kelimeler (VOLT/SALT gibi LT ile biten markalar korunur)."""
    return [w for w in re.split(r'[\s\(\)\[\]\/\-\_]+', _tr_norm(sample_urun))
            if len(w) >= 2 and not _UNIT_SIZE_RE.match(w) and not w.isdigit()]

# ── 1. TÜRKİYE TARIMINDAKİ TÜM MAHSULLER İÇİN RESMİ BAKANLIK ALT BİTKİ HARİTASI ─
from data.crop_plants import PREDEFINED_CROP_SUB_PLANTS

# ── 2. AKILLI İLAÇ KATEGORİ & HEDEF TESPİTİ (INTENT DETECTOR) ─────────────────
def detect_pesticide_intent(urun_adi):
    """
    İlaç adından ve etken maddesinden ilacın tarımsal türünü anında saptar.
    Bu sayede satış anında 40 farklı zararlı taranmaz, hedef alt bitkiye ışık hızında yönlendirilir.
    """
    u = _tr_norm(urun_adi)
    
    # 1. Salyangoz & Sümüklüböcek Peletleri (Kültür Bitkileri)
    if any(k in u for k in ['PELLET', 'PELET', 'TALDEX', 'SALYANGOZ', 'SUMUKLU', 'METALDEHYD', 'HELIM', 'METADEX', 'CUBELS', 'PASCHA', 'SUPERFLOR', 'MOLTOX', 'ALLOWIN']):
        return 'MOLLUSCICIDE'
        
    # 2. Kemirgen & Tarla Faresi İlaçları (Kültür Bitkileri)
    if any(k in u for k in ['FARE', 'RODENT', 'BRODIFACOUM', 'BROMADIOLONE', 'RACUMIN', 'FENDON']):
        return 'RODENTICIDE'
        
    # 3. Total Yabancı Ot İlaçları (Glifosat / Diquat / Bahçe Altı)
    if any(k in u for k in ['KORFOSAT', 'AGNOROUND', 'ROUNDUP', 'KNOCKDOWN', 'GLIFOSAT', 'GLYPHOSATE', 'KORQUID', 'DIQUAT', 'REGLONE']):
        return 'TOTAL_HERBICIDE'
        
    # 4. Mısır Herbisitleri
    if any(k in u for k in ['TAGULA', 'RIBASSO', 'NICOSULFURON', 'FORAMSULFURON', 'MESOTRIONE', 'ELUMIS', 'LAUDIS', 'CALARIS']):
        return 'CORN_HERBICIDE'
        
    # 5. Hububat / Buğday / Arpa Herbisitleri
    if any(k in u for k in ['MUSTANG', 'GRANSTAR', '2,4-D', 'TRIBENURON', 'SEKATOR', 'LANCELOT']):
        return 'CEREAL_HERBICIDE'
        
    return 'GENERAL'

# ── 3. TEMEL BİLGİ BANKASI VERİLERİ (BAKANLIK RESMİ EŞLEŞMELERİ) ───────────────
from data.bku_seed import INITIAL_BKU_SEED_DATA

# BKU Bilgi Havuzu yalnizca Merkez Sunucu veritabaninda saklanir ve API ile dagitilir.

def seed_bku_knowledge_base():
    """
    Yerel veritabanındaki bkst_ilac_rehberi tablosuna temel BKST resmi eşleşmelerini ekler.
    Böylece sistem hiçbir internet araması yapmadan 0 ms'de eşleşme bulur.
    """
    try:
        ensure_db_schema()
        conn = sqlite3.connect(DB_PATH, timeout=15.0)
        c = conn.cursor()
        all_seeds = list(INITIAL_BKU_SEED_DATA) + get_masnamen_seed_records()
        for item in all_seeds:
            c.execute('''INSERT OR IGNORE INTO bkst_ilac_rehberi 
                (clean_brand, sample_urun, mahsul_grubu, bitki_no, bitki_adi, zararli_no, zararli_adi, doz_miktar, birim, olcu, active_no, active_name, form_no, form_name, ruhsat_no, bku_adi, oncelik_sirasi, durum, kaynak, dogrulama_sayisi, guncelleme_tarihi)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'AKTIF', 'TOHUM', 1, datetime('now'))''',
                (item['clean_brand'], item['sample_urun'], item['mahsul_grubu'], item['bitki_no'], item['bitki_adi'], item['zararli_no'], item['zararli_adi'], item['doz_miktar'], item['birim'], item['olcu'], item['active_no'], item['active_name'], item['form_no'], item['form_name'], item['ruhsat_no'], item['bku_adi'], item['oncelik_sirasi']))
        conn.commit()
        conn.close()
    except Exception as e_s:
        logger.debug(f"seed_bku_knowledge_base notice: {e_s}")

def _extract_brands_from_product_names(rows):
    brands = set()
    for r in rows:
        name = (r[0] if isinstance(r, (tuple, list)) else r or '').strip()
        if not name:
            continue
        cb = _tr_norm(re.split(r'[\s\(\[\d]', name)[0].strip())
        if len(cb) < 2 and name.split():
            cb = _tr_norm(name.split()[0])
        if cb and len(cb) >= 2:
            brands.add(cb)
        parts = name.split()
        if len(parts) >= 2:
            cb2 = _tr_norm(parts[1])
            if len(cb2) >= 3 and not any(ch.isdigit() for ch in cb2):
                brands.add(cb2)
    return sorted(list(brands))

from data.manufacturers import MAJOR_BKU_MANUFACTURERS

def get_local_inventory_drugs(username=""):
    """
    Bayinin yerel veritabanındaki (bkst_depo_verileri) gerçek stok ürünlerinden
    yalnızca bayinin elinde bulunan İLAÇLARIN (ürünlerin) anahtar isimlerini çıkarır.
    Şirket markası yerine (örn. Koruma) doğrudan ilacın adını (örn. BAKIR, KORUMA BAKIR) hedefler;
    böylece şirketin bayide olmayan diğer yüzlerce ilacı indirilmez!
    """
    try:
        conn = sqlite3.connect(DB_PATH, timeout=10.0)
        c = conn.cursor()
        rows = []
        if not username:
            # GEMINI.md Kural 4.1: Bayi kimliği yoksa ASLA tüm bayileri tarama!
            conn.close()
            return []

        u_candidates = {str(username).strip()}
        try:
            b_info = get_bayi_by_code(username)
            if b_info:
                if b_info[1]:
                    u_candidates.add(str(b_info[1]).strip())
                if b_info[3]:
                    dec_u = decrypt_credential(b_info[3]).strip()
                    if dec_u:
                        u_candidates.add(dec_u)
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
        u_list = [u for u in u_candidates if u]
        if not u_list:
            conn.close()
            return []

        ph = ','.join(['?'] * len(u_list))
        c.execute(f"SELECT DISTINCT urun_adi FROM bkst_depo_verileri WHERE kullanici_adi IN ({ph})", tuple(u_list))
        rows = c.fetchall()
        if not rows:
            c.execute(f"SELECT DISTINCT urun_adi FROM cikis_kayitlari WHERE bayi_kodu IN ({ph}) AND COALESCE(silindi, 0) = 0", tuple(u_list))
            rows = c.fetchall()
        conn.close()

        drugs = set()
        for r in rows:
            raw_name = str(r[0] or '').strip()
            if not raw_name:
                continue
            # Paketleme ve ambalaj eklerini temizle (Örn: (1 KG), (500 ML))
            cleaned = re.sub(r'\(.*?\)', '', raw_name)
            cleaned = re.sub(r'\b\d+\s*(?:lt|l|kg|gr|g|ml|cc|adet|pk|paket)\b', '', cleaned, flags=re.IGNORECASE)
            tokens = [w for w in re.split(r'[\s\-_/,\.]+', _tr_norm(cleaned)) if len(w) >= 2 and not w.isdigit()]
            if not tokens:
                continue
            first_w = tokens[0]
            if first_w in MAJOR_BKU_MANUFACTURERS:
                if len(tokens) >= 2:
                    drugs.add(tokens[1])
                    drugs.add(f"{tokens[0]} {tokens[1]}")
                    if len(tokens) >= 3 and tokens[2] not in ('WP', 'EC', 'SC', 'SL', 'WG', 'SP', 'OD', 'DF', 'EW', 'CS'):
                        drugs.add(f"{tokens[0]} {tokens[1]} {tokens[2]}")
                        drugs.add(f"{tokens[1]} {tokens[2]}")
                else:
                    drugs.add(tokens[0])
            else:
                drugs.add(tokens[0])
                if len(tokens) >= 2 and tokens[1] not in ('WP', 'EC', 'SC', 'SL', 'WG', 'SP', 'OD', 'DF', 'EW', 'CS'):
                    drugs.add(f"{tokens[0]} {tokens[1]}")

        return sorted(list(drugs))
    except Exception as e:
        logger.debug(f"get_local_inventory_drugs error: {e}")
        return []

def get_local_inventory_brands(username=""):
    """
    Bayinin yerel veritabanındaki (bkst_depo_verileri) gerçek stok ürünlerinden
    temiz marka isimlerini (clean_brand) çıkarır. Hem TC/kullanıcı adı hem de bayi_kodu ile eşleşir.
    """
    try:
        conn = sqlite3.connect(DB_PATH, timeout=5.0)
        c = conn.cursor()
        if not username:
            # GEMINI.md Kural 4.1: Bayi kimliği yoksa ASLA tüm bayileri tarama!
            conn.close()
            return []

        u_candidates = {str(username).strip()}
        try:
            b_info = get_bayi_by_code(username)
            if b_info:
                if b_info[1]:
                    u_candidates.add(str(b_info[1]).strip())
                if b_info[3]:
                    dec_u = decrypt_credential(b_info[3]).strip()
                    if dec_u:
                        u_candidates.add(dec_u)
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
        u_list = [u for u in u_candidates if u]
        if not u_list:
            conn.close()
            return []

        ph = ','.join(['?'] * len(u_list))
        c.execute(f"SELECT DISTINCT urun_adi FROM bkst_depo_verileri WHERE kullanici_adi IN ({ph})", tuple(u_list))
        rows = c.fetchall()
        if not rows:
            c.execute(f"SELECT DISTINCT urun_adi FROM cikis_kayitlari WHERE bayi_kodu IN ({ph}) AND COALESCE(silindi, 0) = 0", tuple(u_list))
            rows = c.fetchall()
        conn.close()
        return _extract_brands_from_product_names(rows)
    except Exception as e:
        logger.debug(f"get_local_inventory_brands error: {e}")
        return []

def _get_bku_rehber_rows(since_ts="", limit=3000, brands=None, drugs=None, bayi_kodu=""):
    """
    Merkezi Bulut Bilgi Havuzu (3. Katman) senkronizasyonu için bkst_ilac_rehberi kayıtlarını döndürür.
    Eğer drugs (bayi depo stoklarındaki gerçek ilaç isimleri) verilmişse, üretici markasının
    (örn. Koruma) tüm kataloğunu indirmek yerine YALNIZCA o bayinin deposunda bulunan ilaçlara ait
    reçete/ruhsat kombinasyonlarını döner.
    """
    rows_out = []
    try:
        conn = sqlite3.connect(DB_PATH, timeout=8.0)
        c = conn.cursor()

        # Eğer drugs veya brands belirtilmemiş fakat bayi_kodu verilmişse, sunucudaki depo/satış kayıtlarından bayinin ilaçlarını bul
        if (not brands or not drugs) and bayi_kodu:
            try:
                if not drugs:
                    drugs = get_local_inventory_drugs(bayi_kodu)
                if not brands:
                    brands = get_local_inventory_brands(bayi_kodu)
            except Exception as _e_deduce:
                logger.debug(f"bayi_kodu drug deduction notice: {_e_deduce}")

        clean_brands = list({_tr_norm(b).strip() for b in brands if _tr_norm(b).strip()}) if brands else []
        clean_drugs = {_tr_norm(d).strip() for d in drugs if _tr_norm(d).strip()} if drugs else set()

        inv_signatures = []
        known_gtin_ruhsats = set()
        if bayi_kodu:
            try:
                c_inv = conn.cursor()
                u_cand2 = {str(bayi_kodu).strip()}
                try:
                    b_inf2 = get_bayi_by_code(bayi_kodu)
                    if b_inf2:
                        if b_inf2[1]: u_cand2.add(str(b_inf2[1]).strip())
                        if b_inf2[3]:
                            dec_u2 = decrypt_credential(b_inf2[3]).strip()
                            if dec_u2: u_cand2.add(dec_u2)
                except Exception as exc:
                    logger.warning("BKU signature extraction: failed to decrypt dealer credentials for %s: %s", bayi_kodu, exc)
                u_list2 = [u for u in u_cand2 if u]
                if u_list2:
                    ph2 = ','.join(['?'] * len(u_list2))
                    c_inv.execute(f"SELECT DISTINCT urun_adi, gtin FROM bkst_depo_verileri WHERE kullanici_adi IN ({ph2})", tuple(u_list2))
                    d_rows = c_inv.fetchall()
                    for dr in d_rows:
                        u_name = dr[0]
                        gtin_val = dr[1]
                        if u_name:
                            inv_signatures.append(extract_bku_signature(u_name))
                        if gtin_val and gtin_val in KNOWN_GTIN_RUHSAT_MAP:
                            known_gtin_ruhsats.add(KNOWN_GTIN_RUHSAT_MAP[gtin_val]['ruhsat_no'])
            except Exception as _e_inv:
                logger.debug(f"inv_signatures error: {_e_inv}")
        elif drugs:
            for d in drugs:
                inv_signatures.append(extract_bku_signature(d))

        if clean_brands:
            placeholders = ','.join(['?'] * len(clean_brands))
            if since_ts:
                query = f'''
                    SELECT clean_brand, sample_urun, mahsul_grubu, bitki_no, bitki_adi, zararli_no, zararli_adi,
                           doz_miktar, birim, olcu, active_no, active_name, form_no, form_name, ruhsat_no, bku_adi,
                           oncelik_sirasi, COALESCE(durum, 'AKTIF'), COALESCE(kaynak, 'MERKEZ_HAVUZ'), COALESCE(dogrulama_sayisi, 1), guncelleme_tarihi
                    FROM bkst_ilac_rehberi
                    WHERE (clean_brand IN ({placeholders}) OR clean_brand = '*' OR clean_brand = 'GENEL')
                      AND guncelleme_tarihi >= ? AND COALESCE(durum, 'AKTIF') = 'AKTIF'
                    ORDER BY guncelleme_tarihi DESC LIMIT ?
                '''
                c.execute(query, (*clean_brands, since_ts, limit))
            else:
                query = f'''
                    SELECT clean_brand, sample_urun, mahsul_grubu, bitki_no, bitki_adi, zararli_no, zararli_adi,
                           doz_miktar, birim, olcu, active_no, active_name, form_no, form_name, ruhsat_no, bku_adi,
                           oncelik_sirasi, COALESCE(durum, 'AKTIF'), COALESCE(kaynak, 'MERKEZ_HAVUZ'), COALESCE(dogrulama_sayisi, 1), guncelleme_tarihi
                    FROM bkst_ilac_rehberi
                    WHERE (clean_brand IN ({placeholders}) OR clean_brand = '*' OR clean_brand = 'GENEL')
                      AND COALESCE(durum, 'AKTIF') = 'AKTIF'
                    ORDER BY oncelik_sirasi ASC, id DESC LIMIT ?
                '''
                c.execute(query, (*clean_brands, limit))
        else:
            if since_ts:
                c.execute('''
                    SELECT clean_brand, sample_urun, mahsul_grubu, bitki_no, bitki_adi, zararli_no, zararli_adi,
                           doz_miktar, birim, olcu, active_no, active_name, form_no, form_name, ruhsat_no, bku_adi,
                           oncelik_sirasi, COALESCE(durum, 'AKTIF'), COALESCE(kaynak, 'MERKEZ_HAVUZ'), COALESCE(dogrulama_sayisi, 1), guncelleme_tarihi
                    FROM bkst_ilac_rehberi
                    WHERE guncelleme_tarihi >= ? AND COALESCE(durum, 'AKTIF') = 'AKTIF'
                    ORDER BY guncelleme_tarihi DESC LIMIT ?
                ''', (since_ts, limit))
            else:
                c.execute('''
                    SELECT clean_brand, sample_urun, mahsul_grubu, bitki_no, bitki_adi, zararli_no, zararli_adi,
                           doz_miktar, birim, olcu, active_no, active_name, form_no, form_name, ruhsat_no, bku_adi,
                           oncelik_sirasi, COALESCE(durum, 'AKTIF'), COALESCE(kaynak, 'MERKEZ_HAVUZ'), COALESCE(dogrulama_sayisi, 1), guncelleme_tarihi
                    FROM bkst_ilac_rehberi
                    WHERE COALESCE(durum, 'AKTIF') = 'AKTIF'
                    ORDER BY oncelik_sirasi ASC, id DESC LIMIT ?
                ''', (limit,))

        for r in c.fetchall():
            cb_val = _tr_norm(r[0] or '').strip()
            bku_val = _tr_norm(r[15] or '').strip()
            sample_val = _tr_norm(r[1] or '').strip()

            ruhsat_val = str(r[14] or '').strip()

            # 🎯 1. BİREBİR GTIN / RUHSAT EŞLEŞMESİ (ADIM 2):
            is_direct_ruhsat = bool(known_gtin_ruhsats and ruhsat_val in known_gtin_ruhsats)

            # 🎯 2. FORMÜLASYON VE KONSANTRASYON UYUMU (ADIM 1):
            if is_direct_ruhsat:
                pass
            elif inv_signatures:
                is_comp = is_variant_compatible(bku_val, inv_signatures) if bku_val else is_variant_compatible(sample_val, inv_signatures)
                if not is_comp:
                    continue
            elif clean_drugs:
                is_matched = any(
                    (d in bku_val) or (d in sample_val) or (d == cb_val) or (cb_val in d and cb_val not in ('*', 'GENEL'))
                    for d in clean_drugs
                )
                if not is_matched:
                    continue

            rows_out.append({
                'clean_brand': r[0], 'sample_urun': r[1], 'mahsul_grubu': r[2],
                'bitki_no': str(r[3]), 'bitki_adi': r[4], 'zararli_no': str(r[5]), 'zararli_adi': r[6],
                'doz_miktar': float(r[7] or 0), 'birim': r[8], 'olcu': r[9],
                'active_no': str(r[10] or '0'), 'active_name': r[11] or '',
                'form_no': str(r[12] or '0'), 'form_name': r[13] or '',
                'ruhsat_no': str(r[14] or ''), 'bku_adi': r[15] or '',
                'oncelik_sirasi': int(r[16] or 10), 'durum': r[17] or 'AKTIF',
                'kaynak': r[18] or 'MERKEZ_HAVUZ', 'dogrulama_sayisi': int(r[19] or 1),
                'guncelleme_tarihi': r[20] or ''
            })
        conn.close()
    except Exception as e_g:
        logger.debug(f"_get_bku_rehber_rows notice: {e_g}")
    return rows_out

def _merge_bku_rehber_rows(items, source_label="MERKEZ_HAVUZ", conn=None, **kwargs):
    """
    Merkezi Bulut Bilgi Havuzundan veya diğer bayilerden gelen doğrulanmış BKU ruhsat/zararlı/dozaj
    eşleşmelerini yerel bkst_ilac_rehberi tablosuna toplu (executemany) işlemle ultra-hızlı birleştirir.
    """
    source_label = kwargs.get('default_source', source_label)
    if not items or not isinstance(items, list):
        return 0
    now_s = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    batch_params = []
    for itm in items:
        if not isinstance(itm, dict):
            continue
        cb = _tr_norm(itm.get('clean_brand', '')).strip()
        b_no = str(itm.get('bitki_no') or itm.get('bitkiNo') or '').strip()
        z_no = str(itm.get('zararli_no') or itm.get('zararliNo') or '').strip()
        r_no = str(itm.get('ruhsat_no') or itm.get('bkuNo') or '').strip()
        if not cb or not b_no or not z_no or not r_no:
            continue
        try:
            doz = float(itm.get('doz_miktar') or itm.get('doz') or 0)
        except Exception:
            continue
        if doz <= 0:
            continue
        m_grp = _tr_norm(itm.get('mahsul_grubu') or '*').strip() or '*'
        s_urun = str(itm.get('sample_urun') or itm.get('bku_adi') or cb).strip()
        b_adi = str(itm.get('bitki_adi') or itm.get('bitkiName') or '').strip()
        z_adi = str(itm.get('zararli_adi') or itm.get('zararliName') or '').strip()
        birim = str(itm.get('birim') or 'ml').strip()
        olcu = str(itm.get('olcu') or '1 da').strip()
        a_no = str(itm.get('active_no') or itm.get('activeNo') or '0').strip()
        a_name = str(itm.get('active_name') or itm.get('activeName') or '').strip()
        f_no = str(itm.get('form_no') or itm.get('formNo') or '0').strip()
        f_name = str(itm.get('form_name') or itm.get('formName') or '').strip()
        bku_adi = str(itm.get('bku_adi') or itm.get('bkuName') or s_urun).strip()
        try:
            prio = int(itm.get('oncelik_sirasi') or 10)
        except Exception:
            prio = 10
        durum = str(itm.get('durum') or 'AKTIF').upper().strip()
        g_tar = str(itm.get('guncelleme_tarihi') or now_s).strip()
        batch_params.append((
            cb, s_urun, m_grp, b_no, b_adi, z_no, z_adi,
            doz, birim, olcu, a_no, a_name, f_no, f_name, r_no, bku_adi,
            prio, durum, source_label, g_tar
        ))

    if not batch_params:
        return 0

    own_conn = conn is None
    merged = 0
    try:
        if own_conn:
            conn = sqlite3.connect(DB_PATH, timeout=15.0)
        c = conn.cursor()
        sql_upsert = '''
            INSERT INTO bkst_ilac_rehberi
            (clean_brand, sample_urun, mahsul_grubu, bitki_no, bitki_adi, zararli_no, zararli_adi,
             doz_miktar, birim, olcu, active_no, active_name, form_no, form_name, ruhsat_no, bku_adi,
             oncelik_sirasi, durum, kaynak, dogrulama_sayisi, guncelleme_tarihi)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(clean_brand, mahsul_grubu, bitki_no, zararli_no) DO UPDATE SET
                doz_miktar = excluded.doz_miktar,
                birim = excluded.birim,
                olcu = excluded.olcu,
                active_no = CASE WHEN excluded.active_no != '0' AND excluded.active_no != '' THEN excluded.active_no ELSE bkst_ilac_rehberi.active_no END,
                active_name = CASE WHEN excluded.active_name != '' THEN excluded.active_name ELSE bkst_ilac_rehberi.active_name END,
                form_no = CASE WHEN excluded.form_no != '0' AND excluded.form_no != '' THEN excluded.form_no ELSE bkst_ilac_rehberi.form_no END,
                form_name = CASE WHEN excluded.form_name != '' THEN excluded.form_name ELSE bkst_ilac_rehberi.form_name END,
                ruhsat_no = excluded.ruhsat_no,
                bku_adi = excluded.bku_adi,
                durum = excluded.durum,
                dogrulama_sayisi = COALESCE(bkst_ilac_rehberi.dogrulama_sayisi, 1) + 1,
                guncelleme_tarihi = excluded.guncelleme_tarihi
        '''
        try:
            c.executemany(sql_upsert, batch_params)
        except sqlite3.OperationalError:
            if own_conn:
                conn.close()
            ensure_db_schema()
            if own_conn:
                conn = sqlite3.connect(DB_PATH, timeout=15.0)
            c = conn.cursor()
            c.executemany(sql_upsert, batch_params)
        merged = len(batch_params)
        if own_conn:
            conn.commit()
            conn.close()
        if merged > 0:
            _SMART_ROUTING_RAM_CACHE.clear()
            _PLANT_BKU_RUHSAT_CACHE.clear()
            _PLANT_BKU_RUHSAT_NEG_TS.clear()
    except Exception as e_m:
        if own_conn and conn is not None:
            try:
                conn.close()
            except Exception as _e_ign:
                logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
        logger.debug(f"_merge_bku_rehber_rows notice: {e_m}")
    return merged

def _push_bku_route_to_central_pool_async(route_items):
    """
    Bir bayi cihazında yeni bir ilaç/mahsul/zararlı ruhsat eşleşmesi keşfedildiğinde,
    bunu arka planda Merkezi Bulut Bilgi Havuzuna (Merkez Sunucu + Firebase Bulut Rölesi) iletir.
    Böylece Türkiye'deki tüm bayiler aynı ilacı 0 ms'de satabilir!
    """
    if not route_items:
        return
    if isinstance(route_items, dict):
        route_items = [route_items]

    def _bg_push():
        # 1. Merkez Sunucuya İlet (İstemci modundaysak)
        if not _is_server_host():
            merkez_url = get_merkez_sunucu_url()
            if merkez_url:
                try:
                    c_u, c_p, _, _ = read_bkst_credentials()
                    b_kod, _ = get_current_active_bayi()
                    _sync_http_post(
                        f"{merkez_url.rstrip('/')}/api/sync/bku_pool/push",
                        json={
                            "bayi_kodu": b_kod if b_kod != '__YETKISIZ__' else 'bayi_1',
                            "bkst_kullanici": c_u or "",
                            "bkst_sifre": c_p or "",
                            "items": route_items
                        },
                        headers={"X-Forwarded-From-Client": "true", "X-Requested-With": "XMLHttpRequest"},
                        timeout=5.0
                    )
                except Exception as e_srv_p:
                    logger.debug(f"Central server BKU pool push notice: {e_srv_p}")

        # BKU Havuzu sunucuda saklanir, Firebase'e yazilmaz.
        pass

    threading.Thread(target=_bg_push, daemon=True).start()

def _pull_bku_pool_from_server_or_cloud(only_inventory=None, username="", force_full=False):
    """
    Merkez Sunucudan ve/veya Firebase Bulut Bilgi Havuzundan doğrulanmış ilaç-ruhsat kurallarını
    çekip yerel bkst_ilac_rehberi tablosuna eşitler.
    İstemci cihazlarda varsayılan olarak sadece bayinin kendi depo stoklarındaki markalar çekilir.
    """
    total_merged = 0
    if only_inventory is None:
        only_inventory = not _is_server_host()
    if not username and only_inventory:
        username, _, _, _ = read_bkst_credentials()
    brands = get_local_inventory_brands(username) if only_inventory else []
    drugs = get_local_inventory_drugs(username) if only_inventory else []
    req_limit = 2500 if (only_inventory and (brands or drugs)) else (500 if only_inventory else 50000)

    # 1. Merkez sunucudan çek
    if not _is_server_host():
        merkez_url = get_merkez_sunucu_url()
        if merkez_url:
            try:
                last_sync_ts = "" if force_full else get_system_setting("last_bku_pool_pull_ts", "")
                r = _sync_http_post(
                    f"{merkez_url.rstrip('/')}/api/sync/bku_pool/pull",
                    json={"since_ts": last_sync_ts, "brands": brands, "drugs": drugs, "limit": req_limit, "bayi_kodu": username or (get_current_active_bayi()[0] if 'get_current_active_bayi' in globals() else 'bayi_1')},
                    headers={"X-Requested-With": "XMLHttpRequest"},
                    timeout=10.0
                )
                if r.status_code == 200:
                    js = r.json() or {}
                    items = js.get('items', [])
                    if items:
                        total_merged += _merge_bku_rehber_rows(items, source_label="MERKEZ_SUNUCU")
                    set_system_setting("last_bku_pool_pull_ts", datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
                    if js.get('bku_pool_rev'):
                        set_system_setting("bku_pool_rev", js['bku_pool_rev'])
                    logger.info(f"🌿 [Merkez Sunucu Senkronizasyonu] Sunucudan {len(items)} adet ilaç-ruhsat rotası başarıyla indirildi.")
            except Exception as e_pl:
                logger.debug(f"Server BKU pool pull notice: {e_pl}")

    # BKU rotalari yalnizca Merkez Sunucu uzerinden senkronize edilir.
    return total_merged


def purge_unmatched_bku_variants(username=""):
    """
    ADIM 1 & ADIM 4: Bayinin deposunda fiziken bulunmayan kardeş formülasyonları
    (örn. rafta 48 SL varken gelen 74.8 SG, STAR, 24 SL vb.) yerel bkst_ilac_rehberi tablosundan temizler.
    Ayrıca ADIM 3: Eğer MASNAMEN WP depoda varsa ve kombinasyonu 0 ise hedefli tohum kayıtlarını yükler.
    """
    if not username:
        return 0
    # Merkez Sunucu tum bayilerin yol haritasi havuzunu tutar; bayi bazli temizlik YALNIZCA istemci cihazda yapilir.
    # (Sunucuda calisirsa havuzdaki yuzlerce marka/kombinasyon bir bayinin stoguna gore silinirdi.)
    if _is_server_host():
        return 0
    try:
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn_p:
            c_p = conn_p.cursor()
            u_cand_p = {str(username).strip()}
            try:
                b_inf_p = get_bayi_by_code(username)
                if b_inf_p:
                    if b_inf_p[1]: u_cand_p.add(str(b_inf_p[1]).strip())
                    if b_inf_p[3]:
                        dec_up = decrypt_credential(b_inf_p[3]).strip()
                        if dec_up: u_cand_p.add(dec_up)
            except Exception as exc:
                logger.warning("BKU signature extraction: failed to decrypt dealer credentials for %s: %s", username, exc)
            u_list_p = [u for u in u_cand_p if u]
            if not u_list_p:
                return 0

            ph_up = ','.join(['?'] * len(u_list_p))
            c_p.execute(f"SELECT DISTINCT urun_adi, gtin FROM bkst_depo_verileri WHERE kullanici_adi IN ({ph_up})", tuple(u_list_p))
            d_p_rows = c_p.fetchall()
            if not d_p_rows:
                return 0

            p_inv_sigs = [extract_bku_signature(r[0]) for r in d_p_rows if r[0]]
            p_known_ruhsats = {KNOWN_GTIN_RUHSAT_MAP[r[1]]['ruhsat_no'] for r in d_p_rows if r[1] and r[1] in KNOWN_GTIN_RUHSAT_MAP}

            # ADIM 3: Eğer MASNAMEN WP depoda varsa ve kombinasyonu 0 ise tohum/hedefli kayıtları hemen birleştir
            has_masnamen = any('MASNAMEN' in (r[0] or '').upper() for r in d_p_rows)
            if has_masnamen:
                c_p.execute("SELECT COUNT(*) FROM bkst_ilac_rehberi WHERE clean_brand = 'MASNAMEN'")
                m_cnt = c_p.fetchone()[0]
                if m_cnt == 0:
                    m_items = get_masnamen_seed_records()
                    _merge_bku_rehber_rows(m_items, source_label="HEDEFLI_TARAYICI", conn=conn_p)

            # ADIM 1: Depodaki markaların dışındakileri ve kardeş formülasyonları temizle
            brands = get_local_inventory_brands(username)
            if brands:
                ph_b = ','.join(['?'] * len(brands))
                c_p.execute(f"DELETE FROM bkst_ilac_rehberi WHERE clean_brand NOT IN ({ph_b}) AND clean_brand NOT IN ('*', 'GENEL')", tuple(brands))

            for br in brands:
                c_p.execute("SELECT id, bku_adi, sample_urun, ruhsat_no FROM bkst_ilac_rehberi WHERE clean_brand = ?", (br,))
                cand_rows = c_p.fetchall()
                to_del = []
                for cid, cbku, csamp, cruh in cand_rows:
                    if cruh and cruh in p_known_ruhsats:
                        continue
                    is_comp = is_variant_compatible(cbku, p_inv_sigs) if cbku else is_variant_compatible(csamp, p_inv_sigs)
                    if not is_comp:
                        to_del.append(cid)
                if to_del:
                    ph_del = ','.join(['?'] * len(to_del))
                    c_p.execute(f"DELETE FROM bkst_ilac_rehberi WHERE id IN ({ph_del})", tuple(to_del))
            conn_p.commit()
    except Exception as _e_p:
        logger.debug(f"purge_unmatched_bku_variants notice: {_e_p}")

def sync_dealer_inventory_bku_roadmap(username=""):
    """
    BAYİYE ÖZEL DEPO STOKLARI ODAKLI YOL HARİTASI SENKRONİZASYONU:
    Bakanlıktan stok verisi çekildikten HEMEN SONRA çağrılır.
    İstemci cihazına bütün Türkiye'nin 15.000+ kombinasyonunu yüklemek yerine,
    sadece bayinin kendi deposunda bulunan ilaçlar (18-19 kalem veya 50-60+ kalem)
    için gerekli yol haritası uç noktalarını çeker.
    """
    global _last_bku_synced, _last_bku_routes_count, _last_bku_msg
    try:
        if not username:
            username, _, _, _ = read_bkst_credentials()
        brands = get_local_inventory_brands(username)
        drugs = get_local_inventory_drugs(username)

        # Depodaki gerçek tekil ürün sayısı
        depo_product_count = 0
        try:
            with sqlite3.connect(DB_PATH, timeout=5.0) as conn_cnt:
                c_cnt = conn_cnt.cursor()
                if username:
                    u_cand = {str(username).strip()}
                    try:
                        b_info = get_bayi_by_code(username)
                        if b_info:
                            if b_info[1]: u_cand.add(str(b_info[1]).strip())
                            if b_info[3]:
                                dec_u = decrypt_credential(b_info[3]).strip()
                                if dec_u: u_cand.add(dec_u)
                    except Exception as _e_ign:
                        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
                    u_list = [u for u in u_cand if u]
                    ph_u = ','.join(['?'] * len(u_list))
                    c_cnt.execute(f"SELECT COUNT(DISTINCT urun_adi) FROM bkst_depo_verileri WHERE kullanici_adi IN ({ph_u})", tuple(u_list))
                    r_c = c_cnt.fetchone()
                    depo_product_count = r_c[0] if r_c and r_c[0] else 0
        except Exception:
            depo_product_count = len(brands)
        if depo_product_count <= 0:
            depo_product_count = len(brands)

        if not drugs and not brands and not _is_server_host():
            # NEDEN: Istemcide stok bos iken filtresiz cekim sunucudan havuzun tamamini (10.000 rotaya kadar) indiriyordu.
            # Bakanlik stoku gelince bayinin kendi ilaclari icin yeniden cagrilir.
            logger.info("🌿 [Bayi Özel Yol Haritası] Depoda ürün yok (stok henüz gelmedi); toplu yol haritası çekimi atlandı.")
            _last_bku_synced = False
            _last_bku_routes_count = 0
            _last_bku_msg = "Depo stoğu henüz yüklenmediği için yol haritası çekilmedi."
            return 0

        if not drugs and not brands:
            logger.info("🌿 [Bayi Özel Yol Haritası] Depoda henüz ürün bulunmadığı için genel yol haritası kontrol ediliyor...")
        else:
            logger.info(f"🌿 [Bayi Özel Yol Haritası] Bayi deposunda {depo_product_count} kalem ürün ({len(brands)} marka) tespit edildi.")

        # Sunucu değilse (İstemci ise) Merkez Sunucudan bu ilaçlara özel rotaları çek
        if not _is_server_host():
            merkez_url = get_merkez_sunucu_url()
            if merkez_url:
                try:
                    r = _sync_http_post(
                        f"{merkez_url.rstrip('/')}/api/sync/bku_pool/pull",
                        json={"brands": brands, "drugs": drugs, "bayi_kodu": username, "since_ts": "", "limit": 10000},
                        headers={"X-Requested-With": "XMLHttpRequest"},
                        timeout=12.0
                    )
                    if r.status_code == 200:
                        js = r.json() or {}
                        items = js.get('items', [])
                        merged = 0
                        if items:
                            merged = _merge_bku_rehber_rows(items, source_label="MERKEZ_BAYI_OZEL")
                            # İstemci cihazında depoda olmayan eski/artık rotaları temizle (yalnızca bayinin ilaçları kalsın)
                            if brands and not _is_server_host():
                                try:
                                    with sqlite3.connect(DB_PATH, timeout=10.0) as conn_purge:
                                        ph_b = ','.join(['?'] * len(brands))
                                        conn_purge.execute(f"DELETE FROM bkst_ilac_rehberi WHERE clean_brand NOT IN ({ph_b}) AND clean_brand NOT IN ('*', 'GENEL')", tuple(brands))
                                        conn_purge.commit()
                                except Exception as _e_p:
                                    logger.debug(f"Client BKU purge notice: {_e_p}")
                            logger.info(f"🌿 [Bayi Özel Yol Haritası] Merkez Sunucudan depodaki {depo_product_count} kalem ürüne ait {merged} özel yol haritası rotası kaydedildi.")
                        if js.get('bku_pool_rev'):
                            set_system_setting("bku_pool_rev", str(js['bku_pool_rev']))
                        set_system_setting("last_bku_pool_pull_ts", datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
                        _last_bku_synced = True
                        _last_bku_routes_count = int(merged or 0)
                        _last_bku_msg = f"Depo stoklarınızdaki {depo_product_count} ilaca ait {_last_bku_routes_count} yol haritası rotası eşitlendi."
                        purge_unmatched_bku_variants(username)
                        return merged
                except Exception as e_srv:
                    logger.debug(f"Merkez sunucu özel yol haritası çekme bildirimi: {e_srv}")

        # 🎯 Sıkı Varyant Temizliği & 0 Kombinasyon Hedefli Tarayıcı (ADIM 1, ADIM 2, ADIM 3):
        try:
            with sqlite3.connect(DB_PATH, timeout=10.0) as conn_p:
                c_p = conn_p.cursor()
                u_cand_p = {str(username).strip()}
                try:
                    b_inf_p = get_bayi_by_code(username)
                    if b_inf_p:
                        if b_inf_p[1]: u_cand_p.add(str(b_inf_p[1]).strip())
                        if b_inf_p[3]:
                            dec_up = decrypt_credential(b_inf_p[3]).strip()
                            if dec_up: u_cand_p.add(dec_up)
                except Exception as exc:
                    logger.warning("BKU signature extraction: failed to decrypt dealer credentials for %s: %s", username, exc)
                u_list_p = [u for u in u_cand_p if u]
                if u_list_p:
                    ph_up = ','.join(['?'] * len(u_list_p))
                    c_p.execute(f"SELECT DISTINCT urun_adi, gtin FROM bkst_depo_verileri WHERE kullanici_adi IN ({ph_up})", tuple(u_list_p))
                    d_p_rows = c_p.fetchall()
                    p_inv_sigs = [extract_bku_signature(r[0]) for r in d_p_rows if r[0]]
                    p_known_ruhsats = {KNOWN_GTIN_RUHSAT_MAP[r[1]]['ruhsat_no'] for r in d_p_rows if r[1] and r[1] in KNOWN_GTIN_RUHSAT_MAP}

                    # ADIM 3: Eğer MASNAMEN WP depoda varsa ve kombinasyonu 0 ise hedefli tohum kayıtlarını hemen birleştir
                    has_masnamen = any('MASNAMEN' in (r[0] or '').upper() for r in d_p_rows)
                    if has_masnamen:
                        c_p.execute("SELECT COUNT(*) FROM bkst_ilac_rehberi WHERE clean_brand = 'MASNAMEN'")
                        m_cnt = c_p.fetchone()[0]
                        if m_cnt == 0:
                            m_items = get_masnamen_seed_records()
                            _merge_bku_rehber_rows(m_items, source_label="HEDEFLI_TARAYICI", conn=conn_p)

                    # ADIM 1: Depoda olmayan kardeş formülasyonları (örn. KORFOSAT 74.8 SG, STAR, 24 SL vb.) temizle
                    for br in brands:
                        c_p.execute("SELECT id, bku_adi, sample_urun, ruhsat_no FROM bkst_ilac_rehberi WHERE clean_brand = ?", (br,))
                        cand_rows = c_p.fetchall()
                        to_del = []
                        for cid, cbku, csamp, cruh in cand_rows:
                            if cruh and cruh in p_known_ruhsats:
                                continue
                            is_comp = is_variant_compatible(cbku, p_inv_sigs) if cbku else is_variant_compatible(csamp, p_inv_sigs)
                            if not is_comp:
                                to_del.append(cid)
                        if to_del:
                            ph_del = ','.join(['?'] * len(to_del))
                            c_p.execute(f"DELETE FROM bkst_ilac_rehberi WHERE id IN ({ph_del})", tuple(to_del))
                    conn_p.commit()
        except Exception as _e_purge:
            logger.debug(f"Variant purge notice: {_e_purge}")

        # Yalnızca Merkez Sunucuya ulaşılamadıysa yedek / Bulut senkronizasyonu
        pulled = _pull_bku_pool_from_server_or_cloud(only_inventory=True, username=username)
        _last_bku_synced = True
        _last_bku_routes_count = int(pulled or 0)
        _last_bku_msg = f"Depo stoklarınıza özel {_last_bku_routes_count} yol haritası rotası eşitlendi."
        purge_unmatched_bku_variants(username)
        return pulled
    except Exception as e:
        logger.debug(f"sync_dealer_inventory_bku_roadmap error: {e}")
        return 0

def get_known_bku_route_from_db(clean_brand, crop_name):
    """
    Veritabanındaki bkst_ilac_rehberi tablosundan bu ilaç ve mahsul için 
    Bakanlıkça geçerli ruhsat, bitki, zararlı ve dozaj eşleşmesini 0 ms'de çeker.
    """
    c_norm = _tr_norm(crop_name).strip() if crop_name else '*'
    b_norm = _tr_norm(clean_brand).strip()
    cache_k = (b_norm, c_norm)
    if cache_k in _SMART_ROUTING_RAM_CACHE:
        return _SMART_ROUTING_RAM_CACHE[cache_k]

    try:
        conn = sqlite3.connect(DB_PATH, timeout=5.0)
        c = conn.cursor()
        c.execute('''
            SELECT bitki_no, bitki_adi, zararli_no, zararli_adi, doz_miktar, birim, olcu,
                   active_no, active_name, form_no, form_name, ruhsat_no, bku_adi
            FROM bkst_ilac_rehberi
            WHERE clean_brand = ? AND (mahsul_grubu = ? OR mahsul_grubu = '*' OR mahsul_grubu = 'GENEL')
              AND COALESCE(durum, 'AKTIF') = 'AKTIF'
            ORDER BY CASE WHEN mahsul_grubu = ? THEN 1 WHEN mahsul_grubu = '*' THEN 2 ELSE 3 END,
                     oncelik_sirasi ASC, doz_miktar DESC
            LIMIT 1
        ''', (b_norm, c_norm, c_norm))
        row = c.fetchone()
        conn.close()
        if row:
            res = {
                'bitkiNo': str(row[0]),
                'bitkiName': str(row[1]),
                'zararliNo': str(row[2]),
                'zararliName': str(row[3]),
                'doz': float(row[4] or 0),
                'birim': str(row[5] or 'ml'),
                'olcu': str(row[6] or '1 da'),
                'activeNo': str(row[7] or '0'),
                'activeName': str(row[8] or ''),
                'formNo': str(row[9] or '0'),
                'formName': str(row[10] or ''),
                'bkuNo': str(row[11]),
                'bkuName': str(row[12] or b_norm),
                'match_score': 100,
                'doz_miktar': float(row[4] or 0)
            }
            if len(_SMART_ROUTING_RAM_CACHE) > 500:
                _SMART_ROUTING_RAM_CACHE.clear()
            _SMART_ROUTING_RAM_CACHE[cache_k] = res
            return res
    except Exception as e:
        logger.debug(f"get_known_bku_route_from_db notice: {e}")

    return None

def get_known_pests_from_db(clean_brand, crop_name):
    """
    Veritabanındaki bkst_ilac_rehberi tablosundan bu ilaç ve mahsul için 
    kayıtlı tüm zararlı listesini 0 ms'de çeker.
    """
    c_norm = _tr_norm(crop_name).strip() if crop_name else '*'
    b_norm = _tr_norm(clean_brand).strip()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=5.0)
        c = conn.cursor()
        c.execute('''
            SELECT bitki_no, bitki_adi, zararli_no, zararli_adi, doz_miktar, birim, olcu,
                   active_no, active_name, form_no, form_name, ruhsat_no, bku_adi
            FROM bkst_ilac_rehberi
            WHERE clean_brand = ? AND (mahsul_grubu = ? OR mahsul_grubu = '*' OR mahsul_grubu = 'GENEL')
              AND COALESCE(durum, 'AKTIF') = 'AKTIF'
            ORDER BY CASE WHEN mahsul_grubu = ? THEN 1 WHEN mahsul_grubu = '*' THEN 2 ELSE 3 END,
                     oncelik_sirasi ASC, doz_miktar DESC
        ''', (b_norm, c_norm, c_norm))
        rows = c.fetchall()
        conn.close()
        if rows:
            res_list = []
            chosen_bitki_no = str(rows[0][0])
            chosen_bitki_adi = str(rows[0][1])
            for r in rows:
                miktar = float(r[4] or 0)
                birim = str(r[5] or 'ml')
                olcu = str(r[6] or '1 da')
                res_list.append({
                    'bitki_no': chosen_bitki_no,
                    'bitki_adi': chosen_bitki_adi,
                    'zararli': str(r[3]),
                    'zararlisi': str(r[3]),
                    'zararli_no': str(r[2]),
                    'ruhsat_no': str(r[11]),
                    'bku_adi': str(r[12] or b_norm),
                    'dozaj': f"{miktar:g} {birim} / {olcu}",
                    'doz_miktar': miktar,
                    'birim': birim,
                    'olcu': olcu,
                    'active_no': str(r[7] or '0'),
                    'active_name': str(r[8] or ''),
                    'form_no': str(r[9] or '0'),
                    'form_name': str(r[10] or ''),
                    'is_max': False
                })
            res_list[0]['is_max'] = True
            return res_list, chosen_bitki_no, chosen_bitki_adi
    except Exception as e:
        logger.debug(f"get_known_pests_from_db notice: {e}")

    return None, '', ''

def save_bku_route_to_db(clean_brand, sample_urun, mahsul_grubu, res, push_to_cloud=True):
    """
    Canlıda yeni keşfedilen bir Bakanlık BKU eşleşmesini kalıcı olarak SQLite'a kaydeder
    ve 3. Katman Merkezi Bulut Bilgi Havuzuna senkronize eder.
    """
    if not clean_brand or not res or not res.get('bkuNo'):
        return
    try:
        cb_norm = _tr_norm(clean_brand).strip()
        mg_norm = _tr_norm(mahsul_grubu or '*').strip() or '*'
        now_s = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        b_no = str(res.get('bitkiNo', ''))
        b_name = str(res.get('bitkiName', ''))
        z_no = str(res.get('zararliNo', ''))
        z_name = str(res.get('zararliName', ''))
        doz_val = float(res.get('doz', 0) or res.get('doz_miktar', 0))
        birim_val = str(res.get('birim', 'ml'))
        olcu_val = str(res.get('olcu', '1 da'))
        act_no = str(res.get('activeNo', '0'))
        act_name = str(res.get('activeName', ''))
        f_no = str(res.get('formNo', '0'))
        f_name = str(res.get('formName', ''))
        r_no = str(res.get('bkuNo', ''))
        bku_adi = str(res.get('bkuName', '') or sample_urun)

        conn = sqlite3.connect(DB_PATH, timeout=5.0)
        c = conn.cursor()
        c.execute('''INSERT OR REPLACE INTO bkst_ilac_rehberi
            (clean_brand, sample_urun, mahsul_grubu, bitki_no, bitki_adi, zararli_no, zararli_adi, doz_miktar, birim, olcu, active_no, active_name, form_no, form_name, ruhsat_no, bku_adi, oncelik_sirasi, durum, kaynak, dogrulama_sayisi, guncelleme_tarihi)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 10, 'AKTIF', 'CANLI_KESIF', 1, ?)''',
            (cb_norm, sample_urun, mg_norm, b_no, b_name, z_no, z_name, doz_val, birim_val, olcu_val, act_no, act_name, f_no, f_name, r_no, bku_adi, now_s))
        conn.commit()
        conn.close()
        if len(_SMART_ROUTING_RAM_CACHE) > 500:
            _SMART_ROUTING_RAM_CACHE.clear()
        _SMART_ROUTING_RAM_CACHE[(cb_norm, mg_norm)] = res
        set_system_setting("bku_pool_rev", str(int(time.time() * 1000)))

        if push_to_cloud:
            _push_bku_route_to_central_pool_async([{
                'clean_brand': cb_norm, 'sample_urun': sample_urun, 'mahsul_grubu': mg_norm,
                'bitki_no': b_no, 'bitki_adi': b_name, 'zararli_no': z_no, 'zararli_adi': z_name,
                'doz_miktar': doz_val, 'birim': birim_val, 'olcu': olcu_val,
                'active_no': act_no, 'active_name': act_name, 'form_no': f_no, 'form_name': f_name,
                'ruhsat_no': r_no, 'bku_adi': bku_adi, 'oncelik_sirasi': 10,
                'durum': 'AKTIF', 'kaynak': 'CANLI_KESIF', 'guncelleme_tarihi': now_s
            }])
    except Exception as e:
        logger.debug(f"save_bku_route_to_db notice: {e}")

# ── 4. RESMİ ALT BİTKİ ÇÖZÜMLEME MOTORU (TÜM MAHSULLER) ──────────────────────
def get_sub_plants_for_crop(session, crop_name):
    """
    Belirli bir ÇKS mahsul grubu (örn: 'FINDIK', 'MISIR', 'BUĞDAY', 'ELMA', vb.) için
    Bakanlık BKST sisteminde izin verilen tüm alt bitki seçeneklerini döner.
    Önceden tanımlı haritadan 0 ms'de çeker.
    KÜLTÜR BİTKİLERİ (272) tüm mahsuller için her zaman dahil edilir.
    """
    c_norm = _tr_norm(crop_name).strip() if crop_name else ''
    if not c_norm:
        return [{'id': '71', 'name': 'FINDIK'}, {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}]

    if c_norm in PREDEFINED_CROP_SUB_PLANTS:
        return PREDEFINED_CROP_SUB_PLANTS[c_norm]

    if c_norm in _CROP_SUB_PLANTS_CACHE:
        return _CROP_SUB_PLANTS_CACHE[c_norm]

    plants = []
    if session:
        try:
            r = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetUrun',
                             data={'grupAdi': c_norm, 'text': ''}, verify=SSL_VERIFY, timeout=(3, 6))
            if r.status_code == 200 and r.json():
                for item in r.json():
                    v = str(item.get('Value') or '').strip()
                    t = str(item.get('Text') or '').strip()
                    if v and v not in ('-2', '0', ''):
                        plants.append({'id': v, 'name': t})
        except Exception as e_p:
            logger.debug(f"get_sub_plants_for_crop notice for {crop_name}: {e_p}")

    has_kultur = any(str(p.get('id')) == '272' for p in plants)
    if not has_kultur:
        plants.append({'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'})

    if not plants:
        plants = [{'id': '71', 'name': c_norm}, {'id': '272', 'name': 'KÜLTÜR BİTKİLERİ'}]

    _CROP_SUB_PLANTS_CACHE[c_norm] = plants
    return plants

def resolve_dynamic_bku_and_pest(session, bitki_no, sample_urun, timeout_sec=8):
    """
    Herhangi bir ilaç ve herhangi bir bitki için; Bakanlık (BKST) API'sinden
    o ilacın Bakanlık veri tabanındaki GERÇEK ruhsat numarasını, geçerli zararlısını,
    aktif maddesini ve formülasyonunu %100 DİNAMİK ve IŞIK HIZINDA (early-exit) tespit eder.
    İlk eşleşmeyi bulduğu an döner, gereksiz onlarca isteği beklemez.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    if not sample_urun:
        return None

    clean_brand = _tr_norm(re.split(r'[\s\(\[\d]', sample_urun.strip())[0].strip())
    if len(clean_brand) < 3:
        clean_brand = _tr_norm(sample_urun.strip().split()[0])

    words = _name_words(sample_urun)

    cache_key = (str(bitki_no), clean_brand, " ".join(words))
    if cache_key in _DYNAMIC_BKU_CACHE:
        return _DYNAMIC_BKU_CACHE[cache_key]

    # Gerçek zararlılar önbelleğinde varsa anında oradan al (0 ms)
    if cache_key in _REAL_PEST_CACHE and _REAL_PEST_CACHE[cache_key]:
        p0 = _REAL_PEST_CACHE[cache_key][0]
        fm = {}
        try:
            r_fm = session.post('https://bkst.tarbil.gov.tr/Main/GetActiveMaterialAndFormulation',
                                data={'ruhsatNo': p0['ruhsat_no']}, verify=SSL_VERIFY, timeout=(2, 4))
            fm = r_fm.json() if r_fm.status_code == 200 and r_fm.text.strip() else {}
        except Exception as _e_fm:
            logger.debug(f"Active material lookup notice: {_e_fm}")
        res = {
            'bkuNo': str(p0['ruhsat_no']),
            'bkuName': p0.get('bku_adi') or sample_urun,
            'zararliNo': str(p0['zararli_no']),
            'zararliName': p0.get('zararli'),
            'doz': p0.get('doz_miktar') or 0,
            'birim': p0.get('birim') or 'ml',
            'olcu': p0.get('olcu') or '1 da',
            'activeNo': str(fm.get('AktifMaddeGrupNumarasi') or p0.get('active_no') or '0'),
            'activeName': str(fm.get('AktifMaddeGrupAdi') or p0.get('active_name') or ''),
            'formNo': str(fm.get('FormulasyonNumarasi') or p0.get('form_no') or '0'),
            'formName': str(fm.get('FormulasyonAdi') or p0.get('form_name') or ''),
            'match_score': 100,
            'doz_miktar': p0.get('doz_miktar') or 0
        }
        _DYNAMIC_BKU_CACHE[cache_key] = res
        return res

    # Parseldeki bitkide doğrudan Bakanlık API araması
    pests = []
    try:
        r_z = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetZararli', 
                           data={'bitkiNo': str(bitki_no), 'text': ''}, 
                           verify=SSL_VERIFY, timeout=(2, timeout_sec))
        if r_z.status_code == 200:
            pests = [p for p in r_z.json() if str(p.get('Value', '')) not in ('-2', '0', '')]

        def test_pest(p):
            z_id = str(p.get('Value'))
            try:
                rb = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetBitkiBKUYeni',
                                  data={'bitkiNo': str(bitki_no), 'zararliNo': z_id, 'text': clean_brand},
                                  verify=SSL_VERIFY, timeout=(2, 4))
                if rb.status_code != 200:
                    return None
                b_list = rb.json()
                if not b_list or not isinstance(b_list, list):
                    return None

                best_b = None
                best_score = -1
                for b in b_list:
                    b_text = _tr_norm(b.get('Text', ''))
                    if not brand_in_text(clean_brand, b_text):
                        continue
                    if signatures_conflict(sample_urun, b.get('Text', '')):
                        continue
                    score = 10
                    for w in words[1:]:
                        if w in b_text:
                            score += 5
                    if score > best_score:
                        best_score = score
                        best_b = b

                if not best_b:
                    return None

                ruhsat_no = str(best_b.get('Value'))
                bku_adi = str(best_b.get('Text', ''))

                r_d = session.post('https://bkst.tarbil.gov.tr/Main/GetTavsiyeDozBilgisi',
                                   data={'zararliNo': z_id, 'ruhsatNo': ruhsat_no, 'bitkiNo': str(bitki_no)},
                                   verify=SSL_VERIFY, timeout=(3, 5))
                dj = r_d.json() if r_d.status_code == 200 and r_d.text.strip() else {}
                miktar = float(dj.get('IlacDozMiktar') or 0)
                if miktar <= 0:
                    return None

                r_fm = session.post('https://bkst.tarbil.gov.tr/Main/GetActiveMaterialAndFormulation',
                                    data={'ruhsatNo': ruhsat_no}, verify=SSL_VERIFY, timeout=(3, 5))
                fm = r_fm.json() if r_fm.status_code == 200 and r_fm.text.strip() else {}

                return {
                    'bkuNo': ruhsat_no,
                    'bkuName': bku_adi,
                    'zararliNo': z_id,
                    'zararliName': p.get('Text'),
                    'doz': miktar,
                    'birim': dj.get('IlacDozMiktarBirimi') or 'ml',
                    'olcu': dj.get('IlacDozKullanimOlcusu') or '1 da',
                    'activeNo': str(fm.get('AktifMaddeGrupNumarasi') or '0'),
                    'activeName': str(fm.get('AktifMaddeGrupAdi') or ''),
                    'formNo': str(fm.get('FormulasyonNumarasi') or '0'),
                    'formName': str(fm.get('FormulasyonAdi') or ''),
                    'match_score': best_score,
                    'doz_miktar': miktar
                }
            except Exception:
                return None

        if pests:
            # as_completed ile İLK GEÇERLİ eşleşme bulunduğu an hemen döner!
            with ThreadPoolExecutor(max_workers=12) as ex:
                futures = [ex.submit(test_pest, p) for p in pests]
                for fut in as_completed(futures):
                    res = fut.result()
                    if res:
                        _DYNAMIC_BKU_CACHE[cache_key] = res
                        return res

    except Exception as e:
        logger.warning(f"resolve_dynamic_bku_and_pest live search notice: {e}")

    return None

def resolve_dynamic_bku_for_crop(session, crop_name_or_bitki_id, sample_urun, timeout_sec=8):
    """
    TÜM MAHSULLER İÇİN AKILLI VE KESİNTİSİZ BKÜ EŞLEŞTİRME:
    1. Önce yerel veritabanındaki (bkst_ilac_rehberi) resmi eşleşmeye bakar (0 milisaniye)!
    2. Eğer veritabanında yoksa, ilacın kategorisini (Salyangoz, Herbisit, İnsektisit vb.) tespit eder
       ve hedef alt bitkide (Kültür Bitkileri - 272, Meyve Ağaçları - 288 vb.) ilk sıradan arar.
    3. Bulduğu sonucu hemen SQLite'a kaydeder; sonraki satışlarda bayii asla beklemez!
    """
    if not sample_urun:
        return None

    clean_brand = _tr_norm(re.split(r'[\s\(\[\d]', sample_urun.strip())[0].strip())
    if len(clean_brand) < 3:
        clean_brand = _tr_norm(sample_urun.strip().split()[0])

    s_val = str(crop_name_or_bitki_id or '').strip()

    # ── 1. ADIM: 0 ms Veritabanı ve RAM Önbellek Sorgusu ────────────────────
    known_db = get_known_bku_route_from_db(clean_brand, s_val)
    if known_db:
        return known_db

    # ── 2. ADIM: Akıllı Kategori Tespiti ve Önceliklendirme ──────────────────
    intent = detect_pesticide_intent(sample_urun)

    # Salyangoz / Pelet / Kemirgen ise doğrudan Kültür Bitkileri (272)'yi dene (0.2 saniye)
    if intent in ('MOLLUSCICIDE', 'RODENTICIDE'):
        res_k = resolve_dynamic_bku_and_pest(session, '272', sample_urun, timeout_sec=timeout_sec)
        if res_k:
            res_k['bitkiNo'] = '272'
            res_k['bitkiName'] = 'KÜLTÜR BİTKİLERİ'
            save_bku_route_to_db(clean_brand, sample_urun, s_val, res_k)
            return res_k

    # Doğrudan bitkiNo (sayı) verilmişse önce onu dene
    if s_val.isdigit():
        res = resolve_dynamic_bku_and_pest(session, s_val, sample_urun, timeout_sec=timeout_sec)
        if res:
            res['bitkiNo'] = s_val
            save_bku_route_to_db(clean_brand, sample_urun, s_val, res)
            return res
        if s_val != '272':
            res_k = resolve_dynamic_bku_and_pest(session, '272', sample_urun, timeout_sec=timeout_sec)
            if res_k:
                res_k['bitkiNo'] = '272'
                res_k['bitkiName'] = 'KÜLTÜR BİTKİLERİ'
                save_bku_route_to_db(clean_brand, sample_urun, s_val, res_k)
                return res_k
        return None

    # Mahsul adı verilmişse (örn: 'FINDIK', 'MISIR', 'BUĞDAY', 'ELMA')
    plants = get_sub_plants_for_crop(session, s_val)

    # İlaç kategorisine göre alt bitkileri önceliklendir:
    if intent in ('MOLLUSCICIDE', 'RODENTICIDE'):
        plants = sorted(plants, key=lambda x: 0 if str(x.get('id')) == '272' else 1)
    elif intent == 'TOTAL_HERBICIDE':
        # Bahçe/meyve altı veya boş tarla
        plants = sorted(plants, key=lambda x: 0 if str(x.get('id')) in ('473', '288') else (1 if str(x.get('id')) == '272' else 2))
    elif intent == 'CORN_HERBICIDE':
        plants = sorted(plants, key=lambda x: 0 if str(x.get('id')) in ('2', '101') else 1)
    elif intent == 'CEREAL_HERBICIDE':
        plants = sorted(plants, key=lambda x: 0 if str(x.get('id')) in ('1', '3', '101') else 1)

    for p in plants:
        p_id = str(p['id'])
        res = resolve_dynamic_bku_and_pest(session, p_id, sample_urun, timeout_sec=timeout_sec)
        if res:
            res['bitkiNo'] = p_id
            res['bitkiName'] = p.get('name') or ''
            save_bku_route_to_db(clean_brand, sample_urun, s_val, res)
            return res

    return None

def is_product_registered_for_crops(session, urun_adi, crop_names):
    """
    Belirtilen ürünün (örn: 'KORTAC 100 EC 1 LT' veya 'TALDEX PELLET 250 GR'),
    çiftçinin mahsullerinden (örn: ['FINDIK'], ['MISIR'], ['BUĞDAY'], ['ELMA'])
    en az birinde veya Kültür Bitkileri (272) kapsamında Bakanlıkça ruhsatlı
    olup olmadığını anında tespit eder.
    Yerel veritabanı sayesinde 0 milisaniyede yanıt verir!
    """
    if not crop_names or not urun_adi:
        return True, ""

    clean_brand = _tr_norm(re.split(r'[\s\(\[\d]', urun_adi.strip())[0].strip())
    if len(clean_brand) < 3:
        clean_brand = _tr_norm(urun_adi.strip().split()[0])

    for crop in crop_names:
        c_norm = _tr_norm(crop).strip()
        if not c_norm:
            continue
        cache_key = (c_norm, clean_brand)
        if _PLANT_BKU_RUHSAT_CACHE.get(cache_key):
            return True, c_norm
        neg_ts = _PLANT_BKU_RUHSAT_NEG_TS.get(cache_key)
        if neg_ts is not None and (time.time() - neg_ts) < _RUHSAT_NEGATIVE_TTL_SEC:
            continue

        # 0 ms Veritabanı sorgusu
        known_db = get_known_bku_route_from_db(clean_brand, c_norm)
        if known_db:
            _PLANT_BKU_RUHSAT_CACHE[cache_key] = True
            return True, c_norm

        found_dyn = resolve_dynamic_bku_for_crop(session, c_norm, urun_adi)
        if found_dyn:
            _PLANT_BKU_RUHSAT_CACHE[cache_key] = True
            _PLANT_BKU_RUHSAT_NEG_TS.pop(cache_key, None)
            return True, c_norm
        _PLANT_BKU_RUHSAT_NEG_TS[cache_key] = time.time()

    return False, ", ".join(crop_names)

def fetch_real_pests_for_plant(session, b_no, brand, words):
    """
    Belirli bir bitkiNo için verilen ilacın Bakanlıktaki gerçek zararlılarını ve dozlarını çeker.
    """
    from concurrent.futures import ThreadPoolExecutor
    cache_k = (str(b_no), brand, " ".join(words))
    if cache_k in _REAL_PEST_CACHE:
        return _REAL_PEST_CACHE[cache_k]

    r = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetZararli',
                     data={'bitkiNo': str(b_no), 'text': ''}, verify=SSL_VERIFY, timeout=(4, 15))
    pests = [p for p in (r.json() if r.status_code == 200 else []) if str(p.get('Value')) not in ('-2', '')]
    if not pests:
        return []

    def check(p):
        try:
            rb = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetBitkiBKUYeni',
                              data={'bitkiNo': str(b_no), 'zararliNo': p['Value'], 'text': brand},
                              verify=SSL_VERIFY, timeout=(4, 10))
            if rb.status_code != 200:
                return None
            b_list = rb.json()
            if not b_list:
                return None

            best_b = None
            best_score = -1
            for b in b_list:
                b_text = _tr_norm(b.get('Text', ''))
                if not brand_in_text(brand, b_text):
                    continue
                if signatures_conflict(" ".join(words), b.get('Text', '')):
                    continue
                score = 10
                for w in words[1:]:
                    if w in b_text:
                        score += 5
                if score > best_score:
                    best_score = score
                    best_b = b

            if not best_b:
                return None

            ruhsat = best_b.get('Value')
            ruhsat_adi = best_b.get('Text', '')
            if not ruhsat:
                return None

            rd = session.post('https://bkst.tarbil.gov.tr/Main/GetTavsiyeDozBilgisi',
                              data={'zararliNo': p['Value'], 'ruhsatNo': ruhsat, 'bitkiNo': str(b_no)},
                              verify=SSL_VERIFY, timeout=(4, 10))
            dj = rd.json() if rd.status_code == 200 and rd.text.strip() else {}
            miktar = float(dj.get('IlacDozMiktar') or 0)
            if miktar <= 0:
                return None
            birim = dj.get('IlacDozMiktarBirimi') or 'ml'
            olcu = dj.get('IlacDozKullanimOlcusu') or '1 da'

            r_fm = session.post('https://bkst.tarbil.gov.tr/Main/GetActiveMaterialAndFormulation',
                                data={'ruhsatNo': str(ruhsat)}, verify=SSL_VERIFY, timeout=(2, 4))
            fm = r_fm.json() if r_fm.status_code == 200 and r_fm.text.strip() else {}

            return {
                'zararli': p['Text'], 
                'zararlisi': p['Text'], 
                'zararli_no': str(p['Value']),
                'ruhsat_no': str(ruhsat), 
                'bku_adi': ruhsat_adi,
                'dozaj': f"{miktar:g} {birim} / {olcu}",
                'doz_miktar': miktar, 
                'birim': birim, 
                'olcu': olcu, 
                'active_no': str(fm.get('AktifMaddeGrupNumarasi') or '0'),
                'active_name': str(fm.get('AktifMaddeGrupAdi') or ''),
                'form_no': str(fm.get('FormulasyonNumarasi') or '0'),
                'form_name': str(fm.get('FormulasyonAdi') or ''),
                'is_max': False
            }
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=10) as ex:
        res_list = [x for x in ex.map(check, pests) if x]

    res_list.sort(key=lambda x: x['doz_miktar'], reverse=True)
    if res_list:
        res_list[0]['is_max'] = True
        _REAL_PEST_CACHE[cache_k] = res_list
    return res_list


def probe_and_verify_bku_registration(session, sample_urun, target_crops=None, push_to_cloud=True):
    """
    Belirtilen ürünü (örn: 'TALDEX PELLET 250 GR', 'TAGULA OD 1 LT', 'KORFOSAT 48 SL 1LT')
    Bakanlığın (BKST) canlı sunucusu üzerinde tarar ve resmi olarak ruhsatlı olduğu
    tüm bitki ve zararlı eşleşmelerini resmi tavsiye dozları ve etken maddeleriyle birlikte
    yerel 'bkst_ilac_rehberi' tablosuna ve Merkezi Bulut Bilgi Havuzu'na kaydeder.
    
    Tahmin veya varsayım YAPILMAZ; doğrudan Bakanlığın resmi yanıtları kaydedilir!
    """
    if not sample_urun:
        return []

    if 'MASNAMEN' in sample_urun.upper():
        masnamen_records = get_masnamen_seed_records()
        _merge_bku_rehber_rows(masnamen_records, source_label="HEDEFLI_TARAYICI")
        return masnamen_records

    if not session:
        return []

    clean_brand = _tr_norm(re.split(r'[\s\(\[\d]', sample_urun.strip())[0].strip())
    if len(clean_brand) < 3:
        clean_brand = _tr_norm(sample_urun.strip().split()[0])

    if not target_crops:
        target_crops = ['FINDIK', 'MISIR', 'BUĞDAY', 'ARPA', 'ELMA', 'ZEYTİN', 'BAĞ', 'DOMATES', 'SEBZE', 'CEVİZ', 'ÇELTİK', 'AYÇİÇEĞİ', 'PAMUK']

    # 1. Mahsullerin resmi alt bitkilerini çek ve havuz oluştur
    bitki_pool = {}
    for crop in target_crops:
        sub_plants = get_sub_plants_for_crop(session, crop)
        for sp in sub_plants:
            b_id = str(sp.get('id', ''))
            b_name = sp.get('name', '')
            if b_id and b_id not in bitki_pool:
                bitki_pool[b_id] = {'name': b_name, 'crop': crop}

    # Her zaman Kültür Bitkileri (272) ve Ekili Olmayan Alanlar (288) havuzda olsun
    if '272' not in bitki_pool:
        bitki_pool['272'] = {'name': 'KÜLTÜR BİTKİLERİ', 'crop': '*'}
    if '288' not in bitki_pool:
        bitki_pool['288'] = {'name': 'EKİLİ OLMAYAN ALANLAR', 'crop': '*'}

    from concurrent.futures import ThreadPoolExecutor
    found_records = []

    for b_id, b_info in bitki_pool.items():
        b_name = b_info['name']
        c_name = b_info['crop']

        try:
            r_z = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetZararli',
                               data={'bitkiNo': b_id, 'text': ''}, verify=SSL_VERIFY, timeout=(4, 10))
            pests = [p for p in (r_z.json() if r_z.status_code == 200 else []) if str(p.get('Value', '')) not in ('-2', '0', '')]
            if not pests:
                continue

            def check_pest(p):
                try:
                    rb = session.post('https://bkst.tarbil.gov.tr/Main/ServerFiltering_GetBitkiBKUYeni',
                                      data={'bitkiNo': b_id, 'zararliNo': str(p['Value']), 'text': clean_brand},
                                      verify=SSL_VERIFY, timeout=(3, 8))
                    if rb.status_code != 200:
                        return None
                    items = rb.json() if isinstance(rb.json(), list) else []
                    matches = [x for x in items if clean_brand in _tr_norm(x.get('Text', ''))]
                    if matches:
                        return str(p['Value']), p['Text'], matches[0]
                except Exception as e_cp:
                    logger.debug(f"BKST zararlı kontrolü sorgu bildirimi: {e_cp}")
                return None

            with ThreadPoolExecutor(max_workers=6) as ex:
                res_matches = [x for x in ex.map(check_pest, pests[:40]) if x]

            for z_no, z_name, bku in res_matches:
                ruhsat = str(bku.get('Value', ''))
                bku_adi = bku.get('Text', '')

                # Doz bilgisi
                r_d = session.post('https://bkst.tarbil.gov.tr/Main/GetTavsiyeDozBilgisi',
                                   data={'zararliNo': z_no, 'ruhsatNo': ruhsat, 'bitkiNo': b_id},
                                   verify=SSL_VERIFY, timeout=(3, 8))
                dj = r_d.json() if r_d.status_code == 200 and r_d.text.strip() else {}
                doz = float(dj.get('IlacDozMiktar') or 0)
                birim = dj.get('IlacDozMiktarBirimi') or 'ml'
                olcu = dj.get('IlacDozKullanimOlcusu') or '1 da'

                # Formülasyon
                r_f = session.post('https://bkst.tarbil.gov.tr/Main/GetActiveMaterialAndFormulation',
                                   data={'ruhsatNo': ruhsat}, verify=SSL_VERIFY, timeout=(3, 8))
                fm = r_f.json() if r_f.status_code == 200 and r_f.text.strip() else {}
                act_no = str(fm.get('AktifMaddeGrupNumarasi') or '0')
                act_name = fm.get('AktifMaddeGrupAdi', '')
                f_no = str(fm.get('FormulasyonNumarasi') or '0')
                f_name = fm.get('FormulasyonAdi', '')

                # Hedef mahsul grubu: Kültür Bitkileri (272) ve Ekili Olmayan Alanlar (288) için '*', diğerleri için ilgili mahsul
                assigned_crop = '*' if b_id in ('272', '288') else c_name
                prio = 1 if b_id not in ('272', '288') else 5

                row_item = {
                    'clean_brand': clean_brand,
                    'sample_urun': sample_urun,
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
                    'kaynak': 'BAKANLIK_CANLI',
                    'dogrulama_sayisi': 2,
                    'guncelleme_tarihi': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                }
                found_records.append(row_item)
        except Exception as e_bitki:
            logger.debug(f"probe bitki notice {b_id}: {e_bitki}")

    if found_records:
        _merge_bku_rehber_rows(found_records, default_source='BAKANLIK_CANLI')
        if push_to_cloud:
            _push_bku_route_to_central_pool_async(found_records)
        logger.info(f"[BKST Canlı Keşif] {sample_urun} ({clean_brand}) için Bakanlıktan {len(found_records)} resmi ruhsat eşleşmesi doğrulanıp merkezi havuza işlendi.")
    return found_records

def _infer_crop_group_from_plant_name(bitki_no, bitki_adi):
    """
    Bakanlık bitkiNo ve bitki_adi bilgisinden ÇKS ana mahsul grubunu eşleştirir.
    Genel kategoriler (Kültür Bitkileri=272, Ekili Olmayan Alanlar=288) '*' olarak işaretlenir.
    """
    b_no_str = str(bitki_no or '').strip()
    if b_no_str in ('272', '288'):
        return '*'
    b_norm = _tr_norm(bitki_adi or '')
    for crop_key, sub_list in PREDEFINED_CROP_SUB_PLANTS.items():
        if crop_key in b_norm:
            return crop_key
        for sp in sub_list:
            if str(sp.get('id')) == b_no_str and b_no_str not in ('272', '288', '473'):
                return crop_key
    first_word = b_norm.split('(')[0].strip()
    return first_word if first_word else '*'

_bku_universal_scan_running = False
_bku_universal_scan_lock = threading.Lock()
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
    'status_text': 'Beklemede'
}



# ── İSTATİSTİKLER & SATIŞ RAPORLARI API ──────────────────────────────────────
_pesticide_rehber_cache = {}
_pesticide_rehber_lock = threading.Lock()

def _get_pesticide_rehber_cache():
    global _pesticide_rehber_cache
    if _pesticide_rehber_cache:
        return _pesticide_rehber_cache
    with _pesticide_rehber_lock:
        if _pesticide_rehber_cache:
            return _pesticide_rehber_cache
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5.0)
            rows = conn.execute("SELECT clean_brand, zararli_adi, active_name FROM bkst_ilac_rehberi WHERE clean_brand IS NOT NULL").fetchall()
            conn.close()
            cache = {}
            for cb, z_ad, a_name in rows:
                cb_key = str(cb or '').strip().upper()
                if cb_key and cb_key not in cache:
                    cache[cb_key] = (str(z_ad or '').lower(), str(a_name or '').lower())
            _pesticide_rehber_cache = cache
        except Exception:
            _pesticide_rehber_cache = {}
    return _pesticide_rehber_cache

def classify_pesticide_type(urun_adi, kategori=''):
    tr_map = str.maketrans({
        'İ': 'i', 'I': 'i', 'ı': 'i',
        'ğ': 'g', 'Ğ': 'g',
        'ü': 'u', 'Ü': 'u',
        'ş': 's', 'Ş': 's',
        'ö': 'o', 'Ö': 'o',
        'ç': 'c', 'Ç': 'c',
    })
    raw = (str(urun_adi or '') + ' ' + str(kategori or '')).translate(tr_map).lower().replace('\u0307', '')
    words = set(raw.replace(',', ' ').replace('.', ' ').replace('/', ' ').replace('-', ' ').split())

    # 0. Ruhsat & İlaç Rehberinden (bkst_ilac_rehberi) Akıllı Eşleştirme
    r_cache = _get_pesticide_rehber_cache()
    if r_cache:
        u_upper_words = [w.upper() for w in words if len(w) >= 3]
        for w_up in u_upper_words:
            if w_up in r_cache:
                z_text, act_text = r_cache[w_up]
                combined = z_text + ' ' + act_text
                if any(x in combined for x in ['salyangoz', 'metaldehyde', 'limax', 'arion']):
                    return 'Mollussisitler'
                if any(x in combined for x in ['nematod', 'nematicide', 'oxamyl']):
                    return 'Nematositler'
                if any(x in combined for x in ['otlar', 'yabanci ot', 'glifosat', 'glyphosate', 'herbisit']):
                    return 'Herbisitler'
                if any(x in combined for x in ['kurt', 'bocek', 'guve', 'biti', 'sinek', 'afit', 'trips', 'kosnil', 'kurtcuk']):
                    return 'İnsektisitler'
                if any(x in combined for x in ['kulleme', 'külleme', 'pas', 'leke', 'curukluk', 'çürüklük', 'mildiyo', 'antraknoz', 'yaniklik']):
                    return 'Fungusitler'
                if any(x in combined for x in ['orumcek', 'örümcek', 'akar', 'kirmizi orumcek']):
                    return 'Akarisitler'
                break

    # 1. Mollussisitler (Salyangoz İlaçları)
    if any(k in raw for k in [
        'salyangoz', 'metaldehyde', 'metaldox', 'helim', 'taldex', 'metadex', 'molluscicide'
    ]):
        return 'Mollussisitler'

    # 2. Nematositler (Nematod İlaçları)
    if any(k in raw for k in [
        'nematisit', 'nematicide', 'nematod', 'oxamyl', 'fosthiazate', 'fluopyram', 'vydate', 'rugby'
    ]):
        return 'Nematositler'

    # 3. Rodentisitler (Kemirgen / Fare İlaçları)
    if any(k in raw for k in [
        'kemirgen', 'fare', 'rodentisit', 'brodifacoum', 'difenacoum', 'bromadiolone', 'pasta yem', 'blok yem'
    ]):
        return 'Rodentisitler'

    # 4. Herbisitler (Yabancı Ot İlaçları)
    if any(k in raw for k in [
        'korfosat', 'glifosat', 'glyphosate', 'roundup', 'agnoround', 'herbisit', 'herbicide',
        '2,4-d', '2.4-d', 'tribenuron', 'clodinafop', 'oxadiazon', 'pendimethalin', 'trifluralin',
        'quizalofop', 'clethodim', 'nicosulfuron', 'rimsulfuron', 'bentazon', 'bromoxynil',
        'ot ilaci', 'yabanci ot', 'gezal', 'targa', 'granstar', 'mustang', 'estap', 'merlin',
        'challenge', 'atlantis', 'agil', 'focus', 'starane'
    ]) or ('sl' in words or '48 sl' in raw):
        return 'Herbisitler'

    # 5. Fungusitler (Mantar İlaçları)
    if any(k in raw for k in [
        'fungisit', 'fungusit', 'fungicide', 'bakir', 'copper', 'mancozeb', 'tebuconazole',
        'difenoconazole', 'azoxystrobin', 'propiconazole', 'kukurt', 'sulfur', 'fludioxonil',
        'metalaxyl', 'cymoxanil', 'folpet', 'captan', 'carbendazim', 'boscalid', 'pyraclostrobin',
        'penconazole', 'trifloxystrobin', 'cyproconazole', 'mantar', 'signum', 'luna', 'switch',
        'score', 'amistar', 'bellis', 'collis', 'teldor', 'cantus', 'flint', 'antracol', 'dithane',
        'cuprocaffaro', 'bordo bulamaci'
    ]):
        return 'Fungusitler'

    # 6. İnsektisitler (Böcek İlaçları)
    if any(k in raw for k in [
        'kortac', 'insektisit', 'insecticide', 'deltamethrin', 'cypermethrin', 'acetamiprid',
        'chlorpyrifos', 'imidacloprid', 'emamectin', 'abamectin', 'spinosad', 'thiamethoxam',
        'lambda-cyhalothrin', 'cyhalothrin', 'alpha-cypermethrin', 'bocek', 'kurt ilaci',
        'mavrik', 'decis', 'karate', 'coragen', 'ampligo', 'laser', 'affirm', 'delegate',
        'spintor', 'calypso', 'mospilan', 'hekat'
    ]) or ('ec' in words or '100 ec' in raw or '500 cc' in raw):
        return 'İnsektisitler'

    # 7. Akarisitler (Kırmızı Örümcek İlaçları)
    if any(k in raw for k in [
        'akarisit', 'acaricide', 'orumcek', 'spirodiclofen', 'fenpyroximate', 'hexythiazox',
        'clofentezine', 'etoxazole', 'bifenazate', 'milbemectin', 'envidor', 'flumite'
    ]):
        return 'Akarisitler'

    # 8. Bitki Gelişim Düzenleyicileri (BGD)
    if any(k in raw for k in [
        'gibberellic', 'giberellik', 'progibb', 'berelex', 'auxin', 'sitokinin', 'dormex', 'regulator', 'duzenleyici'
    ]):
        return 'BGD (Gelişim Düzenleyici)'

    # 9. Bitki Besleme / Gübre
    if any(k in raw for k in [
        'gubre', 'amino', 'cinko', 'demir', 'npk', 'humik', 'fulvik',
        'biyo', 'bio', 'yaprak gubresi', 'besleme', 'kalsiyum', 'potasyum'
    ]):
        return 'Bitki Besleme'

    return 'Diğer / Çeşitli BKU'

# ── İSTATİSTİK VE RAPORLAMA BLUEPRINT (blueprints/stats_bp.py - Rule 3.1) ──────────



# ── BKU Rota Istatistikleri (Kural 3.1) ────────────────────────────────────────

class RoadmapStats(tuple):
    def __new__(cls, synced, count, msg, drug_count=0):
        obj = super().__new__(cls, (synced, count, msg))
        obj.synced = synced
        obj.route_count = count
        obj.msg = msg
        obj.drug_count = drug_count
        return obj

_roadmap_stats_mem_cache = {}
_roadmap_stats_mem_lock = threading.Lock()

def _get_bku_roadmap_stats(target_user=None) -> Tuple[bool, int, str]:
    """BKST ilac rehberi senkronizasyon durumu ve depodaki ilaclarin gercek rota sayisini dondurur."""
    cache_key = str(target_user or "_global").strip()
    now_ts = time.monotonic()
    with _roadmap_stats_mem_lock:
        cached = _roadmap_stats_mem_cache.get(cache_key)
        if cached and (now_ts - cached[0]) < 45.0:
            return cached[1]

    conn = None
    try:
        conn = sqlite3.connect(DB_PATH, timeout=5.0)
        c = conn.cursor()
        drugs = get_local_inventory_drugs(target_user)
        clean_drugs = {_tr_norm(d).strip() for d in drugs if _tr_norm(d).strip()} if drugs else set()

        # Depodaki gercek tekil urun sayisi
        depo_cnt = 0
        if target_user:
            u_candidates = {str(target_user).strip()}
            try:
                b_info = get_bayi_by_code(target_user)
                if b_info:
                    if b_info[1]:
                        u_candidates.add(str(b_info[1]).strip())
                    if b_info[3]:
                        dec_u = decrypt_credential(b_info[3]).strip()
                        if dec_u:
                            u_candidates.add(dec_u)
            except Exception as _e_ign:
                logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
            u_list = [u for u in u_candidates if u]
            ph = ','.join(['?'] * len(u_list))
            c.execute(f"SELECT COUNT(DISTINCT urun_adi) FROM bkst_depo_verileri WHERE kullanici_adi IN ({ph}) AND urun_adi IS NOT NULL AND TRIM(urun_adi) != ''", tuple(u_list))
            row_c = c.fetchone()
            depo_cnt = row_c[0] if row_c and row_c[0] else 0
        else:
            c.execute("SELECT COUNT(DISTINCT urun_adi) FROM bkst_depo_verileri WHERE urun_adi IS NOT NULL AND TRIM(urun_adi) != ''")
            row_c = c.fetchone()
            depo_cnt = row_c[0] if row_c and row_c[0] else 0

        drug_count = depo_cnt if depo_cnt > 0 else len(clean_drugs)

        if clean_drugs:
            c.execute("SELECT clean_brand, sample_urun, bku_adi FROM bkst_ilac_rehberi WHERE COALESCE(durum, 'AKTIF') = 'AKTIF'")
            rows = c.fetchall()
            norm_rows = [(_tr_norm(r[0] or ''), _tr_norm(r[1] or ''), _tr_norm(r[2] or '')) for r in rows]
            count = sum(
                1 for r0, r1, r2 in norm_rows
                if any(
                    (d in r2) or (d in r1) or (d == r0) or (r0 in d and r0 not in ('', '*', 'GENEL'))
                    for d in clean_drugs
                )
            )
        else:
            c.execute("SELECT COUNT(*) FROM bkst_ilac_rehberi WHERE COALESCE(durum, 'AKTIF') = 'AKTIF'")
            row = c.fetchone()
            count = int(row[0]) if row else 0

        synced = count > 0
        msg = f"Depodaki {drug_count} ilaca ait {count} ruhsat rotasi kayitli" if synced else "Rehber henuz senkronize edilmedi"
        res_obj = RoadmapStats(synced, count, msg, drug_count=drug_count)
        with _roadmap_stats_mem_lock:
            _roadmap_stats_mem_cache[cache_key] = (time.monotonic(), res_obj)
        return res_obj
    except Exception as e:
        logger.debug(f"_get_bku_roadmap_stats hatasi: {e}")
        return RoadmapStats(False, 0, str(e), drug_count=0)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception as _e_c:
                logger.debug(f"conn close notice: {_e_c}")