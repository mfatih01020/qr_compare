# -*- coding: utf-8 -*-
"""Bakanlik detay cekiminde gecici zaman asimlari yeniden denenir; kalici eksik kalirsa kismi liste uretilmez."""
from services import bkst_fetcher as bf


def _ogeler(n):
    return [{"BARKOD": f"0869{i:09d}", "URUNADI": f"URUN{i}"} for i in range(n)]


def _fetcher(hatali_ilk_tur, her_zaman_hatali=()):
    cagrilar = {}

    def f(session, gln, tok, idx_item, **zaman):
        idx, it = idx_item
        cagrilar[idx] = cagrilar.get(idx, 0) + 1
        if idx in her_zaman_hatali or (idx in hatali_ilk_tur and cagrilar[idx] == 1):
            return idx, None, True
        return idx, [{"Gtin Numarası": it["BARKOD"]}], False
    f.cagrilar = cagrilar
    return f


def test_gecici_hatalar_yeniden_denemeyle_duzelir():
    f = _fetcher({2, 5, 7})
    sonuc, hata = bf._detaylari_cek(None, "g", "t", _ogeler(10), fetch_fn=f, bekle=lambda s: None)
    assert hata == 0
    assert all(sonuc)
    assert f.cagrilar[2] == 2 and f.cagrilar[0] == 1


def test_kalici_hata_sayilir_ve_kismi_sonuc_isaretlenir():
    f = _fetcher(set(), her_zaman_hatali={3})
    sonuc, hata = bf._detaylari_cek(None, "g", "t", _ogeler(6), fetch_fn=f, bekle=lambda s: None)
    assert hata == 1 and sonuc[3] is None
    assert f.cagrilar[3] == 1 + len(bf._YENIDEN_DENEME_PLANI)


def test_bos_liste():
    assert bf._detaylari_cek(None, "g", "t", [], fetch_fn=_fetcher(set())) == ([], 0)
