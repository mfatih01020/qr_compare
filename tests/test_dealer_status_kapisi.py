# -*- coding: utf-8 -*-
"""Yeni kurulan bayi bilgisayari (bos bayi_kodu) sunucuya kimlik bilgisiyle bayi durumunu sorabilmeli."""
import sys

import pytest


@pytest.fixture()
def istemci(monkeypatch):
    import app as app_mod
    uyg = app_mod.app
    monkeypatch.setitem(uyg.config, "TESTING", False)
    monkeypatch.setattr(uyg, "testing", False, raising=False)
    monkeypatch.delenv("TESTING", raising=False)
    monkeypatch.delitem(sys.modules, "unittest", raising=False)  # kapidaki test muafiyetini kapat
    return uyg.test_client()


KAPI_MESAJI = "Senkronizasyon yetkilendirmesi"


def test_bos_bayi_kodu_ama_kimlik_var_kapidan_gecer(istemci):
    r = istemci.post("/api/sync/dealer_status", json={"username": "00000000000", "password": "x"})
    assert KAPI_MESAJI not in r.get_data(as_text=True)


def test_kimliksiz_istek_kapida_reddedilir(istemci):
    r = istemci.post("/api/sync/dealer_status", json={})
    assert r.status_code == 401 and KAPI_MESAJI in r.get_data(as_text=True)


def test_diger_sync_uclari_icin_kapi_gevsemedi(istemci):
    r = istemci.post("/api/sync/push", json={"username": "00000000000", "password": "x"})
    assert r.status_code == 401 and KAPI_MESAJI in r.get_data(as_text=True)
