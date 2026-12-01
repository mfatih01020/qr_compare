# -*- coding: utf-8 -*-
"""
QR COMPARE & AKILLI STOK SISTEMI - GS1 VE KAREKOD AYRIŞTIRICI (GS1 PARSER)
Standart GS1-128 / DataMatrix etiketlerinden GTIN, Seri No, Parti No ve SKT alanlarını
yüksek hızda, toleranslı ve güvenli şekilde çözer.
GEMINI.md Anayasası Kural 3.1 (İsim Sabitliği) ile tam uyumlu.
"""

import re
import io
import csv
import calendar
import sqlite3
import pandas as pd
from core.constants import DB_PATH
from typing import Dict, Any, Optional, List
import os
import logging

logger = logging.getLogger('qr_compare.gs1_parser')

def get_bkst_cache(*args, **kwargs):
    from services.stock_service import get_bkst_cache as _gbc
    return _gbc(*args, **kwargs)

READER_PREFIXES = (
    "]d2", "]Q3", "]C1", "]e0", "]e1", "]Q4", "]S0", "]d1", "]d3",
    "]J1", "]H1", "]L1", "]P3", "]Q6", "]Q7", "<GS>", "[FNC1]"
)

def clean_qr_str(qr: Any) -> str:
    """Karekod metnindeki parantezleri, boşlukları, barkod okuyucu öneklerini ve kontrol karakterlerini temizler."""
    if qr is None:
        return ""
    qr_str = str(qr).strip()
    # Barkod okuyucu ve FNC1 öneklerini temizle
    for pfx in READER_PREFIXES:
        if qr_str.startswith(pfx):
            qr_str = qr_str[len(pfx):]
            break
    qr_str = qr_str.replace("<GS>", "").replace("[FNC1]", "")
    # GS1 parantezli gösterimleri temizle: (01), (21), (17), (10), (11), (00) vb.
    qr_str = re.sub(r'\((\d{2,4})\)', r'\1', qr_str)
    qr_str = qr_str.replace(" ", "")
    # Kontrol karakterlerini temizle (FNC1 ayracı olabilecek karakterler hariç: \x1d, \x1e, \x04)
    return re.sub(r'[\x00-\x03\x05-\x1c\x1f\x7f-\x9f]', '', qr_str)

normalize_qr = clean_qr_str

def _format_gs1_date(yy: str, mm: str, dd: str) -> Optional[str]:
    """GS1 YYMMDD tarihini DD.MM.YYYY formatına dönüştürür. Gün 00 ise ayın son gününü atar."""
    try:
        y_int = int(yy)
        m_int = int(mm)
        if not (1 <= m_int <= 12):
            return None
        full_year = (1900 if 50 <= y_int <= 99 else 2000) + y_int
        d_int = int(dd)
        if d_int == 0 or d_int > 31:
            _, max_d = calendar.monthrange(full_year, m_int)
            d_int = max_d
        return f"{d_int:02d}.{m_int:02d}.{full_year}"
    except Exception:
        return None

