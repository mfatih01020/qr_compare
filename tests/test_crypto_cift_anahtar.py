# -*- coding: utf-8 -*-
"""Sunucu .env anahtariyla da, data/.master_key ile de acilsa iki anahtarla sifrelenmis kayitlar cozulmeli."""
import base64
import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core import crypto


def _sifrele(k, metin):
    n = os.urandom(12)
    return "ENC:GCM:" + base64.urlsafe_b64encode(n + AESGCM(k).encrypt(n, metin.encode(), None)).decode()


def test_env_anahtariyla_acilinca_dosya_anahtarli_kayit_cozulur(tmp_path, monkeypatch):
    dosya_anahtar = os.urandom(32)
    (tmp_path / ".master_key").write_bytes(dosya_anahtar)
    env_anahtar = hashlib.sha256(b"env-gizli").digest()
    monkeypatch.setattr(crypto, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(crypto, "_MASTER_KEY_32", env_anahtar)
    monkeypatch.setenv("QR_MASTER_KEY", "env-gizli")
    monkeypatch.setattr(crypto, "_KNOWN_CLUSTER_KEYS_32", list(crypto._KNOWN_CLUSTER_KEYS_32))
    crypto._alternatif_anahtarlari_ekle()
    assert crypto.decrypt_credential(_sifrele(dosya_anahtar, "eski-kayit")) == "eski-kayit"
    assert crypto.decrypt_credential(_sifrele(env_anahtar, "yeni-kayit")) == "yeni-kayit"


def test_dosya_anahtariyla_acilinca_env_anahtarli_kayit_cozulur(tmp_path, monkeypatch):
    dosya_anahtar = os.urandom(32)
    env_anahtar = hashlib.sha256(b"env-gizli").digest()
    (tmp_path / ".env").write_text("APP_ENV=production\nQR_MASTER_KEY=env-gizli\n", encoding="utf-8")
    monkeypatch.setattr(crypto, "BASE_DIR", str(tmp_path))
    monkeypatch.setattr(crypto, "_MASTER_KEY_32", dosya_anahtar)
    monkeypatch.delenv("QR_MASTER_KEY", raising=False)
    monkeypatch.setattr(crypto, "_KNOWN_CLUSTER_KEYS_32", list(crypto._KNOWN_CLUSTER_KEYS_32))
    crypto._alternatif_anahtarlari_ekle()
    assert crypto.decrypt_credential(_sifrele(env_anahtar, "env-kaydi")) == "env-kaydi"
    assert crypto.decrypt_credential(_sifrele(dosya_anahtar, "dosya-kaydi")) == "dosya-kaydi"


def test_tanimsiz_anahtar_hala_cozulmez():
    assert crypto.decrypt_credential(_sifrele(os.urandom(32), "x")) == ""
