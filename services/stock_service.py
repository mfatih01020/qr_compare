from core.database import get_sqlite_connection
# -*- coding: utf-8 -*-
"""
QR COMPARE & AKILLI STOK SISTEMI - DEPO VE STOK SERVİSİ (STOCK SERVICE)
Bakanlık ve yerel depo stoklarının yönetimi, staging tablosu üzerinden atomik kayıt
ve envanter marka/ilaç analizi.
GEMINI.md Anayasası Kural 2.2, Kural 3.6 ve Kural 4.1 ile tam uyumlu.
"""

import re
import sqlite3
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional, Set, Tuple

import pandas as pd

from core.constants import DEFAULT_DB_PATH
from core.crypto import decrypt_credential
from core.state import AppState
from core.exceptions import DatabaseError
from services.gs1_parser import normalize_qr, parse_gs1_qr, find_koli_column
from services.dealer_service import get_dealer_bkst_context, resolve_dealer_code, read_bkst_credentials
from data.manufacturers import MAJOR_BKU_MANUFACTURERS

logger = logging.getLogger("qr_compare.stock")
_state = AppState.get_instance()

def tr_norm(s: Any) -> str:
    """Türkçe karakterleri ASCII büyük harfe çevirir."""
    tbl = str.maketrans('İıŞşĞğÜüÖöÇç', 'IiSsGgUuOoCc')
    return str(s or '').translate(tbl).upper()

_tr_norm = tr_norm

def _extract_brands_from_product_names(rows: List[Any]) -> List[str]:
    """Ürün isimlerinden temiz üretici ve marka köklerini çıkarır."""
    brands: Set[str] = set()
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

def save_bkst_data_to_db(df: Any, username: str = "") -> bool:
    """
    Bakanlıktan veya Excel'den gelen stok listesini staging tablosu üzerinden
    atomik transaction ile bkst_depo_verileri tablosuna kaydeder.
    """
    if not username:
        logger.warning("save_bkst_data_to_db: username boş, işlem iptal.")
        return False
    if df is None:
        return False
    if isinstance(df, pd.DataFrame) and df.empty:
        return False
    if isinstance(df, list) and len(df) == 0:
        return False

    conn = get_sqlite_connection()
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    c = conn.cursor()

    try:
        c.execute("BEGIN IMMEDIATE")
        c.execute("DELETE FROM bkst_depo_verileri_staging WHERE kullanici_adi = ?", (username,))

        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        if isinstance(df, pd.DataFrame):
            koli_col = find_koli_column(list(df.columns))
            records = df.to_dict(orient="records")
        else:
            koli_col = None
            records = df

        rows_to_insert = []
        for r in records:
            qr_val = normalize_qr(str(r.get("Karekod", r.get("tam_karekod", r.get("QR", "")))))
            gtin_val = ""
            for k in ("Gtin Numarası", "Gtin / Barkod", "Gtin/Barkod", "gtin", "GTIN", "BARKOD", "Barkod", "BARCODE", "Barcode"):
                v = r.get(k)
                if v is not None and str(v).strip() and str(v).strip().upper() != "NAN":
                    gtin_val = str(v).strip()
                    break
            if not gtin_val and qr_val:
                parsed = parse_gs1_qr(qr_val)
                if parsed and parsed.get("gtin"):
                    gtin_val = str(parsed["gtin"]).strip()

            urun_val = str(r.get("Ürün Adı", r.get("urun_adi", r.get("URUNADI", "")))).strip()
            seri_val = str(r.get("Seri Numarası", r.get("seri_no", r.get("SERIALNUMBER", "")))).strip()
            parti_val = str(r.get("Parti Numarası", r.get("parti_no", r.get("SARJNO", "")))).strip()
            raw_koli = r.get(koli_col) if koli_col else (r.get("Koli Numarası") or r.get("koli_no") or r.get("PAKETNO") or r.get("KOLINO"))
            koli_val = str(raw_koli).strip().upper() if raw_koli is not None else ""
            if koli_val in ("NAN", "NONE", "NULL"):
                koli_val = ""
            palet_val = str(r.get("Palet Numarası", r.get("palet_no", ""))).strip()
            uretim_val = str(r.get("Üretim Tarihi", r.get("uretim_tarihi", ""))).strip()
            skt_val = str(r.get("Son Kullanma Tarihi", r.get("skt", r.get("SKT", "")))).strip()

            rows_to_insert.append((gtin_val, urun_val, seri_val, parti_val, koli_val, palet_val, uretim_val, skt_val, qr_val, username, now_str))

        c.executemany('''INSERT INTO bkst_depo_verileri_staging
            (gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod, kullanici_adi, guncelleme_tarihi)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''', rows_to_insert)

        c.execute("DELETE FROM bkst_depo_verileri WHERE kullanici_adi = ?", (username,))
        c.execute('''INSERT INTO bkst_depo_verileri
            (gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod, kullanici_adi, guncelleme_tarihi)
            SELECT gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod, kullanici_adi, guncelleme_tarihi
            FROM bkst_depo_verileri_staging WHERE kullanici_adi = ?''', (username,))
        c.execute("DELETE FROM bkst_depo_verileri_staging WHERE kullanici_adi = ?", (username,))
        conn.commit()
        invalidate_bkst_cache(username)
        return True
    except Exception as e:
        logger.error(f"save_bkst_data_to_db transaction error: {e}", exc_info=True)
        try:
            conn.rollback()
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
        return False
    finally:
        conn.close()

