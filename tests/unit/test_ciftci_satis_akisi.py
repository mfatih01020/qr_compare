# -*- coding: utf-8 -*-
"""
Ciftciye recetesiz satis akisi, BKU eslesmesi ve GS1 ayristirma icin mock'lu birim testleri.
Gercek Bakanlik (BKST) istegi ATILMAZ; tum ag cagrilari mock'lanir.
"""
import os
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

import requests
from flask import Flask

from blueprints import bkst_bp as bp
from services import bku_engine
from services.bku_variant_matcher import extract_bku_signature, signatures_conflict
from services.gs1_parser import parse_gs1_qr

GS = chr(0x1d)
QR_A = "0108693814003187" + "21ABC123456789" + GS + "17271231" + GS + "10LOT1"
QR_B = "0108693814003187" + "21ABC123456790" + GS + "17271231" + GS + "10LOT1"
QR_OTHER_PRODUCT = "0108699999999990" + "21ZZZ1" + GS + "17271231" + GS + "10LOT9"

HARMFUL = {
    'cksProductName': 'FINDIK', 'productNo': '71', 'productName': 'FINDIK',
    'bkuNo': '387', 'bkuName': 'KORTAC 100 EC', 'harmfulOrganismNo': '5',
    'harmfulOrganismName': 'ZARARLI', 'activeMaterialGroupNo': '1', 'formulationNo': '2',
}


class Gs1AyristirmaTests(unittest.TestCase):
    def test_seri_icindeki_17_tarih_sanilmaz_ayrac_varken(self):
        r = parse_gs1_qr("0108693814003187" + "21AB1724010199" + GS + "17271231" + GS + "10LOT1")
        self.assertEqual(r['seri_no'], 'AB1724010199')
        self.assertEqual(r['skt'], '31.12.2027')
        self.assertEqual(r['parti_no'], 'LOT1')
        self.assertEqual(r['gtin'], '08693814003187')

    def test_ayracsiz_okuyucu_cikisi_calismaya_devam_eder(self):
        r = parse_gs1_qr("0108693814003187" + "21123456789012" + "17271231" + "10L1")
        self.assertEqual(r['seri_no'], '123456789012')
        self.assertEqual(r['skt'], '31.12.2027')
        self.assertEqual(r['parti_no'], 'L1')


class VaryantEslesmeTests(unittest.TestCase):
    def test_ondalik_virgul_ve_bitisik_formulasyon(self):
        self.assertEqual(extract_bku_signature('ALTO 74,8 SG 1 LT')['strength'], '74.8')
        sig = extract_bku_signature('KORTAC 100EC 1LT')
        self.assertEqual((sig['formulation'], sig['strength']), ('EC', '100'))

    def test_guc_ve_formulasyon_cakismasi(self):
        self.assertTrue(signatures_conflict('KORTAC 100 EC 1 LT', 'KORTAC 250 EC (IMAL)'))
        self.assertTrue(signatures_conflict('KORFOSAT 48 SL', 'KORFOSAT 48 SG'))
        self.assertFalse(signatures_conflict('KORTAC 100 EC 1 LT', 'KORTAC 100 EC (IMAL)'))

    def test_marka_kelime_basinda_eslesir(self):
        self.assertTrue(bku_engine.brand_in_text('ALTO', 'Alto 100 SL'))
        self.assertFalse(bku_engine.brand_in_text('ALTO', 'SALTO 100 SL'))
        self.assertTrue(bku_engine.brand_in_text('SİLVAN', 'SILVAN 5 EC'))

    def test_lt_ile_biten_marka_kelimeleri_atilmaz(self):
        words = bku_engine._name_words('VOLT 100 EC 1 LT')
        self.assertIn('VOLT', words)
        self.assertNotIn('1', words)

    def test_olumsuz_ruhsat_sonucu_sureli_onbellek(self):
        bku_engine._PLANT_BKU_RUHSAT_CACHE.clear()
        bku_engine._PLANT_BKU_RUHSAT_NEG_TS.clear()
        calls = []

        def fake_resolve(session, crop, urun):
            calls.append(1)
            return None if len(calls) == 1 else {'bkuNo': '1'}

        with mock.patch.object(bku_engine, 'get_known_bku_route_from_db', return_value=None), \
                mock.patch.object(bku_engine, 'resolve_dynamic_bku_for_crop', side_effect=fake_resolve):
            ok1, _ = bku_engine.is_product_registered_for_crops(None, 'KORTAC 100 EC', ['FINDIK'])
            self.assertFalse(ok1)
            # sure dolmadan tekrar sorulmaz
            ok2, _ = bku_engine.is_product_registered_for_crops(None, 'KORTAC 100 EC', ['FINDIK'])
            self.assertFalse(ok2)
            self.assertEqual(len(calls), 1)
            # sure dolunca yeniden denenir (gecici ag hatasi kalici ret olmaz)
            for k in list(bku_engine._PLANT_BKU_RUHSAT_NEG_TS):
                bku_engine._PLANT_BKU_RUHSAT_NEG_TS[k] = time.time() - bku_engine._RUHSAT_NEGATIVE_TTL_SEC - 1
            ok3, _ = bku_engine.is_product_registered_for_crops(None, 'KORTAC 100 EC', ['FINDIK'])
            self.assertTrue(ok3)
        bku_engine._PLANT_BKU_RUHSAT_CACHE.clear()
        bku_engine._PLANT_BKU_RUHSAT_NEG_TS.clear()


