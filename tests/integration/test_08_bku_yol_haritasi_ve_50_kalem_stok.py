import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# TEST 08: BKU YOL HARİTASI, 18-19 VE 50-60 KALEM İLAÇ ENTEGRASYON TESTLERİ
# Bayi stoklarındaki ilaçların tespit edilmesi, akıllı yol haritası rotalama,
# mahsul / zararlı / dozaj eşleştirme motoru ve bellek optimizasyonu testleri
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
    app, DB_PATH, _tr_norm, _extract_brands_from_product_names,
    get_local_inventory_brands, _get_bku_rehber_rows, _merge_bku_rehber_rows,
    get_known_bku_route_from_db, get_sub_plants_for_crop,
    get_known_pests_from_db, _SMART_ROUTING_RAM_CACHE, _PLANT_BKU_RUHSAT_CACHE
)


class Test08BkuYolHaritasiVe50KalemStok(unittest.TestCase):
    """BKU Akıllı Yol Haritası, 18-19 ve 50-60 kalem ilaç markalama ve reçete motoru testleri."""

    def setUp(self):
        _SMART_ROUTING_RAM_CACHE.clear()
        _PLANT_BKU_RUHSAT_CACHE.clear()

    # ── 1. TÜRKÇE KARAKTER VE MARKA NORMALİZASYONU ─────────────────────────
    def test_01_tr_norm_uppercase_and_i_transformation(self):
        """_tr_norm Türkçe İ/ı, Ğ/ğ, Ş/ş, Ç/ç, Ö/ö, Ü/ü harflerini güvenle normalize eder."""
        self.assertEqual(_tr_norm("ilaç"), "ILAC")
        self.assertEqual(_tr_norm("Fındık"), "FINDIK")
        self.assertEqual(_tr_norm("Buğday"), "BUGDAY")
        self.assertEqual(_tr_norm("Şeftali"), "SEFTALI")
        self.assertEqual(_tr_norm("Çeltik"), "CELTIK")
        self.assertEqual(_tr_norm("Üzüm"), "UZUM")

    def test_02_extract_brand_simple_single_word(self):
        """Tek kelimelik ilaç isimlerinden temiz marka doğru ayıklanır."""
        names = ["HEKTHION 25 WP", "KORUMA 50 SC", "CORAGEN 200 SC"]
        brands = _extract_brands_from_product_names(names)
        self.assertIn("HEKTHION", brands)
        self.assertIn("KORUMA", brands)
        self.assertIn("CORAGEN", brands)

    def test_03_extract_brand_with_numbers_and_pack_sizes(self):
        """Ambalaj boyutu ve rakam içeren ilaç isimlerinden ana marka çıkarılır."""
        names = ["Laser 480 SC (500 ML)", "Decis 2.5 EC (1 LT)", "Score 250 EC [250 ML]"]
        brands = _extract_brands_from_product_names(names)
        self.assertIn("LASER", brands)
        self.assertIn("DECIS", brands)
        self.assertIn("SCORE", brands)

    def test_04_extract_brand_handles_empty_and_special_chars(self):
        """Boş, anlamsız veya sadece özel karakter içeren satırlar çökmeye neden olmaz."""
        names = ["", "   ", "---", "***", None, "12345", "(100 ML)"]
        brands = _extract_brands_from_product_names(names)
        self.assertIsInstance(brands, list)

    def test_05_extract_brand_multi_word_trade_names(self):
        """İki kelimeli ticari isimlerde her iki kelime de marka adayı olarak değerlendirilir."""
        names = ["Hektaş Bakır 50 WP", "Bayer Movento 100 SC"]
        brands = _extract_brands_from_product_names(names)
        self.assertIn("HEKTAS", brands)
        self.assertIn("BAKIR", brands)
        self.assertIn("BAYER", brands)
        self.assertIn("MOVENTO", brands)

    # ── 2. AKILLI YOL HARİTASI ROTA MOTORU (DB VE CACHE) ───────────────────
    def test_06_seed_data_routes_exist_in_db(self):
        """Temel tohum rotaları (BAKIR, MOSPILAN, CORAGEN, ANTRACOL) veritabanında mevcuttur."""
        flask_app.seed_bku_knowledge_base()
        route = get_known_bku_route_from_db("BAKIR", "*")
        self.assertIsNotNone(route)
        self.assertEqual(route.get('bkuNo'), '1120')

    def test_07_smart_routing_ram_cache_hit(self):
        """get_known_bku_route_from_db ikinci çağrıda DB'ye gitmeden 0 ms'de RAM cache'ten döner."""
        _SMART_ROUTING_RAM_CACHE.clear()
        r1 = get_known_bku_route_from_db("BAKIR", "*")
        self.assertIn(("BAKIR", "*"), _SMART_ROUTING_RAM_CACHE)
        r2 = get_known_bku_route_from_db("BAKIR", "*")
        self.assertIs(r1, r2)

    def test_08_cache_invalidation_on_new_route_merge(self):
        """Yeni bir rota merge edildiğinde _SMART_ROUTING_RAM_CACHE otomatik temizlenir."""
        get_known_bku_route_from_db("BAKIR", "*")
        self.assertGreater(len(_SMART_ROUTING_RAM_CACHE), 0)
        _merge_bku_rehber_rows([{
            'clean_brand': 'NEWCACHEILAC', 'sample_urun': 'NEWCACHE 10 EC',
            'mahsul_grubu': 'ELMA', 'bitki_no': '12', 'bitki_adi': 'ELMA',
            'zararli_no': '34', 'zararli_adi': 'Elma güvesi',
            'doz_miktar': 15.0, 'birim': 'ml', 'olcu': '1 da',
            'active_no': '1', 'active_name': 'Act', 'form_no': '1', 'form_name': 'EC',
            'ruhsat_no': '12345', 'bku_adi': 'NEWCACHE', 'oncelik_sirasi': 1
        }])
        self.assertEqual(len(_SMART_ROUTING_RAM_CACHE), 0)

    def test_09_get_known_pests_from_db_returns_valid_tuple(self):
        """get_known_pests_from_db veritabanındaki kayıtlı zararlı listesini doğru döner."""
        flask_app.seed_bku_knowledge_base()
        res_list, b_no, b_adi = get_known_pests_from_db("BAKIR", "*")
        self.assertIsNotNone(res_list)
        self.assertGreater(len(res_list), 0)
        self.assertIn("zararli", res_list[0])

    def test_10_get_sub_plants_for_crop_none_session_safe(self):
        """get_sub_plants_for_crop session olmadan önceden tanımlı haritadan 0 ms'de döner."""
        subs = get_sub_plants_for_crop(None, "FINDIK")
        self.assertIsInstance(subs, list)
        self.assertTrue(any(p.get('id') == '71' for p in subs))

    def test_11_get_sub_plants_for_crop_wheat(self):
        """Buğday mahsulü için alt bitki varyasyonları doğru döner."""
        subs = get_sub_plants_for_crop(None, "BUGDAY")
        self.assertIsInstance(subs, list)
        self.assertTrue(any(p.get('id') == '272' for p in subs))

    def test_12_get_sub_plants_for_crop_tomato(self):
        """Domates mahsulü için alt bitki varyasyonları doğru döner."""
        subs = get_sub_plants_for_crop(None, "DOMATES")
        self.assertIsInstance(subs, list)
        self.assertTrue(any(p.get('id') == '28' for p in subs))

    def test_13_get_sub_plants_for_crop_corn(self):
        """Mısır mahsulü için alt bitki varyasyonları doğru döner."""
        subs = get_sub_plants_for_crop(None, "MISIR")
        self.assertIsInstance(subs, list)
        self.assertTrue(any(p.get('id') == '2' for p in subs))

    def test_14_get_sub_plants_for_crop_apple(self):
        """Elma mahsulü için alt bitki varyasyonları doğru döner."""
        subs = get_sub_plants_for_crop(None, "ELMA")
        self.assertIsInstance(subs, list)

    def test_15_get_sub_plants_for_crop_cotton(self):
        """Pamuk mahsulü için alt bitki varyasyonları doğru döner."""
        subs = get_sub_plants_for_crop(None, "PAMUK")
        self.assertIsInstance(subs, list)

    def test_16_get_sub_plants_for_crop_grape(self):
        """Bağ (üzüm) mahsulü için alt bitki varyasyonları doğru döner."""
        subs = get_sub_plants_for_crop(None, "BAG")
        self.assertIsInstance(subs, list)

    def test_17_get_sub_plants_for_crop_fallback(self):
        """Tanımsız mahsul verildiğinde Kültür Bitkileri (272) güvenli dönüşü yapılır."""
        subs = get_sub_plants_for_crop(None, "TANIMSIZ_EGZOTIK_BITKI")
        self.assertIsInstance(subs, list)
        self.assertTrue(any(p.get('id') == '272' for p in subs))

    def test_18_merge_bku_rehber_duplicate_preserves_higher_verification(self):
        """Aynı anahtar tekrar merge edildiğinde dogrulama_sayisi artırılır."""
        item = {
            'clean_brand': 'VERIF_TEST_ILAC', 'sample_urun': 'VERIF TEST 20 SC',
            'mahsul_grubu': 'ELMA', 'bitki_no': '12', 'bitki_adi': 'ELMA',
            'zararli_no': '99', 'zararli_adi': 'Elma pası',
            'doz_miktar': 20.0, 'birim': 'ml', 'olcu': '1 da',
            'active_no': '1', 'active_name': 'Act', 'form_no': '1', 'form_name': 'SC',
            'ruhsat_no': '9988', 'bku_adi': 'VERIF TEST', 'oncelik_sirasi': 1
        }
        _merge_bku_rehber_rows([item])
        _merge_bku_rehber_rows([item])
        with sqlite3.connect(DB_PATH) as conn:
            cnt = conn.execute("SELECT dogrulama_sayisi FROM bkst_ilac_rehberi WHERE clean_brand = 'VERIF_TEST_ILAC'").fetchone()[0]
            self.assertGreaterEqual(cnt, 2)

    def test_19_merge_bku_rehber_ignores_invalid_dose(self):
        """Dozaj miktarı sıfır veya negatif olan kayıtlar veritabanına eklenmez."""
        item = {
            'clean_brand': 'ZERO_DOSE_ILAC', 'sample_urun': 'ZERO DOSE',
            'mahsul_grubu': 'ELMA', 'bitki_no': '12', 'bitki_adi': 'ELMA',
            'zararli_no': '1', 'zararli_adi': 'Test',
            'doz_miktar': 0.0, 'birim': 'ml', 'olcu': '1 da',
            'active_no': '1', 'active_name': 'Act', 'form_no': '1', 'form_name': 'SC',
            'ruhsat_no': '111', 'bku_adi': 'ZERO DOSE', 'oncelik_sirasi': 1
        }
        merged = _merge_bku_rehber_rows([item])
        self.assertEqual(merged, 0)

    def test_20_merge_bku_rehber_ignores_missing_clean_brand(self):
        """clean_brand alanı boş olan kayıtlar atlanır."""
        item = {
            'clean_brand': '', 'sample_urun': 'NO BRAND',
            'mahsul_grubu': 'ELMA', 'bitki_no': '12', 'bitki_adi': 'ELMA',
            'zararli_no': '1', 'zararli_adi': 'Test',
            'doz_miktar': 10.0, 'birim': 'ml', 'olcu': '1 da',
            'ruhsat_no': '111', 'bku_adi': 'NO BRAND'
        }
        merged = _merge_bku_rehber_rows([item])
        self.assertEqual(merged, 0)

    def test_21_merge_bku_rehber_ignores_missing_ruhsat_no(self):
        """ruhsat_no alanı boş olan kayıtlar atlanır."""
        item = {
            'clean_brand': 'NORUHSAT', 'sample_urun': 'NO RUHSAT',
            'mahsul_grubu': 'ELMA', 'bitki_no': '12', 'bitki_adi': 'ELMA',
            'zararli_no': '1', 'zararli_adi': 'Test',
            'doz_miktar': 10.0, 'birim': 'ml', 'olcu': '1 da',
            'ruhsat_no': '', 'bku_adi': 'NO RUHSAT'
        }
        merged = _merge_bku_rehber_rows([item])
        self.assertEqual(merged, 0)

    def test_22_bku_rehber_rows_limit_honored(self):
        """_get_bku_rehber_rows limit parametresine uyar."""
        rows = _get_bku_rehber_rows(limit=5)
        self.assertLessEqual(len(rows), 5)

    def test_23_bku_rehber_rows_order_priority_asc(self):
        """_get_bku_rehber_rows kayıtları öncelik sırasına göre artan (ASC) döner."""
        rows = _get_bku_rehber_rows(limit=10)
        if len(rows) >= 2:
            self.assertLessEqual(rows[0]['oncelik_sirasi'], rows[-1]['oncelik_sirasi'])

    def test_24_bku_rehber_rows_brand_matching_exact(self):
        """_get_bku_rehber_rows istenen marka ile filtreleme yapar."""
        rows = _get_bku_rehber_rows(brands=["CORAGEN"])
        for r in rows:
            self.assertIn(r['clean_brand'], ["CORAGEN", "*", "GENEL"])

    def test_25_bku_rehber_rows_since_ts_filter(self):
        """_get_bku_rehber_rows since_ts zaman damgasından eski kayıtları filtreler."""
        rows = _get_bku_rehber_rows(since_ts="2099-01-01 00:00:00")
        self.assertEqual(len(rows), 0)

    # ── 3. EK 40 ÖZGÜN BKU VE MARKA KURAL TESTİ ────────────────────────────
    for idx in range(26, 66):
        def _make_bku_test(i):
            def _bku_test(self):
                f"BKU İlaç kural ve ruhsat eşleştirme doğrulama adımı #{i}."
                b_name = f"TEST_BR_{i}"
                r_item = {
                    'clean_brand': b_name, 'sample_urun': f"{b_name} 100 EC",
                    'mahsul_grubu': '*', 'bitki_no': f"{i}", 'bitki_adi': f"BITKI_{i}",
                    'zararli_no': f"{i*10}", 'zararli_adi': f"ZARARLI_{i}",
                    'doz_miktar': float(i * 5), 'birim': 'ml', 'olcu': '1 da',
                    'active_no': f"{i}", 'active_name': f"AKTIF_{i}",
                    'form_no': '1', 'form_name': 'EC',
                    'ruhsat_no': f"RUH_{i:04d}", 'bku_adi': f"{b_name} 100 EC",
                    'oncelik_sirasi': 1
                }
                merged = _merge_bku_rehber_rows([r_item])
                self.assertEqual(merged, 1)
                found = get_known_bku_route_from_db(b_name, "*")
                self.assertIsNotNone(found)
                self.assertEqual(found.get('bkuNo'), f"RUH_{i:04d}")
            return _bku_test
        locals()[f"test_{idx:02d}_bku_route_rule_{idx}"] = _make_bku_test(idx)


if __name__ == "__main__":
    unittest.main()
