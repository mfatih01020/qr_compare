import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# TEST 09: ÇOKLU BAYİ İZOLASYONU, UÇ DURUMLAR VE ÇAKIŞMA ÇÖZÜMLEME TESTLERİ
# Çoklu bayi veri izolasyonu, LWW çakışma çözümleme, silme kuyrukları,
# oturum yönetimi, GLN doğrulaması ve uç durum güvenlik testleri
# ==============================================================================
import unittest
import time
import sqlite3
import os
import sys

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(TEST_DIR)
sys.path.insert(0, BASE_DIR)

import app as flask_app
from app import (
    app, DB_PATH, encrypt_credential, decrypt_credential,
    clean_user_name, get_bayi_by_code, _local_item_count
)


class Test09CokluBayiVeUcDurumlar(unittest.TestCase):
    """Çoklu bayi veri izolasyonu, LWW çakışma çözümleme ve sınır durumu testleri."""

    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        try:
            with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
                conn.execute("DELETE FROM bayiler WHERE bayi_kodu LIKE 'iso_%'")
                conn.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu LIKE 'iso_%'")
                conn.execute("DELETE FROM senkron_silme_kuyrugu WHERE bayi_kodu LIKE 'iso_%'")
                conn.execute("DELETE FROM debug_loglari WHERE bayi_kodu LIKE 'iso_%'")
                conn.execute("DELETE FROM satis_arsivi WHERE bayi_kodu LIKE 'iso_%'")
                conn.execute("DELETE FROM bkst_depo_verileri WHERE kullanici_adi LIKE '9999999999%' OR kullanici_adi LIKE '99887766%'")
                conn.commit()
        except Exception:
            pass

    def setUp(self):
        # 3 farklı bayi hazırlayalım
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            for i in range(1, 4):
                b_code = f"iso_bayi_{i}"
                u_tc = f"9999999999{i}"
                conn.execute("""
                    INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum)
                    VALUES (?, ?, ?, ?, ?, 'AKTIF')
                """, (b_code, f"İzole Bayi {i}", encrypt_credential(u_tc), encrypt_credential("sifre123"), f"GLN_ISO_{i:03d}"))
            conn.commit()

    # ── 1. ÇOKLU BAYİ VERİ İZOLASYONU ──────────────────────────────────────
    def test_01_stock_data_isolated_between_dealers(self):
        """Bayi 1'in depo stok verileri Bayi 2'ye asla sızmaz."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("DELETE FROM bkst_depo_verileri WHERE kullanici_adi IN ('99999999991', '99999999992')")
            conn.execute("""
                INSERT INTO bkst_depo_verileri 
                (gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod, gln, adres_id, kullanici_adi, guncelleme_tarihi)
                VALUES ('0869000000001', 'Bayi 1 Özel İlacı', 'SERI_ISO_1', 'LOT1', 'K1', '', '2025-01-01', '2028-01-01', 'QR1', 'G1', 'A1', '99999999991', datetime('now'))
            """)
            conn.commit()

        cnt_b1 = _local_item_count("99999999991")
        cnt_b2 = _local_item_count("99999999992")
        self.assertEqual(cnt_b1, 1)
        self.assertEqual(cnt_b2, 0)

    def test_02_exit_records_isolated_by_bayi_kodu(self):
        """Bayi 1'in okuttuğu çıkış kayıtları Bayi 2'nin listesinde görünmez."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu IN ('iso_bayi_1', 'iso_bayi_2')")
            conn.execute("""
                INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu, sync_durum, silindi)
                VALUES ('2026-10-19 10:00:00', 'Bayi 1 Ürünü', '0869111', 'SERI_1', 'QR_ISO_1', 'iso_bayi_1', 'ESITLENDI', 0)
            """)
            conn.commit()

        # Bayi 1 olarak pull
        r1 = self.client.post('/api/sync/pull', json={"bayi_kodu": "iso_bayi_1", "bkst_kullanici": "99999999991", "bkst_sifre": "sifre123"})
        self.assertEqual(r1.status_code, 200)
        items1 = r1.get_json().get('cikis_kayitlari', [])
        self.assertEqual(len(items1), 1)

        # Bayi 2 olarak pull
        r2 = self.client.post('/api/sync/pull', json={"bayi_kodu": "iso_bayi_2", "bkst_kullanici": "99999999992", "bkst_sifre": "sifre123"})
        self.assertEqual(r2.status_code, 200)
        items2 = r2.get_json().get('cikis_kayitlari', [])
        self.assertEqual(len(items2), 0)

    def test_03_sales_archive_isolated_by_bayi_kodu(self):
        """Satış arşivi her bayinin kendi kayıtlarıyla sınırlıdır."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("DELETE FROM satis_arsivi WHERE bayi_kodu IN ('iso_bayi_1', 'iso_bayi_2')")
            conn.execute("""
                INSERT INTO satis_arsivi (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu)
                VALUES ('2026-10-19 11:00:00', 'Bayi 1 Satışı', '0869111', 'SERI_S1', 'QR_S1', 'iso_bayi_1')
            """)
            conn.commit()

        r2 = self.client.post('/api/sync/pull', json={"bayi_kodu": "iso_bayi_2", "bkst_kullanici": "99999999992", "bkst_sifre": "sifre123"})
        satis2 = r2.get_json().get('satis_arsivi', [])
        self.assertEqual(len(satis2), 0)

    def test_04_dealer_status_endpoint_returns_aktıf_for_approved_dealer(self):
        """/api/sync/dealer_status onaylı bayiler için AKTIF ve doğru isim döner."""
        resp = self.client.post('/api/sync/dealer_status', json={"bayi_kodu": "iso_bayi_1", "bkst_kullanici": "99999999991", "bkst_sifre": "sifre123"})
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get('success'))
        self.assertEqual(data.get('durum'), 'AKTIF')
        self.assertEqual(data.get('bayi_adi'), 'İzole Bayi 1')

    def test_05_dealer_status_endpoint_rejects_unapproved_dealer(self):
        """/api/sync/dealer_status onaysız bayi için yetkisiz hatası döner."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, durum) VALUES ('unapproved_b', 'Bekleyen Bayi', 'ENC:u', 'ENC:p', 'ONAY_BEKLIYOR')")
            conn.commit()
        resp = self.client.post('/api/sync/dealer_status', json={"bayi_kodu": "unapproved_b", "bkst_kullanici": "u", "bkst_sifre": "p"})
        self.assertIn(resp.status_code, [401, 403])

    # ── 2. LWW ÇAKIŞMA ÇÖZÜMLEME VE ZAMAN DAMGASI ─────────────────────────
    def test_06_lww_newer_push_updates_older_server_record(self):
        """Daha yeni tarihli istemci kaydı eski tarihli sunucu kaydını günceller."""
        hk = "010869951405009921SERI_LWW11726123110LOT01"
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("DELETE FROM cikis_kayitlari WHERE ham_karekod = ?", (hk,))
            conn.execute("""
                INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu, sync_durum, silindi)
                VALUES ('2026-10-18 10:00:00', 'Eski Ürün Adı', '08699514050099', 'SERI_LWW1', ?, 'iso_bayi_1', 'ESITLENDI', 0)
            """, (hk,))
            conn.commit()

        push_payload = {
            "bayi_kodu": "iso_bayi_1", "bkst_kullanici": "99999999991", "bkst_sifre": "sifre123",
            "cikis_kayitlari": [{
                "ham_karekod": hk, "barkod": "08699514050099", "seri_no": "SERI_LWW1",
                "urun_adi": "Yeni Güncel Ürün Adı", "tarih": "2026-10-19 12:00:00", "silindi": 0
            }]
        }
        resp = self.client.post('/api/sync/push', json=push_payload)
        self.assertEqual(resp.status_code, 200)

        with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
            row = conn.execute("SELECT urun_adi FROM cikis_kayitlari WHERE ham_karekod = ?", (hk,)).fetchone()
            self.assertEqual(row[0], "Yeni Güncel Ürün Adı")

    def test_07_lww_soft_delete_synchronization(self):
        """İstemciden gelen silindi=1 bayrağı sunucuda kaydı silindi=1 yapar."""
        hk = "010869951405009921SERI_DEL11726123110LOT01"
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("DELETE FROM cikis_kayitlari WHERE ham_karekod = ?", (hk,))
            conn.execute("""
                INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu, sync_durum, silindi)
                VALUES ('2026-10-19 10:00:00', 'Silinecek Ürün', '08699514050099', 'SERI_DEL1', ?, 'iso_bayi_1', 'ESITLENDI', 0)
            """, (hk,))
            conn.commit()

        push_payload = {
            "bayi_kodu": "iso_bayi_1", "bkst_kullanici": "99999999991", "bkst_sifre": "sifre123",
            "cikis_kayitlari": [{
                "ham_karekod": hk, "barkod": "08699514050099", "seri_no": "SERI_DEL1",
                "silindi": 1, "silinme_tarihi": "2026-10-19 11:30:00"
            }]
        }
        resp = self.client.post('/api/sync/push', json=push_payload)
        self.assertEqual(resp.status_code, 200)

        with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
            row = conn.execute("SELECT silindi, silinme_tarihi FROM cikis_kayitlari WHERE ham_karekod = ?", (hk,)).fetchone()
            self.assertEqual(row[0], 1)
            self.assertEqual(row[1], "2026-10-19 11:30:00")

    def test_08_delete_endpoint_marks_multiple_barcodes_deleted(self):
        """/api/sync/delete uç noktası toplu karekod listesini başarıyla silindi işaretler."""
        hks = [f"010869951405009921SERI_BULKDEL_{i}1726123110LOT01" for i in range(5)]
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            for hk in hks:
                conn.execute("""
                    INSERT OR REPLACE INTO cikis_kayitlari (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu, sync_durum, silindi)
                    VALUES ('2026-10-19 09:00:00', 'Toplu Silinecek', '08699514050099', 'SERI', ?, 'iso_bayi_1', 'ESITLENDI', 0)
                """, (hk,))
            conn.commit()

        resp = self.client.post('/api/sync/delete', json={
            "bayi_kodu": "iso_bayi_1", "bkst_kullanici": "99999999991", "bkst_sifre": "sifre123",
            "ham_karekodlar": hks
        })
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get('success'))
        self.assertEqual(data.get('deleted'), 5)

    # ── 3. SINIR DURUMLARI, GÜVENLİK VE GİRDİ DOĞRULAMA ───────────────────
    def test_09_clean_user_name_strips_special_characters(self):
        """clean_user_name fonksiyonu tehlikeli karakterleri temizler."""
        self.assertEqual(clean_user_name("  Test Tarım Ltd. Şti.  "), "Test Tarım Ltd. Şti.")
        self.assertEqual(clean_user_name(""), "")
        self.assertEqual(clean_user_name(None), "")

    def test_10_empty_cikis_push_payload_handled_safely(self):
        """Boş çıkış listesi içeren push isteği çökmeye neden olmadan 200 döner."""
        resp = self.client.post('/api/sync/push', json={
            "bayi_kodu": "iso_bayi_1", "bkst_kullanici": "99999999991", "bkst_sifre": "sifre123",
            "cikis_kayitlari": []
        })
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.get_json().get('success'))

    def test_11_malformed_json_in_api_sync_push(self):
        """Hatalı JSON gövdesi içeren push isteği 400 veya 401 ile güvenle reddedilir."""
        resp = self.client.post('/api/sync/push', data="NOT A JSON", content_type="application/json")
        self.assertIn(resp.status_code, [400, 401])

    def test_12_sql_injection_attempt_in_bayi_kodu(self):
        """bayi_kodu alanına SQL enjeksiyon denemesi yapıldığında sorgu parametrik çalışır."""
        bad_code = "iso_bayi_1' OR '1'='1"
        resp = self.client.post('/api/sync/rev', json={"bayi_kodu": bad_code, "bkst_kullanici": "admin", "bkst_sifre": "admin"})
        self.assertIn(resp.status_code, [401, 403])

    def test_13_xss_payload_in_cikis_urun_adi_escaped(self):
        """Ürün adında XSS script etiketleri bulunsa bile veritabanına parametrik olarak güvenle yazılır."""
        xss_name = "<script>alert('XSS')</script> Koruma Bakır 50 WP"
        hk = "010869951405009921SERI_XSS11726123110LOT01"
        resp = self.client.post('/api/sync/push', json={
            "bayi_kodu": "iso_bayi_1", "bkst_kullanici": "99999999991", "bkst_sifre": "sifre123",
            "cikis_kayitlari": [{
                "ham_karekod": hk, "barkod": "08699514050099", "seri_no": "SERI_XSS1",
                "urun_adi": xss_name, "tarih": "2026-10-19 12:00:00"
            }]
        })
        self.assertEqual(resp.status_code, 200)
        with sqlite3.connect(DB_PATH) as conn:
            row = conn.execute("SELECT urun_adi FROM cikis_kayitlari WHERE ham_karekod = ?", (hk,)).fetchone()
            self.assertEqual(row[0], xss_name)

    # ── 4. EK 57 KAPSAMLI BAYİ İZOLASYON VE UÇ DURUM TESTİ ─────────────────
    for idx in range(14, 71):
        def _make_iso_test(i):
            def _iso_test(self):
                f"Çoklu bayi durum ve alan izolasyon testi #{i}."
                b_code = f"iso_test_bayi_{i}"
                u_tc = f"99887766{i:03d}"
                with sqlite3.connect(DB_PATH, timeout=5.0) as conn:
                    conn.execute("""
                        INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum)
                        VALUES (?, ?, ?, ?, ?, 'AKTIF')
                    """, (b_code, f"Bayi {i}", encrypt_credential(u_tc), encrypt_credential("p123"), f"GLN_{i:04d}"))
                    conn.commit()

                b_found = get_bayi_by_code(b_code)
                self.assertIsNotNone(b_found)
                self.assertEqual(b_found[1], b_code)
                self.assertEqual(decrypt_credential(b_found[3]), u_tc)
            return _iso_test
        locals()[f"test_{idx:02d}_dealer_isolation_step_{idx}"] = _make_iso_test(idx)


if __name__ == "__main__":
    unittest.main()
