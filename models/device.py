# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - AKTİF CİHAZ VE DONANIM MODELİ
Terminal, mobil okuyucu ve istemci donanım takibi.
"""

from dataclasses import dataclass
from typing import Optional, Dict, Any

@dataclass
class ActiveDevice:
    """Sistemde aktif veya kayıtlı bir okuyucu terminal/cihaz."""
    device_id: str
    bayi_kodu: str
    device_name: str = "Terminal"
    last_seen: str = ""
    ip_address: str = ""
    role: str = "CLIENT"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "device_id": self.device_id,
            "bayi_kodu": self.bayi_kodu,
            "device_name": self.device_name,
            "last_seen": self.last_seen,
            "ip_address": self.ip_address,
            "role": self.role
        }