class _Resp:
    def __init__(self, status=200, payload=None, text=None):
        self.status_code = status
        self._payload = payload
        self.text = text if text is not None else str(payload)

    def json(self):
        if self._payload is None:
            raise ValueError('json degil')
        return self._payload


class RecetesizSatisTests(unittest.TestCase):
    def setUp(self):
        fd, self.db = tempfile.mkstemp(suffix='.db')
        os.close(fd)
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            CREATE TABLE satis_arsivi (id INTEGER PRIMARY KEY AUTOINCREMENT, tarih TEXT, urun_adi TEXT, barkod TEXT,
                koli_no TEXT, seri_no TEXT, parti_no TEXT, palet_no TEXT, uretim_tarihi TEXT, skt TEXT, ham_karekod TEXT,
                tekrar_uyari INTEGER, kullanici_adi TEXT, durum TEXT, bayi_kodu TEXT);
            CREATE TABLE cikis_kayitlari (id INTEGER PRIMARY KEY AUTOINCREMENT, ham_karekod TEXT, seri_no TEXT,
                bayi_kodu TEXT, silindi INTEGER DEFAULT 0, silinme_tarihi TEXT, sync_durum TEXT);
            CREATE TABLE ciftciler (id INTEGER PRIMARY KEY AUTOINCREMENT, tc_no TEXT, ad_soyad TEXT, il TEXT,
                telefon TEXT, eklenme_tarihi TEXT, son_islem_tarihi TEXT, kullanici_adi TEXT, UNIQUE(tc_no, kullanici_adi));
        """)
        conn.execute("INSERT INTO cikis_kayitlari (ham_karekod, seri_no, bayi_kodu) VALUES (?, 'ABC123456789', 'bayi_t')", (QR_A,))
        conn.execute("INSERT INTO cikis_kayitlari (ham_karekod, seri_no, bayi_kodu) VALUES (?, 'ABC123456789', 'bayi_diger')", (QR_OTHER_PRODUCT,))
        conn.commit()
        conn.close()

        self.sess = mock.MagicMock()
        row = {'Ürün Adı': 'KORTAC 100 EC 1 LT', 'Gtin Numarası': '08693814003187'}
        self.patches = [
            mock.patch.object(bp, 'DB_PATH', self.db),
            mock.patch.object(bp, 'get_bkst_authenticated_session', return_value=(self.sess, 'gln-guid', 'tok', None)),
            mock.patch.object(bp, 'get_bkst_cache', return_value=(None, {}, {}, {})),
            mock.patch.object(bp, 'resolve_product_from_cache', side_effect=lambda code, *a, **k: row if '08693814003187' in code else None),
            mock.patch.object(bp, 'get_current_active_bayi', return_value=('bayi_t', 'kullanici_t')),
            mock.patch.object(bp, 'read_bkst_credentials', return_value=('bkst_user', '', '', '')),
            mock.patch.object(bp, 'get_system_setting', return_value=''),
            mock.patch.object(bp, 'is_product_registered_for_crops', return_value=(True, 'FINDIK')),
            mock.patch.object(bp, '_tr_norm', bku_engine._tr_norm),
        ]
        for p in self.patches:
            p.start()
        app = Flask(__name__)
        app.secret_key = 'test'
        app.register_blueprint(bp.bkst_bp)
        self.client = app.test_client()
        with self.client.session_transaction() as s:
            s['dealer_logged_in'] = True
            s['active_bayi_kodu'] = 'bayi_t'

    def tearDown(self):
        for p in self.patches:
            p.stop()
        try:
            os.remove(self.db)
        except OSError:
            pass

    def _post(self, karekods=None, **extra):
        body = {'tc_no': '12345678901', 'verification_token': 'v', 'karekods': karekods or [QR_A],
                'parcel_list': 'P1', 'province': 'SAMSUN', 'harmful_choice': dict(HARMFUL), 'ciftci_adi': 'ALI'}
        body.update(extra)
        return self.client.post('/api/bkst/recetesiz_satis', json=body).get_json()

    def _durumlar(self):
        conn = sqlite3.connect(self.db)
        rows = [r[0] for r in conn.execute("SELECT durum FROM satis_arsivi")]
        conn.close()
        return rows

    def test_bakanlik_reddi_rezervasyonu_serbest_birakir(self):
        self.sess.post.return_value = _Resp(200, {'Result': False, 'Data': [{'Message': 'Reddedildi'}]})
        out = self._post()
        self.assertFalse(out['success'])
        self.assertIn('Reddedildi', out['error'])
        self.assertEqual(self._durumlar(), [])
        # urun tekrar satilabilir
        self.sess.post.return_value = _Resp(200, {'Result': True})
        self.assertTrue(self._post()['success'])

    def test_result_false_data_olsa_bile_basari_sayilmaz(self):
        self.sess.post.return_value = _Resp(200, {'Result': False, 'data': {'x': 1}})
        self.assertFalse(self._post()['success'])
        self.assertEqual(self._durumlar(), [])

    def test_json_olmayan_200_yaniti_sahte_basari_degildir(self):
        self.sess.post.return_value = _Resp(200, None, text='<html>Giris</html>')
        out = self._post()
        self.assertFalse(out['success'])
        self.assertEqual(self._durumlar(), [])

    def test_basarili_satis_kesinlesir_ve_cikis_listesinden_duser(self):
        self.sess.post.return_value = _Resp(200, {'Result': True})
        out = self._post()
        self.assertTrue(out['success'])
        self.assertEqual(self._durumlar(), ['RECETESIZ_SATIS_BKST'])
        conn = sqlite3.connect(self.db)
        silinen = dict(conn.execute("SELECT bayi_kodu, silindi FROM cikis_kayitlari").fetchall())
        ciftci_sahip = conn.execute("SELECT kullanici_adi FROM ciftciler").fetchone()[0]
        conn.close()
        self.assertEqual(silinen['bayi_t'], 1)
        self.assertEqual(silinen['bayi_diger'], 0)  # baska bayinin kaydina dokunulmaz
        self.assertEqual(ciftci_sahip, 'kullanici_t')

    def test_ayni_karekod_iki_kez_satilamaz(self):
        self.sess.post.return_value = _Resp(200, {'Result': True})
        self.assertTrue(self._post()['success'])
        self.sess.post.reset_mock()
        out = self._post()
        self.assertFalse(out['success'])
        self.assertIn('TEKRAR SATIŞ', out['error'])
        self.sess.post.assert_not_called()

    def test_istek_icinde_tekrar_eden_karekod_tek_kayit(self):
        self.sess.post.return_value = _Resp(200, {'Result': True})
        self.assertTrue(self._post(karekods=[QR_A, QR_A])['success'])
        self.assertEqual(self._durumlar(), ['RECETESIZ_SATIS_BKST'])

    def test_okuma_zaman_asiminda_rezervasyon_korunur(self):
        self.sess.post.side_effect = requests.exceptions.ReadTimeout('zaman asimi')
        out = self._post()
        self.assertFalse(out['success'])
        self.assertEqual(self._durumlar(), ['REZERVE_SATIS'])
        # yanit gelmeyen satis hemen tekrar gonderilemez
        self.sess.post.side_effect = None
        self.sess.post.return_value = _Resp(200, {'Result': True})
        self.assertIn('TEKRAR SATIŞ', self._post()['error'])

    def test_baglanti_kurulamazsa_rezervasyon_silinir(self):
        self.sess.post.side_effect = requests.exceptions.ConnectTimeout('baglanti')
        out = self._post()
        self.assertFalse(out['success'])
        self.assertEqual(self._durumlar(), [])

    def test_ayni_seri_farkli_gtin_cakismaz(self):
        self.sess.post.return_value = _Resp(200, {'Result': True})
        self.assertTrue(self._post()['success'])
        conn = sqlite3.connect(self.db)
        conn.execute("INSERT INTO satis_arsivi (tarih, urun_adi, barkod, seri_no, ham_karekod, durum, bayi_kodu) "
                     "VALUES ('2020-01-01 00:00:00', 'BASKA', '08690000000001', 'ZZZ1', 'X', 'RECETESIZ_SATIS_BKST', 'bayi_t')")
        conn.commit()
        conn.close()
        # QR_OTHER_PRODUCT serisi ZZZ1, farkli GTIN: engellenmemeli
        out = self._post(karekods=[QR_OTHER_PRODUCT])
        self.assertNotIn('TEKRAR SATIŞ', out.get('error', ''))

    def test_farkli_markalar_marka_gruplarina_bolunur(self):
        def resolver(code, *a, **k):
            if '08693814003187' in code:
                return {'Ürün Adı': 'KORTAC 100 EC 1 LT'}
            return {'Ürün Adı': 'DECIS 2.5 EC'}
        with mock.patch.object(bp, 'resolve_product_from_cache', side_effect=resolver):
            out = self._post(karekods=[QR_A, QR_OTHER_PRODUCT])
        self.assertFalse(out['success'])
        # Farklı markalar reddedilmez: marka grupları dönülür, arayüz aynı SMS ile ayrı bildirimler gönderir
        self.assertTrue(out.get('multi_brand'))
        markalar = sorted(g['marka'] for g in out['brand_groups'])
        self.assertEqual(len(markalar), 2)
        self.assertEqual(sum(len(g['karekods']) for g in out['brand_groups']), 2)
        self.assertEqual(self._durumlar(), [])
        self.sess.post.assert_not_called()

    def test_bayi_oturumdan_cozulemezse_reddedilir(self):
        with mock.patch.object(bp, 'get_current_active_bayi', return_value=('__YETKISIZ__', '')):
            resp = self.client.post('/api/bkst/recetesiz_satis', json={'tc_no': '1', 'karekods': [QR_A]})
        self.assertEqual(resp.status_code, 403)

    def test_il_veya_mahsul_belirlenemezse_uydurma_deger_gonderilmez(self):
        self.sess.post.return_value = _Resp(404, None, text='')
        hc = dict(HARMFUL)
        hc.pop('cksProductName')
        out = self._post(province='', parcel_list='', harmful_choice=hc)
        self.assertFalse(out['success'])
        self.assertEqual(self._durumlar(), [])

    def test_yerel_kesinlestirme_hatasinda_urun_satildi_kalir(self):
        conn = sqlite3.connect(self.db)
        conn.execute("DROP TABLE cikis_kayitlari")
        conn.commit()
        conn.close()
        self.sess.post.return_value = _Resp(200, {'Result': True})
        out = self._post()
        # Bakanlik kabul etti: kullaniciya hata gosterilmez ama uyari verilir, urun tekrar satilamaz
        self.assertTrue(out['success'])
        self.assertEqual(out.get('warning'), 'LOCAL_FINALIZE_FAILED')
        self.assertEqual(self._durumlar(), ['RECETESIZ_SATIS_BKST'])

    def test_hazir_bku_satilan_urunle_uyusmuyorsa_dinamik_cozumlenir(self):
        self.sess.post.return_value = _Resp(200, {'Result': True})
        hc = dict(HARMFUL)
        hc['bkuName'] = 'BASKAILAC 50 SC'
        dyn = {'bkuNo': '387', 'bkuName': 'KORTAC 100 EC', 'zararliNo': '9', 'zararliName': 'Z',
               'activeNo': '1', 'activeName': 'A', 'formNo': '2', 'formName': 'F'}
        with mock.patch.object(bp, 'resolve_dynamic_bku_and_pest', return_value=dyn) as m_dyn:
            out = self._post(harmful_choice=hc)
        self.assertTrue(out['success'])
        m_dyn.assert_called_once()


if __name__ == '__main__':
    unittest.main()
