# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - CLOUDFLARE TÜNEL VE HEARTBEAT İŞÇİSİ (TUNNEL WORKER)
"""
import os
import re
import sys
import time
import random
import logging
import subprocess
import threading
from datetime import datetime
from core.constants import BASE_DIR
from services.auth_service import is_internet_available
from services.dealer_service import get_system_setting, set_system_setting
from services.tunnel_service import mask_tunnel_url, is_rate_limit_line

# cloudflared cikti logu ust siniri (bayt); asilinca satirlar diske yazilmaz (log sisme korumasi)
TUNNEL_LOG_MAX_BYTES = 5 * 1024 * 1024

# Modül düzeyinde tünel durum değişkenleri (PEP 526 SyntaxError korumalı)
PUBLIC_TUNNEL_URL = ""
_tunnel_proc = None
_tunnel_thread = None
_last_firebase_published_url = ""
_merkez_url_lock = threading.Lock()
_merkez_url_cache = {"url": "", "ts": 0.0}

logger = logging.getLogger("qr_compare.tunnel_worker")

# Re-export original functions
def _get_deps():
    from app import (
        _tunnel_lock, _is_server_host, get_system_setting, set_system_setting,
        _write_tunnel_status_file, PUBLIC_TUNNEL_URL, _tunnel_proc
    )
    return (_tunnel_lock, _is_server_host, get_system_setting, set_system_setting,
            _write_tunnel_status_file, PUBLIC_TUNNEL_URL, _tunnel_proc)

def _start_tunnel_heartbeat():
    if not _is_server_host() or os.environ.get("SUPERVISOR_MANAGED_TUNNEL") == "1":
        return
    def _hb():
        global PUBLIC_TUNNEL_URL, _tunnel_proc
        consecutive_dead = 0
        while True:
            try:
                time.sleep(35)
                if _is_server_host():
                    cur_url = PUBLIC_TUNNEL_URL
                    if cur_url and cur_url.startswith("http"):
                        # Tünelin dışarıdan gerçekten erişilebilir olduğunu doğrula (Error 1033 / 530 / Timeout tespiti)
                        tun_ok = False
                        try:
                            import urllib.request
                            req = urllib.request.Request(f"{cur_url.rstrip('/')}/api/system/version", headers={'User-Agent': 'Mozilla/5.0'})
                            with urllib.request.urlopen(req, timeout=5.0) as resp:
                                if resp.status in (200, 302, 401, 403):
                                    tun_ok = True
                        except Exception:
                            tun_ok = False

                        if tun_ok:
                            consecutive_dead = 0
                            if cur_url != _last_firebase_published_url:
                                publish_tunnel_to_firebase(cur_url)
                        else:
                            consecutive_dead += 1
                            logger.warning(f"⚠️ Canlı tünel erişim kontrolü başarısız ({consecutive_dead}/2): {mask_tunnel_url(cur_url)}")
                            if consecutive_dead >= 2 and is_internet_available():
                                logger.warning("🔄 Cloudflare tüneli yanıt vermiyor (Error 1033 / Süresi dolmuş). Otomatik yeniden başlatılıyor...")
                                PUBLIC_TUNNEL_URL = ""
                                _write_tunnel_status_file("")
                                consecutive_dead = 0
                                if _tunnel_proc:
                                    try:
                                        _tunnel_proc.kill()
                                    except Exception as _e_tk:
                                        logger.debug(f"Tunnel process kill notice: {_e_tk}")
            except Exception as e_hb:
                logger.debug(f"Heartbeat notice: {e_hb}")
    threading.Thread(target=_hb, name="TunnelHeartbeatThread", daemon=True).start()

# _start_tunnel_heartbeat()

_tunnel_thread_started = False
_tunnel_lock = threading.Lock()

def _start_cloudflare_tunnel(force=False):
    global _tunnel_thread_started, _tunnel_thread
    if os.environ.get("SUPERVISOR_MANAGED_TUNNEL") == "1":
        logger.info("ℹ️ Tünel yönetimi Gözetmen (Supervisor) tarafından yapılıyor. app.py içi tünel atlandı.")
        return
    with _tunnel_lock:
        if _tunnel_thread_started and not force:
            return
        if force and _tunnel_thread is not None and _tunnel_thread.is_alive():
            # Calisan bir tunel is parcacigi varsa ikincisini ACMA (cift cloudflared / URL carpismasi);
            # mevcut sureci oldur, calisan dongu yeni tuneli kendisi acar.
            _proc_now = _tunnel_proc
            if _proc_now is not None and _proc_now.poll() is None:
                try:
                    _proc_now.kill()
                except Exception as e_fk:
                    logger.debug(f"Zorla yeniden baslatma kill bildirimi: {e_fk}")
            return
        if not _is_server_host() and not force:
            logger.info("ℹ️ Bu cihaz ana sunucu (SUNUCU_CIHAZ.txt yok) olmadığı için Cloudflare tünel başlatılmadı.")
            return
        _tunnel_thread_started = True

    def _tun_worker():
        global PUBLIC_TUNNEL_URL, _tunnel_proc
        cand_paths = [
            os.path.join(BASE_DIR, "cloudflared.exe"),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "cloudflared.exe"),
            r"F:\BkstSunucu\cloudflared.exe",
            r"C:\BkstSunucu\cloudflared.exe",
            "cloudflared.exe"
        ]
        exe_path = None
        for p in cand_paths:
            if os.path.exists(p):
                exe_path = p
                break
        if not exe_path:
            import shutil
            w = shutil.which("cloudflared") or shutil.which("cloudflared.exe")
            if w:
                exe_path = w

        if not exe_path:
            logger.warning("cloudflared.exe bulunamadı.")
            return

        consecutive_429 = 0

        while True:
            if not _is_server_host():
                logger.info("ℹ️ Cihaz sunucu modu kapalı (SUNUCU_CIHAZ.txt yok). Tünel iş parçacığı sonlandırılıyor.")
                global _tunnel_thread_started
                _tunnel_thread_started = False
                break
            PUBLIC_TUNNEL_URL = ""
            _write_tunnel_status_file("")
            # Yalnizca KENDI onceki sureci sonlandirilir (tum cloudflared.exe'leri oldurmek diger ortamlari/tuneli bozuyordu)
            _old_proc = _tunnel_proc
            if _old_proc is not None and _old_proc.poll() is None:
                try:
                    _old_proc.kill()
                    _old_proc.wait(timeout=3)
                except Exception as _e_old:
                    logger.debug(f"Onceki tunel sureci sonlandirma bildirimi: {_e_old}")
            try:
                tok_files = [os.path.join(BASE_DIR, "cloudflare_token.txt"),
                             os.path.join(BASE_DIR, "tunnel_token.txt")]
                cf_token = ""
                for tf in tok_files:
                    if os.path.exists(tf):
                        try:
                            with open(tf, 'r', encoding='utf-8') as f_tok:
                                cf_token = f_tok.read().strip()
                            if cf_token:
                                break
                        except Exception as _ignored_err:
                            logger.debug(f"Suppressed notice: {_ignored_err}")
                if cf_token:
                    # Token komut satirina (surec listesinde gorunur) degil ortam degiskenine yazilir
                    cmd = [exe_path, "tunnel", "run"]
                    proc_env = dict(os.environ)
                    proc_env["TUNNEL_TOKEN"] = cf_token
                    logger.info("Starting Cloudflare Named Tunnel with custom token...")
                else:
                    proc_env = None
                    cmd = [exe_path, "tunnel", "--url", "http://127.0.0.1:5000", "--edge-ip-version", "4", "--protocol", "auto", "--no-autoupdate"]
                    logger.info(f"Starting Cloudflare Quick Tunnel (QUIC IPv4) via {exe_path}...")

                flags = 0x08000000 if os.name == 'nt' else 0
                log_dir_tun = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs")
                os.makedirs(log_dir_tun, exist_ok=True)
                tun_log_path = os.path.join(log_dir_tun, "cloudflared_output.log")
                
                # Her denemede logu sıfırla ki geçmiş 429'lar bugünü bloke etmesin
                try:
                    with open(tun_log_path, "w", encoding="utf-8") as f_init:
                        f_init.write(f"--- Cloudflare Tünel Başlatıldı: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ---\n")
                except Exception as _ignored_err:
                    logger.debug(f"Suppressed notice: {_ignored_err}")
                _tunnel_proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding='utf-8',
                    errors='replace',
                    bufsize=1,
                    creationflags=flags,
                    env=proc_env
                )
                started_at = time.monotonic()
                log_bytes = 0
                f_log = None
                try:
                    f_log = open(tun_log_path, "a", encoding="utf-8")
                except Exception as _e_lo:
                    logger.debug(f"Tunel log dosyasi acilamadi: {_e_lo}")

                url_captured = False
                session_has_429 = False
                dead_tunnel_error_count = 0

                for line in iter(_tunnel_proc.stdout.readline, ''):
                    if not line:
                        break
                    if f_log is not None and log_bytes < TUNNEL_LOG_MAX_BYTES:
                        try:
                            f_log.write(line)
                            f_log.flush()
                            log_bytes += len(line)
                        except Exception as _e_lw:
                            logger.debug(f"Tunel log satiri yazilamadi: {_e_lw}")
                            f_log = None
                    if is_rate_limit_line(line):
                        session_has_429 = True

                    # Uyku modu / ağ kopması sonrası Cloudflare Quick Tunnel silinmişse ("Tunnel not found"):
                    # cloudflared.exe kendiliğinden kapanmaz, sonsuz döngüde hata basar. Anında yakalayıp yeni tünel aç!
                    if any(dead_kw in line for dead_kw in ("Tunnel not found", "Unauthorized: Tunnel not found", "unregister tunnel")):
                        dead_tunnel_error_count += 1
                        if dead_tunnel_error_count >= 2:
                            logger.warning("🔄 Cloudflare tünel oturumu sunucu tarafında sonlanmış ('Tunnel not found'). Yeni tünel açılıyor...")
                            PUBLIC_TUNNEL_URL = ""
                            _write_tunnel_status_file("")
                            try:
                                _tunnel_proc.kill()
                            except Exception as e_tk:
                                logger.debug(f"Önceki tünel süreci sonlandırma bildirimi: {e_tk}")
                            break

                    m = re.search(r'(https://[a-zA-Z0-9-]+\.trycloudflare\.com)', line)
                    if m and not url_captured:
                        cand_url = m.group(1).strip()
                        if "api.trycloudflare.com" in cand_url:
                            continue
                        url_captured = True
                        consecutive_429 = 0
                        dead_tunnel_error_count = 0
                        PUBLIC_TUNNEL_URL = cand_url
                        logger.info(f"🌐 Cloudflare Tunnel Hazır ve Canlı: {mask_tunnel_url(PUBLIC_TUNNEL_URL)}")
                        publish_tunnel_to_firebase(PUBLIC_TUNNEL_URL)
                        
                        set_system_setting("merkez_sunucu_url", PUBLIC_TUNNEL_URL)
                        with _merkez_url_lock:
                            _merkez_url_cache["url"] = PUBLIC_TUNNEL_URL
                            _merkez_url_cache["ts"] = time.monotonic()
                        cfg_file = os.path.join(BASE_DIR, "sunucu_adresi.txt")
                        try:
                            with open(cfg_file, "w", encoding="utf-8") as f_cfg:
                                f_cfg.write(PUBLIC_TUNNEL_URL)
                        except Exception as _ignored_err:
                            logger.debug(f"Suppressed notice: {_ignored_err}")

                        local_ip = _write_tunnel_status_file(PUBLIC_TUNNEL_URL)
                        try:
                            print("\n" + "=" * 72)
                            print(f"🏠 AYNI WIFI / YEREL AG ADRESI (EN HIZLI): http://{local_ip}:5000")
                            print(f"🌍 HER YERDEN / MOBİL VERİDEN CANLI TÜNEL: {PUBLIC_TUNNEL_URL}")
                            print(f"👑 Admin Yönetim Paneli: {PUBLIC_TUNNEL_URL}/login")
                            print("=" * 72 + "\n")
                        except Exception as e_pr:
                            logger.debug(f"Konsol tünel bilgi çıktısı bildirimi: {e_pr}")

                if f_log is not None:
                    try:
                        f_log.close()
                    except Exception as _e_lc:
                        logger.debug(f"Tunel log kapatma bildirimi: {_e_lc}")
                if _tunnel_proc:
                    try:
                        _tunnel_proc.wait(timeout=3)
                    except Exception:
                        try:
                            _tunnel_proc.kill()
                            _tunnel_proc.wait(timeout=3)
                        except Exception as e_tk2:
                            logger.debug(f"Tünel kapatma bildirimi: {e_tk2}")
                    try:
                        if _tunnel_proc.stdout:
                            _tunnel_proc.stdout.close()
                    except Exception as e_so:
                        logger.debug(f"Tunel stdout kapatma bildirimi: {e_so}")

                # Tünel kapandı, eski adresi sıfırla ki kullanıcı kapalı adreste Error 1033 ile takılı kalmasın
                PUBLIC_TUNNEL_URL = ""
                _write_tunnel_status_file("")
                logger.warning("Cloudflare tünel bağlantısı kapandı veya koptu, yeniden bağlanılıyor...")
                # Firebase'de eski (olu) adres kalmasin: istemciler OFFLINE gorup yedek yollara gecsin
                if _last_firebase_published_url:
                    publish_tunnel_to_firebase("")
                # Uzun yasayan bir tunel dustuyse geri cekilme sayaci sifirlanir
                if url_captured and (time.monotonic() - started_at) > 120:
                    consecutive_429 = 0

                if session_has_429:
                    consecutive_429 += 1
                    base_wait = min(30 * consecutive_429, 120)
                    jitter = base_wait * random.uniform(-0.15, 0.15)
                    wait_time = max(5.0, base_wait + jitter)
                    logger.warning(f"Cloudflare Rate Limit (HTTP 429) algılandı. Cloudflare API sıfırlanması için {wait_time:.1f} saniye bekleniyor...")
                    time.sleep(wait_time)
                else:
                    consecutive_429 += 1
                    # [PERFORMANS] Exponential backoff (2, 4, 8, 16... max 60s) + jitter (Item 22)
                    backoff = min(2 * (2 ** min(consecutive_429, 5)), 60)
                    jitter = backoff * random.uniform(-0.2, 0.2)
                    sleep_time = max(2.0, backoff + jitter)
                    time.sleep(sleep_time)

            except Exception as e_tun:
                logger.warning(f"Cloudflare tunnel error: {e_tun}")
                consecutive_429 += 1
                err_wait = min(8 * (2 ** min(consecutive_429 - 1, 4)), 120)
                time.sleep(err_wait * random.uniform(0.85, 1.15))

    t = threading.Thread(target=_tun_worker, name="CloudflareTunnelThread", daemon=True)
    _tunnel_thread = t
    t.start()

# # _start_cloudflare_tunnel() -> moved to start_background_workers()

# ── OTOMATİK ARKA PLAN EŞİTLEME (İNTERNET GELDİĞİNDE BEKLEYENLERİ GÖNDERME) ──────────


def _setup_windows_job():
    if os.name != 'nt':
        return None
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.windll.kernel32
        hJob = kernel32.CreateJobObjectW(None, None)
        if not hJob:
            return None
        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ('PerProcessUserTimeLimit', wintypes.LARGE_INTEGER),
                ('PerJobUserTimeLimit', wintypes.LARGE_INTEGER),
                ('LimitFlags', wintypes.DWORD),
                ('MinimumWorkingSetSize', ctypes.c_size_t),
                ('MaximumWorkingSetSize', ctypes.c_size_t),
                ('ActiveProcessLimit', wintypes.DWORD),
                ('Affinity', ctypes.c_size_t),
                ('PriorityClass', wintypes.DWORD),
                ('SchedulingClass', wintypes.DWORD),
            ]
        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ('ReadOperationCount', ctypes.c_uint64),
                ('WriteOperationCount', ctypes.c_uint64),
                ('OtherOperationCount', ctypes.c_uint64),
                ('ReadTransferCount', ctypes.c_uint64),
                ('WriteTransferCount', ctypes.c_uint64),
                ('OtherTransferCount', ctypes.c_uint64),
            ]
        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ('BasicLimitInformation', JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ('IoInfo', IO_COUNTERS),
                ('ProcessMemoryLimit', ctypes.c_size_t),
                ('JobMemoryLimit', ctypes.c_size_t),
                ('PeakProcessMemoryLimit', ctypes.c_size_t),
                ('PeakJobMemoryLimit', ctypes.c_size_t),
            ]
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = 0x00002000
        kernel32.SetInformationJobObject(hJob, 9, ctypes.byref(info), ctypes.sizeof(info))
        kernel32.AssignProcessToJobObject(hJob, kernel32.GetCurrentProcess())
        return hJob
    except Exception:
        return None

def _cleanup_all_child_processes():
    pass


# ── Firebase ve Durum Dosyasi Yardimcilari (Kural 3.1) ────────────────────────

def _resolve_firebase_relay_url() -> str:
    """Ortama gore (production/staging) dogru Firebase rolesini dondurur; test ortami canli rolesi ezemez."""
    from core.config import AppConfig
    return AppConfig.get_instance().firebase_relay_url

FIREBASE_RELAY_URL = _resolve_firebase_relay_url()

def publish_tunnel_to_firebase(url: str = ""):
    """Tünel URL'sini Firebase veritabanına yayınlar."""
    global _last_firebase_published_url
    cleaned_url = (url or "").strip().rstrip('/')
    try:
        import urllib.request, json
        from core.config import AppConfig
        payload = json.dumps({
            'tunnel_url': cleaned_url,
            'updated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'status': 'ONLINE' if cleaned_url else 'OFFLINE'
        }).encode('utf-8')
        req = urllib.request.Request(
            AppConfig.get_instance().firebase_write_url,
            data=payload,
            method='PUT',
            headers={'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0'}
        )
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            if resp.status == 200:
                _last_firebase_published_url = cleaned_url
                logger.info(f"Firebase RTDB basariyla guncellendi: {mask_tunnel_url(cleaned_url)}")
                return True
    except Exception as ex:
        logger.warning(f"Firebase guncelleme hatasi: {ex}")
    return False