def invalidate_bkst_cache(username: Optional[str] = None) -> None:
    """
    Önbellekte tutulan BKST depo verilerini temizler.
    """
    with _state.state_lock:
        if username:
            u_clean = str(username).strip()
            _state.user_cache_map.pop(u_clean, None)
            try:
                ctx = get_dealer_bkst_context(username=u_clean)
                if ctx.get('storage_user'):
                    _state.user_cache_map.pop(str(ctx['storage_user']).strip(), None)
                if ctx.get('dealer_kodu'):
                    _state.user_cache_map.pop(str(ctx['dealer_kodu']).strip(), None)
            except Exception as _e_ign:
                logger.debug("invalidate_bkst_cache context notice: %s", _e_ign)
        _state.user_cache_map.clear()

def append_bkst_items_to_db(items: List[Dict[str, Any]], username: str = "", gln: str = "", adres_id: str = "") -> int:
    """
    Kabul edilen yeni ürünleri mevcut stokları silmeden, duplicate karekodları atlayarak
    bkst_depo_verileri tablosuna atomik olarak ekler.
    """
    if not items or not username:
        return 0

    try:
        ctx = get_dealer_bkst_context(username=username)
        storage_u = ctx.get('storage_user') or username
    except Exception:
        storage_u = username

    conn = get_sqlite_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT tam_karekod FROM bkst_depo_verileri WHERE kullanici_adi = ?", (storage_u,))
        existing_qrs = {str(row[0]).strip().casefold() for row in c.fetchall() if row[0]}

        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        rows_to_insert = []
        for r in items:
            qr_val = normalize_qr(str(r.get("Karekod") or r.get("tam_karekod") or r.get("KAREKOD") or r.get("ham_karekod") or "")).strip()
            if qr_val and qr_val.casefold() in existing_qrs:
                continue

            gtin_val = ""
            for k in ("Gtin Numarası", "Gtin / Barkod", "Gtin/Barkod", "gtin", "GTIN", "BARKOD", "Barkod", "BARCODE", "Barcode"):
                v = r.get(k)
                if v is not None and str(v).strip() and str(v).strip().upper() != "NAN":
                    gtin_val = str(v).strip()
                    break
            if not gtin_val and qr_val:
                parsed = parse_gs1_qr(qr_val)
                if parsed and parsed.get("gtin"):
                    gtin_val = str(parsed["gtin"]).strip()

            urun_val = str(r.get("Ürün Adı") or r.get("urun_adi") or r.get("BKUStokName") or r.get("STOCKNAME") or r.get("URUNADI") or "").strip()
            seri_val = str(r.get("Seri Numarası") or r.get("seri_no") or r.get("SERIALNUMBER") or r.get("SERINO") or "").strip()
            parti_val = str(r.get("Parti Numarası") or r.get("parti_no") or r.get("LOTNUMBER") or r.get("SARJNO") or r.get("LOT") or "").strip()
            koli_val = str(r.get("Koli Numarası") or r.get("koli_no") or r.get("CARRIERLABEL2") or r.get("PAKETNO") or r.get("KOLINO") or "").strip()
            if koli_val.upper() in ("NAN", "NONE", "NULL"):
                koli_val = ""
            palet_val = str(r.get("Palet Numarası") or r.get("palet_no") or r.get("CARRIERLABEL1") or r.get("PALETNO") or "").strip()
            uretim_val = str(r.get("Üretim Tarihi") or r.get("uretim_tarihi") or r.get("PRODUCTIONDATE") or r.get("URETIMTARIHI") or "").strip()
            skt_val = str(r.get("Son Kullanma Tarihi") or r.get("skt") or r.get("EXPIRATIONDATE") or r.get("SKT") or "").strip()

            rows_to_insert.append((
                gtin_val, urun_val, seri_val, parti_val, koli_val, palet_val,
                uretim_val, skt_val, qr_val, gln or "", adres_id or "", storage_u, now_str
            ))
            if qr_val:
                existing_qrs.add(qr_val.casefold())

        if rows_to_insert:
            c.executemany('''INSERT INTO bkst_depo_verileri
                (gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod, gln, adres_id, kullanici_adi, guncelleme_tarihi)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''', rows_to_insert)
            conn.commit()

        invalidate_bkst_cache(storage_u)
        return len(rows_to_insert)
    except Exception as e:
        logger.error(f"append_bkst_items_to_db error: {e}", exc_info=True)
        try:
            conn.rollback()
        except Exception as _e_ign:
            logger.debug('Suppressed notice: %s', _e_ign)
        return 0
    finally:
        conn.close()

