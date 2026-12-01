# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - BELLEK KORUYUCU ISCI (MEMORY GUARDIAN WORKER)
"""
import os
import sys
import time
import logging
import threading
import sqlite3

from core.constants import DB_PATH

logger = logging.getLogger("qr_compare.memory_guardian")

def _get_app_symbol(name, fallback=None):
    app_m = sys.modules.get('app')
    if app_m and hasattr(app_m, name):
        return getattr(app_m, name)
    try:
        import app
        return getattr(app, name, fallback)
    except Exception:
        return fallback

def _start_memory_guardian_worker():
    """
    Hem masaüstünde hem de sunucuda RAM şişmesini önlemek için:
    Sınırsız büyüyebilecek geçici önbellek sözlüklerini güvenli sınırlarda tutar.
    (BKST oturumları kapatılmaz ve EmptyWorkingSet çağrılmaz.)
    """
    def _guardian():
        time.sleep(60)
        while True:
            try:
                # 1. Geçici önbellek boyutlarını sınırla
                real_pest_cache = _get_app_symbol('_REAL_PEST_CACHE', {})
                dynamic_bku_cache = _get_app_symbol('_DYNAMIC_BKU_CACHE', {})
                plant_ruhsat_cache = _get_app_symbol('_PLANT_BKU_RUHSAT_CACHE', {})
                crop_sub_cache = _get_app_symbol('_CROP_SUB_PLANTS_CACHE', {})
                smart_routing_cache = _get_app_symbol('_SMART_ROUTING_RAM_CACHE', {})

                for cache_dict, max_len in (
                    (real_pest_cache, 500),
                    (dynamic_bku_cache, 500),
                    (plant_ruhsat_cache, 500),
                    (crop_sub_cache, 300),
                    (smart_routing_cache, 800),
                ):
                    try:
                        if isinstance(cache_dict, dict) and len(cache_dict) > max_len:
                            keys_to_drop = list(cache_dict.keys())[:len(cache_dict) - (max_len // 2)]
                            for k in keys_to_drop:
                                cache_dict.pop(k, None)
                    except Exception as _e_c:
                        logger.debug("Cache eviction notice: %s", _e_c)

                # 2. Karşılaştırma önbelleğini sınırla
                compare_cache_lock = _get_app_symbol('_compare_cache_lock')
                compare_cache_map = _get_app_symbol('_compare_cache_map', {})
                if compare_cache_lock and isinstance(compare_cache_map, dict):
                    with compare_cache_lock:
                        while len(compare_cache_map) > 10:
                            try:
                                oldest_k = next(iter(compare_cache_map))
                                compare_cache_map.pop(oldest_k, None)
                            except (StopIteration, RuntimeError):
                                break

                # 3. Belirli aralıklarla Chromium önbelleklerini temizle (Her 1 saatte bir)
                now_t = time.time()
                if now_t - getattr(_guardian, '_last_cache_clean', 0) >= 3600:
                    _guardian._last_cache_clean = now_t
                    try:
                        clean_browser_profile_cache()
                    except Exception as _e_cln:
                        logger.debug("Periodic browser cache clean notice: %s", _e_cln)
            except Exception as _e_mem:
                logger.debug(f"Memory guardian notice: {_e_mem}")
            time.sleep(300)

    _start_db_maintenance_worker()
    threading.Thread(target=_guardian, name="MemoryGuardianWorker", daemon=True).start()


def clean_browser_profile_cache(profile_dir: str = None) -> int:
    """
    Chromium / WebView2 tarayıcı profilinin geçici önbellek klasörlerini
    (Cache, Code Cache, GrShaderCache, DawnGraphiteCache, ShaderCache, Crashpad/reports)
    oturum çerezlerine (Cookies, Network, Local Storage) kesinlikle dokunmadan temizler.
    Temizlenen toplam bayt miktarını döndürür.
    """
    from core.constants import BASE_DIR
    if profile_dir is None:
        profile_dir = os.path.join(BASE_DIR, "data", "browser_profile")
    
    if not os.path.exists(profile_dir):
        return 0

    target_cache_names = {
        "cache", "code cache", "grshadercache", "dawngraphitecache", 
        "shadercache", "gpucache", "dawncache"
    }

    freed_bytes = 0
    try:
        for root, dirs, files in os.walk(profile_dir, topdown=False):
            # Asla silinmeyecek hayati oturum ve veri klasörleri koruması
            base_folder = os.path.basename(root).lower()
            if base_folder in ("local storage", "session storage", "cookies", "network", "sync data", "extensions"):
                continue

            if base_folder in target_cache_names or (base_folder == "reports" and "crashpad" in root.lower()):
                for f in files:
                    fp = os.path.join(root, f)
                    try:
                        sz = os.path.getsize(fp)
                        os.remove(fp)
                        freed_bytes += sz
                    except Exception as _e_f:
                        logger.debug("Cache file remove notice: %s", _e_f)
                try:
                    os.rmdir(root)
                except Exception as _e_d:
                    logger.debug("Cache dir remove notice: %s", _e_d)

        if freed_bytes > 0:
            logger.info("Browser profile önbellek temizliği: %s MB serbest bırakıldı.", round(freed_bytes / (1024 * 1024), 2))
    except Exception as e_clean:
        logger.warning(f"Browser profile önbellek temizleme hatası: {e_clean}")

    return freed_bytes

# ==============================================================================
# 🚀 UZAKTAN SUNUCU GÜNCELLEME (OTA DEPLOY) VE TÜNEL YENİDEN BAŞLATMA MOTORU

def _start_db_maintenance_worker():
    """WAL checkpoint, günlük yedekleme ve periyodik veritabanı bütünlük denetimi (P0-5)."""
    def _db_worker():
        from core.database import DatabaseManager
        from core.constants import BASE_DIR
        last_checkpoint = time.time()
        last_integrity = time.time()
        last_backup_day = -1

        time.sleep(120)
        while True:
            try:
                now = time.time()
                mgr = DatabaseManager.get_instance()

                # 1. Her 6 saatte bir: wal_checkpoint(TRUNCATE)
                if now - last_checkpoint >= 6 * 3600:
                    try:
                        mgr.checkpoint("TRUNCATE")
                        last_checkpoint = now
                        logger.info("Periyodik WAL checkpoint (TRUNCATE) tamamlandı.")
                    except Exception as e_cp:
                        logger.warning(f"WAL checkpoint hatası: {e_cp}")

                # 2. Her 24 saatte bir: integrity_check
                if now - last_integrity >= 24 * 3600:
                    try:
                        res = mgr.integrity_check()
                        last_integrity = now
                        if res != "ok":
                            logger.critical(f"Veritabanı bütünlük hatası: {res}")
                        else:
                            logger.info("Periyodik veritabanı bütünlük denetimi OK.")
                    except Exception as e_ic:
                        logger.error(f"Integrity check hatası: {e_ic}")

                # 3. Her gün 03:00'te: backup_to("backups/")
                lt = time.localtime(now)
                if lt.tm_mday != last_backup_day and lt.tm_hour == 3:
                    try:
                        backup_dir = os.path.join(BASE_DIR, "backups")
                        dest = mgr.backup_to(backup_dir)
                        last_backup_day = lt.tm_mday
                        logger.info(f"Günlük veritabanı yedeği alındı: {dest}")
                    except Exception as e_bk:
                        logger.error(f"Günlük veritabanı yedekleme hatası: {e_bk}")
            except Exception as _e_loop:
                logger.debug(f"DB maintenance notice: {_e_loop}")
            time.sleep(300)

    threading.Thread(target=_db_worker, name="DbMaintenanceWorker", daemon=True).start()
