# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - DEPO STOKLARI VE DEPO KABUL BLUEPRINT (STOCK BP)
Depo stok listesi, Bakanlik depo kabul gelen irsaliyeleri ve kabul onaylama.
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
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
import requests
import concurrent.futures
import pandas as pd
from flask import Blueprint, request, jsonify, session as flask_session

from core.constants import DB_PATH
from core.crypto import decrypt_credential

logger = logging.getLogger("qr_compare.stock_bp")
stock_bp = Blueprint('stock_bp', __name__)
SSL_VERIFY = True

# Tamamlanmis bildirim onbellegi (Stoga alinmislar tekrar sorgulanmaz)
_COMPLETED_INCOMING_HEADERS = set()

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

class _DictProxy:
    def __init__(self, name):
        self.name = name
    def _d(self):
        d = _get_app_symbol(self.name)
        return d if isinstance(d, dict) else {}
    def get(self, k, default=None):
        return self._d().get(k, default)
    def pop(self, k, default=None):
        d = _get_app_symbol(self.name)
        if isinstance(d, dict):
            return d.pop(k, default)
        return default
    def __setitem__(self, k, v):
        d = _get_app_symbol(self.name)
        if isinstance(d, dict):
            d[k] = v
    def __getitem__(self, k):
        return self._d()[k]
    def __contains__(self, k):
        return k in self._d()
    def clear(self):
        d = _get_app_symbol(self.name)
        if isinstance(d, dict):
            d.clear()

_db_write_lock = _LockProxy('_db_write_lock')
_state_lock = _LockProxy('_state_lock')
_user_cache_map = _DictProxy('_user_cache_map')
get_dealer_write_lock = lambda *a, **kw: _get_app_symbol('get_dealer_write_lock', lambda b=None: _db_write_lock)(*a, **kw)
log_debug = lambda *a, **kw: _get_app_symbol('log_debug', lambda *args, **kwargs: None)(*a, **kw)
get_current_active_bayi = lambda *a, **kw: _get_app_symbol('get_current_active_bayi')(*a, **kw)
get_bayi_by_code = lambda *a, **kw: _get_app_symbol('get_bayi_by_code')(*a, **kw)
read_bkst_credentials = lambda *a, **kw: _get_app_symbol('read_bkst_credentials')(*a, **kw)
get_bkst_authenticated_session = lambda *a, **kw: _get_app_symbol('get_bkst_authenticated_session')(*a, **kw)
get_merkez_sunucu_url = lambda *a, **kw: _get_app_symbol('get_merkez_sunucu_url')(*a, **kw)
_is_server_host = lambda *a, **kw: _get_app_symbol('_is_server_host')(*a, **kw)
get_bkst_cache = lambda *a, **kw: _get_app_symbol('get_bkst_cache')(*a, **kw)
parse_gs1_qr = lambda *a, **kw: _get_app_symbol('parse_gs1_qr')(*a, **kw)
save_bkst_data_to_db = lambda *a, **kw: _get_app_symbol('save_bkst_data_to_db')(*a, **kw)

