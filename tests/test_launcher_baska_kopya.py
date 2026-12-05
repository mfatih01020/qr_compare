# -*- coding: utf-8 -*-
"""Ayni portu baska bir kopya tutuyorsa baslatici onu kendi uygulamasi sanmamali."""
import io
import json

import launcher


class _Yanit(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _sahte(kimlik):
    def f(url, timeout=3):
        return _Yanit(json.dumps({"success": True, "klasor_kimligi": kimlik} if kimlik else {"success": True}).encode())
    return f


def test_ayni_kimlik_bizim(monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", _sahte(launcher.klasor_kimligi()))
    assert launcher.port_bizim_mi(5050) is True


def test_farkli_kimlik_baska_kopya(monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", _sahte("baska-klasor-123"))
    assert launcher.port_bizim_mi(5050) is False


def test_kimliksiz_eski_surum_bizim_sayilir(monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", _sahte(None))
    assert launcher.port_bizim_mi(5050) is True


def test_baska_kopya_varsa_port_degisir_ve_env_yazilir(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "BASE_DIR", str(tmp_path))
    monkeypatch.setattr(launcher, "PORT", 5050)
    monkeypatch.setattr(launcher, "is_port_in_use", lambda p=None: (p or 5050) == 5050)
    monkeypatch.setattr(launcher, "port_bizim_mi", lambda p=None: False)
    monkeypatch.delenv("PORT", raising=False)
    (tmp_path / ".env").write_text("A=1\nPORT=5050\n", encoding="utf-8")
    launcher.baska_kopya_varsa_port_degistir()
    assert launcher.PORT == 5051
    assert (tmp_path / ".env").read_text(encoding="utf-8").splitlines() == ["A=1", "PORT=5051"]
