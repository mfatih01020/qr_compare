# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - CIKIS VE DEPO ISLEMLERI SERVISI (EXIT SERVICE)
Cikis okutma, listeleme, silme ve cift-yonlu silinmis urun hafiza kalkani (tombstones).
GEMINI.md Anayasasi Kural 2.2 ve Kural 3.1 ile tam uyumlu.
"""
import time
import sqlite3
import logging
import threading
from typing import Dict, Any, List, Optional
from core.constants import DB_PATH
from core.state import db_write_lock

logger = logging.getLogger("qr_compare.exit_service")

# Yerelde silinmis kayitlarin bellek hafiza kalkani (Tombstones)
_locally_deleted_tombstones: Dict[str, float] = {}
_tombstones_lock = threading.Lock()

def mark_locally_deleted(ham_karekod: str):
    """Silinen bir karekodu bellek kalkanina ekler."""
    if not ham_karekod:
        return
    hk_str = str(ham_karekod).strip()
    if not hk_str:
        return
    with _tombstones_lock:
        _locally_deleted_tombstones[hk_str] = time.time()
        # 24 saatten eski kayitlari temizle
        now = time.time()
        expired = [k for k, v in _locally_deleted_tombstones.items() if now - v > 86400]
        for k in expired:
            _locally_deleted_tombstones.pop(k, None)

def unmark_locally_deleted(ham_karekod: str):
    """Karekod yeniden okutulduğunda silinmişler hafıza kalkanından (tombstones) kaldırır."""
    if not ham_karekod:
        return
    hk_str = str(ham_karekod).strip()
    with _tombstones_lock:
        _locally_deleted_tombstones.pop(hk_str, None)

def unmark_locally_deleted_bulk(ham_karekodlar: list):
    """Toplu karekod eklemede tek bir kilit altında silinmişler hafıza kalkanını temizler (Yüksek Performans)."""
    if not ham_karekodlar:
        return
    with _tombstones_lock:
        for hk in ham_karekodlar:
            if hk:
                _locally_deleted_tombstones.pop(str(hk).strip(), None)

def clear_all_tombstones():
    """Tüm silinmişler hafıza kalkanını sıfırlar."""
    with _tombstones_lock:
        _locally_deleted_tombstones.clear()

def is_recently_deleted(ham_karekod: str, ttl_seconds: int = 86400) -> bool:
    """Karekodun silinip silinmedigini kontrol eder (Resurrection Shield)."""
    if not ham_karekod:
        return False
    hk_str = str(ham_karekod).strip()
    if not hk_str:
        return False
    now = time.time()
    with _tombstones_lock:
        ts = _locally_deleted_tombstones.get(hk_str)
        if ts and (now - ts < ttl_seconds):
            return True
        elif ts and (now - ts >= 86400):
            _locally_deleted_tombstones.pop(hk_str, None)
    return False

def _local_item_count(custom_user: Optional[str] = None) -> int:
    """Bayinin yerel depo stok kaydı sayısını döndürür."""
    try:
        from services.stock_service import get_bkst_cache
        res = get_bkst_cache(custom_user=custom_user)
        if isinstance(res, tuple) and len(res) == 4:
            df = res[0]
            return len(df) if df is not None and not df.empty else 0
        elif isinstance(res, list):
            return len(res)
        return 0
    except Exception as e:
        logger.debug(f"_local_item_count hatasi: {e}")
        return 0

_cnt_cache: Dict[str, Any] = {"val": 0, "ts": 0.0, "user": None}

def _local_item_count_cached(custom_user: Optional[str] = None) -> int:
    """Yerel depo stok sayısını kısa süreli önbellekten döndürür."""
    now = time.time()
    if _cnt_cache.get("user") == custom_user and (now - float(_cnt_cache.get("ts") or 0.0)) < 15.0:
        return int(_cnt_cache.get("val") or 0)
    val = _local_item_count(custom_user)
    _cnt_cache["val"] = val
    _cnt_cache["ts"] = now
    _cnt_cache["user"] = custom_user
    return val
