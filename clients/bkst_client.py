# -*- coding: utf-8 -*-
"""
BKST API Client Katmanı.
Bakanlık (BKST) servislerine yapılan tüm dış HTTP çağrılarını izole eder.
"""
import logging
import requests
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

class BKSTClient:
    """Bakanlık BKST API istemcisi."""

    def __init__(self, base_url: str = "https://bkst.tarimorman.gov.tr", timeout: float = 15.0):
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) BKST-SyncClient/2.0",
            "Accept": "application/json, text/plain, */*",
        })

    def login(self, username: str, password: str) -> Dict[str, Any]:
        """Bakanlık sistemine kullanıcı adı ve şifre ile giriş yapar, oturum çerezlerini alır."""
        url = f"{self.base_url}/api/auth/login"
        payload = {"username": username, "password": password}
        try:
            resp = self.session.post(url, json=payload, timeout=self.timeout)
            resp.raise_for_status()
            if resp.headers.get("Content-Type", "").startswith("application/json"):
                return resp.json()
            return {
                "status": resp.status_code,
                "error": "Invalid Content-Type (HTML received)",
                "is_html": True
            }
        except Exception as e:
            logger.warning("BKST login çağrısı başarısız: %s", e)
            raise

    def get_dealer_stocks(self, token: Optional[str] = None) -> Dict[str, Any]:
        """Bakanlıktan bayi depo stok verilerini çeker."""
        url = f"{self.base_url}/api/stok/depo-liste"
        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            resp = self.session.get(url, headers=headers, timeout=self.timeout)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            logger.warning("BKST stok listesi çekilemedi: %s", e)
            raise

    def send_stock_exit(self, exit_data: Dict[str, Any], token: Optional[str] = None) -> Dict[str, Any]:
        """Bakanlığa karekodlu stok çıkış bildirimi yapar."""
        url = f"{self.base_url}/api/stok/karekod-cikis"
        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            resp = self.session.post(url, json=exit_data, headers=headers, timeout=self.timeout)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            logger.warning("BKST stok çıkış bildirimi başarısız: %s", e)
            raise
