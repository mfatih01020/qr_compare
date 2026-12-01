# -*- coding: utf-8 -*-
"""Gomulu anahtar yok; eski kayitlar yalniz QR_ESKI_ANAHTARLAR ile cozulur."""
import base64, hashlib, os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from core import crypto


def test_kaynakta_gomulu_anahtar_yok():
    src = open(crypto.__file__, encoding="utf-8").read()
    assert "SHARED_APP_SECRET" not in src and "ENTERPRISE_KEY" not in src


def test_eski_anahtar_ortamdan_okunur(monkeypatch):
    k = os.urandom(32)
    monkeypatch.setenv("QR_ESKI_ANAHTARLAR", k.hex() + ",baska-metin")
    anahtarlar = crypto._eski_anahtarlari_yukle()
    assert k in anahtarlar and hashlib.sha256(b"baska-metin").digest() in anahtarlar
    nonce = os.urandom(12)
    ct = AESGCM(k).encrypt(nonce, b"gizli", None)
    monkeypatch.setattr(crypto, "_KNOWN_CLUSTER_KEYS_32", anahtarlar)
    assert crypto.decrypt_credential("ENC:GCM:" + base64.urlsafe_b64encode(nonce + ct).decode()) == "gizli"