@stock_bp.route('/api/depo_stoklari', methods=['GET'])
def api_depo_stoklari():
    try:
        from flask import session as flask_session
        if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
            return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

        bayi_kodu, username = get_current_active_bayi()
        if not username and not flask_session.get('is_admin'):
            username = flask_session.get('dealer_username', '')
            if not username:
                username, _, _, _ = read_bkst_credentials()
        if not username and not flask_session.get('is_admin'):
            return jsonify({'success': False, 'error': 'Aktif bayi oturumu bulunamadı.', 'code': 401}), 401

        df, _, _, _ = get_bkst_cache(custom_user=username)
        rows = []
        if df is not None and not df.empty:
            df_clean = df.fillna("")
            for col in df_clean.columns:
                df_clean[col] = df_clean[col].astype(str)
            raw_rows = df_clean.to_dict(orient="records")
            for r in raw_rows:
                gtin_val = r.get('Gtin Numarası') or r.get('Gtin / Barkod') or r.get('gtin') or r.get('GTIN') or r.get('BARCODE') or r.get('barkod') or ''
                karekod_str = r.get('Karekod') or r.get('tam_karekod') or r.get('ham_karekod') or r.get('KAREKOD') or ''
                if (not gtin_val or gtin_val in ('-', 'None', 'nan', 'null', 'BELİRSİZ')) and karekod_str:
                    parsed = parse_gs1_qr(karekod_str)
                    if parsed and parsed.get('gtin'):
                        gtin_val = str(parsed['gtin'])
                    elif karekod_str.startswith('01') and len(karekod_str) >= 16:
                        gtin_val = karekod_str[2:16]
                    else:
                        m14 = re.findall(r'\d{14}', karekod_str)
                        if m14:
                            gtin_val = m14[0]
                r['Gtin Numarası'] = gtin_val
                r['Gtin / Barkod'] = gtin_val
                r['gtin'] = gtin_val
                r['GTIN'] = gtin_val
                rows.append(r)

        total_count = len(rows)
        page_param = request.args.get('page')
        size_param = request.args.get('size')

        if page_param is not None or size_param is not None:
            try:
                page = max(1, int(page_param or 1))
            except Exception:
                page = 1
            try:
                size = min(2000, max(1, int(size_param or 500)))
            except Exception:
                size = 500
            start_idx = (page - 1) * size
            end_idx = start_idx + size
            paged_products = rows[start_idx:end_idx]
            has_more = end_idx < total_count
            return jsonify({
                "success": True,
                "products": paged_products,
                "total": total_count,
                "page": page,
                "size": size,
                "has_more": has_more
            })

        return jsonify({
            "success": True,
            "products": rows,
            "total": total_count,
            "page": 1,
            "size": total_count,
            "has_more": False
        })
    except Exception as e:
        logger.error(f"api_depo_stoklari error: {e}", exc_info=True)
        return jsonify({
            "success": False,
            "products": [],
            "total": 0,
            "page": 1,
            "size": 0,
            "has_more": False,
            "error": "Sunucu hatası oluştu."
        })


def format_date_val(val):
    if not val or str(val).strip() in ["", "None", "nan", "NaN", "null"]:
        return ""
    val_str = str(val).strip()
    if "/Date(" in val_str:
        try:
            m = re.search(r'\d+', val_str)
            if m:
                ts = int(m.group()) / 1000.0
                return datetime.fromtimestamp(ts).strftime("%d.%m.%Y")
        except Exception as _ignored_err:
            logger.debug(f"Suppressed notice: {_ignored_err}")
    if "T" in val_str:
        try:
            clean_iso = val_str.split("T")[0]
            parts = clean_iso.split("-")
            if len(parts) == 3:
                return f"{parts[2]}.{parts[1]}.{parts[0]}"
        except Exception as _ignored_err:
            logger.debug(f"Suppressed notice: {_ignored_err}")
    return val_str