def parse_gs1_detailed(qr_str: Any) -> Dict[str, Any]:
    """
    GS1 standardındaki DataMatrix karekodlarını ve parantezli/parantezsiz varyantlarını
    ayrıntılı sonuç ve hata toleransı ile çözümler.
    """
    raw_input = "" if qr_str is None else str(qr_str)
    result = {
        "ham_karekod": raw_input,
        "normalize_edilmis_karekod": "",
        "gtin": None,
        "seri_no": None,
        "parti_no": None,
        "skt": None,
        "uretim_tarihi": None,
        "tespit_edilen_format": "BILINMIYOR",
        "ayristirma_basarili_mi": False,
        "ayrıştırma_başarılı_mı": False,
        "ayristirilamayan_kisimlar": []
    }
    if not raw_input.strip():
        return result

    # 1. Okuyucu önek kontrolü ve format tespiti
    detected_pfx = None
    work_str = raw_input.strip()
    for pfx in READER_PREFIXES:
        if work_str.startswith(pfx):
            detected_pfx = pfx
            work_str = work_str[len(pfx):]
            break

    if "(" in work_str and ")" in work_str:
        result["tespit_edilen_format"] = f"GS1_PARANTEZLI ({detected_pfx or 'STANDART'})"
    elif detected_pfx:
        result["tespit_edilen_format"] = f"GS1_DATAMATRIX ({detected_pfx})"
    else:
        result["tespit_edilen_format"] = "GS1_STANDART"

    # 2. Parantezli gösterim özel ayrıştırma (01)...(21)...
    if "(" in work_str and ")" in work_str:
        try:
            paren_matches = re.findall(r'\((\d{2,4})\)([^\(\)]+)', work_str)
            for ai, val in paren_matches:
                ai = ai.strip()
                val = val.strip()
                if ai == "01" and not result["gtin"]:
                    result["gtin"] = val.zfill(14) if len(val) <= 14 else val[:14]
                elif ai == "21" and not result["seri_no"]:
                    result["seri_no"] = val
                elif ai == "10" and not result["parti_no"]:
                    result["parti_no"] = val
                elif ai == "17" and not result["skt"] and len(val) >= 6:
                    result["skt"] = _format_gs1_date(val[:2], val[2:4], val[4:6])
                elif ai == "11" and not result["uretim_tarihi"] and len(val) >= 6:
                    result["uretim_tarihi"] = _format_gs1_date(val[:2], val[2:4], val[4:6])
        except Exception as _e_p:
            logger.debug("Parantezli GS1 ayrıştırma uyarısı: %s", _e_p)

    # 3. FNC1 ayraçlarını (\x1d, \x1e, \x04, <GS>, [FNC1]) standart \x1d ile normalize et
    clean_norm = clean_qr_str(raw_input)
    result["normalize_edilmis_karekod"] = clean_norm

    work_fnc1 = raw_input
    for pfx in READER_PREFIXES:
        if work_fnc1.startswith(pfx):
            work_fnc1 = work_fnc1[len(pfx):]
            break
    # Parantezleri kaldır
    work_fnc1 = re.sub(r'\((\d{2,4})\)', r'\1', work_fnc1)
    # FNC1 ve diğer kontrol karakterlerini \x1d ayıracına çevir
    work_fnc1 = re.sub(r'[\x04\x1d\x1e]', '\x1d', work_fnc1)
    work_fnc1 = work_fnc1.replace("<GS>", "\x1d").replace("[FNC1]", "\x1d")
    tokens = [t for t in work_fnc1.split('\x1d') if t]
    # Ayrac (GS/FNC1) varsa degisken uzunluklu AI'lar (21, 10) ayraca kadar tamamen o alana aittir;
    # seri icindeki '17YYMMDD' benzeri rakamlar tarih sanilip seri kesilmemelidir.
    has_fnc1 = len(tokens) > 1 and '\x1d' in work_fnc1.strip('\x1d')

    for token in tokens:
        idx = 0
        unparsed = []
        while idx < len(token):
            if token[idx:].startswith("01") and len(token[idx:]) >= 16 and token[idx+2:idx+16].isdigit():
                if not result["gtin"]:
                    result["gtin"] = token[idx+2:idx+16]
                idx += 16
                continue
            elif token[idx:].startswith("17") and len(token[idx:]) >= 8 and token[idx+2:idx+8].isdigit():
                if not result["skt"]:
                    yy, mm, dd = token[idx+2:idx+4], token[idx+4:idx+6], token[idx+6:idx+8]
                    result["skt"] = _format_gs1_date(yy, mm, dd)
                idx += 8
                continue
            elif token[idx:].startswith("11") and len(token[idx:]) >= 8 and token[idx+2:idx+8].isdigit():
                if not result["uretim_tarihi"]:
                    yy, mm, dd = token[idx+2:idx+4], token[idx+4:idx+6], token[idx+6:idx+8]
                    result["uretim_tarihi"] = _format_gs1_date(yy, mm, dd)
                idx += 8
                continue
            elif token[idx:].startswith("21") and len(token[idx:]) > 2 and has_fnc1:
                if not result["seri_no"]:
                    result["seri_no"] = token[idx+2:]
                break
            elif token[idx:].startswith("21") and len(token[idx:]) > 2:
                tail = token[idx+2:]
                m_sub = re.search(r'17(\d{2}(?:0[1-9]|1[0-2])(?:0[0-9]|[12]\d|3[01]))(?:10([A-Za-z0-9_\-\./]+))?', tail)
                if m_sub:
                    if not result["seri_no"]:
                        result["seri_no"] = tail[:m_sub.start()]
                    if not result["skt"]:
                        s_raw = m_sub.group(1)
                        result["skt"] = _format_gs1_date(s_raw[:2], s_raw[2:4], s_raw[4:6])
                    if m_sub.group(2) and not result["parti_no"]:
                        result["parti_no"] = m_sub.group(2)
                    break
                m_lot = re.search(r'10([A-Za-z0-9_\-\./]+)', tail)
                if m_lot:
                    if not result["seri_no"]:
                        result["seri_no"] = tail[:m_lot.start()]
                    if not result["parti_no"]:
                        result["parti_no"] = m_lot.group(1)
                    break
                if not result["seri_no"]:
                    result["seri_no"] = tail
                break
            elif token[idx:].startswith("10") and len(token[idx:]) > 2:
                if not result["parti_no"]:
                    result["parti_no"] = token[idx+2:]
                break
            else:
                unparsed.append(token[idx])
                idx += 1
        if unparsed:
            result["ayristirilamayan_kisimlar"].append("".join(unparsed))

    # GTIN bulunamadıysa serbest hane araması
    if not result["gtin"]:
        digits14 = re.findall(r'\b\d{14}\b', clean_norm)
        if digits14:
            result["gtin"] = digits14[0]
        else:
            digits13 = re.findall(r'\b\d{13}\b', clean_norm)
            if digits13:
                result["gtin"] = "0" + digits13[0]

    is_ok = bool(result["gtin"] or result["seri_no"] or result["parti_no"])
    result["ayristirma_basarili_mi"] = is_ok
    result["ayrıştırma_başarılı_mı"] = is_ok
    result["ayrıştırılamayan_kısımlar"] = result["ayristirilamayan_kisimlar"]
    return result

