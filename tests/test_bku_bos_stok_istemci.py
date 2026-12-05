# -*- coding: utf-8 -*-
"""Istemcide stok bos iken sunucudan toplu (10.000'lik) yol haritasi cekilmemeli."""
from services import bku_engine as be


def test_bos_stokta_istemci_toplu_cekim_yapmaz(monkeypatch):
    monkeypatch.setattr(be, "get_local_inventory_brands", lambda u: [])
    monkeypatch.setattr(be, "get_local_inventory_drugs", lambda u: [])
    monkeypatch.setattr(be, "_is_server_host", lambda: False)

    def _olmamali(*a, **k):
        raise AssertionError("sunucudan toplu cekim yapildi")
    monkeypatch.setattr(be, "_sync_http_post", _olmamali)
    monkeypatch.setattr(be, "_pull_bku_pool_from_server_or_cloud", _olmamali)
    assert be.sync_dealer_inventory_bku_roadmap("12345678901") == 0