@stock_bp.route('/api/depo_kabul/gelen_listesi', methods=['POST', 'GET'])
def api_depo_kabul_gelen_listesi():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({"success": False, "error": "Yetkisiz erişim: Oturum açmanız gerekmektedir.", "code": 401}), 401
    if flask_session.get('mobile_quick_login') or flask_session.get('is_staff'):
        return jsonify({"success": False, "error": "Depo Kabul Yetkisi Bulunmamaktadır. Bu işlem yalnızca yetkili bayi tarafından yapılabilir.", "code": 403}), 403

    session, gln_guid, token2, err = get_bkst_authenticated_session()
    if err:
        return jsonify({"success": False, "error": err})

    # Token'ı ReceivedNotificationList sayfasından al
    try:
        r_page = session.get("https://bkst.tarbil.gov.tr/Main/ReceivedNotificationList", verify=SSL_VERIFY, timeout=(5, 10))
        token_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_page.text)
        if token_match:
            token2 = token_match.group(1)
    except Exception as _ignored_err:
        logger.debug(f"Suppressed notice: {_ignored_err}")
    req_data = request.get_json(silent=True) or {}
    period = req_data.get('period') or request.args.get('period') or 'son_180'
    start_date = req_data.get('start_date') or request.args.get('start_date')
    end_date = req_data.get('end_date') or request.args.get('end_date')

    def _norm_date(d):
        if not d:
            return ""
        d = str(d).strip()
        m = re.match(r'^(\d{4})-(\d{2})-(\d{2})$', d)
        if m:
            return f"{m.group(3)}.{m.group(2)}.{m.group(1)}"
        return d

    start_date = _norm_date(start_date)
    end_date = _norm_date(end_date)

    now = datetime.now()
    range_label = ""
    if period == 'son_30':
        start_date = (now - timedelta(days=30)).strftime('%d.%m.%Y')
        end_date = now.strftime('%d.%m.%Y')
        range_label = f"Son 30 Gün ({start_date} - {end_date})"
    elif period == 'son_90':
        start_date = (now - timedelta(days=90)).strftime('%d.%m.%Y')
        end_date = now.strftime('%d.%m.%Y')
        range_label = f"Son 90 Gün ({start_date} - {end_date})"
    elif period == 'son_180':
        start_date = (now - timedelta(days=180)).strftime('%d.%m.%Y')
        end_date = now.strftime('%d.%m.%Y')
        range_label = f"Son 6 Ay / Sezon ({start_date} - {end_date})"
    elif period in ['son_365', 'son_1_yil', 'bu_yil']:
        start_date = (now - timedelta(days=365)).strftime('%d.%m.%Y')
        end_date = now.strftime('%d.%m.%Y')
        range_label = f"Son 1 Yıl ({start_date} - {end_date})"
    elif period == 'tum':
        start_date = ""
        end_date = ""
        range_label = "Tüm Zamanlar"
    elif not start_date:
        # Varsayılan: Son 180 Gün (6 Ay / Sezon) - Yıl geçişlerinde (örneğin 2027 başında 2026 sonu faturaları) KESİNLİKLE kesilmez!
        start_date = (now - timedelta(days=180)).strftime('%d.%m.%Y')
        end_date = now.strftime('%d.%m.%Y')
        range_label = f"Son 6 Ay / Sezon ({start_date} - {end_date})"
    else:
        range_label = f"Özel Tarih ({start_date} - {end_date or 'Bugün'})"

    notifications = []
    try:
        payload = {
            "CompanyAddressId": gln_guid,
            "SenderGln": "",
            "DocumentNo": "",
            "StartDate": start_date or "",
            "EndDate": end_date or "",
            "NotificationType": "",
            "page": 1,
            "pageSize": 100,
            "__RequestVerificationToken": token2
        }
        res = session.post("https://bkst.tarbil.gov.tr/Main/GetReceivedNotificationList", data=payload, verify=SSL_VERIFY, timeout=(5, 15))
        if res.status_code == 200:
            jdata = res.json()
            raw_list = jdata.get("Data") if isinstance(jdata, dict) else (jdata if isinstance(jdata, list) else [])
            for item in raw_list:
                state = str(item.get("HEADERSTATE") or item.get("StateDescription") or "").upper()
                if "IPTAL" in state or "İPTAL" in state:
                    continue

                op_raw = str(item.get("OPERATION") or "MALALIM").upper()
                op_display = "MAL ALIM" if op_raw in ["SATIS", "MALALIM"] else op_raw

                h_id = str(item.get("HEADERID") or item.get("Id") or item.get("ID") or item.get("WAYBILLNUMBER") or "")
                w_no = str(item.get("WAYBILLNUMBER") or item.get("WaybillNumber") or item.get("BELGENO") or "-")
                w_date = format_date_val(item.get("WAYBILLDATE") or item.get("WaybillDate") or item.get("TARIH"))
                s_title = item.get("CompanyTitle") or item.get("SenderTitle") or item.get("GonderenFirma") or item.get("FIRMA") or "Tedarikçi / Üretici"
                raw_s = str(item.get("SENDER") or "")
                if not s_title or s_title == "Tedarikçi / Üretici":
                    if raw_s and not raw_s.isdigit():
                        s_title = raw_s
                s_gln = str(raw_s if raw_s.isdigit() else (item.get("SENDERGLN") or item.get("SenderGln") or ""))
                p_cnt = item.get("PRODUCTCOUNT") or item.get("ProductCount") or item.get("ADET") or 0

                notifications.append({
                    "HEADERID": h_id,
                    "header_id": h_id,
                    "id": h_id,
                    "WAYBILLNUMBER": w_no,
                    "belge_no": w_no,
                    "bildirim_no": w_no,
                    "WAYBILLDATE": w_date,
                    "belge_tarihi": w_date,
                    "SENDER": s_title,
                    "CompanyTitle": s_title,
                    "gonderen_firma": s_title,
                    "SENDERGLN": s_gln,
                    "SENDER_GLN": s_gln,
                    "gonderen_gln": s_gln,
                    "PRODUCTCOUNT": p_cnt,
                    "adet": p_cnt,
                    "HEADERSTATE": "Stoğa Alınmış",
                    "OPERATION": op_display,
                    "products": []
                })

            # Her bildirimin urun detaylarini paralel sorgulayarak 'Kabul Bekliyor' mu 'Stoga Alinmis' mi belirle
            def resolve_header_state(notif):
                h_id = notif.get("HEADERID")
                if not h_id:
                    return h_id, "Stoğa Alınmış", 0
                if h_id in _COMPLETED_INCOMING_HEADERS:
                    return h_id, "Stoğa Alınmış", 0
                try:
                    r = session.post(
                        "https://bkst.tarbil.gov.tr/Main/GetNotificationDetailList",
                        data={"CompanyAddressId": gln_guid, "HeaderId": h_id, "__RequestVerificationToken": token2},
                        verify=SSL_VERIFY,
                        timeout=(4, 10)
                    )
                    if r.status_code == 200:
                        d = r.json()
                        d_list = d if isinstance(d, list) else (d.get("Data", []) if isinstance(d, dict) else [])
                        waiting_cnt = sum(1 for x in d_list if "ALIMA UYGUN" in str(x.get("DETAILSTATE", "")).upper() and "DEĞİL" not in str(x.get("DETAILSTATE", "")).upper() and "DEGIL" not in str(x.get("DETAILSTATE", "")).upper())
                        if waiting_cnt > 0:
                            return h_id, "Kabul Bekliyor", waiting_cnt
                        else:
                            _COMPLETED_INCOMING_HEADERS.add(h_id)
                            return h_id, "Stoğa Alınmış", 0
                except Exception as e:
                    logger.warning(f"resolve_header_state hatasi (h_id={h_id}): {e}")
                return h_id, "Stoğa Alınmış", 0

            # Bildirimleri kontrollu eszamanli sorgula (max_workers=10)
            state_map = {}
            with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
                for h_id, state_str, w_cnt in executor.map(resolve_header_state, notifications):
                    state_map[h_id] = (state_str, w_cnt)

            for n in notifications:
                h_id = n.get("HEADERID")
                if h_id in state_map:
                    st, w_cnt = state_map[h_id]
                    n["HEADERSTATE"] = st
                    n["WAITINGCOUNT"] = w_cnt
                else:
                    n["HEADERSTATE"] = "Stoğa Alınmış"
                    n["WAITINGCOUNT"] = 0

            # Kabul Bekleyen bildirimleri en başa getir (kullanıcı hemen görsün)
            notifications.sort(key=lambda x: 0 if x.get("HEADERSTATE") == "Kabul Bekliyor" else 1)

    except Exception as e:
        logger.error(f"BKST gelen bildirim hatası: {e}", exc_info=True)
        return jsonify({"success": False, "error": "BKST sunucusundan bildirimler çekilirken hata oluştu."})

    kabul_bekleyen_sayisi = sum(1 for n in notifications if n.get("HEADERSTATE") == "Kabul Bekliyor")
    msg = f"Toplam {len(notifications)} bildirim incelendi [{range_label}]. ({kabul_bekleyen_sayisi} adet Kabul Bekliyor, {len(notifications)-kabul_bekleyen_sayisi} adet Stoğa Alınmış)" if notifications else f"Belirtilen dönemde [{range_label}] gelen bildirim bulunamadı."

    return jsonify({
        "success": True,
        "notifications": notifications,
        "kabul_bekleyen_sayisi": kabul_bekleyen_sayisi,
        "period": period,
        "start_date": start_date,
        "end_date": end_date,
        "range_label": range_label,
        "message": msg
    })