def parse_gs1_qr(qr_str: Any) -> Dict[str, Any]:
    """
    Geriye dönük %100 tam uyumlu GS1 ayrıştırıcı.
    Mevcut dict alanlarını (gtin, seri_no, parti_no, skt, uretim_tarihi) aynen korur,
    aynı zamanda genişletilmiş sonuçları da içerir.
    """
    return parse_gs1_detailed(qr_str)

def extract_gtin(qr_str: Any) -> Optional[str]:
    """Barkod/karekod içerisinden GTIN alanını çeker."""
    return parse_gs1_qr(qr_str).get("gtin")

def extract_sn(qr_str: Any) -> Optional[str]:
    """Barkod/karekod içerisinden Seri Numarasını çeker."""
    return parse_gs1_qr(qr_str).get("seri_no")

def extract_lot(qr_str: Any) -> Optional[str]:
    """Barkod/karekod içerisinden Parti Numarasını çeker."""
    return parse_gs1_qr(qr_str).get("parti_no")

parse_barcode_flexible = parse_gs1_qr

def find_koli_column(cols: List[Any]) -> Optional[str]:
    """Excel veya veri tablolarında koli/paket/palet sütununu bulur."""
    cols_list = [str(c) for c in cols]
    for c in cols_list:
        if 'koli' in c.lower():
            return c
    for c in cols_list:
        if 'paket' in c.lower():
            return c
    for c in cols_list:
        if 'palet' in c.lower():
            return c
    return None


_MAP_CACHE = {}

def _get_cache_for_df(df, key):
    if df is None:
        return None
    if hasattr(df, 'attrs') and key in df.attrs:
        return df.attrs[key]
    entry = _MAP_CACHE.get(id(df))
    if entry and key in entry:
        return entry[key]
    return getattr(df, key, None)