def get_local_inventory_drugs(username: str = "") -> List[str]:
    """
    Bayinin yerel veritabanındaki (bkst_depo_verileri) gerçek stok ürünlerinden
    yalnızca bayinin elinde bulunan İLAÇLARIN anahtar isimlerini çıkarır.
    """
    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        rows = []
        if username:
            u_candidates = {str(username).strip()}
            try:
                c.execute("SELECT id, bayi_kodu, bayi_adi, bkst_kullanici FROM bayiler WHERE bayi_kodu = ?", (username,))
                b_info = c.fetchone()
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
            c.execute(f"SELECT DISTINCT urun_adi FROM bkst_depo_verileri WHERE kullanici_adi IN ({ph})", tuple(u_list))
            rows = c.fetchall()
            if not rows:
                c.execute(f"SELECT DISTINCT urun_adi FROM cikis_kayitlari WHERE bayi_kodu IN ({ph}) AND COALESCE(silindi, 0) = 0", tuple(u_list))
                rows = c.fetchall()
        else:
            c.execute("SELECT DISTINCT urun_adi FROM bkst_depo_verileri")
            rows = c.fetchall()
        conn.close()

        drugs = set()
        for r in rows:
            raw_name = str(r[0] or '').strip()
            if not raw_name:
                continue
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
        logger.error("get_local_inventory_drugs database error: %s", e, exc_info=True)
        raise DatabaseError(f"Yerel envanter ilaçları sorgulanırken veritabanı hatası: {e}") from e

def get_local_inventory_brands(username: str = "") -> List[str]:
    """
    Bayinin yerel veritabanındaki (bkst_depo_verileri) gerçek stok ürünlerinden
    temiz marka isimlerini (clean_brand) çıkarır.
    """
    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        if username:
            u_candidates = {str(username).strip()}
            try:
                c.execute("SELECT id, bayi_kodu, bayi_adi, bkst_kullanici FROM bayiler WHERE bayi_kodu = ?", (username,))
                b_info = c.fetchone()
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
            c.execute(f"SELECT DISTINCT urun_adi FROM bkst_depo_verileri WHERE kullanici_adi IN ({ph})", tuple(u_list))
            rows = c.fetchall()
            if not rows:
                c.execute(f"SELECT DISTINCT urun_adi FROM cikis_kayitlari WHERE bayi_kodu IN ({ph}) AND COALESCE(silindi, 0) = 0", tuple(u_list))
                rows = c.fetchall()
        else:
            c.execute("SELECT DISTINCT urun_adi FROM bkst_depo_verileri")
            rows = c.fetchall()
        conn.close()
        return _extract_brands_from_product_names(rows)
    except Exception as e:
        logger.debug(f"get_local_inventory_brands error: {e}")
        return []

