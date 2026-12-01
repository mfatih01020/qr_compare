# -*- coding: utf-8 -*-
"""
Cloudflare Tunnel & Harici Tünel İstemci Katmanı.
Merkez sunucu tünel durumunu ve harici ağ bağlantı kontrollerini yönetir.
"""
import logging
import requests
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

class TunnelClient:
    """Tünel ve harici merkez sunucu API istemcisi."""

    def __init__(self, timeout: float = 8.0):
        self.timeout = timeout
        self.session = requests.Session()

    def check_tunnel_health(self, public_url: str) -> bool:
        """Harici tünel URL'sinin canlı olup olmadığını test eder."""
        if not public_url or not public_url.startswith("http"):
            return False
        health_url = f"{public_url.rstrip('/')}/api/system/health"
        try:
            resp = self.session.get(health_url, timeout=self.timeout)
            return resp.status_code == 200
        except Exception:
            return False

    def fetch_server_time(self, public_url: str) -> Optional[str]:
        """Merkez sunucu saat ve durum bilgisini çeker."""
        if not public_url or not public_url.startswith("http"):
            return None
        url = f"{public_url.rstrip('/')}/api/system/health"
        try:
            resp = self.session.get(url, timeout=self.timeout)
            if resp.status_code == 200:
                data = resp.json()
                return data.get("server_time")
        except Exception as e:
            logger.debug("Tünel saat sorgusu başarısız: %s", e)
        return None
