import unittest
import json
import sqlite3
import time
from app import create_app
from core.constants import DEFAULT_DB_PATH
from core.crypto import encrypt_credential, decrypt_credential, generate_admin_token

class TestKayitOlVeGiris(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.test_tc = f"999{int(time.time()) % 100000000:08d}"
        self.admin_token = generate_admin_token('admin')

    def tearDown(self):
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            conn.execute("DELETE FROM bayiler WHERE telefon = '05551234567' OR bkst_kullanici = ?", (encrypt_credential(self.test_tc),))
            conn.execute("DELETE FROM sistem_bildirimleri WHERE tc_no = ?", (self.test_tc,))
            conn.commit()

    def test_01_kayit_ol_validations(self):
        # 1. Eksik onay
        res = self.client.post('/api/system/kayit_ol', json={
            'tc': self.test_tc,
            'sifre': 'TestPass123',
            'ad_soyad': 'Test Yetkili',
            'bayi_adi': 'Test Bayi Ltd',
            'telefon': '05551234567',
            'aydinlatma_onay': False,
            'sorumluluk_onay': True
        })
        self.assertEqual(res.status_code, 400)
        data = res.get_json()
        self.assertFalse(data.get('success'))

        # 2. Eksik alan
        res = self.client.post('/api/system/kayit_ol', json={
            'tc': '',
            'sifre': 'TestPass123',
            'ad_soyad': 'Test Yetkili',
            'bayi_adi': 'Test Bayi Ltd',
            'telefon': '05551234567',
            'aydinlatma_onay': True,
            'sorumluluk_onay': True
        })
        self.assertEqual(res.status_code, 400)

    def test_02_kayit_ol_and_admin_approval_cycle(self):
        # 1. Kayıt başvurusu yap
        res = self.client.post('/api/system/kayit_ol', json={
            'tc': self.test_tc,
            'sifre': 'TestPass123',
            'ad_soyad': 'Ahmet Yetkili',
            'bayi_adi': 'Ahmet Tarım Ltd',
            'telefon': '05551234567',
            'aydinlatma_onay': True,
            'sorumluluk_onay': True
        })
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json().get('success'))

        # 2. DB'de ONAY_BEKLIYOR ve BAYI_BASVURUSU olduğunu doğrula
        nid = None
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            c = conn.cursor()
            b = c.execute("SELECT durum, telefon, yetkili_kisi FROM bayiler WHERE telefon = '05551234567'").fetchone()
            self.assertIsNotNone(b)
            self.assertEqual(b[0], 'ONAY_BEKLIYOR')
            self.assertEqual(b[1], '05551234567')
            self.assertEqual(b[2], 'Ahmet Yetkili')

            n = c.execute("SELECT id, tur FROM sistem_bildirimleri WHERE tc_no = ?", (self.test_tc,)).fetchone()
            self.assertIsNotNone(n)
            self.assertEqual(n[1], 'BAYI_BASVURUSU')
            nid = n[0]

        # 3. Giriş denemesi -> Onay beklediği için engellenmeli (403)
        login_res = self.client.post('/api/system/login', json={
            'username': self.test_tc,
            'password': 'TestPass123'
        })
        self.assertEqual(login_res.status_code, 403)

        # 4. Admin bildirimi onaylasın
        with self.client.session_transaction() as sess:
            sess['is_admin'] = True
            sess['admin_user'] = 'admin'

        appr_res = self.client.post(f'/api/admin/bildirim/{nid}/onayla', headers={
            'Authorization': f'Bearer {self.admin_token}',
            'X-Admin-Token': self.admin_token
        })
        self.assertEqual(appr_res.status_code, 200)
        self.assertTrue(appr_res.get_json().get('success'))

        # 5. DB'de durum AKTIF oldu mu?
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            c = conn.cursor()
            b = c.execute("SELECT durum FROM bayiler WHERE telefon = '05551234567'").fetchone()
            self.assertEqual(b[0], 'AKTIF')

    def test_03_kayitsiz_kullanici_login_denemesi_basarisiz(self):
        # Sistemde hiç olmayan kullanıcı ile giriş denemesi -> 401 dönmeli ve otomatik kayıt OLUŞMAMALI
        random_tc = f"888{int(time.time()) % 100000000:08d}"
        res = self.client.post('/api/system/login', json={
            'username': random_tc,
            'password': 'RandomPassword'
        })
        self.assertEqual(res.status_code, 401)
        data = res.get_json()
        self.assertFalse(data.get('success'))
        self.assertIn('Kayıt Ol', data.get('error', ''))

        # Otomatik kayıt oluşmadığından emin ol
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            c = conn.cursor()
            b = c.execute("SELECT id FROM bayiler WHERE bayi_kodu = ? OR bkst_kullanici = ?", (random_tc, random_tc)).fetchone()
            self.assertIsNone(b)

if __name__ == '__main__':
    unittest.main()
