# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - BAYİ VERİ MODELİ (DEALER MODEL)
Çok bayili SaaS mimarisinde bayi kayıtları ve oturum bağlamı.
"""

from dataclasses import dataclass
from typing import Optional, Dict, Any

@dataclass
class Dealer:
    """Veritabanındaki bir bayiyi temsil eden veri modeli."""
    id: Optional[int] = None
    bayi_kodu: str = ""
    bayi_adi: str = ""
    il: str = ""
    ilce: str = ""
    gln_no: str = ""
    bkst_kullanici: str = ""
    bkst_sifre: str = ""
    durum: str = "AKTIF"
    remote_url: str = ""
    son_senkronizasyon: str = ""
    eklenme_tarihi: str = ""
    notlar: str = ""
    test_modu: int = 0
    test_hedef_bayi: str = ""
    lisans_bitis_tarihi: str = ""

    def to_dict(self, mask_secret: bool = True) -> Dict[str, Any]:
        return {
            "id": self.id,
            "bayi_kodu": self.bayi_kodu,
            "bayi_adi": self.bayi_adi,
            "il": self.il,
            "ilce": self.ilce,
            "gln_no": self.gln_no,
            "bkst_kullanici": self.bkst_kullanici,
            "bkst_sifre": "***" if mask_secret else self.bkst_sifre,
            "durum": self.durum,
            "remote_url": self.remote_url,
            "son_senkronizasyon": self.son_senkronizasyon,
            "eklenme_tarihi": self.eklenme_tarihi,
            "notlar": self.notlar,
            "test_modu": bool(self.test_modu),
            "test_hedef_bayi": self.test_hedef_bayi,
            "lisans_bitis_tarihi": self.lisans_bitis_tarihi
        }

@dataclass
class DealerContext:
    """Çalışma anındaki bayi işlem bağlamı (Gerçek veya Test Bayisi Taklidi)."""
    dealer_kodu: str
    dealer_adi: str
    username: str
    password: str
    address_id: str
    storage_user: str
    is_test: bool = False
    target_dealer_code: str = ""