def _set_cache_for_df(df, key, val):
    if df is None:
        return
    if hasattr(df, 'attrs'):
        try:
            df.attrs[key] = val
        except Exception as exc:
            logger.debug("DataFrame attribute caching not supported, falling back to _MAP_CACHE: %s", exc)
    try:
        setattr(df, key, val)
    except Exception as exc:
        logger.debug("DataFrame attribute caching not supported, falling back to _MAP_CACHE: %s", exc)
    df_id = id(df)
    if len(_MAP_CACHE) > 20:
        _MAP_CACHE.clear()
    if df_id not in _MAP_CACHE:
        _MAP_CACHE[df_id] = {}
    _MAP_CACHE[df_id][key] = val

def _get_df_records(df):
    if df is None:
        return []
    if isinstance(df, list):
        return df
    if hasattr(df, 'empty') and df.empty:
        return []
    cached = _get_cache_for_df(df, '_cached_records')
    if cached is not None:
        return cached
    try:
        records = df.to_dict(orient="records")
        _set_cache_for_df(df, '_cached_records', records)
    except Exception:
        records = []
    return records

def _get_df_parti_map(df):
    if df is None:
        return {}
    if hasattr(df, 'empty') and df.empty and not isinstance(df, list):
        return {}
    cached = _get_cache_for_df(df, '_cached_parti_map')
    if cached is not None:
        return cached
    pmap = {}
    for r in _get_df_records(df):
        p = str(r.get("Parti Numarası") or r.get("parti_no") or "").strip().casefold()
        if p:
            pmap.setdefault(p, []).append(r)
    _set_cache_for_df(df, '_cached_parti_map', pmap)
    return pmap

def _get_df_seri_map(df):
    if df is None:
        return {}
    if hasattr(df, 'empty') and df.empty and not isinstance(df, list):
        return {}
    cached = _get_cache_for_df(df, '_cached_seri_map')
    if cached is not None:
        return cached
    smap = {}
    for r in _get_df_records(df):
        s = str(r.get("Seri Numarası") or r.get("seri_no") or "").strip().casefold()
        if s:
            smap[s] = r
    _set_cache_for_df(df, '_cached_seri_map', smap)
    return smap

def _get_df_gtin_map(df, gtin_map=None):
    if gtin_map:
        return gtin_map
    if df is None:
        return {}
    if hasattr(df, 'empty') and df.empty and not isinstance(df, list):
        return {}
    cached = _get_cache_for_df(df, '_cached_gtin_map')
    if cached is not None:
        return cached
    gmap = {}
    for r in _get_df_records(df):
        g = normalize_qr(str(r.get("Gtin Numarası") or r.get("Gtin / Barkod") or r.get("gtin") or ""))
        if g:
            gmap.setdefault(g, []).append(r)
    _set_cache_for_df(df, '_cached_gtin_map', gmap)
    return gmap

def check_is_parti_no(code, df):
    if not code or df is None or (hasattr(df, 'empty') and df.empty):
        return False, 0, ""
    code_clean = str(code).strip()
    candidates = [code_clean.casefold()]
    if code_clean.startswith("(10)") and len(code_clean) > 4:
        candidates.append(code_clean[4:].strip().casefold())
    elif code_clean.startswith("10") and len(code_clean) > 2:
        candidates.append(code_clean[2:].strip().casefold())

    parti_map = _get_df_parti_map(df)
    for cand in candidates:
        if cand and cand in parti_map:
            matches = parti_map[cand]
            urun_adi = str(matches[0].get("Ürün Adı") or matches[0].get("urun_adi") or "").strip()
            return True, len(matches), urun_adi

    return False, 0, ""

