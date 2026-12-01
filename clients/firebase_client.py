# -*- coding: utf-8 -*-
"""
Firebase Realtime Database İstemci Katmanı.
Sunucu tünel URL'si ve küme durumunun Firebase üzerinden yayınlanması ve sorgulanmasını yönetir.
"""
import logging
import time
import requests
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

DEFAULT_FIREBASE_URL = "https://qr-stok-64d79-default-rtdb.europe-west1.firebasedatabase.app/server_info.json"

class FirebaseClient:
    """Firebase Realtime Relay API istemcisi."""

    def __init__(self, relay_url: str = DEFAULT_FIREBASE_URL, timeout: float = 5.0):
        self.relay_url = relay_url
        self.timeout = timeout

    def get_server_info(self) -> Optional[Dict[str, Any]]:
        """Firebase'den güncel tünel URL ve sunucu durumunu çeker."""
        try:
            resp = requests.get(self.relay_url, timeout=self.timeout)
            if resp.status_code == 200:
                return resp.json()
        except Exception as e:
            logger.debug("Firebase sunucu bilgisi alınamadı: %s", e)
        return None

    def update_tunnel_url(self, tunnel_url: str, server_ip: str = "") -> bool:
        """Yeni Cloudflare tünel adresini Firebase'e yazar."""
        cleaned = (tunnel_url or "").strip().rstrip("/")
        payload = {
            "tunnel_url": cleaned,
            "server_ip": server_ip,
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "status": "ONLINE" if cleaned else "OFFLINE",
        }
        try:
            resp = requests.put(self.relay_url, json=payload, timeout=self.timeout)
            return resp.status_code == 200
        except Exception as e:
            logger.warning("Firebase tünel güncelleme hatası: %s", e)
            return False
