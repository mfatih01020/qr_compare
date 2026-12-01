# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - BKU VE YOL HARİTASI MODELLERİ
Reçetesiz satış motoru için bitki koruma ürünleri ve zararlı rota tanımları.
"""

from dataclasses import dataclass
from typing import Optional, Dict, Any

@dataclass
class BkuRoute:
    """Veritabanındaki bir BKU ruhsat/reçete rotasını temsil eder."""
    id: Optional[int] = None
    clean_brand: str = ""
    bitki: str = ""
    zararli: str = ""
    doz: str = ""
    hasat_ara: str = ""
    ruhsat_no: str = ""
    durum: str = "AKTIF"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "clean_brand": self.clean_brand,
            "bitki": self.bitki,
            "zararli": self.zararli,
            "doz": self.doz,
            "hasat_ara": self.hasat_ara,
            "ruhsat_no": self.ruhsat_no,
            "durum": self.durum
        }

@dataclass
class PestRoute:
    """Katalog eşleşmesinde tespit edilen spesifik zararlı ve dozaj eşleşmesi."""
    plant: str = ""
    pest: str = ""
    dose: str = ""
    phi: str = ""
