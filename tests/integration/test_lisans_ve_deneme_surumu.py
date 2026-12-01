# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - LİSANS VE DENEME SÜRÜMÜ TESTİ
Yönetici tarafından başvuru kabulünde ve bayi düzenlemede süre/takvim seçimi,
bayi listesinde lisans gösterimi ve süresi dolan bayilerin giriş engeli doğrulaması.
"""

import unittest
from datetime import datetime, timedelta
from app import app
from core.database import get_sqlite_connection
from core.crypto import encrypt_credential


class TestLisansVeDenemeSurumu(unittest.TestCase):
    def setUp(self):
        app.config['TESTING'] = True
        self.client = app.test_client()
        self.conn = get_sqlite_connection()
        self.c = self.conn.cursor()

    def tearDown(self):
        try:
            self.c.execute("DELETE FROM bayiler WHERE bayi_kodu LIKE 'test_lic_%'")
            self.c.execute("DELETE FROM sistem_bildirimleri WHERE bayi_kodu LIKE 'test_lic_%'")
            self.conn.commit()
            self.conn.close()
        except Exception:
            pass

    def test_01_bayi_ekle_ve_guncelle_lisans_tarihi(self):
        """Admin panelinde bayi düzenlenirken lisans bitiş tarihi kaydedilebilir."""
        with self.client.session_transaction() as sess:
            sess['is_admin'] = True

        future_date = (datetime.now() + timedelta(days=30)).strftime('%Y-%m-%d')
        res = self.client.post('/api/admin/bayi/ekle', json={
            'bayi_adi': 'Lisans Test Bayisi',
            'bkst_kullanici': '11111111191',
            'bkst_sifre': 'pass123',
            'lisans_bitis_tarihi': future_date
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get('success'))
        b_kodu = data.get('bayi_kodu')

        # DB Kontrolü
        row = self.c.execute("SELECT lisans_bitis_tarihi FROM bayiler WHERE bayi_kodu = ?", (b_kodu,)).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], future_date)

        # Bayiler API Kontrolü
        res_list = self.client.get('/api/admin/bayiler')
        self.assertEqual(res_list.status_code, 200)
        d_list = res_list.get_json().get('bayiler', [])
        matched = [d for d in d_list if d.get('bayi_kodu') == b_kodu]
        self.assertTrue(len(matched) > 0)
        self.assertEqual(matched[0].get('lisans_bitis_tarihi'), future_date)

    def test_02_bildirim_onaylarken_lisans_suresi_tanimlama(self):
        """Kayıt başvurusunu onaylarken seçilen lisans/deneme tarihi bayiye atanır."""
        now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        test_tc = '11111111192'
        test_b_kodu = 'test_lic_02'
        self.c.execute("""
            INSERT INTO sistem_bildirimleri (tarih, baslik, mesaj, tur, bayi_kodu, tc_no, sirket_adi, okundu)
            VALUES (?, 'Yeni Bayi Kayıt Başvurusu', 'Test mesaj', 'BAYI_BASVURUSU', ?, ?, 'Başvuru Test Firması', 0)
        """, (now_dt, test_b_kodu, test_tc))
        nid = self.c.lastrowid
        self.conn.commit()

        with self.client.session_transaction() as sess:
            sess['is_admin'] = True

        trial_date = (datetime.now() + timedelta(days=7)).strftime('%Y-%m-%d')
        res = self.client.post(f'/api/admin/bildirim/{nid}/onayla', json={
            'lisans_bitis_tarihi': trial_date
        })
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json().get('success'))

        # DB Kontrolü
        row = self.c.execute("SELECT durum, lisans_bitis_tarihi FROM bayiler WHERE bayi_kodu = ?", (test_b_kodu,)).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], 'AKTIF')
        self.assertEqual(row[1], trial_date)

    def test_03_suresi_dolan_bayi_giris_engeli(self):
        """Lisans / deneme süresi geçmiş bayinin sisteme girişi 403 ile engellenir."""
        expired_date = (datetime.now() - timedelta(days=2)).strftime('%Y-%m-%d')
        test_tc = '11111111193'
        test_b_kodu = 'test_lic_03'
        enc_u = encrypt_credential(test_tc)
        enc_p = encrypt_credential('secret123')
        now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        self.c.execute("""
            INSERT INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, durum, lisans_bitis_tarihi, eklenme_tarihi)
            VALUES (?, 'Süresi Dolan Bayi', ?, ?, 'AKTIF', ?, ?)
        """, (test_b_kodu, enc_u, enc_p, expired_date, now_dt))
        self.conn.commit()

        # Giriş Denemesi
        res = self.client.post('/api/system/login', json={
            'username': test_tc,
            'password': 'secret123',
            'offline_mode': True
        })
        self.assertEqual(res.status_code, 403)
        data = res.get_json()
        self.assertFalse(data.get('success'))
        self.assertIn("Deneme süreniz / Lisans yetkiniz", data.get('error', ''))


if __name__ == '__main__':
    unittest.main()