@stock_bp.route('/api/depo_kabul/detay/<header_id>', methods=['GET'])
def api_depo_kabul_detay(header_id):
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401
    if flask_session.get('mobile_quick_login') or flask_session.get('is_staff'):
        return jsonify({'success': False, 'error': 'Personel hesabı ile bu işlem yapılamaz.', 'code': 403}), 403

    session, gln_guid, token2, err = get_bkst_authenticated_session()
    if err:
        return jsonify({"success": False, "error": err, "products": []})

    try:
        r_page = session.get("https://bkst.tarbil.gov.tr/Main/ReceivedNotificationList", verify=SSL_VERIFY, timeout=(5, 10))
        token_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_page.text)
        if token_match:
            token2 = token_match.group(1)
    except Exception as _ignored_err:
        logger.debug(f"Suppressed notice: {_ignored_err}")
    products = []
    waiting_count = 0
    in_stock_count = 0
    try:
        res = session.post(
            "https://bkst.tarbil.gov.tr/Main/GetNotificationDetailList",
            data={"CompanyAddressId": gln_guid, "HeaderId": header_id, "__RequestVerificationToken": token2},
            verify=SSL_VERIFY,
            timeout=(5, 15)
        )
        if res.status_code == 200:
            jdata = res.json()
            raw_list = jdata if isinstance(jdata, list) else (jdata.get("Data", []) if isinstance(jdata, dict) else [])
            for item in raw_list:
                gtin = item.get("BARCODE") or item.get("GTIN") or item.get("Gtin") or ""
                qr = item.get("KAREKOD") or item.get("HAMKAREKOD") or item.get("Barcode") or ""
                seri = item.get("SERIALNUMBER") or item.get("SERINO") or item.get("SerialNumber") or ""
                parti = item.get("LOTNUMBER") or item.get("SARJNO") or item.get("LOT") or item.get("BatchNumber") or ""
                koli = item.get("CARRIERLABEL2") or item.get("CARRIERLABEL1") or item.get("PAKETNO") or item.get("KOLINO") or ""
                palet = item.get("CARRIERLABEL1") or item.get("PALETNO") or ""
                urun_adi = item.get("STOCKNAME") or item.get("URUNADI") or item.get("ProductName") or "Bitki Koruma Ürünü"
                ur_tarih = format_date_val(item.get("PRODUCTIONDATE") or item.get("URETIMTARIHI") or item.get("ProductionDate"))
                skt_val = format_date_val(item.get("SKT") or item.get("ExpirationDate"))

                d_state = str(item.get("DETAILSTATE") or "").upper()
                if "ALIMA UYGUN" in d_state and "DEĞİL" not in d_state and "DEGIL" not in d_state:
                    product_durum = "Kabul Bekliyor"
                    waiting_count += 1
                else:
                    product_durum = "Stoğa Alınmış"
                    in_stock_count += 1

                products.append({
                    "karekod": qr,
                    "barkod": gtin,
                    "gtin": gtin,
                    "urun_adi": urun_adi,
                    "seri_no": seri,
                    "parti_no": parti,
                    "skt": skt_val,
                    "koli_no": koli,
                    "koli_kodu": koli,
                    "palet_no": palet,
                    "durum": product_durum,
                    "Koli Numarası": koli,
                    "Ürün Adı": urun_adi,
                    "Karekod": qr,
                    "Gtin / Barkod": gtin,
                    "Seri Numarası": seri,
                    "Parti Numarası": parti,
                    "Palet Numarası": palet,
                    "Üretim Tarihi": ur_tarih,
                    "Son Kullanma Tarihi": skt_val,
                    "KAREKOD": qr,
                    "BARCODE": gtin,
                    "STOCKNAME": urun_adi,
                    "SERIALNUMBER": seri,
                    "LOTNUMBER": parti,
                    "SKT": skt_val,
                    "CARRIERLABEL2": koli
                })
    except Exception as e:
        logger.error(f"Detail fetch error: {e}", exc_info=True)
        return jsonify({"success": False, "error": "Detay çekilirken hata oluştu.", "products": []})

    overall_status = "Kabul Bekliyor" if waiting_count > 0 else "Stoğa Alınmış"
    unique_palets = {p.get("palet_no") for p in products if p.get("palet_no")}
    unique_kolis = {p.get("koli_no") for p in products if p.get("koli_no")}
    palet_count = len(unique_palets) if unique_palets else (1 if products else 0)
    koli_count = len(unique_kolis) if unique_kolis else (max(1, (len(products) + 23) // 24) if products else 0)

    return jsonify({
        "success": True,
        "products": products,
        "overall_status": overall_status,
        "bekleyen_adet": waiting_count,
        "stoktaki_adet": in_stock_count,
        "palet_count": palet_count,
        "koli_count": koli_count,
        "urun_count": len(products)
    })

@stock_bp.route('/api/depo_kabul/onayla', methods=['POST'])
def api_depo_kabul_onayla():
    """
    Gelen mal alım bildirimini Bakanlık (BKST) sisteminde onaylar ve ürünleri yerel depoya kaydeder.
    """
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401
    if flask_session.get('mobile_quick_login') or flask_session.get('is_staff'):
        return jsonify({'success': False, 'error': 'Personel hesabı ile bu işlem yapılamaz.', 'code': 403}), 403

    req_data = request.get_json() or {}
    header_id = req_data.get('header_id') or req_data.get('irsaliye_id')
    if not header_id:
        return jsonify({'success': False, 'error': 'Geçerli bir bildirim (Header ID veya İrsaliye ID) belirtiniz.'}), 400

    waybill_number = req_data.get('waybill_number') or ''
    incoming_products = req_data.get('products') or []
    sender_gln = req_data.get('sender_gln') or ''

    bayi_kodu = flask_session.get('active_bayi_kodu') or flask_session.get('dealer_username') or ''

    from services.bkst_service import BKSTService
    service = BKSTService.get_instance()
    success, msg, added_count = service.accept_received_notification(
        header_id=str(header_id),
        waybill_number=str(waybill_number),
        products=incoming_products,
        sender_gln=str(sender_gln) if sender_gln else None,
        username=bayi_kodu
    )

    if not success:
        return jsonify({
            'success': False,
            'error': msg,
            'message': msg
        }), 400

    try:
        _COMPLETED_INCOMING_HEADERS.add(str(header_id))
    except Exception as e_cache:
        logger.debug("Failed adding header %s to in-memory completed cache: %s", header_id, e_cache)
    return jsonify({
        'success': True,
        'message': msg,
        'eklenen_adet': added_count,
        'added_count': added_count,
        'bkst_onay': True
    })