def get_bkst_cache(custom_user: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Bayinin yerel veritabanındaki stok verilerini sorgular.
    Test bayisi ise yalnızca test bayisinin verilerini getirir (izolasyon).
    """
    if not custom_user:
        try:
            from flask import session as flask_session, has_request_context
            if has_request_context():
                custom_user = flask_session.get('dealer_username') or flask_session.get('active_bayi_kodu') or None
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    ctx = get_dealer_bkst_context(username=custom_user)
    cand_users: Set[str] = set()
    username = ""

    if ctx.get('is_test'):
        st_u = ctx.get('storage_user')
        if st_u: cand_users.add(st_u)
        dk = ctx.get('dealer_kodu')
        if dk: cand_users.add(dk)
    else:
        if custom_user:
            cu_str = str(custom_user).strip()
            cand_users.add(cu_str)
            res_c = resolve_dealer_code('', cu_str)
            if res_c: cand_users.add(res_c)
            try:
                with get_sqlite_connection() as _c_rev:
                    _r = _c_rev.execute("SELECT bkst_kullanici FROM bayiler WHERE bayi_kodu = ?", (cu_str,)).fetchone()
                    if _r and _r[0]:
                        _dec_u = decrypt_credential(_r[0]) or _r[0]
                        if _dec_u: cand_users.add(_dec_u)
            except Exception as _e_ign:
                logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
        else:
            username, _, _, _ = read_bkst_credentials()
            if username:
                cand_users.add(username)
                cand_users.add(str(username).strip())
                resolved_c = resolve_dealer_code('', username)
                if resolved_c: cand_users.add(resolved_c)

    user_key = (str(custom_user).strip() if custom_user else None) or (next(iter(cand_users), 'default_user') if cand_users else 'default_user')

    with _state.state_lock:
        if user_key in _state.user_cache_map:
            cached = _state.user_cache_map[user_key]
            if isinstance(cached, tuple) and len(cached) == 4:
                return cached

    # Veritabanından çek
    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        u_list = list(cand_users) if cand_users else [user_key]
        ph = ','.join(['?'] * len(u_list))
        c.execute(f"""
            SELECT gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod 
            FROM bkst_depo_verileri WHERE kullanici_adi IN ({ph})
        """, tuple(u_list))
        rows = c.fetchall()
        conn.close()

        items = []
        for r in rows:
            items.append({
                "gtin": r[0] or "",
                "urun_adi": r[1] or "",
                "seri_no": r[2] or "",
                "parti_no": r[3] or "",
                "koli_no": r[4] or "",
                "palet_no": r[5] or "",
                "uretim_tarihi": r[6] or "",
                "skt": r[7] or "",
                "tam_karekod": r[8] or "",
                "Gtin Numarası": r[0] or "",
                "Ürün Adı": r[1] or "",
                "Seri Numarası": r[2] or "",
                "Parti Numarası": r[3] or "",
                "Koli Numarası": r[4] or "",
                "Palet Numarası": r[5] or "",
                "Üretim Tarihi": r[6] or "",
                "Son Kullanma Tarihi": r[7] or "",
                "Karekod": r[8] or ""
            })

        import pandas as pd
        from services.gs1_parser import normalize_qr
        df = pd.DataFrame(items)
        parti_map = {}
        seri_map = {}
        for it in items:
            p = str(it.get('parti_no') or it.get('Parti Numarası') or '').strip().casefold()
            if p:
                parti_map.setdefault(p, []).append(it)
            s = str(it.get('seri_no') or it.get('Seri Numarası') or '').strip().casefold()
            if s:
                seri_map[s] = it
        if hasattr(df, 'attrs'):
            df.attrs['_cached_records'] = items
            df.attrs['_cached_parti_map'] = parti_map
            df.attrs['_cached_seri_map'] = seri_map
        qr_map = {normalize_qr(it.get('tam_karekod') or it.get('Karekod')): it for it in items if (it.get('tam_karekod') or it.get('Karekod'))}
        gtin_map = {str(it.get('gtin') or it.get('Gtin Numarası') or '').strip(): it for it in items if (it.get('gtin') or it.get('Gtin Numarası'))}
        koli_map = {}
        for it in items:
            k = str(it.get('koli_no') or it.get('Koli Numarası') or '').strip()
            if k:
                koli_map.setdefault(k, []).append(it)
        res = (df, qr_map, gtin_map, koli_map)
        with _state.state_lock:
            _state.user_cache_map[user_key] = res
        return res
    except Exception as e:
        logger.error("get_bkst_cache database error: %s", e, exc_info=True)
        raise DatabaseError(f"BKST önbellek verileri yüklenirken veritabanı hatası: {e}") from e