def check_is_gtin_no(code, df, gtin_map):
    if not code or df is None or (hasattr(df, 'empty') and df.empty):
        return False, 0, ""
    code_str = str(code).strip()

    # Tam bir GS1 karekod ise (içinde seri numarası varsa), bu saf GTIN değildir!
    parsed = parse_gs1_qr(code_str)
    if parsed and parsed.get('seri_no'):
        return False, 0, ""

    norm = normalize_qr(code_str)
    candidates = [norm]
    if norm.isdigit():
        candidates.append(norm.lstrip('0'))
        if len(norm) == 13:
            candidates.append('0' + norm)
        elif len(norm) == 14 and norm.startswith('0'):
            candidates.append(norm[1:])

    matched_name = ""
    for cand in candidates:
        if cand and gtin_map and cand in gtin_map:
            item = gtin_map[cand]
            matched_name = str(item.get('Ürün Adı') or item.get('urun_adi') or '').strip()
            return True, 1, matched_name

    if not matched_name and norm.isdigit() and len(norm) in (8, 12, 13, 14):
        df_gmap = _get_df_gtin_map(df)
        for cand in candidates:
            if cand and cand in df_gmap:
                matches = df_gmap[cand]
                matched_name = str(matches[0].get("Ürün Adı") or matches[0].get("urun_adi") or "").strip()
                return True, len(matches), matched_name

    return False, 0, ""

def resolve_product_from_cache(code, df, qr_map, gtin_map):
    if not code:
        return None
    code_norm = normalize_qr(code)

    # 1. Tam karekod eşleşmesi (EN HIZLI: O(1) doğrudan hash table)
    if qr_map and code_norm in qr_map:
        return qr_map[code_norm]

    code_case = code_norm.casefold()

    # Parti Numarası tekil kutu olarak asla eşleşmemelidir
    is_parti, _, _ = check_is_parti_no(code_norm, df)
    if is_parti:
        return None

    # GTIN / Barkod tekil kutu olarak asla eşleşmemelidir
    is_gtin, _, _ = check_is_gtin_no(code_norm, df, gtin_map)
    if is_gtin:
        return None

    seri_map = _get_df_seri_map(df)

    # 2. GS1 Karekod ayrıştırma denemesi (Karekod içindeki seri ve gtin)
    parsed = parse_gs1_qr(code_norm)
    if parsed and parsed.get('seri_no'):
        p_seri = str(parsed['seri_no']).strip().casefold()
        p_gtin = str(parsed.get('gtin', '')).strip().casefold()
        if p_seri and p_seri in seri_map:
            r = seri_map[p_seri]
            r_gtin = str(r.get("Gtin Numarası") or r.get("Gtin / Barkod") or r.get("gtin") or "").strip().casefold()
            if not p_gtin or not r_gtin or p_gtin == r_gtin:
                return r

    # 3. Seri Numarası doğrudan eşleşmesi (Kullanıcı barkod yerine seri no okuttuysa)
    if code_case and code_case in seri_map:
        return seri_map[code_case]

    return None

def build_gtin_name_map():
    mapping = {}
    try:
        df, _, _, _ = get_bkst_cache()
        if df is not None:
            records = _get_df_records(df)
            for row in records:
                gtin = normalize_qr(str(row.get('gtin', row.get('Gtin Numarası', ''))))
                name = str(row.get('urun_adi', row.get('Ürün Adı', ''))).strip()
                if gtin and name:
                    mapping[gtin] = name
    except Exception as _ignored_err:
        logger.debug(f"Suppressed notice: {_ignored_err}")
    return mapping

