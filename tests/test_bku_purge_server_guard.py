# -*- coding: utf-8 -*-
"""Merkez sunucuda bayi bazli BKU temizligi havuzu silmemeli; istemcide silmeye devam etmeli."""
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

import services.bku_engine as eng


def _db_hazirla(path):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE bkst_ilac_rehberi (id INTEGER PRIMARY KEY, clean_brand TEXT, bku_adi TEXT, sample_urun TEXT, ruhsat_no TEXT)")
    c.execute("CREATE TABLE bkst_depo_verileri (urun_adi TEXT, gtin TEXT, kullanici_adi TEXT)")
    c.executemany("INSERT INTO bkst_ilac_rehberi (clean_brand, bku_adi) VALUES (?, ?)",
                  [("MARKA_A", "A 48 SL"), ("MARKA_B", "B 24 SL"), ("MARKA_C", "C 10 WP")])
    c.execute("INSERT INTO bkst_depo_verileri VALUES ('MARKA_A 48 SL', '', 'bayi1')")
    c.commit()
    c.close()


class BkuPurgeServerGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "t.db")
        _db_hazirla(self.db)

    def _say(self):
        c = sqlite3.connect(self.db)
        n = c.execute("SELECT COUNT(*) FROM bkst_ilac_rehberi").fetchone()[0]
        c.close()
        return n

    def test_sunucuda_havuz_silinmez(self):
        with mock.patch.object(eng, "DB_PATH", self.db), mock.patch.object(eng, "_is_server_host", return_value=True):
            eng.purge_unmatched_bku_variants("bayi1")
        self.assertEqual(self._say(), 3)

    def test_istemcide_temizlik_calisir(self):
        with mock.patch.object(eng, "DB_PATH", self.db), mock.patch.object(eng, "_is_server_host", return_value=False), \
                mock.patch.object(eng, "get_local_inventory_brands", return_value=["MARKA_A"]), \
                mock.patch.object(eng, "get_bayi_by_code", return_value=None):
            eng.purge_unmatched_bku_variants("bayi1")
        self.assertLess(self._say(), 3)


if __name__ == "__main__":
    unittest.main()


def test_havuz_cekme_sunucuda_none_donmez(monkeypatch):
    """Merkez sunucuda _pull_bku_pool_from_server_or_cloud sayi dondurmeli (yanlis girinti None donduruyordu)."""
    from services import bku_engine
    monkeypatch.setattr(bku_engine, '_is_server_host', lambda: True)
    sonuc = bku_engine._pull_bku_pool_from_server_or_cloud(only_inventory=False)
    assert isinstance(sonuc, int) and sonuc >= 0
