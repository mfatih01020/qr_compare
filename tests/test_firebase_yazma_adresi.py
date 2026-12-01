# -*- coding: utf-8 -*-
"""FIREBASE_AUTH tanimliysa yazma adresine ?auth= eklenir; tanimsizsa adres aynen kalir."""
from core.config import AppConfig


def test_auth_yoksa_adres_degismez(monkeypatch):
    monkeypatch.delenv("FIREBASE_AUTH", raising=False)
    c = AppConfig.get_instance()
    assert c.firebase_write_url == c.firebase_relay_url
    assert "auth=" not in c.firebase_write_url


def test_auth_varsa_kodlanarak_eklenir(monkeypatch):
    monkeypatch.setenv("FIREBASE_AUTH", "ab c/+=")
    url = AppConfig.get_instance().firebase_write_url
    assert url.endswith("?auth=ab%20c%2F%2B%3D")


def test_adreste_zaten_sorgu_varsa_ampersand_kullanilir(monkeypatch):
    monkeypatch.setenv("FIREBASE_AUTH", "x")
    monkeypatch.setenv("FIREBASE_RELAY_URL", "https://ornek.firebaseio.com/s.json?print=silent")
    assert AppConfig.get_instance().firebase_write_url.endswith("?print=silent&auth=x")
