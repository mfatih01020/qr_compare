# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - AKILLI TASISI VE PAKET TIPI OTOMATIK ALGILAYICI (SMART CARRIER DETECTOR)
Kullaniciya Koli/Kutu/Palet secimi sormadan; okutulan karekod, SSCC veya tasiyici kodunu
veritabanindan ve GS1 standartlarindan otomatik olarak cozer.
"""

import re
import sqlite3
import logging
from typing import Dict, Any, List, Optional
from core.constants import DB_PATH
try:
    from services.gs1_parser import parse_gs1_qr
except Exception:
    parse_gs1_qr = lambda x: {}

logger = logging.getLogger("qr_compare.carrier_detector")

def detect_and_resolve_carrier(raw_code: str, bayi_kodu: str = '', address_id: str = '') -> Dict[str, Any]:
    """
    Okutulan karekod veya tasiyici etiketini inceler.
    Kullaniciya hicbir secim yaptirmadan; Kutu mu, Koli mi, Palet mi oldugunu otomatik tespit eder.
    Palet veya Koli ise, altindaki tum kutulari tek seferde genisleterek dondurur.
    """
    clean_code = str(raw_code or '').strip()
    if not clean_code:
        return {'success': False, 'error': 'Lütfen bir karekod veya taşıyıcı numarası okutunuz.'}

    # 1. ADIM: YEREL DEPO VERITABANINDA (bkst_depo_verileri) ARAMA
    try:
        conn = sqlite3.connect(DB_PATH, timeout=5.0)
        c = conn.cursor()

        # A) PALET NUMARASI MI? (palet_no eslesmesi)
        c.execute("""
            SELECT gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod
            FROM bkst_depo_verileri
            WHERE palet_no = ? AND (kullanici_adi = ? OR ? = '')
            ORDER BY id ASC
        """, (clean_code, bayi_kodu, bayi_kodu))
        palet_rows = c.fetchall()

        if palet_rows:
            items = []
            for r in palet_rows:
                items.append({
                    'barkod': r[0] or '',
                    'urun_adi': r[1] or 'İlaç Ürünü',
                    'seri_no': r[2] or '',
                    'parti_no': r[3] or '',
                    'koli_no': r[4] or '',
                    'palet_no': r[5] or clean_code,
                    'uretim_tarihi': r[6] or '',
                    'skt': r[7] or '',
                    'karekod': r[8] or '',
                    'paket_tipi': 'PALET',
                    'badge': '📦 PALET'
                })
            conn.close()
            return {
                'success': True,
                'carrier_type': 'PALET',
                'badge': '📦 PALET',
                'message': f"Palet otomatik algılandı: İçerisindeki {len(items)} adet kutu başarıyla listeye eklendi.",
                'total_count': len(items),
                'items': items
            }

        # B) KOLI NUMARASI MI? (koli_no eslesmesi)
        c.execute("""
            SELECT gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod
            FROM bkst_depo_verileri
            WHERE koli_no = ? AND (kullanici_adi = ? OR ? = '')
            ORDER BY id ASC
        """, (clean_code, bayi_kodu, bayi_kodu))
        koli_rows = c.fetchall()

        if koli_rows:
            items = []
            for r in koli_rows:
                items.append({
                    'barkod': r[0] or '',
                    'urun_adi': r[1] or 'İlaç Ürünü',
                    'seri_no': r[2] or '',
                    'parti_no': r[3] or '',
                    'koli_no': r[4] or clean_code,
                    'palet_no': r[5] or '',
                    'uretim_tarihi': r[6] or '',
                    'skt': r[7] or '',
                    'karekod': r[8] or '',
                    'paket_tipi': 'KOLİ',
                    'badge': '📦 KOLİ'
                })
            conn.close()
            return {
                'success': True,
                'carrier_type': 'KOLİ',
                'badge': '📦 KOLİ',
                'message': f"Koli otomatik algılandı: İçerisindeki {len(items)} adet kutu başarıyla listeye eklendi.",
                'total_count': len(items),
                'items': items
            }

        # C) KUTU MU? (tam_karekod veya seri_no eslesmesi)
        c.execute("""
            SELECT gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod
            FROM bkst_depo_verileri
            WHERE (tam_karekod = ? OR seri_no = ?) AND (kullanici_adi = ? OR ? = '')
            LIMIT 1
        """, (clean_code, clean_code, bayi_kodu, bayi_kodu))
        single_row = c.fetchone()

        if single_row:
            item = {
                'barkod': single_row[0] or '',
                'urun_adi': single_row[1] or 'İlaç Ürünü',
                'seri_no': single_row[2] or clean_code,
                'parti_no': single_row[3] or '',
                'koli_no': single_row[4] or '',
                'palet_no': single_row[5] or '',
                'uretim_tarihi': single_row[6] or '',
                'skt': single_row[7] or '',
                'karekod': single_row[8] or clean_code,
                'paket_tipi': 'KUTU',
                'badge': '💊 KUTU'
            }
            conn.close()
            return {
                'success': True,
                'carrier_type': 'KUTU',
                'badge': '💊 KUTU',
                'message': f"Tekil kutu otomatik algılandı: {item['urun_adi']}",
                'total_count': 1,
                'items': [item]
            }

        conn.close()
    except Exception as e_db:
        logger.debug(f"Depo carrier sorgu hatasi: {e_db}")

    # 2. ADIM: DEPO DISINDA ISE GS1 FORMATI & AKILLI HEURISTIC COZUMLEME
    # SSCC Kontrolu: 18-20 haneli saf rakam ve 00 ile basliyorsa (veya 005... palet, 004... koli)
    clean_digits = re.sub(r'\D', '', clean_code)
    if len(clean_digits) in (18, 20) and clean_digits.startswith('00'):
        c_type = 'PALET' if clean_digits.startswith('005') else 'KOLİ'
        badge = '📦 ' + c_type
        return {
            'success': True,
            'carrier_type': c_type,
            'badge': badge,
            'message': f"{c_type} taşıyıcı etiketi algılandı (SSCC: {clean_digits}). Yerel depoda alt ürün bulunamadıysa doğrudan taşıyıcı kodu olarak kaydedildi.",
            'total_count': 1,
            'items': [{
                'barkod': '',
                'urun_adi': f'{c_type} Taşıyıcı Birimi',
                'seri_no': clean_digits,
                'parti_no': '',
                'koli_no': clean_digits if c_type == 'KOLİ' else '',
                'palet_no': clean_digits if c_type == 'PALET' else '',
                'uretim_tarihi': '',
                'skt': '',
                'karekod': clean_code,
                'paket_tipi': c_type,
                'badge': badge
            }]
        }

    # GS1 Standart Kutu Karekodu Ayristirma (01 GTIN, 21 Seri No, 17 SKT, 10 Parti No)
    try:
        parsed = parse_gs1_qr(clean_code)
        gtin = parsed.get('gtin') or ''
        seri = parsed.get('seri_no') or ''
        if gtin and seri:
            item = {
                'barkod': gtin,
                'urun_adi': parsed.get('urun_adi') or 'BKÜ Bitki Koruma Ürünü',
                'seri_no': seri,
                'parti_no': parsed.get('parti_no') or '',
                'koli_no': '',
                'palet_no': '',
                'uretim_tarihi': parsed.get('uretim_tarihi') or '',
                'skt': parsed.get('skt') or '',
                'karekod': clean_code,
                'paket_tipi': 'KUTU',
                'badge': '💊 KUTU'
            }
            return {
                'success': True,
                'carrier_type': 'KUTU',
                'badge': '💊 KUTU',
                'message': "Tekil karekod (Kutu) başarıyla ayrıştırıldı ve eklendi.",
                'total_count': 1,
                'items': [item]
            }
    except Exception as e_gs1:
        logger.debug(f"GS1 cozumleme uyarisi: {e_gs1}")

    # Fallback: Serbest veya bilinmeyen etiket
    return {
        'success': True,
        'carrier_type': 'KUTU',
        'badge': '💊 KUTU',
        'message': "Karekod eklendi.",
        'total_count': 1,
        'items': [{
            'barkod': clean_digits[:14] if len(clean_digits) >= 14 else '',
            'urun_adi': 'Genel Ürün',
            'seri_no': clean_code,
            'parti_no': '',
            'koli_no': '',
            'palet_no': '',
            'uretim_tarihi': '',
            'skt': '',
            'karekod': clean_code,
            'paket_tipi': 'KUTU',
            'badge': '💊 KUTU'
        }]
    }


class SmartCarrierDetector:
    """
    Akıllı Taşıyıcı ve Paket Tipi Algılayıcı Sınıfı.
    GEMINI.md Kural 3.1 gereği hem sınıf hem fonksiyonel çağrıyı destekler.
    """
    @staticmethod
    def detect_and_expand(raw_code: str, bayi_kodu: str = '', address_id: str = '') -> Dict[str, Any]:
        res = detect_and_resolve_carrier(raw_code, bayi_kodu, address_id)
        if res.get('success'):
            res['package_type'] = str(res.get('carrier_type', '')).upper().replace('İ', 'I').lower()
            res['count'] = res.get('total_count', len(res.get('items', [])))
        return res

