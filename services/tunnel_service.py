# ==============================================================================
# QR COMPARE & AKILLI STOK SISTEMI - TUNEL & ROLEY SERVISI (TUNNEL SERVICE)
# Cloudflare tünel yaşam döngüsü, 429 backoff ve Firebase relay entegrasyonu
# ==============================================================================

import os
import re
import time
import json
import random
import logging
import urllib.request
import subprocess
from typing import Optional

from core.constants import BASE_DIR, MAX_EXPONENTIAL_BACKOFF_SEC, BASE_BACKOFF_SEC
from core.config import AppConfig

logger = logging.getLogger("qr_compare.tunnel")


def mask_tunnel_url(url: str) -> str:
    """Tunel adresini loglarda maskeler (alt alan adinin yalnizca bas/son harfleri gorunur)."""
    u = (url or "").strip()
    if not u:
        return ""
    m = re.match(r'^(https?://)([^./]+)(\..+)$', u)
    if not m:
        return "***"
    sub = m.group(2)
    masked = (sub[:2] + "***" + sub[-1:]) if len(sub) > 4 else "***"
    return f"{m.group(1)}{masked}{m.group(3)}"


def is_rate_limit_line(line: str) -> bool:
    """cloudflared cikti satirinin gercek bir HTTP 429 / rate-limit olup olmadigini soyler (UUID/port icindeki '429' yanlis pozitif vermez)."""
    return bool(re.search(r'(?i)(status(?: code)?[ =:]+429\b|\b429 too many|too many requests|error code: 1015)', line or ""))

class TunnelService:
    _instance: Optional['TunnelService'] = None
    _cached_url: str = ""
    _cache_time: float = 0.0

    def __init__(self):
        self._config = AppConfig.get_instance()
        self.tun_file = os.path.join(BASE_DIR, "TUNEL_BAGLANTI_ADRESI.txt")
        self.cfg_file = os.path.join(BASE_DIR, "sunucu_adresi.txt")

    @classmethod
    def get_instance(cls) -> 'TunnelService':
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def get_active_tunnel_url(self, force_refresh: bool = False) -> str:
        """
        Canli Cloudflare tunel URL'sini dondurur.
        1. Onbellek (30 saniye)
        2. TUNEL_BAGLANTI_ADRESI.txt dosyasi
        3. sunucu_adresi.txt dosyasi
        4. Firebase Akilli Dagitici Role
        """
        now = time.monotonic()
        if not force_refresh and self._cached_url and (now - self._cache_time < 30):
            return self._cached_url

        # 1. Dosyadan kontrol
        if os.path.exists(self.tun_file):
            try:
                with open(self.tun_file, "r", encoding="utf-8") as f:
                    m = re.search(r'(https://[a-zA-Z0-9-]+\.trycloudflare\.com)', f.read())
                    if m:
                        cand = m.group(1).strip()
                        if self._is_url_reachable(cand):
                            self._cached_url = cand
                            self._cache_time = now
                            return cand
            except Exception as e:
                logger.warning(f"Tunnel file read error: {e}")

        # 2. Firebase'den sorgula
        fb_url = self._fetch_from_firebase()
        if fb_url:
            self._cached_url = fb_url
            self._cache_time = now
            return fb_url

        return ""

    def get_public_url(self) -> str:
        """Ag istegi atmadan, onbellekteki son bilinen tunel adresini dondurur."""
        return self._cached_url or ""

    def _is_url_reachable(self, url: str) -> bool:
        try:
            req = urllib.request.Request(f"{url.rstrip('/')}/api/system/version", headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=1.8) as resp:
                return resp.status in (200, 302, 401, 403)
        except Exception:
            return False

    def _fetch_from_firebase(self) -> str:
        try:
            req = urllib.request.Request(self._config.firebase_relay_url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                if data and data.get('tunnel_url'):
                    t_url = str(data['tunnel_url']).strip().rstrip('/')
                    if t_url.startswith("http") and str(data.get('status', '')).upper() != 'OFFLINE':
                        return t_url
        except Exception as e:
            logger.warning(f"Firebase fetch notice: {e}")
        return ""

    def publish_to_firebase(self, tunnel_url: str):
        """Tunel adresini Firebase uzerine iletir."""
        def _worker():
            try:
                payload = json.dumps({
                    'tunnel_url': tunnel_url,
                    'updated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                    'status': 'ONLINE' if tunnel_url else 'OFFLINE'
                }).encode('utf-8')
                req = urllib.request.Request(
                    self._config.firebase_relay_url,
                    data=payload,
                    method='PUT',
                    headers={'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0'}
                )
                with urllib.request.urlopen(req, timeout=4.0) as resp:
                    if resp.status == 200:
                        logger.info(f"🔥 Canli tunel adresi Firebase'e kaydedildi: {mask_tunnel_url(tunnel_url)}")
            except Exception as e:
                logger.warning(f"Firebase publish notice: {e}")

        import threading
        threading.Thread(target=_worker, daemon=True).start()

    def calculate_backoff(self, attempt: int) -> float:
        """HTTP 429 rate-limit durumunda ustel gecikme (exponential backoff + jitter) hesaplar."""
        delay = min(MAX_EXPONENTIAL_BACKOFF_SEC, BASE_BACKOFF_SEC * (2 ** attempt))
        jitter = random.uniform(0.1, 1.0)
        return delay + jitter