def _write_tunnel_status_file(url: str = ""):
    """Tünel durum dosyasını günceller."""
    try:
        with open(os.path.join(BASE_DIR, "sunucu_adresi.txt"), "w", encoding="utf-8") as f:
            f.write(url)
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    try:
        with open(os.path.join(BASE_DIR, "TUNEL_BAGLANTI_ADRESI.txt"), "w", encoding="utf-8") as f:
            f.write(f"CANLI CLOUDFLARE TUNELI:\n{url}\nAdmin: {url}/login\n")
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    return "127.0.0.1"

def _is_server_host() -> bool:
    """Sunucu ana makinesinde çalışıp çalışmadığını kontrol eder."""
    try:
        from core.config import _is_server_host as _cfg_is_server
        return _cfg_is_server()
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    for m in ("SUNUCU_CIHAZ.txt", "SERVER_MODE"):
        if os.path.exists(os.path.join(BASE_DIR, m)):
            return True
    if os.environ.get("IS_SERVER") == "1" or os.environ.get("QR_ROLE") == "SERVER" or os.environ.get("IS_BKST_SERVER") == "server":
        return True
    import socket
    try:
        h = socket.gethostname().lower()
        return "server" in h or "sunucu" in h
    except Exception:
        return False

# PUBLIC_TUNNEL_URL modül başında tanımlandı


def get_current_tunnel_url() -> str:
    """Mevcut aktif Cloudflare canlı tünel adresini döndürür."""
    return PUBLIC_TUNNEL_URL or ""
