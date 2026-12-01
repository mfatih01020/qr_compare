# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - ÇIKIŞ LİSTESİ EXCEL / CSV AYRIŞTIRMA SERVİSİ
Excel, CSV ve çoklu kopyala-yapıştır karekod listelerini yüksek toleransla
ayrıştırarak yapılandırılmış ürün listesi döndürür.
GEMINI.md Anayasası Kural 1.1 (Tek Sorumluluk) ve Kural 3.1 (İsim Sabitliği) ile tam uyumlu.
"""

import re
import io
import csv
import logging
from typing import Dict, Any, List, Optional

logger = logging.getLogger('qr_compare.cikis_excel_service')


def clean_cell_str(val: Any) -> str:
    """Hücre içeriğindeki float (.0), boşluk ve None değerlerini temizler."""
    if val is None:
        return ''
    if isinstance(val, float):
        if val.is_integer():
            return str(int(val))
        return f"{val:.0f}" if abs(val - round(val)) < 1e-6 else str(val).strip()
    if isinstance(val, int):
        return str(val)
    s = str(val).strip()
    if re.match(r'^\d+\.0$', s):
        s = s[:-2]
    return s


def map_table_headers(first_row: Any) -> Dict[str, int]:
    """Başlık satırından karekod, ürün adı, barkod, seri no, parti no vb. sütun indekslerini tespit eder."""
    h_map: Dict[str, int] = {}
    if not first_row:
        return h_map

    for idx, cell_val in enumerate(first_row):
        cv = str(cell_val or '').strip().lower()
        if not cv:
            continue
        if any(k in cv for k in ['tam karekod', 'tam_karekod', 'full_qr', 'raw_qr', 'karekod', 'datamatrix', 'qr kod', 'qr_kod', 'karekod no', 'karekod_no']) and not any(neg in cv for neg in ['tip', 'durum', 'uyari', 'hata']):
            if 'qr' not in h_map:
                h_map['qr'] = idx
        elif any(k in cv for k in ['ürün adı', 'urun adi', 'ürün_adı', 'urun_adi', 'ürün', 'urun', 'product', 'stok adı', 'stok adi', 'stok_adi', 'stok tanımı', 'stok tanimi', 'malzeme adı', 'malzeme adi', 'malzeme açıklaması', 'malzeme aciklamasi', 'malzeme tanımı', 'malzeme tanimi', 'malzeme', 'ticari adı', 'ticari adi', 'ilaç adı', 'ilac adi', 'bku adı', 'bku adi', 'açıklama', 'aciklama', 'tanım', 'tanim']):
            if 'urun_adi' not in h_map:
                h_map['urun_adi'] = idx
        elif any(k in cv for k in ['gtin', 'barkod', 'barcode', 'barkodu', 'ean', 'barkod no', 'gtin no']) and not any(neg in cv for neg in ['tip', 'durum', 'uyari']):
            if 'gtin' not in h_map:
                h_map['gtin'] = idx
        elif any(k in cv for k in ['seri numarası', 'seri no', 'seri_no', 'seri', 'sn', 'serial']):
            if 'seri_no' not in h_map:
                h_map['seri_no'] = idx
        elif any(k in cv for k in ['parti numarası', 'parti no', 'parti_no', 'lot no', 'lot', 'parti', 'batch']):
            if 'parti_no' not in h_map:
                h_map['parti_no'] = idx
        elif any(k in cv for k in ['koli numarası', 'koli no', 'koli_no', 'koli', 'box']):
            if 'koli_no' not in h_map:
                h_map['koli_no'] = idx
        elif any(k in cv for k in ['palet numarası', 'palet no', 'palet_no', 'palet', 'pallet']):
            if 'palet_no' not in h_map:
                h_map['palet_no'] = idx
        elif any(k in cv for k in ['üretim tarihi', 'uretim tarihi', 'üretim', 'uretim']):
            if 'uretim_tarihi' not in h_map:
                h_map['uretim_tarihi'] = idx
        elif any(k in cv for k in ['son kullanma tarihi', 'skt', 'son kullanma', 'exp']):
            if 'skt' not in h_map:
                h_map['skt'] = idx

    # 'qr' doğrudan bulunamadıysa ama 'qr' harfleri tek başına veya parantez içinde varsa
    if 'qr' not in h_map:
        for idx, cell_val in enumerate(first_row):
            cv = str(cell_val or '').strip().lower()
            if cv in ('qr', 'karekod', 'datamatrix') or 'karekod' in cv or 'datamatrix' in cv:
                h_map['qr'] = idx
                break

    # Sadece barkod/gtin varsa son çare olarak qr kabul et
    if 'qr' not in h_map and 'gtin' in h_map and 'seri_no' not in h_map:
        h_map['qr'] = h_map['gtin']

    return h_map


def parse_csv_stream(f_stream) -> List[Dict[str, str]]:
    """CSV dosyasını veya bayt dizisini UTF-8 / CP1254 toleransı ile okur."""
    raw_items: List[Dict[str, str]] = []
    try:
        raw_bytes = f_stream.read()
        text_content = None
        for enc in ['utf-8-sig', 'utf-8', 'cp1254', 'latin-1']:
            try:
                text_content = raw_bytes.decode(enc)
                break
            except Exception:
                continue
        if not text_content:
            text_content = raw_bytes.decode('utf-8', errors='replace')

        lines = [l.strip() for l in text_content.splitlines() if l.strip()]
        if not lines:
            return raw_items

        first_line = lines[0]
        delim = ';' if ';' in first_line else (',' if ',' in first_line else '\t')
        reader = csv.reader(io.StringIO(text_content), delimiter=delim)
        first_row = next(reader, None)
        h_map = map_table_headers(first_row) if first_row else {}

        if 'qr' not in h_map:
            first_row_has_qr = any(len(str(c).strip()) >= 14 for c in (first_row or []))
            if first_row_has_qr:
                best_col = 0
                for idx, c in enumerate(first_row):
                    c_str = str(c or '').strip()
                    if len(c_str) >= 20 and (c_str.startswith('010') or c_str.startswith('01')):
                        best_col = idx
                        break
                h_map['qr'] = best_col
                raw_items.append({'qr': str(first_row[best_col]).strip()})

        for r in reader:
            if not r:
                continue
            qr_idx = h_map.get('qr', 0)
            if qr_idx < len(r):
                q_val = str(r[qr_idx] or '').strip()
                if q_val and len(q_val) >= 8:
                    raw_items.append({
                        'qr': q_val,
                        'urun_adi': str(r[h_map['urun_adi']] or '').strip() if 'urun_adi' in h_map and h_map['urun_adi'] < len(r) else '',
                        'barkod': str(r[h_map['gtin']] or '').strip() if 'gtin' in h_map and h_map['gtin'] < len(r) else '',
                        'koli_no': str(r[h_map['koli_no']] or '').strip() if 'koli_no' in h_map and h_map['koli_no'] < len(r) else '',
                        'seri_no': str(r[h_map['seri_no']] or '').strip() if 'seri_no' in h_map and h_map['seri_no'] < len(r) else '',
                        'parti_no': str(r[h_map['parti_no']] or '').strip() if 'parti_no' in h_map and h_map['parti_no'] < len(r) else '',
                        'palet_no': str(r[h_map['palet_no']] or '').strip() if 'palet_no' in h_map and h_map['palet_no'] < len(r) else '',
                        'uretim_tarihi': str(r[h_map['uretim_tarihi']] or '').strip() if 'uretim_tarihi' in h_map and h_map['uretim_tarihi'] < len(r) else '',
                        'skt': str(r[h_map['skt']] or '').strip() if 'skt' in h_map and h_map['skt'] < len(r) else ''
                    })
    except Exception as e_csv:
        logger.error(f"CSV okuma hatasi: {e_csv}", exc_info=True)
    return raw_items


def parse_excel_stream(f_stream) -> List[Dict[str, str]]:
    """Excel (.xlsx, .xls) dosyasını openpyxl veya pandas kullanarak ayrıştırır."""
    raw_items: List[Dict[str, str]] = []
    try:
        import openpyxl
        wb = openpyxl.load_workbook(f_stream, read_only=True, data_only=True)
        sheets_to_check = []
        if wb.active:
            sheets_to_check.append(wb.active)
        for s_name in wb.sheetnames:
            s_obj = wb[s_name]
            if s_obj not in sheets_to_check:
                sheets_to_check.append(s_obj)

        for ws in sheets_to_check:
            sheet_items: List[Dict[str, str]] = []
            all_rows = list(ws.iter_rows(values_only=True))
            if not all_rows:
                continue

            h_map: Dict[str, int] = {}
            header_row_idx = -1
            for r_idx in range(min(15, len(all_rows))):
                cand_map = map_table_headers(all_rows[r_idx])
                if 'qr' in cand_map or 'gtin' in cand_map:
                    h_map = cand_map
                    header_row_idx = r_idx
                    break

            if 'qr' not in h_map:
                for r_idx in range(min(10, len(all_rows))):
                    row_cands = all_rows[r_idx] or []
                    best_col = None
                    for idx, cell_val in enumerate(row_cands):
                        cv_str = clean_cell_str(cell_val)
                        if len(cv_str) >= 14 and ('01086' in cv_str or cv_str.startswith('010') or len(cv_str) >= 20):
                            best_col = idx
                            sheet_items.append({'qr': cv_str})
                            break
                    if best_col is not None:
                        h_map['qr'] = best_col
                        header_row_idx = r_idx
                        break

            start_row = header_row_idx + 1 if header_row_idx >= 0 else 0
            consecutive_empty = 0
            for r in all_rows[start_row:]:
                if not r or all(c is None or str(c).strip() == '' for c in r):
                    consecutive_empty += 1
                    if consecutive_empty > 40:
                        break
                    continue
                consecutive_empty = 0

                if 'qr' in h_map and h_map['qr'] < len(r):
                    q_val = clean_cell_str(r[h_map['qr']])
                    if q_val and len(q_val) >= 8:
                        sheet_items.append({
                            'qr': q_val,
                            'urun_adi': clean_cell_str(r[h_map['urun_adi']]) if 'urun_adi' in h_map and h_map['urun_adi'] < len(r) else '',
                            'barkod': clean_cell_str(r[h_map['gtin']]) if 'gtin' in h_map and h_map['gtin'] < len(r) else '',
                            'koli_no': clean_cell_str(r[h_map['koli_no']]) if 'koli_no' in h_map and h_map['koli_no'] < len(r) else '',
                            'seri_no': clean_cell_str(r[h_map['seri_no']]) if 'seri_no' in h_map and h_map['seri_no'] < len(r) else '',
                            'parti_no': clean_cell_str(r[h_map['parti_no']]) if 'parti_no' in h_map and h_map['parti_no'] < len(r) else '',
                            'palet_no': clean_cell_str(r[h_map['palet_no']]) if 'palet_no' in h_map and h_map['palet_no'] < len(r) else '',
                            'uretim_tarihi': clean_cell_str(r[h_map['uretim_tarihi']]) if 'uretim_tarihi' in h_map and h_map['uretim_tarihi'] < len(r) else '',
                            'skt': clean_cell_str(r[h_map['skt']]) if 'skt' in h_map and h_map['skt'] < len(r) else ''
                        })
                else:
                    for cell_val in r:
                        cv_str = clean_cell_str(cell_val)
                        if len(cv_str) >= 13 and ('01086' in cv_str or cv_str.startswith('010') or len(cv_str) >= 20 or re.match(r'^\d{13,14}$', cv_str)):
                            sheet_items.append({'qr': cv_str})
                            break

            if sheet_items:
                raw_items.extend(sheet_items)
                break

        wb.close()
        del wb
    except Exception as e_xl:
        logger.warning(f"openpyxl failed, trying pandas: {e_xl}")
        try:
            import pandas as pd
            f_stream.seek(0)
            df_ex = pd.read_excel(f_stream)
            h_map = map_table_headers(df_ex.columns)
            if 'qr' in h_map:
                qr_col = df_ex.columns[h_map['qr']]
                for _, row in df_ex.iterrows():
                    q_val = str(row[qr_col] or '').strip()
                    if q_val and len(q_val) >= 8 and q_val.lower() != 'nan':
                        raw_items.append({
                            'qr': q_val,
                            'urun_adi': str(row[df_ex.columns[h_map['urun_adi']]]).strip() if 'urun_adi' in h_map and str(row[df_ex.columns[h_map['urun_adi']]]).lower() != 'nan' else '',
                            'barkod': str(row[df_ex.columns[h_map['gtin']]]).strip() if 'gtin' in h_map and str(row[df_ex.columns[h_map['gtin']]]).lower() != 'nan' else '',
                            'koli_no': str(row[df_ex.columns[h_map['koli_no']]]).strip() if 'koli_no' in h_map and str(row[df_ex.columns[h_map['koli_no']]]).lower() != 'nan' else '',
                            'seri_no': str(row[df_ex.columns[h_map['seri_no']]]).strip() if 'seri_no' in h_map and str(row[df_ex.columns[h_map['seri_no']]]).lower() != 'nan' else '',
                            'parti_no': str(row[df_ex.columns[h_map['parti_no']]]).strip() if 'parti_no' in h_map and str(row[df_ex.columns[h_map['parti_no']]]).lower() != 'nan' else '',
                            'palet_no': str(row[df_ex.columns[h_map['palet_no']]]).strip() if 'palet_no' in h_map and str(row[df_ex.columns[h_map['palet_no']]]).lower() != 'nan' else '',
                            'uretim_tarihi': str(row[df_ex.columns[h_map['uretim_tarihi']]]).strip() if 'uretim_tarihi' in h_map and str(row[df_ex.columns[h_map['uretim_tarihi']]]).lower() != 'nan' else '',
                            'skt': str(row[df_ex.columns[h_map['skt']]]).strip() if 'skt' in h_map and str(row[df_ex.columns[h_map['skt']]]).lower() != 'nan' else ''
                        })
            del df_ex
        except Exception as e_pd:
            logger.error(f"pandas excel fallback failed: {e_pd}")
    return raw_items


def parse_pasted_lines(karekodlar: List[str]) -> List[Dict[str, str]]:
    """Yapıştırılan çoklu satır metinlerini CSV veya düz karekod olarak ayrıştırır."""
    raw_items: List[Dict[str, str]] = []
    if not karekodlar:
        return raw_items

    first_line = str(karekodlar[0]).strip()
    if ',' in first_line or ';' in first_line or '\t' in first_line:
        delim = ';' if ';' in first_line else (',' if ',' in first_line else '\t')
        reader = csv.reader(io.StringIO('\n'.join(karekodlar)), delimiter=delim)
        first_row = next(reader, None)
        h_map = map_table_headers(first_row) if first_row else {}

        if 'qr' not in h_map:
            best_col = 0
            for idx, c in enumerate(first_row or []):
                c_str = str(c or '').strip()
                if len(c_str) >= 20 and (c_str.startswith('010') or c_str.startswith('01')):
                    best_col = idx
                    break
            h_map['qr'] = best_col
            if first_row and best_col < len(first_row):
                raw_items.append({'qr': str(first_row[best_col]).strip()})

        for r in reader:
            if not r:
                continue
            qr_idx = h_map.get('qr', 0)
            if qr_idx < len(r):
                q_val = str(r[qr_idx] or '').strip()
                if q_val and len(q_val) >= 8:
                    raw_items.append({
                        'qr': q_val,
                        'urun_adi': str(r[h_map['urun_adi']] or '').strip() if 'urun_adi' in h_map and h_map['urun_adi'] < len(r) else '',
                        'barkod': str(r[h_map['gtin']] or '').strip() if 'gtin' in h_map and h_map['gtin'] < len(r) else '',
                        'koli_no': str(r[h_map['koli_no']] or '').strip() if 'koli_no' in h_map and h_map['koli_no'] < len(r) else '',
                        'seri_no': str(r[h_map['seri_no']] or '').strip() if 'seri_no' in h_map and h_map['seri_no'] < len(r) else '',
                        'parti_no': str(r[h_map['parti_no']] or '').strip() if 'parti_no' in h_map and h_map['parti_no'] < len(r) else '',
                        'palet_no': str(r[h_map['palet_no']] or '').strip() if 'palet_no' in h_map and h_map['palet_no'] < len(r) else '',
                        'uretim_tarihi': str(r[h_map['uretim_tarihi']] or '').strip() if 'uretim_tarihi' in h_map and h_map['uretim_tarihi'] < len(r) else '',
                        'skt': str(r[h_map['skt']] or '').strip() if 'skt' in h_map and h_map['skt'] < len(r) else ''
                    })
    else:
        for k in karekodlar:
            k_str = str(k).strip()
            if k_str and len(k_str) >= 8:
                raw_items.append({'qr': k_str})
    return raw_items


def extract_raw_items_from_request(request) -> List[Dict[str, str]]:
    """Flask request nesnesinden dosya veya JSON yapıştırma verilerini okur."""
    raw_items: List[Dict[str, str]] = []
    if 'file' in request.files:
        f = request.files['file']
        if not f or not f.filename:
            return raw_items
        fn = f.filename.lower()
        if fn.endswith('.csv'):
            return parse_csv_stream(f)
        elif fn.endswith('.xlsx') or fn.endswith('.xls'):
            return parse_excel_stream(f)
    else:
        data = request.get_json(silent=True) or {}
        karekodlar = data.get('karekodlar') or []
        if isinstance(karekodlar, str):
            karekodlar = [l.strip() for l in karekodlar.splitlines() if l.strip()]
        if karekodlar:
            return parse_pasted_lines(karekodlar)
    return raw_items