def parse_system_file(file_or_path, gtin_map=None):
    if gtin_map is None:
        gtin_map = {}
    items = []
    
    if isinstance(file_or_path, str):
        file_path = file_or_path
        filename = os.path.basename(file_path)
        if filename.endswith(('.xls', '.xlsx')):
            try:
                xl = pd.ExcelFile(file_path)
                target_sheet = "Tüm Ürünler (QR)" if "Tüm Ürünler (QR)" in xl.sheet_names else xl.sheet_names[0]
                df = pd.read_excel(file_path, sheet_name=target_sheet)
                
                qr_col = None
                for col in df.columns:
                    c_str = str(col).lower()
                    if 'karekod' in c_str or 'qr' in c_str:
                        qr_col = col
                        break
                if qr_col is None:
                    qr_col = df.columns[0]
                    
                name_col = None
                for col in df.columns:
                    if 'ürün adı' in str(col).lower() or 'urun' in str(col).lower() or 'ad' in str(col).lower():
                        name_col = col
                        break
                        
                for _, row in df.iterrows():
                    q = normalize_qr(row[qr_col])
                    if q:
                        p_name = str(row[name_col]).strip() if name_col and pd.notna(row[name_col]) else ""
                        if not p_name:
                            gtin = extract_gtin(q)
                            p_name = gtin_map.get(gtin, "Bilinmeyen Ürün")
                            
                        metadata = {}
                        for col in df.columns:
                            if col not in [qr_col, name_col]:
                                val = row[col]
                                if pd.notna(val):
                                    metadata[str(col)] = str(val)
                                    
                        items.append({
                            "qr": q,
                            "product_name": p_name,
                            "metadata": metadata
                        })
            except Exception as e:
                logger.error(f"Error parsing system file: {e}")
    else:
        file = file_or_path
        filename = file.filename
        if filename.endswith(('.xls', '.xlsx')):
            try:
                xl = pd.ExcelFile(file)
                target_sheet = "Tüm Ürünler (QR)" if "Tüm Ürünler (QR)" in xl.sheet_names else xl.sheet_names[0]
                df = pd.read_excel(file, sheet_name=target_sheet)
                
                qr_col = None
                for col in df.columns:
                    c_str = str(col).lower()
                    if 'karekod' in c_str or 'qr' in c_str:
                        qr_col = col
                        break
                if qr_col is None:
                    qr_col = df.columns[0]
                    
                name_col = None
                for col in df.columns:
                    if 'ürün adı' in str(col).lower() or 'urun' in str(col).lower() or 'ad' in str(col).lower():
                        name_col = col
                        break
                        
                for _, row in df.iterrows():
                    q = normalize_qr(row[qr_col])
                    if q:
                        p_name = str(row[name_col]).strip() if name_col and pd.notna(row[name_col]) else ""
                        if not p_name:
                            gtin = extract_gtin(q)
                            p_name = gtin_map.get(gtin, "Bilinmeyen Ürün")
                            
                        metadata = {}
                        for col in df.columns:
                            if col not in [qr_col, name_col]:
                                val = row[col]
                                if pd.notna(val):
                                    metadata[str(col)] = str(val)
                                    
                        items.append({
                            "qr": q,
                            "product_name": p_name,
                            "metadata": metadata
                        })
            except Exception as e:
                logger.error(f"Error parsing system file: {e}")

    return items

def parse_sales_file(file):
    sales_qrs = []
    filename = file.filename
    
    if filename.endswith('.txt'):
        content = file.read().decode('utf-8', errors='ignore')
        for line in content.splitlines():
            q = normalize_qr(line)
            if q:
                sales_qrs.append(q)
    elif filename.endswith(('.xls', '.xlsx')):
        df = pd.read_excel(file)
        qr_col = None
        for col in df.columns:
            col_str = str(col).lower()
            if 'qr' in col_str or 'karekod' in col_str or 'barkod' in col_str:
                qr_col = col
                break
        if qr_col is None:
            qr_col = df.columns[0]
            
        for val in df[qr_col].dropna():
            q = normalize_qr(val)
            if q:
                sales_qrs.append(q)
                
    return sales_qrs




# ── Yardimci Alan Cikaricilar (Kural 3.1 Geriye Donuk Uyumluluk) ──────────────

def extract_skt(qr_str: Any) -> Optional[str]:
    """Karekoddan Son Kullanma Tarihini cikarir."""
    res = parse_gs1_qr(qr_str)
    return res.get("skt")

def extract_uretim_tarihi(qr_str: Any) -> Optional[str]:
    """Karekoddan Uretim Tarihini cikarir."""
    res = parse_gs1_qr(qr_str)
    return res.get("uretim_tarihi")

def parse_barcode_flexible(code: Any) -> Dict[str, Any]:
    """Herhangi bir barkod veya karekod metnini esnek sekilde cozer."""
    res = parse_gs1_qr(code)
    gtin = res.get("gtin") or extract_gtin(code)
    sn = res.get("seri_no") or extract_sn(code)
    lot = res.get("parti_no") or extract_lot(code)
    skt = res.get("skt")
    return {
        "gtin": gtin,
        "seri_no": sn,
        "parti_no": lot,
        "skt": skt,
        "ham_karekod": code
    }
