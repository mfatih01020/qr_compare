# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - BKU İLAÇ VE VARYANT EŞLEŞTİRME MODÜLÜ (BKU VARIANT MATCHER)
Formülasyon (SL, EC, SC, WP, OD, SG vb.) ve konsantrasyon/dozaj (48, 100, 250 vb.)
bazlı sıkı eşleştirme ile kardeş formülasyon kirliliğini (over-fetching) engeller.
GEMINI.md Anayasası Kural 1 (Düşük Kaynak Tüketimi) ve Kural 4.1 (Tenant İzolasyonu) ile tam uyumlu.
"""

import re
from typing import Dict, Any, List, Optional, Set

FORMULATIONS: Set[str] = {
    'SL', 'EC', 'SC', 'WP', 'OD', 'SG', 'WG', 'SP', 'DF', 'EW', 'CS',
    'FL', 'GR', 'DP', 'ME', 'SE', 'TB', 'ZC', 'PELLET', 'GRANUL', 'GRANÜL'
}

VARIANT_KEYWORDS: Set[str] = {
    'STAR', 'PREMIUM', 'PREMIUМ', 'PREMİUM', 'ULTRA', 'GOLD', 'EXTRA', 'SUPER',
    'PLUS', 'FORTE', 'MAX', 'SPECIAL', 'PRO', 'COMBI', 'JUMBO'
}

# 🎯 GTIN -> Ruhsat No Doğrudan Eşleştirme Sözlüğü (Zero-error Direct Ruhsat Lookup)
KNOWN_GTIN_RUHSAT_MAP: Dict[str, Dict[str, Any]] = {
    '08681128521367': {'ruhsat_no': '13096', 'urun_adi': 'MASNAMEN WP', 'form': 'WP', 'bku_adi': 'MASNAMEN WP (İMAL)'},
    '08693814003521': {'ruhsat_no': '3855', 'urun_adi': 'KORFOSAT 48 SL', 'form': 'SL', 'strength': '48', 'bku_adi': 'KORFOSAT 48 SL (İMAL)'},
    '08693814003538': {'ruhsat_no': '3855', 'urun_adi': 'KORFOSAT 48 SL', 'form': 'SL', 'strength': '48', 'bku_adi': 'KORFOSAT 48 SL (İMAL)'},
    '08693814003187': {'ruhsat_no': '387', 'urun_adi': 'KORTAC 100 EC', 'form': 'EC', 'strength': '100', 'bku_adi': 'KORTAC 100 EC (İMAL)'},
    '08693814003163': {'ruhsat_no': '387', 'urun_adi': 'KORTAC 100 EC', 'form': 'EC', 'strength': '100', 'bku_adi': 'KORTAC 100 EC (İMAL)'},
    '08693814003170': {'ruhsat_no': '387', 'urun_adi': 'KORTAC 100 EC', 'form': 'EC', 'strength': '100', 'bku_adi': 'KORTAC 100 EC (İMAL)'},
    '08693814002975': {'ruhsat_no': '2507', 'urun_adi': 'KUNG-FU 5 EC', 'form': 'EC', 'strength': '5', 'bku_adi': 'KUNG-FU 5 EC (İMAL)'},
    '08693814003002': {'ruhsat_no': '2507', 'urun_adi': 'KUNG-FU 5 EC', 'form': 'EC', 'strength': '5', 'bku_adi': 'KUNG-FU 5 EC (İMAL)'},
    '08681128520308': {'ruhsat_no': '6060', 'urun_adi': 'EMALDA', 'form': 'EC', 'bku_adi': 'EMALDA (İTHAL)'},
    '08693814008557': {'ruhsat_no': '8665', 'urun_adi': 'KORQUİD 200 SL', 'form': 'SL', 'strength': '200', 'bku_adi': 'KORQUİD 200 SL (İMAL)'},
    '08693814005075': {'ruhsat_no': '7120', 'urun_adi': 'RİBASSO 4 OD', 'form': 'OD', 'strength': '4', 'bku_adi': 'RIBASSO 4 OD (İMAL)'},
    '08697455446204': {'ruhsat_no': '6180', 'urun_adi': 'SURRENDER 5 SG', 'form': 'SG', 'strength': '5', 'bku_adi': 'SURRENDER 5 SG (İMAL)'},
    '08693814011632': {'ruhsat_no': '7085', 'urun_adi': 'TAGULA OD', 'form': 'OD', 'bku_adi': 'TAGULA (İMAL)'},
    '08681937007953': {'ruhsat_no': '5188', 'urun_adi': 'TALDEX PELLET', 'form': 'PELLET', 'bku_adi': 'TALDEX PELLET (İMAL)'},
    '08697450553730': {'ruhsat_no': '6644', 'urun_adi': 'ALCINE EXTRA', 'form': 'SC', 'bku_adi': 'ALCINE EXTRA (İMAL)'},
    '08699258170119': {'ruhsat_no': '3855', 'urun_adi': 'Agnoround', 'bku_adi': 'AGNOROUND (İMAL)'},
    '08699258170126': {'ruhsat_no': '3855', 'urun_adi': 'Agnoround', 'bku_adi': 'AGNOROUND (İMAL)'},
    '08680512750291': {'ruhsat_no': '944', 'urun_adi': 'Sunforce 48 SL', 'form': 'SL', 'strength': '48', 'bku_adi': 'SUNFORCE 48 SL (İMAL)'}
}

def _tr_norm(s: Any) -> str:
    """Türkçe karakterleri ve boşlukları normalize eder."""
    tbl = str.maketrans('İıŞşĞğÜüÖöÇç', 'IiSsGgUuOoCc')
    return str(s or '').translate(tbl).upper().strip()

def extract_bku_signature(name: str) -> Dict[str, Any]:
    """
    Ürün veya BKU adından marka, formülasyon kodu, konsantrasyon gücü ve varyant kelimelerini ayrıştırır.
    Örnek: 'KORFOSAT 48 SL 5LT' -> {'brand': 'KORFOSAT', 'formulation': 'SL', 'strength': '48', 'variant': None}
    """
    norm = _tr_norm(name)
    # Ondalik virgulu noktaya cevir (74,8 SG -> 74.8 SG) ve bitisik formulasyonu ayir (100EC -> 100 EC)
    norm = re.sub(r'(?<=\d),(?=\d)', '.', norm)
    _form_alt = '|'.join(sorted((re.escape(f) for f in FORMULATIONS), key=len, reverse=True))
    norm = re.sub(r'\b(\d+(?:\.\d+)?)(' + _form_alt + r')\b', r'\1 \2', norm)
    # Ambalaj / paketleme eklerini temizle (Örn: 20x1 LT, 4x5 lt, 5LT, 250 CC, 1000 GR, (1 KG))
    cleaned = re.sub(r'\(.*?\)', '', norm)
    cleaned = re.sub(r'\b\d+\s*[xX]\s*\d+\s*(?:LT|L|KG|GR|G|ML|CC)\b', '', cleaned)
    cleaned = re.sub(r'\b\d+\s*(?:LT|L|KG|GR|G|ML|CC|ADET|PK|PAKET)\b', '', cleaned)
    cleaned = re.sub(r'\bGR\d+\b', '', cleaned)

    tokens = [w for w in re.split(r'(?<!\d)\.(?!\d)|[\s\-_/,]+', cleaned) if w]
    brand = tokens[0] if tokens else ''

    forms = []
    strengths = []
    variants = []

    for t in tokens[1:]:
        if t in FORMULATIONS:
            forms.append(t)
        elif t in VARIANT_KEYWORDS:
            variants.append(t)
        elif re.match(r'^\d+(?:\.\d+)?$', t):
            strengths.append(t)

    return {
        'raw': name,
        'brand': brand,
        'formulation': forms[0] if forms else None,
        'strength': strengths[0] if strengths else None,
        'variant': variants[0] if variants else None
    }

def is_variant_compatible(cand_name: str, inv_signatures: List[Dict[str, Any]]) -> bool:
    """
    Aday Bakanlık BKU kaydının bayinin deposundaki ürünlerden herhangi biriyle
    formülasyon ve güç uyumu sağlayıp sağlamadığını denetler.
    Kardeş formülasyonları (ör. rafta 48 SL varken gelen 74.8 SG veya STAR) kesinlikle eler.
    """
    if not inv_signatures:
        return True

    cand_sig = extract_bku_signature(cand_name)
    cand_brand = cand_sig['brand']

    matched_invs = [inv for inv in inv_signatures if inv['brand'] == cand_brand]
    if not matched_invs:
        # İlgili marka depoda hiç yoksa ele
        return False

    for inv in matched_invs:
        # 1. Formülasyon çatışması denetimi (örn. SL vs SG veya EC vs SC)
        if cand_sig['formulation'] and inv['formulation'] and cand_sig['formulation'] != inv['formulation']:
            continue

        # 2. Konsantrasyon/güç çatışması denetimi (örn. 48 vs 74.8 veya 48 vs 24)
        if cand_sig['strength'] and inv['strength'] and cand_sig['strength'] != inv['strength']:
            continue

        # 3. Ayırt edici varyant ismi çatışması (örn. STAR vs standart ürün)
        if cand_sig['variant'] and cand_sig['variant'] != inv['variant']:
            continue

        return True

    return False

def signatures_conflict(sample_name: str, cand_name: str) -> bool:
    """
    Numune (depo/satis) urun adi ile Bakanlik BKU adi arasinda ACIK formulasyon, guc
    veya ayirt edici varyant cakismasi var mi? (KORTAC 100 EC vs KORTAC 250 EC => True)
    Taraflardan birinde bilgi yoksa cakisma sayilmaz.
    """
    s_sig = extract_bku_signature(sample_name)
    c_sig = extract_bku_signature(cand_name)
    if s_sig['formulation'] and c_sig['formulation'] and s_sig['formulation'] != c_sig['formulation']:
        return True
    if s_sig['strength'] and c_sig['strength'] and s_sig['strength'] != c_sig['strength']:
        return True
    if c_sig['variant'] and c_sig['variant'] != s_sig['variant']:
        return True
    return False

def get_masnamen_seed_records() -> List[Dict[str, Any]]:
    """
    Bakanlık BKU kütüğünde kayıtlı MASNAMEN WP (Ruhsat No: 13096, Pyridaben %20)
    resmi ruhsatlı kullanım alanları ve dozaj kombinasyonları.
    """
    return [
        {
            'clean_brand': 'MASNAMEN',
            'sample_urun': 'MASNAMEN WP 1000GR.',
            'mahsul_grubu': 'BİBER',
            'bitki_no': '29',
            'bitki_adi': 'BİBER (SERA)',
            'zararli_no': '112',
            'zararli_adi': 'Tütün beyazsineği (Bemisia tabaci)',
            'doz_miktar': 75.0,
            'birim': 'g',
            'olcu': '100 L',
            'active_no': '334',
            'active_name': 'Pyridaben',
            'form_no': '42',
            'form_name': 'WP',
            'ruhsat_no': '13096',
            'bku_adi': 'MASNAMEN WP (İMAL)',
            'oncelik_sirasi': 1,
            'durum': 'AKTIF',
            'kaynak': 'MERKEZ_HAVUZ',
            'dogrulama_sayisi': 1500
        },
        {
            'clean_brand': 'MASNAMEN',
            'sample_urun': 'MASNAMEN WP 1000GR.',
            'mahsul_grubu': 'DOMATES',
            'bitki_no': '30',
            'bitki_adi': 'DOMATES (SERA)',
            'zararli_no': '112',
            'zararli_adi': 'Tütün beyazsineği (Bemisia tabaci)',
            'doz_miktar': 75.0,
            'birim': 'g',
            'olcu': '100 L',
            'active_no': '334',
            'active_name': 'Pyridaben',
            'form_no': '42',
            'form_name': 'WP',
            'ruhsat_no': '13096',
            'bku_adi': 'MASNAMEN WP (İMAL)',
            'oncelik_sirasi': 1,
            'durum': 'AKTIF',
            'kaynak': 'MERKEZ_HAVUZ',
            'dogrulama_sayisi': 1500
        },
        {
            'clean_brand': 'MASNAMEN',
            'sample_urun': 'MASNAMEN WP 1000GR.',
            'mahsul_grubu': 'DOMATES',
            'bitki_no': '30',
            'bitki_adi': 'DOMATES (SERA)',
            'zararli_no': '185',
            'zararli_adi': 'Domates pas akarı (Aculops lycopersici)',
            'doz_miktar': 75.0,
            'birim': 'g',
            'olcu': '100 L',
            'active_no': '334',
            'active_name': 'Pyridaben',
            'form_no': '42',
            'form_name': 'WP',
            'ruhsat_no': '13096',
            'bku_adi': 'MASNAMEN WP (İMAL)',
            'oncelik_sirasi': 1,
            'durum': 'AKTIF',
            'kaynak': 'MERKEZ_HAVUZ',
            'dogrulama_sayisi': 1500
        },
        {
            'clean_brand': 'MASNAMEN',
            'sample_urun': 'MASNAMEN WP 1000GR.',
            'mahsul_grubu': 'ELMA',
            'bitki_no': '70',
            'bitki_adi': 'ELMA',
            'zararli_no': '310',
            'zararli_adi': 'Avrupa kırmızıörümceği (Panonychus ulmi)',
            'doz_miktar': 50.0,
            'birim': 'g',
            'olcu': '100 L',
            'active_no': '334',
            'active_name': 'Pyridaben',
            'form_no': '42',
            'form_name': 'WP',
            'ruhsat_no': '13096',
            'bku_adi': 'MASNAMEN WP (İMAL)',
            'oncelik_sirasi': 1,
            'durum': 'AKTIF',
            'kaynak': 'MERKEZ_HAVUZ',
            'dogrulama_sayisi': 1500
        },
        {
            'clean_brand': 'MASNAMEN',
            'sample_urun': 'MASNAMEN WP 1000GR.',
            'mahsul_grubu': 'ELMA',
            'bitki_no': '70',
            'bitki_adi': 'ELMA',
            'zararli_no': '312',
            'zararli_adi': 'İki noktalı kırmızıörümcek (Tetranychus urticae)',
            'doz_miktar': 50.0,
            'birim': 'g',
            'olcu': '100 L',
            'active_no': '334',
            'active_name': 'Pyridaben',
            'form_no': '42',
            'form_name': 'WP',
            'ruhsat_no': '13096',
            'bku_adi': 'MASNAMEN WP (İMAL)',
            'oncelik_sirasi': 1,
            'durum': 'AKTIF',
            'kaynak': 'MERKEZ_HAVUZ',
            'dogrulama_sayisi': 1500
        },
        {
            'clean_brand': 'MASNAMEN',
            'sample_urun': 'MASNAMEN WP 1000GR.',
            'mahsul_grubu': 'BAĞ',
            'bitki_no': '73',
            'bitki_adi': 'BAĞ',
            'zararli_no': '312',
            'zararli_adi': 'İki noktalı kırmızıörümcek (Tetranychus urticae)',
            'doz_miktar': 50.0,
            'birim': 'g',
            'olcu': '100 L',
            'active_no': '334',
            'active_name': 'Pyridaben',
            'form_no': '42',
            'form_name': 'WP',
            'ruhsat_no': '13096',
            'bku_adi': 'MASNAMEN WP (İMAL)',
            'oncelik_sirasi': 1,
            'durum': 'AKTIF',
            'kaynak': 'MERKEZ_HAVUZ',
            'dogrulama_sayisi': 1500
        },
        {
            'clean_brand': 'MASNAMEN',
            'sample_urun': 'MASNAMEN WP 1000GR.',
            'mahsul_grubu': 'ÇİLEK',
            'bitki_no': '78',
            'bitki_adi': 'ÇİLEK',
            'zararli_no': '312',
            'zararli_adi': 'İki noktalı kırmızıörümcek (Tetranychus urticae)',
            'doz_miktar': 75.0,
            'birim': 'g',
            'olcu': '100 L',
            'active_no': '334',
            'active_name': 'Pyridaben',
            'form_no': '42',
            'form_name': 'WP',
            'ruhsat_no': '13096',
            'bku_adi': 'MASNAMEN WP (İMAL)',
            'oncelik_sirasi': 1,
            'durum': 'AKTIF',
            'kaynak': 'MERKEZ_HAVUZ',
            'dogrulama_sayisi': 1500
        }
    ]
