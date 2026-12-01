# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - KARŞILAŞTIRMA VE RAPOR İNDİRME BLUEPRINT (COMPARE BP)
Sistem depo verileri ile fiili satış/sayım listesini karşılaştırır ve Excel raporları üretir.
"""
from flask import Blueprint, request, jsonify, send_file, session as flask_session
import uuid
import logging
import io
import re
import pandas as pd
from datetime import datetime
from services.gs1_parser import (
    check_is_gtin_no, check_is_parti_no, find_koli_column, extract_gtin
)

logger = logging.getLogger("qr_compare.compare_bp")
compare_bp = Blueprint('compare_bp', __name__)

def _get_app_deps():
    import sys
    app_mod = sys.modules.get('app') or sys.modules.get('sunucu_app')
    if not app_mod:
        try:
            import app as app_mod
        except Exception:
            import sunucu_app as app_mod
    return (app_mod.build_gtin_name_map, app_mod.parse_system_file, app_mod.parse_sales_file,
            app_mod.extract_gtin, app_mod.read_bkst_credentials, app_mod.get_current_active_bayi,
            app_mod._state_lock, app_mod._compare_cache_map)

@compare_bp.route('/api/compare', methods=['POST'])
def api_compare():
    try:
        (build_gtin_map, parse_sys, parse_sales, extract_g,
         read_creds, get_active_bayi, state_lck, compare_cache) = _get_app_deps()

        if 'system_file' not in request.files or 'sales_file' not in request.files:
            return jsonify({"success": False, "error": "Lütfen hem Sistem Depo hem de Satış dosyasını yükleyin."})

        system_file = request.files['system_file']
        sales_file = request.files['sales_file']

        gtin_map = build_gtin_map()
        inventory = parse_sys(system_file, gtin_map)
        sales_qrs = parse_sales(sales_file)

        if not inventory:
            return jsonify({"success": False, "error": "Sistem Depo dosyasından geçerli karekod okunamadı."})
        if not sales_qrs:
            return jsonify({"success": False, "error": "Satış dosyasından geçerli karekod okunamadı."})

        inventory_dict = {item["qr"]: item for item in inventory}
        matched_sales = []
        unmatched_sales = []
        sold_qrs_set = set()
        sales_by_product = {}

        koli_stats = {}
        for item in inventory:
            meta = item.get("metadata", {})
            koli_no = meta.get("Koli Numarası") or meta.get("Paket Numarası") or meta.get("Palet Numarası") or meta.get("KOLINO")
            if koli_no:
                koli_no = str(koli_no).strip()
                if koli_no not in koli_stats:
                    koli_stats[koli_no] = {"total": 0, "sold": 0, "product_name": item["product_name"]}
                koli_stats[koli_no]["total"] += 1

        for sale_qr in sales_qrs:
            if sale_qr in inventory_dict:
                item = dict(inventory_dict[sale_qr])
                meta = item.get("metadata", {})
                koli_no = meta.get("Koli Numarası") or meta.get("Paket Numarası") or meta.get("Palet Numarası") or meta.get("KOLINO")
                if koli_no:
                    koli_no = str(koli_no).strip()
                    if koli_no in koli_stats:
                        koli_stats[koli_no]["sold"] += 1
                matched_sales.append(item)
                sold_qrs_set.add(sale_qr)
                p_name = item["product_name"]
                sales_by_product[p_name] = sales_by_product.get(p_name, 0) + 1
            else:
                unmatched_sales.append({"qr": sale_qr})

        for item in matched_sales:
            meta = item.get("metadata", {})
            koli_no = meta.get("Koli Numarası") or meta.get("Paket Numarası") or meta.get("Palet Numarası") or meta.get("KOLINO")
            if koli_no:
                koli_no = str(koli_no).strip()
                if koli_no in koli_stats:
                    tot_cnt = koli_stats[koli_no]["total"]
                    sold_cnt = koli_stats[koli_no]["sold"]
                    rem_cnt = tot_cnt - sold_cnt
                    if rem_cnt == 0:
                        item["Koli Durumu"] = f"Koli {koli_no}: Tamamı Satıldı ({sold_cnt}/{tot_cnt})"
                    else:
                        item["Koli Durumu"] = f"Koli {koli_no}: Kısmi Satıldı ({sold_cnt}/{tot_cnt} - Depoda {rem_cnt} Kaldı)"
            else:
                item["Koli Durumu"] = "Koli Bilgisi Yok"

        remaining_inventory = [item for item in inventory if item["qr"] not in sold_qrs_set]

        remaining_counts = {}
        for item in remaining_inventory:
            p_name = item["product_name"]
            remaining_counts[p_name] = remaining_counts.get(p_name, 0) + 1

        initial_counts = {}
        for item in inventory:
            p_name = item["product_name"]
            initial_counts[p_name] = initial_counts.get(p_name, 0) + 1

        if not flask_session.get('anon_compare_token'):
            flask_session['anon_compare_token'] = str(uuid.uuid4())
        anon_id = flask_session.get('anon_compare_token')

        username_cred, _, _, _ = read_creds()
        bayi_kodu, _ = get_active_bayi()
        if bayi_kodu and bayi_kodu not in ('__YETKISIZ__', '__NONE__'):
            user_key = bayi_kodu
        elif username_cred:
            user_key = username_cred
        else:
            user_key = f"_anon_{anon_id}"

        with state_lck:
            if len(compare_cache) > 50:
                oldest_keys = list(compare_cache.keys())[:10]
                for ok in oldest_keys:
                    compare_cache.pop(ok, None)
            compare_cache[user_key] = {
                "matched_sales": matched_sales,
                "unmatched_sales": unmatched_sales,
                "remaining_inventory": remaining_inventory,
                "sales_by_product": sales_by_product,
                "initial_counts": initial_counts,
                "remaining_counts": remaining_counts,
                "koli_stats": koli_stats
            }

        return jsonify({
            "success": True,
            "total_initial": len(inventory),
            "total_sold": len(sales_qrs),
            "total_matched": len(matched_sales),
            "total_unmatched": len(unmatched_sales),
            "total_remaining": len(remaining_inventory),
            "stats": {
                "total_system": len(inventory),
                "total_sales": len(sales_qrs),
                "matched": len(matched_sales),
                "remaining": len(remaining_inventory),
                "total_unmatched": len(unmatched_sales)
            },
            "matched_sales": matched_sales,
            "sales_by_product": sales_by_product,
            "remaining_counts": remaining_counts
        })
    except Exception as e:
        logger.error(f"api_compare error: {e}", exc_info=True)
        return jsonify({"success": False, "error": "Sunucu hatası oluştu."})

@compare_bp.route('/api/download/sales', methods=['GET'])
@compare_bp.route('/api/download/full_report', methods=['GET'])
def download_sales():
    try:
        (build_gtin_map, parse_sys, parse_sales, extract_g,
         read_creds, get_active_bayi, state_lck, compare_cache) = _get_app_deps()

        anon_id = flask_session.get('anon_compare_token', '')
        username_cred, _, _, _ = read_creds()
        bayi_kodu, _ = get_active_bayi()
        if bayi_kodu and bayi_kodu not in ('__YETKISIZ__', '__NONE__'):
            user_key = bayi_kodu
        elif username_cred:
            user_key = username_cred
        else:
            user_key = f"_anon_{anon_id}"

        with state_lck:
            cached_data = compare_cache.get(user_key)
            if not cached_data:
                return "No comparison run yet", 400
            res_copy = dict(cached_data)

        matched_rows = []
        for item in res_copy.get("matched_sales", []):
            meta = item.get("metadata", {})
            koli_no = meta.get("Koli Numarası") or meta.get("Paket Numarası") or meta.get("Palet Numarası") or meta.get("KOLINO") or ""
            gtin = extract_g(item["qr"]) or meta.get("Gtin Numarası") or meta.get("BARKOD") or ""
            seri_no = meta.get("Seri Numarası") or meta.get("SERINO") or ""
            parti_no = meta.get("Parti Numarası") or meta.get("SARJNO") or ""
            palet_no = meta.get("Palet Numarası") or meta.get("PALETNO") or ""
            uretim = meta.get("Üretim Tarihi") or meta.get("URETIMTARIHI") or ""
            skt = meta.get("Son Kullanma Tarihi") or meta.get("SKT") or ""

            matched_rows.append({
                "Ürün Adı": item["product_name"],
                "Karekod": item["qr"],
                "Gtin / Barkod": gtin,
                "Koli Numarası": koli_no,
                "Seri Numarası": seri_no,
                "Parti Numarası": parti_no,
                "Palet Numarası": palet_no,
                "Üretim Tarihi": uretim,
                "Son Kullanma Tarihi": skt,
                "Koli / Depo Durumu": item.get("Koli Durumu", ""),
                "Açıklama / İşlem": "Bu ürün sistemde görünüyor, sistemden çık"
            })

        df_matched = pd.DataFrame(matched_rows)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            (df_matched if not df_matched.empty else pd.DataFrame([{"Bilgi": "Eşleşen Satış Yok"}])).to_excel(writer, index=False, sheet_name="Eşleşen Satışlar")
        output.seek(0)

        return send_file(
            output,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name="satis_karsilastirma_raporu.xlsx"
        )
    except Exception as e:
        logger.error(f"download_sales error: {e}", exc_info=True)
        return 'Sunucu hatası oluştu.', 500


from services.stock_service import get_bkst_cache
from services.gs1_parser import (
    normalize_qr, parse_gs1_qr, resolve_product_from_cache
)

def _get_app_symbol(name, fallback=None):
    import sys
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
    if name == 'get_bkst_cache':
        return get_bkst_cache
    if name in ('normalize_qr', 'parse_gs1_qr', 'resolve_product_from_cache'):
        import services.gs1_parser as _gs1
        return getattr(_gs1, name, fallback)
    return fallback

def find_matching_koli(code, koli_dict):
    if not code or not koli_dict:
        return None, []

    raw_code = str(code).strip().upper()
    clean_code_all = re.sub(r'[^A-Z0-9]', '', raw_code.replace("İ", "I"))
    digits_only = re.sub(r'\D', '', raw_code)

    digits_stripped = digits_only
    if len(digits_only) == 20 and digits_only.startswith('00'):
        digits_stripped = digits_only[2:]

    if raw_code in koli_dict:
        return raw_code, koli_dict[raw_code]

    if code in koli_dict:
        return code, koli_dict[code]

    for k_key, k_rows in koli_dict.items():
        key_str = str(k_key).strip().upper()
        clean_key_all = re.sub(r'[^A-Z0-9]', '', key_str.replace("İ", "I"))
        key_digits = re.sub(r'\D', '', key_str)

        key_digits_stripped = key_digits
        if len(key_digits) == 20 and key_digits.startswith('00'):
            key_digits_stripped = key_digits[2:]

        if clean_code_all and clean_key_all and len(clean_code_all) >= 6 and len(clean_key_all) >= 6 and clean_code_all == clean_key_all:
            return k_key, k_rows

        if (digits_stripped and key_digits_stripped
            and len(digits_stripped) >= 6 and len(key_digits_stripped) >= 6
            and digits_stripped == key_digits_stripped):
            return k_key, k_rows

    return None, []

@compare_bp.route('/api/audit_box', methods=['GET'])
def audit_box():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401
    code = request.args.get('code', '').strip().upper()
    if not code:
        return jsonify({"success": False, "error": "Barkod veya koli no boş olamaz."})

    df, qr_dict, gtin_dict, koli_dict = get_bkst_cache()
    code_norm = normalize_qr(code)
    target_koli = None
    matched_rows = []
    is_koli_scan = False
    scanned_qr = None

    if df is not None and not df.empty:
        matched_koli_key, matched_koli_rows = find_matching_koli(code, koli_dict)
        if matched_koli_key and matched_koli_rows:
            target_koli = matched_koli_key
            matched_rows = matched_koli_rows
            is_koli_scan = True

        # Koli değilse ve bir GTIN / Çizgi Barkod veya Parti No ise REDDET (rastgele ürün seçilmesini engelle)
        if not is_koli_scan:
            is_gtin, g_count, g_urun = check_is_gtin_no(code_norm, df, gtin_dict)
            if is_gtin:
                return jsonify({
                    "success": False,
                    "is_gtin_no": True,
                    "error": f'"{code}" bir GTIN / Çizgi Barkod numarasıdır ({g_urun}). Bu barkod tekil bir ilaca ait karekod değildir. Lütfen kutu üzerindeki 2D Karekodu (DataMatrix) okutunuz.'
                })
            if code_norm.isdigit() and len(code_norm) in (8, 12, 13, 14):
                return jsonify({
                    "success": False,
                    "is_gtin_no": True,
                    "error": f'"{code}" bir ürün çizgi barkodudur (GTIN). Tekil ilaç sayımı için lütfen kutu üzerindeki 2D Karekodu (DataMatrix) okutunuz.'
                })
            is_parti, p_count, p_urun = check_is_parti_no(code_norm, df)
            if is_parti:
                return jsonify({
                    "success": False,
                    "is_parti_no": True,
                    "error": f'"{code}" bir Parti Numarasıdır ({p_urun}). Bu numara üretim grubunu temsil eder. Lütfen kutu üzerindeki 2D Karekodu (DataMatrix) okutunuz.'
                })

        if not target_koli and code_norm in qr_dict:
            item_row = qr_dict[code_norm]
            scanned_qr = str(item_row.get("Karekod", item_row.get("QR", ""))).strip()
            k_col = find_koli_column(item_row.keys())
            if k_col and item_row.get(k_col):
                val = str(item_row[k_col]).strip().upper()
                if val and val != "NAN":
                    target_koli = val
                    matched_rows = koli_dict.get(target_koli, [item_row])
            if not target_koli:
                target_koli = str(item_row.get("Ürün Adı", "Kolisiz Stok Ürün"))
                matched_rows = [item_row]

        # Seri numarası ve GS1 bileşenleri ile arama
        parsed_code = parse_gs1_qr(code_norm)
        parsed_sn = parsed_code.get("seri_no")
        parsed_gtin = parsed_code.get("gtin")
        parsed_parti = parsed_code.get("parti_no")
        parsed_skt = parsed_code.get("skt")

        if not target_koli and parsed_sn:
            seri_map = df.attrs.get('_cached_seri_map', {}) if hasattr(df, 'attrs') else {}
            if parsed_sn.casefold() in seri_map:
                item_row = seri_map[parsed_sn.casefold()]
                scanned_qr = str(item_row.get("Karekod", item_row.get("QR", ""))).strip()
                k_col = find_koli_column(item_row.keys())
                if k_col and item_row.get(k_col):
                    val = str(item_row[k_col]).strip().upper()
                    if val and val != "NAN":
                        target_koli = val
                        matched_rows = koli_dict.get(target_koli, [item_row])
                if not target_koli:
                    target_koli = str(item_row.get("Ürün Adı", "Kolisiz Stok Ürün"))
                    matched_rows = [item_row]

        if not target_koli and len(code_norm) >= 20:
            for q_key, r_dict in qr_dict.items():
                if len(q_key) >= 20 and (code_norm in q_key or q_key in code_norm or (parsed_sn and len(parsed_sn) >= 6 and parsed_sn in q_key)):
                    item_row = r_dict
                    scanned_qr = str(item_row.get("Karekod", item_row.get("QR", ""))).strip()
                    k_col = find_koli_column(item_row.keys())
                    if k_col and item_row.get(k_col):
                        val = str(item_row[k_col]).strip().upper()
                        if val and val != "NAN":
                            target_koli = val
                            matched_rows = koli_dict.get(target_koli, [item_row])
                    if not target_koli:
                        target_koli = str(item_row.get("Ürün Adı", "Kolisiz Stok Ürün"))
                        matched_rows = [item_row]
                    break

    if not target_koli or not matched_rows:
        if len(code_norm) < 18:
            return jsonify({
                "success": False,
                "error": f'"{code}" geçerli bir 2D Karekod (DataMatrix) veya koli numarası değildir. Lütfen kutu üzerindeki karekodu okutunuz.'
            })
        scanned_qr = code_norm if code_norm else code
        parsed_code = parse_gs1_qr(code_norm)
        parsed_sn = parsed_code.get("seri_no")
        parsed_gtin = parsed_code.get("gtin")
        parsed_parti = parsed_code.get("parti_no")
        parsed_skt = parsed_code.get("skt")

        known_prod_name = None
        if parsed_gtin and parsed_gtin in gtin_dict:
            sample_row = gtin_dict[parsed_gtin]
            known_prod_name = str(sample_row.get("Ürün Adı", sample_row.get("urun_adi", ""))).strip() or None

        if known_prod_name:
            target_koli = "Depo Dışı / Sayım Ürünü"
            matched_rows = [{
                "Ürün Adı": known_prod_name,
                "Karekod": scanned_qr,
                "Gtin Numarası": parsed_gtin,
                "Seri Numarası": parsed_sn or "—",
                "Parti Numarası": parsed_parti or "—",
                "Palet Numarası": "—",
                "Son Kullanma Tarihi": parsed_skt or ""
            }]
        else:
            target_koli = "Sistem Dışı Ürün"
            matched_rows = [{
                "Ürün Adı": "Sistem Dışı / Bilinmeyen Ürün",
                "Karekod": scanned_qr,
                "Gtin Numarası": parsed_gtin or extract_gtin(code_norm) or "—",
                "Seri Numarası": parsed_sn or "—",
                "Parti Numarası": parsed_parti or "—",
                "Palet Numarası": "—",
                "Son Kullanma Tarihi": parsed_skt or ""
            }]

    results = []
    seen_qrs = set()
    for row in matched_rows:
        qr_val = str(row.get("Karekod", row.get("QR", ""))).strip()
        if not qr_val or qr_val in seen_qrs:
            continue
        seen_qrs.add(qr_val)

        results.append({
            "product_name": str(row.get("Ürün Adı", "Ürün")),
            "qr": qr_val,
            "koli_no": target_koli,
            "gtin": str(row.get("Gtin Numarası", row.get("BARKOD", ""))),
            "seri_no": str(row.get("Seri Numarası", row.get("SERINO", ""))),
            "parti_no": str(row.get("Parti Numarası", row.get("SARJNO", ""))),
            "palet_no": str(row.get("Palet Numarası", row.get("PALETNO", ""))),
            "uretim_tarihi": str(row.get("Üretim Tarihi", row.get("URETIMTARIHI", ""))),
            "skt": str(row.get("Son Kullanma Tarihi", row.get("SKT", "")))
        })

    return jsonify({
        "success": True,
        "is_koli_scan": is_koli_scan,
        "scanned_qr": scanned_qr,
        "koli_no": target_koli,
        "total_items": len(results),
        "items": results
    })

@compare_bp.route('/api/audit_all', methods=['POST', 'GET'])
def audit_all():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401
    df, qr_dict, gtin_dict, koli_dict = get_bkst_cache()
    if df is None or df.empty:
        return jsonify({"success": False, "error": "Bakanlık depo verisi bulunamadı."})

    gtins = []
    product_names = []

    if request.method == 'POST':
        data = request.get_json(silent=True) or {}
        gtins = data.get('gtins', [])
        product_names = data.get('product_names', [])
    else:
        gtin_str = request.args.get('gtins', '')
        if gtin_str:
            gtins = [g.strip() for g in gtin_str.split(',') if g.strip()]

    scanned_gtin_norms = set()
    for g in gtins:
        if not g:
            continue
        digits = re.sub(r'\D', '', str(g)).lstrip('0')
        if digits:
            scanned_gtin_norms.add(digits)

    scanned_pnames = set(str(p).strip().upper() for p in product_names if p and str(p).strip() not in ('—', '-', ''))

    if not scanned_gtin_norms and not scanned_pnames:
        return jsonify({
            "success": False,
            "error": "Lütfen önce karşılaştırmak istediğiniz en az bir ürün veya koli barkodu okutun."
        })

    results = []
    seen_qrs = set()
    koli_col = find_koli_column(df.columns)

    # Ultra-fast dict conversion avoiding iterrows GIL freeze
    records = df.to_dict('records')
    MAX_LIMIT = 2500

    for r in records:
        qr_val = str(r.get("Karekod") or r.get("tam_karekod") or r.get("QR") or "").strip()
        if not qr_val or qr_val in seen_qrs:
            continue

        raw_gtin = str(r.get("Gtin Numarası") or r.get("gtin") or r.get("BARKOD") or "").strip()
        if not raw_gtin or raw_gtin in ("—", "-", "NAN", "None"):
            raw_gtin = extract_gtin(qr_val) or ""

        row_gtin_norm = re.sub(r'\D', '', raw_gtin).lstrip('0')
        row_pname = str(r.get("Ürün Adı") or r.get("urun_adi") or r.get("Urun Adi") or "").strip().upper()

        gtin_matched = bool(scanned_gtin_norms and row_gtin_norm in scanned_gtin_norms)
        pname_matched = bool(scanned_pnames and row_pname in scanned_pnames)

        if not (gtin_matched or pname_matched):
            continue

        seen_qrs.add(qr_val)
        koli_val = str(r.get(koli_col, "")).strip() if koli_col and pd.notna(r.get(koli_col)) else (str(r.get("koli_no") or "").strip() or "Kolisiz Stok")

        results.append({
            "product_name": str(r.get("Ürün Adı") or r.get("urun_adi") or "Ürün"),
            "qr": qr_val,
            "koli_no": koli_val,
            "gtin": raw_gtin or "—",
            "seri_no": str(r.get("Seri Numarası") or r.get("seri_no") or r.get("SERINO") or ""),
            "parti_no": str(r.get("Parti Numarası") or r.get("parti_no") or r.get("SARJNO") or ""),
            "palet_no": str(r.get("Palet Numarası") or r.get("palet_no") or r.get("PALETNO") or ""),
            "uretim_tarihi": str(r.get("Üretim Tarihi") or r.get("uretim_tarihi") or r.get("URETIMTARIHI") or ""),
            "skt": str(r.get("Son Kullanma Tarihi") or r.get("skt") or r.get("SKT") or "")
        })

        if len(results) >= MAX_LIMIT:
            break

    return jsonify({
        "success": True,
        "total_items": len(results),
        "gtin_count": len(scanned_gtin_norms),
        "items": results
    })

@compare_bp.route('/api/download/audit_excel', methods=['POST'])
def download_audit_excel():
    from flask import session as flask_session
    if not (flask_session.get('dealer_logged_in') or flask_session.get('is_admin')):
        return jsonify({'error': 'Yetkisiz erişim'}), 401
    try:
        data = request.json
        if not data or not isinstance(data, list):
             return jsonify({"error": "Geçersiz veri"}), 400
             
        df = pd.DataFrame(data)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name="Eksik Ürünler")
            
        output.seek(0)
        return send_file(
            output,
            as_attachment=True,
            download_name='koli_sayim_eksikler.xlsx',
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
    except Exception as e:
        logger.error(f"download_audit_excel error: {e}", exc_info=True)
        return jsonify({"error": "Sunucu hatası oluştu."}), 500
