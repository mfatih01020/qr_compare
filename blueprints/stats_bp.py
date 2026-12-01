# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - İSTATİSTİK VE RAPORLAMA BLUEPRINT (STATS BP)
Tam orijinal JSON şeması, Chart.js ve KPI metrikleri ile uyumlu (GEMINI.md Kural 9.2).
"""
import io
import re
import sqlite3
import logging
from datetime import datetime
from flask import Blueprint, request, jsonify, send_file, session as flask_session

from core.constants import DB_PATH
from services.auth_service import is_admin_authenticated

logger = logging.getLogger("qr_compare.stats_bp")
stats_bp = Blueprint('stats_bp', __name__)

def _get_context():
    from app import get_current_active_bayi, read_bkst_credentials
    return get_current_active_bayi, read_bkst_credentials

def _classify_pesticide_category(product_name: str) -> str:
    """Ürün adına göre zirai ilaç kategorisi belirler."""
    pn = (product_name or '').lower()
    if any(k in pn for k in ['bakır', 'mancozeb', 'kükürt', 'thiram', 'difenoconazole', 'tebuconazole', 'metalaxyl', 'azoxystrobin', 'captan', 'sc', 'wp', 'wg']):
        return 'Fungusitler (Mantar)'
    if any(k in pn for k in ['cypermethrin', 'deltamethrin', 'imidacloprid', 'acetamiprid', 'chlorpyrifos', 'emamectin', 'lambda', 'ec', 'sp']):
        return 'İnsektisitler (Böcek)'
    if any(k in pn for k in ['glyphosate', '2,4-d', 'tribenuron', 'oxadiazon', 'pendimethalin', 'herbisit', 'sl']):
        return 'Herbisitler (Yabancı Ot)'
    if any(k in pn for k in ['abamectin', 'hexythiazox', 'fenpyroximate', 'spirodiclofen', 'akarisit']):
        return 'Akarisitler (Örümcek)'
    if any(k in pn for k in ['gübre', 'çinko', 'bor', 'amino', 'hümiko', 'npk', 'potas', 'kalsiyum', 'besleme', 'fert']):
        return 'Bitki Besleme & Gübre'
    return 'Diğer / Çeşitli BKU'

@stats_bp.route('/api/istatistikler/ozet', methods=['GET'])
def api_istatistikler_ozet():
    try:
        is_admin = bool(flask_session.get('is_admin') or is_admin_authenticated())
        if not (flask_session.get('dealer_logged_in') or is_admin):
            return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

        get_active_bayi, read_creds = _get_context()
        bayi_kodu, username = get_active_bayi()
        if not username:
            username = flask_session.get('dealer_username', '')
        if not username and not is_admin:
            username, _, _, _ = read_creds()

        if not username and not is_admin:
            return jsonify({'success': False, 'error': 'Aktif bayi oturumu bulunamadı.', 'code': 401}), 401

        target_bayi = request.args.get('bayi_kodu', '').strip()
        if not is_admin or not target_bayi:
            target_bayi = bayi_kodu

        yil = request.args.get('yil', 'tum').strip()
        baslangic = request.args.get('baslangic', '').strip()
        bitis = request.args.get('bitis', '').strip()

        conn = sqlite3.connect(DB_PATH, timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            c = conn.cursor()

            # Mevcut yılları tespit et
            yil_sql = """
                SELECT DISTINCT strftime('%Y', tarih) as y 
                FROM cikis_kayitlari 
                WHERE COALESCE(silindi, 0) = 0 AND tarih IS NOT NULL AND TRIM(tarih) != ''
            """
            yil_params = []
            if not is_admin or (is_admin and target_bayi and target_bayi != 'tum'):
                yil_sql += " AND bayi_kodu = ?"
                yil_params.append(target_bayi)
            c.execute(yil_sql + " ORDER BY y DESC", yil_params)
            mevcut_yillar = [r['y'] for r in c.fetchall() if r['y']]
            cur_year_str = str(datetime.now().year)
            if cur_year_str not in mevcut_yillar:
                mevcut_yillar.insert(0, cur_year_str)

            # Filtre koşulları
            filters = ["COALESCE(silindi, 0) = 0"]
            params = []

            # Tenant filtrelemesi
            if not is_admin or (is_admin and target_bayi and target_bayi != 'tum'):
                filters.append("(bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))")
                params.extend([target_bayi, target_bayi])

            if yil != 'tum' and yil.isdigit():
                filters.append("strftime('%Y', tarih) = ?")
                params.append(yil)
            if baslangic:
                filters.append("date(tarih) >= date(?)")
                params.append(baslangic)
            if bitis:
                filters.append("date(tarih) <= date(?)")
                params.append(bitis)

            where_sql = " WHERE " + " AND ".join(filters) if filters else ""

            # 1. Genel Çıkış ve Tekil Ürün Sayısı
            c.execute(f"SELECT COUNT(*), COUNT(DISTINCT barkod) FROM cikis_kayitlari {where_sql}", params)
            cikis_row = c.fetchone()
            toplam_cikis = cikis_row[0] if cikis_row else 0
            tekil_urun_sayisi = cikis_row[1] if cikis_row else 0

            # 2. Satış Arşivi Toplamı
            tenant_satis = ""
            satis_params = []
            if not is_admin or (is_admin and target_bayi and target_bayi != 'tum'):
                tenant_satis = " WHERE (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))"
                satis_params = [target_bayi, target_bayi]
            c.execute(f"SELECT COUNT(*) FROM satis_arsivi {tenant_satis}", satis_params)
            s_row = c.fetchone()
            toplam_satis = s_row[0] if s_row else 0

            # 3. Lider Ürün
            c.execute(f"""
                SELECT urun_adi, COUNT(*) as adet
                FROM cikis_kayitlari {where_sql} AND urun_adi IS NOT NULL AND TRIM(urun_adi) != ''
                GROUP BY urun_adi
                ORDER BY adet DESC
                LIMIT 1
            """, params)
            top_p = c.fetchone()
            lider_urun = top_p['urun_adi'] if top_p else '-'
            lider_adet = top_p['adet'] if top_p else 0

            # 4. Koli vs Tekil
            c.execute(f"""
                SELECT 
                    SUM(CASE WHEN koli_no IS NOT NULL AND TRIM(koli_no) != '' THEN 1 ELSE 0 END) as koli_cnt,
                    SUM(CASE WHEN koli_no IS NULL OR TRIM(koli_no) = '' THEN 1 ELSE 0 END) as tekil_cnt
                FROM cikis_kayitlari {where_sql}
            """, params)
            k_row = c.fetchone()
            koli_adet = (k_row['koli_cnt'] if k_row else 0) or 0
            tekil_adet = (k_row['tekil_cnt'] if k_row else 0) or 0
            koli_orani = round((koli_adet / max(1, toplam_cikis)) * 100, 1)

            # 5. Günlük Ortalama ve Mükerrer / Tekrar
            c.execute(f"SELECT COUNT(DISTINCT date(tarih)) FROM cikis_kayitlari {where_sql} AND tarih IS NOT NULL", params)
            gun_row = c.fetchone()
            gun_sayisi = (gun_row[0] if gun_row else 0) or 1
            gunluk_ortalama = round(toplam_cikis / max(1, gun_sayisi), 1)

            c.execute(f"SELECT COUNT(*) FROM cikis_kayitlari {where_sql} AND tekrar_uyari > 0", params)
            t_row = c.fetchone()
            tekrar_adet = (t_row[0] if t_row else 0) or 0
            tekrar_orani = round((tekrar_adet / max(1, toplam_cikis)) * 100, 1)

            # 6. En Çok Çıkışı Yapılan Ürünler Listesi (Tablo & Doughnut için)
            c.execute(f"""
                SELECT 
                    urun_adi, 
                    barkod,
                    COUNT(*) as adet,
                    SUM(CASE WHEN koli_no IS NOT NULL AND TRIM(koli_no) != '' THEN 1 ELSE 0 END) as koli_sayisi,
                    MAX(tarih) as son_cikis
                FROM cikis_kayitlari {where_sql} AND urun_adi IS NOT NULL AND TRIM(urun_adi) != ''
                GROUP BY urun_adi
                ORDER BY adet DESC
                LIMIT 15
            """, params)
            top_products = []
            for r in c.fetchall():
                cnt = r['adet']
                pct = round((cnt / max(1, toplam_cikis)) * 100, 1)
                top_products.append({
                    'urun_adi': r['urun_adi'] or 'Tanımsız Ürün',
                    'barkod': r['barkod'] or '-',
                    'adet': cnt,
                    'koli_sayisi': r['koli_sayisi'] or 0,
                    'yuzde': pct,
                    'son_cikis': r['son_cikis'] or '-'
                })

            # 7. Parti Dağılımı Tablosu
            c.execute(f"""
                SELECT 
                    parti_no,
                    urun_adi,
                    COUNT(*) as adet,
                    MAX(skt) as skt
                FROM cikis_kayitlari {where_sql} AND parti_no IS NOT NULL AND TRIM(parti_no) != ''
                GROUP BY parti_no, urun_adi
                ORDER BY adet DESC
                LIMIT 15
            """, params)
            parti_dagilimi = []
            for r in c.fetchall():
                parti_dagilimi.append({
                    'parti': r['parti_no'] or 'Belirtilmemiş',
                    'urun_adi': r['urun_adi'] or 'Tanımsız Ürün',
                    'adet': r['adet'],
                    'skt': r['skt'] or '-'
                })

            # 8. Aylık Grafik (12 Ay Çıkış Verisi)
            tr_aylar = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara']
            aylik_veriler = [0] * 12
            c.execute(f"""
                SELECT CAST(strftime('%m', tarih) AS INTEGER) as ay_num, COUNT(*) as cnt
                FROM cikis_kayitlari {where_sql} AND tarih IS NOT NULL
                GROUP BY ay_num
            """, params)
            for r in c.fetchall():
                anum = r['ay_num']
                if anum and 1 <= anum <= 12:
                    aylik_veriler[anum - 1] = r['cnt']

            aylik_grafik = {
                'etiketler': tr_aylar,
                'veriler': aylik_veriler
            }

            # 9. Yıllık Grafik
            c.execute("""
                SELECT strftime('%Y', tarih) as y_str, COUNT(*) as cnt
                FROM cikis_kayitlari 
                WHERE COALESCE(silindi, 0) = 0 AND tarih IS NOT NULL AND TRIM(tarih) != ''
                GROUP BY y_str
                ORDER BY y_str ASC
            """)
            yillik_labels = []
            yillik_counts = []
            for r in c.fetchall():
                if r['y_str']:
                    yillik_labels.append(r['y_str'])
                    yillik_counts.append(r['cnt'])

            yillik_grafik = {
                'etiketler': yillik_labels,
                'veriler': yillik_counts
            }

            # 10. Haftalık Dağılım (Pazartesi'den Pazar'a)
            # strftime('%w', tarih): 0=Pazar, 1=Pazartesi ... 6=Cumartesi
            weekday_labels = ['Pazartesi', 'Salı', 'Çarşamba', 'Perşembe', 'Cuma', 'Cumartesi', 'Pazar']
            day_counts_map = {i: 0 for i in range(7)}
            c.execute(f"""
                SELECT CAST(strftime('%w', tarih) AS INTEGER) as w_day, COUNT(*) as cnt
                FROM cikis_kayitlari {where_sql} AND tarih IS NOT NULL
                GROUP BY w_day
            """, params)
            for r in c.fetchall():
                w = r['w_day']
                if w is not None and 0 <= w <= 6:
                    day_counts_map[w] = r['cnt']
            
            # Pazartesi(1) -> Cumartesi(6) -> Pazar(0)
            haftalik_veriler = [day_counts_map[1], day_counts_map[2], day_counts_map[3], day_counts_map[4], day_counts_map[5], day_counts_map[6], day_counts_map[0]]
            haftalik_grafik = {
                'etiketler': weekday_labels,
                'veriler': haftalik_veriler
            }

            # 11. Zirai İlaç Kategorileri Dağılımı
            cat_counts = {
                'Fungusitler (Mantar)': 0,
                'İnsektisitler (Böcek)': 0,
                'Herbisitler (Yabancı Ot)': 0,
                'Akarisitler (Örümcek)': 0,
                'Bitki Besleme & Gübre': 0,
                'Diğer / Çeşitli BKU': 0
            }
            c.execute(f"""
                SELECT urun_adi, COUNT(*) as adet
                FROM cikis_kayitlari {where_sql} AND urun_adi IS NOT NULL
                GROUP BY urun_adi
            """, params)
            for r in c.fetchall():
                cat = _classify_pesticide_category(r['urun_adi'])
                cat_counts[cat] = cat_counts.get(cat, 0) + r['adet']

            cat_labels = list(cat_counts.keys())
            cat_values = [cat_counts[k] for k in cat_labels]
            cat_detaylar = []
            for k in cat_labels:
                v = cat_counts[k]
                pct = round((v / max(1, toplam_cikis)) * 100, 1)
                cat_detaylar.append({'kategori': k, 'adet': v, 'yuzde': pct})

            ilac_kategorileri = {
                'etiketler': cat_labels,
                'veriler': cat_values,
                'detaylar': cat_detaylar
            }

        finally:
            conn.close()

        kpi_obj = {
            'toplam_cikis': toplam_cikis,
            'tekil_urun_sayisi': tekil_urun_sayisi,
            'toplam_satis': toplam_satis,
            'lider_urun': lider_urun,
            'lider_adet': lider_adet,
            'koli_orani': koli_orani,
            'koli_adet': koli_adet,
            'tekil_adet': tekil_adet,
            'gunluk_ortalama': gunluk_ortalama,
            'tekrar_orani': tekrar_orani,
            'tekrar_adet': tekrar_adet,
            'ilac_kategorileri': ilac_kategorileri
        }

        return jsonify({
            'success': True,
            'kpi': kpi_obj,
            'toplam_cikis': toplam_cikis,
            'tekil_urun_sayisi': tekil_urun_sayisi,
            'toplam_satis': toplam_satis,
            'en_cok_satanlar': top_products,
            'en_cok_satilanlar': top_products,  # Geriye dönük uyumluluk takma adı
            'parti_dagilimi': parti_dagilimi,
            'aylik_grafik': aylik_grafik,
            'yillik_grafik': yillik_grafik,
            'haftalik_grafik': haftalik_grafik,
            'ilac_kategorileri': ilac_kategorileri,
            'mevcut_yillar': mevcut_yillar,
            'aylik_satislar': [{'ay': f"Ay {i+1}", 'adet': aylik_veriler[i]} for i in range(12)]
        })
    except Exception as e:
        logger.error("api_istatistikler_ozet error: %s", e, exc_info=True)
        return jsonify({'success': False, 'error': 'Sunucu hatası oluştu.'}), 500

@stats_bp.route('/api/istatistikler/excel_indir', methods=['GET'])
def api_istatistikler_excel_indir():
    try:
        is_admin = bool(flask_session.get('is_admin') or is_admin_authenticated())
        if not (flask_session.get('dealer_logged_in') or is_admin):
            return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

        get_active_bayi, read_creds = _get_context()
        bayi_kodu, username = get_active_bayi()
        if not username and not is_admin:
            username, _, _, _ = read_creds()

        if not username and not is_admin:
            return jsonify({'success': False, 'error': 'Aktif bayi oturumu bulunamadı.', 'code': 401}), 401

        conn = sqlite3.connect(DB_PATH, timeout=30.0)
        try:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()

            tenant_sql = ""
            params = []
            if not is_admin:
                tenant_sql = " WHERE (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))"
                params = [bayi_kodu, bayi_kodu]

            c.execute(f"""
                SELECT tarih, urun_adi, barkod, seri_no, parti_no, koli_no, skt, durum
                FROM satis_arsivi
                {tenant_sql}
                ORDER BY tarih DESC
            """, params)
            rows = c.fetchall()
        finally:
            conn.close()

        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Satış Raporu"
        headers = ["Tarih", "Ürün Adı", "Barkod / GTIN", "Seri No", "Parti No", "Koli No", "SKT", "Durum"]
        ws.append(headers)

        _illegal_xml_re = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')
        def _clean_cell(val):
            return _illegal_xml_re.sub('', str(val)) if isinstance(val, str) else val

        for r in rows:
            ws.append([_clean_cell(r['tarih']), _clean_cell(r['urun_adi']), _clean_cell(r['barkod']), _clean_cell(r['seri_no']), _clean_cell(r['parti_no']), _clean_cell(r['koli_no']), _clean_cell(r['skt']), _clean_cell(r['durum'])])

        out = io.BytesIO()
        wb.save(out)
        out.seek(0)

        filename = f"Satis_Raporu_{bayi_kodu}_{datetime.now().strftime('%Y%m%d')}.xlsx"
        return send_file(out, as_attachment=True, download_name=filename, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except Exception as e:
        logger.error("api_istatistikler_excel_indir error: %s", e, exc_info=True)
        return jsonify({'success': False, 'error': 'Sunucu hatası oluştu.'}), 500


@stats_bp.route('/api/istatistikler/excel_yukle', methods=['POST'])
def api_istatistikler_excel_yukle():
    """İstatistikler sayfası üzerinden geçmiş satış verilerinin Excel ile sisteme yüklenmesini sağlar."""
    try:
        is_admin = bool(flask_session.get('is_admin') or is_admin_authenticated())
        if not (flask_session.get('dealer_logged_in') or is_admin):
            return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

        get_active_bayi, read_creds = _get_context()
        bayi_kodu, username = get_active_bayi()
        if not username and not is_admin:
            username, _, _, _ = read_creds()
        if not username and not is_admin:
            return jsonify({'success': False, 'error': 'Aktif bayi oturumu bulunamadı.', 'code': 401}), 401

        if not bayi_kodu or bayi_kodu in ('__YETKISIZ__', '__NONE__'):
            bayi_kodu = 'bayi_1'

        file = request.files.get('file')
        if not file or not file.filename:
            return jsonify({'success': False, 'error': 'Lütfen geçerli bir Excel dosyası (.xlsx) seçin.'}), 400

        import openpyxl
        wb = openpyxl.load_workbook(file, data_only=True)
        ws = wb.active

        headers = []
        for cell in ws[1]:
            val = str(cell.value or '').strip().lower()
            headers.append(val)

        col_map = {}
        for idx, h in enumerate(headers):
            if any(k in h for k in ['tarih', 'date']):
                col_map['tarih'] = idx
            elif any(k in h for k in ['ürün', 'urun', 'product', 'stok']):
                col_map['urun_adi'] = idx
            elif any(k in h for k in ['barkod', 'gtin', 'barcode']):
                col_map['barkod'] = idx
            elif any(k in h for k in ['seri', 'serial']):
                col_map['seri_no'] = idx
            elif any(k in h for k in ['parti', 'lot', 'batch']):
                col_map['parti_no'] = idx
            elif any(k in h for k in ['koli', 'box', 'carrier']):
                col_map['koli_no'] = idx
            elif any(k in h for k in ['skt', 'exp']):
                col_map['skt'] = idx
            elif any(k in h for k in ['karekod', 'qr']):
                col_map['ham_karekod'] = idx

        rows_to_insert = []
        now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row or not any(row):
                continue
            tarih_val = str(row[col_map['tarih']]) if 'tarih' in col_map and row[col_map['tarih']] else now_dt
            urun_val = str(row[col_map['urun_adi']]) if 'urun_adi' in col_map and row[col_map['urun_adi']] else 'BKÜ Ürün'
            barkod_val = str(row[col_map['barkod']]) if 'barkod' in col_map and row[col_map['barkod']] else ''
            seri_val = str(row[col_map['seri_no']]) if 'seri_no' in col_map and row[col_map['seri_no']] else ''
            parti_val = str(row[col_map['parti_no']]) if 'parti_no' in col_map and row[col_map['parti_no']] else ''
            koli_val = str(row[col_map['koli_no']]) if 'koli_no' in col_map and row[col_map['koli_no']] else ''
            skt_val = str(row[col_map['skt']]) if 'skt' in col_map and row[col_map['skt']] else ''
            hk_val = str(row[col_map['ham_karekod']]) if 'ham_karekod' in col_map and row[col_map['ham_karekod']] else f"01{barkod_val}21{seri_val}"

            rows_to_insert.append((
                tarih_val, urun_val, barkod_val, koli_val, seri_val, parti_val, skt_val, hk_val, bayi_kodu, username or 'admin'
            ))

        if not rows_to_insert:
            return jsonify({'success': False, 'error': 'Excel dosyasında eklenecek geçerli satır bulunamadı.'}), 400

        conn = sqlite3.connect(DB_PATH, timeout=30.0)
        try:
            c = conn.cursor()
            for r in rows_to_insert:
                tarih_v, urun_v, barkod_v, koli_v, seri_v, parti_v, skt_v, hk_v, b_kod, u_name = r
                c.execute("""
                    INSERT INTO satis_arsivi (
                        tarih, urun_adi, barkod, koli_no, seri_no, parti_no, skt, ham_karekod, bayi_kodu, kullanici_adi, durum
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'CIKIS_YAPILDI')
                """, (tarih_v, urun_v, barkod_v, koli_v, seri_v, parti_v, skt_v, hk_v, b_kod, u_name))
                c.execute("""
                    INSERT INTO cikis_kayitlari (
                        tarih, urun_adi, barkod, koli_no, seri_no, parti_no, skt, ham_karekod, bayi_kodu, sync_durum, silindi
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ESITLENDI', 0)
                """, (tarih_v, urun_v, barkod_v, koli_v, seri_v, parti_v, skt_v, hk_v, b_kod))
            conn.commit()
        finally:
            conn.close()

        count = len(rows_to_insert)
        return jsonify({
            'success': True,
            'message': f'{count} adet geçmiş satış kaydı başarıyla yüklendi.',
            'eklenen_adet': count
        })
    except Exception as e:
        logger.error("api_istatistikler_excel_yukle error: %s", e, exc_info=True)
        return jsonify({'success': False, 'error': 'Excel yükleme hatası oluştu.'}), 500


@stats_bp.route('/api/istatistikler/sifirla', methods=['POST'])
def api_istatistikler_sifirla():
    """Geçmiş satış arşivi ve istatistik kayıtlarını temizler/sıfırlar."""
    try:
        is_admin = bool(flask_session.get('is_admin') or is_admin_authenticated())
        if not (flask_session.get('dealer_logged_in') or is_admin):
            return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

        get_active_bayi, read_creds = _get_context()
        bayi_kodu, username = get_active_bayi()
        if not username and not is_admin:
            username, _, _, _ = read_creds()
        if not username and not is_admin:
            return jsonify({'success': False, 'error': 'Aktif bayi oturumu bulunamadı.', 'code': 401}), 401

        data = request.get_json(silent=True) or {}
        yil = str(data.get('yil', 'tum')).strip()

        conn = sqlite3.connect(DB_PATH, timeout=30.0)
        try:
            c = conn.cursor()
            params = []
            where_sa = []
            where_ck = []

            if is_admin:
                # Admin toplu silme kazasını önlemek için hedef bayi açıkça belirtilmelidir
                hedef_bayi = str(data.get('bayi_kodu') or flask_session.get('active_bayi_kodu') or '').strip()
                if not hedef_bayi:
                    return jsonify({'success': False, 'error': 'Sıfırlanacak bayi seçilmelidir (bayi_kodu).', 'code': 400}), 400
                bayi_kodu = hedef_bayi
            where_sa.append("(bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))")
            where_ck.append("(bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))")
            params.extend([bayi_kodu, bayi_kodu])

            if yil != 'tum' and yil.isdigit():
                where_sa.append("strftime('%Y', tarih) = ?")
                where_ck.append("strftime('%Y', tarih) = ?")
                params.append(yil)

            sa_where = (" WHERE " + " AND ".join(where_sa)) if where_sa else ""
            ck_where = (" WHERE " + " AND ".join(where_ck)) if where_ck else ""

            c.execute(f"SELECT COUNT(*) FROM satis_arsivi {sa_where}", params)
            del_sa_cnt = c.fetchone()[0] or 0

            c.execute(f"DELETE FROM satis_arsivi {sa_where}", params)
            now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            c.execute(f"UPDATE cikis_kayitlari SET silindi = 1, silinme_tarihi = ? {ck_where}", [now_dt] + params)
            conn.commit()
        finally:
            conn.close()

        return jsonify({
            'success': True,
            'message': 'İstatistikler ve satış arşivi sıfırlandı.',
            'silinen_adet': del_sa_cnt
        })
    except Exception as e:
        logger.error("api_istatistikler_sifirla error: %s", e, exc_info=True)
        return jsonify({'success': False, 'error': 'Sunucu hatası oluştu.'}), 500


@stats_bp.route('/api/istatistikler/ornek_gecmis_ekle', methods=['POST'])
def api_istatistikler_ornek_gecmis_ekle():
    """Geliştirici veya demo amaçlı 2024 ve 2025 yıllarına ait örnek geçmiş satış verileri ekler."""
    try:
        is_admin = bool(flask_session.get('is_admin') or is_admin_authenticated())
        if not (flask_session.get('dealer_logged_in') or is_admin):
            return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

        get_active_bayi, read_creds = _get_context()
        bayi_kodu, username = get_active_bayi()
        if not username and not is_admin:
            username, _, _, _ = read_creds()
        if not username and not is_admin:
            return jsonify({'success': False, 'error': 'Aktif bayi oturumu bulunamadı.', 'code': 401}), 401

        if not bayi_kodu or bayi_kodu in ('__YETKISIZ__', '__NONE__'):
            bayi_kodu = 'bayi_1'

        sample_catalog = [
            ("Bakır Sülfat 25Kg (Örnek)", "8691234000101", "Fungusit"),
            ("Mancozeb 80 WP 1Kg (Örnek)", "8691234000200", "Fungusit"),
            ("Deltamethrin 25 EC 1L (Örnek)", "8691234000309", "İnsektisit"),
            ("Acetamiprid 20 SP 200g (Örnek)", "8691234000408", "İnsektisit"),
            ("Glyphosate 480 SL 5L (Örnek)", "8691234000507", "Herbisit"),
            ("Abamectin 18 EC 250ml (Örnek)", "8691234000606", "Akarisit"),
            ("Çinko & Bor Sıvı Gübre 5L (Örnek)", "8691234000705", "Bitki Besleme"),
            ("Azoxystrobin 250 SC 1L (Örnek)", "8691234000804", "Fungusit")
        ]

        sample_dates = [
            "2024-03-15 10:30:00", "2024-04-10 14:15:00", "2024-04-25 11:20:00",
            "2024-05-08 09:45:00", "2024-05-20 16:10:00", "2024-06-12 13:00:00",
            "2024-06-28 15:30:00", "2024-07-15 11:00:00", "2024-08-05 10:15:00",
            "2024-09-18 14:40:00", "2024-10-12 16:50:00", "2024-11-04 11:30:00",
            "2025-02-14 09:15:00", "2025-03-02 11:45:00", "2025-03-20 15:20:00",
            "2025-04-05 10:00:00", "2025-04-18 14:10:00", "2025-05-02 16:30:00",
            "2025-05-15 11:15:00", "2025-06-08 09:50:00", "2025-06-22 13:40:00",
            "2025-07-10 10:25:00", "2025-08-14 15:00:00", "2025-09-05 12:30:00"
        ]

        conn = sqlite3.connect(DB_PATH, timeout=30.0)
        added_count = 0
        try:
            c = conn.cursor()
            for idx, dt_str in enumerate(sample_dates):
                prod = sample_catalog[idx % len(sample_catalog)]
                p_name, gtin, _ = prod
                seri = f"SN{20240000 + idx}"
                parti = f"ORNEK-LOT{idx+1:03d}"
                koli = f"KOLI-{idx//3 + 1:03d}" if idx % 2 == 0 else ""
                skt = "2027-12-31"
                hk = f"ORNEK-(01){gtin}(21){seri}(10){parti}"

                c.execute("""
                    INSERT INTO satis_arsivi (
                        tarih, urun_adi, barkod, koli_no, seri_no, parti_no, skt, ham_karekod, bayi_kodu, kullanici_adi, durum
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'CIKIS_YAPILDI')
                """, (dt_str, p_name, gtin, koli, seri, parti, skt, hk, bayi_kodu, username or 'admin'))

                c.execute("""
                    INSERT INTO cikis_kayitlari (
                        tarih, urun_adi, barkod, koli_no, seri_no, parti_no, skt, ham_karekod, bayi_kodu, sync_durum, silindi
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ESITLENDI', 0)
                """, (dt_str, p_name, gtin, koli, seri, parti, skt, hk, bayi_kodu))
                added_count += 1
            conn.commit()
        finally:
            conn.close()

        return jsonify({
            'success': True,
            'message': f'{added_count} adet gerçekçi örnek geçmiş veri başarıyla eklendi.',
            'eklenen_adet': added_count
        })
    except Exception as e:
        logger.error("api_istatistikler_ornek_gecmis_ekle error: %s", e, exc_info=True)
        return jsonify({'success': False, 'error': 'Sunucu hatası oluştu.'}), 500


@stats_bp.route('/api/istatistikler/ornek_gecmis_temizle', methods=['POST'])
def api_istatistikler_ornek_gecmis_temizle():
    """Eklenen örnek geçmiş verileri (ORNEK- ön ekli) temizler."""
    try:
        is_admin = bool(flask_session.get('is_admin') or is_admin_authenticated())
        if not (flask_session.get('dealer_logged_in') or is_admin):
            return jsonify({'success': False, 'error': 'Yetkisiz erişim: Oturum açmanız gerekmektedir.', 'code': 401}), 401

        get_active_bayi, read_creds = _get_context()
        bayi_kodu, username = get_active_bayi()
        if not username and not is_admin:
            username, _, _, _ = read_creds()
        if not username and not is_admin:
            return jsonify({'success': False, 'error': 'Aktif bayi oturumu bulunamadı.', 'code': 401}), 401

        conn = sqlite3.connect(DB_PATH, timeout=30.0)
        try:
            c = conn.cursor()
            tenant_filter = ""
            params = []
            if not is_admin:
                tenant_filter = "AND (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))"
                params = [bayi_kodu, bayi_kodu]

            c.execute(f"SELECT COUNT(*) FROM satis_arsivi WHERE (ham_karekod LIKE 'ORNEK-%' OR parti_no LIKE 'ORNEK-%') {tenant_filter}", params)
            cnt = c.fetchone()[0] or 0

            c.execute(f"DELETE FROM satis_arsivi WHERE (ham_karekod LIKE 'ORNEK-%' OR parti_no LIKE 'ORNEK-%') {tenant_filter}", params)
            c.execute(f"DELETE FROM cikis_kayitlari WHERE (ham_karekod LIKE 'ORNEK-%' OR parti_no LIKE 'ORNEK-%') {tenant_filter}", params)
            conn.commit()
        finally:
            conn.close()

        return jsonify({
            'success': True,
            'message': f'{cnt} adet örnek geçmiş veri temizlendi.',
            'silinen_adet': cnt
        })
    except Exception as e:
        logger.error("api_istatistikler_ornek_gecmis_temizle error: %s", e, exc_info=True)
        return jsonify({'success': False, 'error': 'Sunucu hatası oluştu.'}), 500
