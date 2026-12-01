import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# BOLUM 4: GS1 KAREKOD AYRISTIRMA, DEPO STOKLARI VE CIKIS LISTESI TESTLERI (22 TEST)
# ==============================================================================
import unittest
import sqlite3
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_mod
from app import (
    app, DB_PATH, LOCAL_SESSION_TOKEN, normalize_qr, parse_gs1_qr,
    extract_gtin, extract_sn, extract_lot, find_koli_column, get_bkst_cache,
    encrypt_credential, set_system_setting
)


class Test04KarekodVeStokCikis(unittest.TestCase):
    """GS1 DataMatrix ayrıştırma, Depo Stokları, 30+ Ürün Çıkış Listesi, Koli Okutma ve İstatistik testleri."""

    def setUp(self):
        self.client = app.test_client()
        self.client.testing = True
        self.test_bayi = "test_bayi_stok"
        self.test_user = "77788899900"
        self.headers = {"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}

        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT OR REPLACE INTO bayiler (bayi_kodu, bayi_adi, gln_no, bkst_kullanici, bkst_sifre, durum, test_modu)
                VALUES (?, 'Test Stok Bayi', '8680007778889', ?, ?, 'AKTIF', 1)
            """, (self.test_bayi, encrypt_credential(self.test_user), encrypt_credential("StokPass123")))

            # Test bayisi için örnek depo stok verileri ekle
            c.execute("DELETE FROM bkst_depo_verileri WHERE kullanici_adi = ?", (self.test_user,))
            for i in range(1, 35):
                qr = f"010869951405555521SNSTOK{i:04d}\x1d17271231\x1d10LOTSTOK01"
                koli = "KOLISTOK-01" if i <= 5 else "KOLISTOK-02"
                c.execute("""
                    INSERT INTO bkst_depo_verileri
                    (gtin, urun_adi, seri_no, parti_no, koli_no, palet_no, uretim_tarihi, skt, tam_karekod, gln, adres_id, kullanici_adi, guncelleme_tarihi)
                    VALUES (?, ?, ?, ?, ?, '', '01.01.2025', '31.12.2027', ?, '8680007778889', '101', ?, datetime('now'))
                """, ("08699514055555", "Test Fungisit 250 EC", f"SNSTOK{i:04d}", "LOTSTOK01", koli, qr, self.test_user))

            c.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu IN (?, 'test_bayi_diger')", (self.test_bayi,))
            conn.commit()

        set_system_setting("bkst_kullanici_adi", encrypt_credential(self.test_user))
        set_system_setting("active_bayi_kodu", self.test_bayi)
        with app_mod._state_lock:
            app_mod._user_cache_map.clear()

        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = self.test_bayi
            sess["bkst_username"] = self.test_user
            sess["dealer_username"] = self.test_user

    def tearDown(self):
        with app_mod._state_lock:
            app_mod._user_cache_map.clear()
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu IN (?, 'test_bayi_diger')", (self.test_bayi,))
            c.execute("DELETE FROM bkst_depo_verileri WHERE kullanici_adi = ?", (self.test_user,))
            c.execute("DELETE FROM bayiler WHERE bayi_kodu = ?", (self.test_bayi,))
            conn.commit()

    def test_01_gs1_fnc1_ayracli_karekod_ayristirma(self):
        """01. FNC1 (\\x1d) ayraçlı GS1 DataMatrix karekodundan GTIN, Seri No, SKT ve Parti No eksiksiz ayrıştırılır."""
        sample_qr = "0108699514012345\x1d219876543210\x1d17261231\x1d10ABC1234"
        parsed = parse_gs1_qr(sample_qr)
        self.assertEqual(parsed.get("gtin"), "08699514012345")
        self.assertEqual(parsed.get("seri_no"), "9876543210")
        self.assertEqual(parsed.get("parti_no"), "ABC1234")
        self.assertIn("2026", str(parsed.get("skt", "")))

    def test_02_gs1_sabit_uzunluklu_karekod_ayristirma(self):
        """02. FNC1 ayracı olmayan standart uzunluklu GS1 karekodları doğru ayrıştırılır."""
        qr = "010869951401234521SN1234567890"
        parsed = parse_gs1_qr(qr)
        self.assertEqual(parsed.get("gtin"), "08699514012345")
        self.assertIsNotNone(parsed.get("seri_no"))

    def test_03_extract_gtin_sn_lot_yardimci_fonksiyonlari(self):
        """03. extract_gtin, extract_sn ve extract_lot fonksiyonları doğru alanları döndürür."""
        qr = "0108699514012345\x1d21SN778899\x1d17280630\x1d10PARTI99"
        self.assertEqual(extract_gtin(qr), "08699514012345")
        self.assertEqual(extract_sn(qr), "SN778899")
        self.assertEqual(extract_lot(qr), "PARTI99")

    def test_04_normalize_qr_kontrol_karakterleri_ve_bosluk_temizligi(self):
        """04. normalize_qr baştaki/sondaki boşlukları, \\r\\n ve kontrol karakterlerini temizler."""
        raw = "  \x1d010869951401234521SN998877\r\n "
        norm = normalize_qr(raw)
        self.assertTrue(norm.startswith("0108699514012345"))
        self.assertNotIn("\r", norm)
        self.assertNotIn("\n", norm)
        self.assertIn("SN998877", norm)

    def test_05_find_koli_column_sutun_adi_tespiti(self):
        """05. find_koli_column farklı Excel başlıklarından Koli/Paket/Palet sütununu bulur."""
        self.assertEqual(find_koli_column(["Ürün Adı", "Koli Numarası", "GTIN"]), "Koli Numarası")
        self.assertEqual(find_koli_column(["Ürün Adı", "Paket No"]), "Paket No")
        self.assertEqual(find_koli_column(["Ürün Adı", "Palet Kodu"]), "Palet Kodu")
        self.assertIsNone(find_koli_column(["Ürün Adı", "GTIN"]))

    def test_06_tekil_karekod_okutma_cikis_listesine_ekler(self):
        """06. /api/cikis/okut uç noktası okutulan karekodu veritabanına ve çıkış listesine ekler."""
        qr = "010869951405555521SNSTOK0001\x1d17271231\x1d10LOTSTOK01"
        res = self.client.post("/api/cikis/okut", json={"barkod": qr}, headers=self.headers)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"))

    def test_07_mukerrer_karekod_okutma_uyari_verir_ve_cift_kayit_olusturmaz(self):
        """07. Aynı karekod ikinci kez okutulduğunda mükerrer kayıt oluşmaz."""
        qr = "010869951405555521SNSTOK0002\x1d17271231\x1d10LOTSTOK01"
        self.client.post("/api/cikis/okut", json={"barkod": qr}, headers=self.headers)
        self.client.post("/api/cikis/okut", json={"barkod": qr}, headers=self.headers)

        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            cnt = conn.execute(
                "SELECT COUNT(*) FROM cikis_kayitlari WHERE bayi_kodu = ? AND seri_no = 'SNSTOK0002' AND COALESCE(silindi,0)=0",
                (self.test_bayi,)
            ).fetchone()[0]
            self.assertEqual(cnt, 1)

    def test_08_koli_numarasi_okutma_kolideki_tum_urunleri_ekler(self):
        """08. Koli numarası (KOLISTOK-01) okutulduğunda kolideki 5 ürünün tamamı tek seferde çıkış listesine eklenir."""
        res = self.client.post("/api/cikis/okut", json={"barkod": "KOLISTOK-01"}, headers=self.headers)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"))

        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            cnt = conn.execute(
                "SELECT COUNT(*) FROM cikis_kayitlari WHERE bayi_kodu = ? AND koli_no = 'KOLISTOK-01' AND COALESCE(silindi,0)=0",
                (self.test_bayi,)
            ).fetchone()[0]
            self.assertEqual(cnt, 5)

    def test_09_toplu_karekod_ekleme_ve_30_urun_listeleme_dogrulamasi(self):
        """09. Çıkış listesine 30 adet ürün eklendiğinde /api/cikis/listesi 30 ürünün tamamını eksiksiz listeler."""
        items_30 = [
            f"010869951405555521SNSTOK{i:04d}\x1d17271231\x1d10LOTSTOK01"
            for i in range(1, 31)
        ]
        res_add = self.client.post("/api/cikis/toplu_ekle", json={"items": items_30}, headers=self.headers)
        self.assertEqual(res_add.status_code, 200)
        self.assertTrue(res_add.get_json().get("success"))

        res_list = self.client.get("/api/cikis/listesi", headers=self.headers)
        self.assertEqual(res_list.status_code, 200)
        list_data = res_list.get_json()
        self.assertTrue(list_data.get("success"))
        kayitlar = list_data.get("kayitlar", [])
        self.assertEqual(len(kayitlar), 30, f"Çıkış listesinde 30 ürün olmalıydı, {len(kayitlar)} döndü!")

    def test_10_gruplanmis_urunler_apisi_dogru_adet_doner(self):
        """10. /api/cikis/gruplanmis_urunler uç noktası çıkış listesindeki ürünleri gruplayarak döndürür."""
        self.test_09_toplu_karekod_ekleme_ve_30_urun_listeleme_dogrulamasi()
        res = self.client.get("/api/cikis/gruplanmis_urunler", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"))
        self.assertGreaterEqual(len(data.get("gruplar", [])), 1)
        self.assertEqual(data.get("toplam_kayit"), 30)

    def test_11_tekil_cikis_kaydi_silme_id_ile(self):
        """11. /api/cikis/sil/<id> uç noktası belirtilen kaydı çıkış listesinden siler."""
        qr = "010869951405555521SNSTOK0001\x1d17271231\x1d10LOTSTOK01"
        self.client.post("/api/cikis/okut", json={"barkod": qr}, headers=self.headers)
        res_list = self.client.get("/api/cikis/listesi", headers=self.headers).get_json()
        kayit_id = res_list["kayitlar"][0]["id"]

        res_del = self.client.delete(f"/api/cikis/sil/{kayit_id}", headers=self.headers)
        self.assertEqual(res_del.status_code, 200)
        self.assertTrue(res_del.get_json().get("success"))

    def test_12_ham_karekod_ile_cikis_kaydi_silme(self):
        """12. /api/cikis/sil_by_hk uç noktası ham karekod ile kaydı siler."""
        qr = "010869951405555521SNSTOK0003\x1d17271231\x1d10LOTSTOK01"
        self.client.post("/api/cikis/okut", json={"barkod": qr}, headers=self.headers)
        res_list = self.client.get("/api/cikis/listesi", headers=self.headers).get_json()
        hk = res_list["kayitlar"][0]["ham_karekod"]

        res_del = self.client.post("/api/cikis/sil_by_hk", json={"ham_karekod": hk}, headers=self.headers)
        self.assertEqual(res_del.status_code, 200)
        self.assertTrue(res_del.get_json().get("success"))

    def test_13_cikis_listesi_tamamen_temizleme_sadece_aktif_bayiyi_etkiler(self):
        """13. /api/cikis/temizle aktif bayinin çıkış listesini sıfırlar, başka bayinin verisine dokunmaz."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("""
                INSERT INTO cikis_kayitlari (bayi_kodu, urun_adi, ham_karekod, tarih, silindi)
                VALUES ('test_bayi_diger', 'Diğer Bayi Ürünü', '010869951408888821SNDIGER01', datetime('now'), 0)
            """)
            conn.commit()

        qr = "010869951405555521SNSTOK0004\x1d17271231\x1d10LOTSTOK01"
        self.client.post("/api/cikis/okut", json={"barkod": qr}, headers=self.headers)
        res_clr = self.client.post("/api/cikis/temizle", headers=self.headers)
        self.assertEqual(res_clr.status_code, 200)
        self.assertTrue(res_clr.get_json().get("success"))

        res_list = self.client.get("/api/cikis/listesi", headers=self.headers).get_json()
        self.assertEqual(len(res_list.get("kayitlar", [])), 0)

        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            diger_cnt = conn.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE bayi_kodu = 'test_bayi_diger' AND COALESCE(silindi,0)=0").fetchone()[0]
            self.assertEqual(diger_cnt, 1)

    def test_14_cikis_listesi_excel_indirme_apisi(self):
        """14. /api/cikis/indir uç noktası çıkış listesini Excel/TXT olarak indirilebilir akış döner."""
        qr = "010869951405555521SNSTOK0005\x1d17271231\x1d10LOTSTOK01"
        self.client.post("/api/cikis/okut", json={"barkod": qr}, headers=self.headers)
        res = self.client.get("/api/cikis/indir", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        self.assertGreater(len(res.data), 10)

    def test_15_depo_stoklari_apisi_bayi_stoklarini_listeler(self):
        """15. /api/depo_stoklari uç noktası aktif bayinin 34 adet depo stok verisini döndürür."""
        res = self.client.get("/api/depo_stoklari", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"))
        self.assertEqual(len(data.get("products", [])), 34)

    def test_16_get_bkst_cache_bellek_ve_sozluk_yapisi(self):
        """16. get_bkst_cache() DataFrame, qr_dict, gtin_dict ve koli_dict nesnelerini doğru üretir."""
        df, qr_dict, gtin_dict, koli_dict = get_bkst_cache()
        self.assertIsNotNone(df)
        self.assertIn("08699514055555", gtin_dict)
        self.assertIn("KOLISTOK-01", koli_dict)
        self.assertEqual(len(koli_dict["KOLISTOK-01"]), 5)

    def test_17_parti_numarasi_tekil_urun_olarak_toplu_cikisa_eklenmez(self):
        """17. Parti numarası (LOTSTOK01) yanlışlıkla tekil karekod gibi gönderilirse çıkışa eklenmez."""
        res = self.client.post("/api/cikis/toplu_ekle", json={"items": ["LOTSTOK01"]}, headers=self.headers)
        self.assertEqual(res.status_code, 200)
        res_list = self.client.get("/api/cikis/listesi", headers=self.headers).get_json()
        self.assertEqual(len(res_list.get("kayitlar", [])), 0)

    def test_18_gtin_numarasi_tekil_urun_olarak_toplu_cikisa_eklenmez(self):
        """18. Sadece 14 haneli GTIN (08699514055555) tekil karekod gibi gönderilirse çıkışa eklenmez."""
        res = self.client.post("/api/cikis/toplu_ekle", json={"items": ["08699514055555"]}, headers=self.headers)
        self.assertEqual(res.status_code, 200)
        res_list = self.client.get("/api/cikis/listesi", headers=self.headers).get_json()
        self.assertEqual(len(res_list.get("kayitlar", [])), 0)

    def test_19_istatistikler_ozet_apisi_kpi_verilerini_doner(self):
        """19. /api/istatistikler/ozet uç noktası toplam_cikis ve tekil_urun_sayisi KPI metriklerini döner."""
        res = self.client.get("/api/istatistikler/ozet", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"))
        self.assertIn("kpi", data)
        self.assertIn("toplam_cikis", data["kpi"])
        self.assertIn("tekil_urun_sayisi", data["kpi"])

    def test_20_istatistikler_excel_indirme_apisi(self):
        """20. /api/istatistikler/excel_indir uç noktası GS1 FNC1 karakterleri içerse bile geçerli bir .xlsx dosyası üretir."""
        res = self.client.get("/api/istatistikler/excel_indir", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data.startswith(b"PK\x03\x04"))

    def test_21_depo_kabul_gelen_listesi_apisi_kontrollu_yanit_verir(self):
        """21. /api/depo_kabul/gelen_listesi uç noktası 500 çökmesi olmadan JSON yanıt döndürür."""
        res = self.client.post("/api/depo_kabul/gelen_listesi", json={}, headers=self.headers)
        self.assertIn(res.status_code, (200, 400, 502, 503))
        data = res.get_json()
        self.assertIsInstance(data, dict)

    def test_22_coklu_bayi_cikis_listesi_izolasyonu(self):
        """22. Bir bayinin çıkış listesi sorgusu asla başka bir bayinin okuttuğu ürünleri döndürmez."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            conn.execute("""
                INSERT INTO cikis_kayitlari (bayi_kodu, urun_adi, ham_karekod, tarih, silindi)
                VALUES ('test_bayi_diger', 'İzole Ürün', '010869951407777721SNIZOLE01', datetime('now'), 0)
            """)
            conn.commit()

        res = self.client.get("/api/cikis/listesi", headers=self.headers).get_json()
        barkodlar = [k.get("ham_karekod") for k in res.get("kayitlar", [])]
        self.assertNotIn("010869951407777721SNIZOLE01", barkodlar)


if __name__ == "__main__":
    unittest.main()
