#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QR Compare - Kurumsal Merkez Sunucu Kesintisiz Gözetmen (Supervisor & Watchdog v3.9)
Bu gözetmen;
  1. Port 5000 üzerinde Flask/Waitress sunucu sürecini yönetir.
  2. Cloudflare Zero-Trust Tünelini doğrudan başlatır, canlı URL'yi yakalar ve Firebase'e anında yazar.
  3. Donma, çökme veya ağ kopmalarında sistemi otomatik olarak sıfırdan ayağa kaldırır.
"""

import os
import sys
import time
import subprocess
import socket
import urllib.request
import ssl
import json
import re
import logging
import threading
from datetime import datetime

# Windows konsol UTF-8 koruması (CP1254/CP857 çökmesini önler)
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception as _e_rec_out:
        if sys.stderr and hasattr(sys.stderr, 'write'):
            sys.stderr.write(f"stdout reconfigure uyarisi: {_e_rec_out}\n")
if sys.stderr and hasattr(sys.stderr, 'reconfigure'):
    try:
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception as _e_rec_err:
        pass  # stderr reconfigure basarisiz olursa ek hata uretilmez

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE_DIR)

# .env dosyasını otomatik oku
_env_p = os.path.join(BASE_DIR, ".env")
if os.path.exists(_env_p):
    try:
        with open(_env_p, "r", encoding="utf-8") as _ef:
            for _line in _ef:
                _line = _line.strip()
                if _line and not _line.startswith("#") and "=" in _line:
                    _k, _v = _line.split("=", 1)
                    if _k.strip() not in os.environ:
                        os.environ[_k.strip()] = _v.strip()
    except Exception as _e_env:
        if sys.stderr and hasattr(sys.stderr, 'write'):
            sys.stderr.write(f".env dosyasi okunamadi ({_e_env}), varsayilan ayarlar kullanilacak.\n")

PORT = int(os.environ.get("PORT", 5000))
APP_ENV = os.environ.get("APP_ENV", "production").strip().lower()

LOG_FILE = os.path.join(BASE_DIR, "supervisor.log")
logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format='%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger("SUPERVISOR")

NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
# Staging / Test ortamı gerçek bayilerin kullandığı üretim Firebase tünelini ezmez (Kural 1.2: Tenant ve Ortam İzolasyonu)
default_fb_url = (
    "https://qr-stok-64d79-default-rtdb.europe-west1.firebasedatabase.app/server_info_staging.json"
    if (APP_ENV == "staging" or PORT != 5000)
    else "https://qr-stok-64d79-default-rtdb.europe-west1.firebasedatabase.app/server_info.json"
)
FIREBASE_RELAY_URL = os.environ.get("FIREBASE_RELAY_URL", default_fb_url).strip()

current_live_tunnel_url = ""
_last_pushed_url = ""
tunnel_proc = None
tunnel_thread = None

def log_event(msg, level="INFO"):
    t_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    formatted = f"[{t_str}] [GOZETMEN] {msg}"
    try:
        print(formatted, flush=True)
    except Exception:
        try:
            print(formatted.encode('ascii', errors='replace').decode('ascii'), flush=True)
        except Exception as _e_prn:
            logger.debug(f"Konsol yazdirma hatasi: {_e_prn}")
    if level == "ERROR":
        logger.error(formatted)
    elif level == "WARNING":
        logger.warning(formatted)
    else:
        logger.info(formatted)

def ensure_server_marker():
    """SUNUCU_CIHAZ.txt ve SERVER_MODE dosyalarının varlığını garanti eder."""
    for m_name in ["SUNUCU_CIHAZ.txt", "SERVER_MODE"]:
        m_path = os.path.join(BASE_DIR, m_name)
        if not os.path.exists(m_path):
            try:
                with open(m_path, "w", encoding="utf-8") as f:
                    f.write("SUNUCU_MERKEZ_CIHAZ\n")
                log_event(f"{m_name} olusturuldu (Merkez Sunucu Yetkisi Aktif).")
            except Exception as e:
                logger.warning("%s olusturulamadi (sunucu modu algilanamayabilir): %s", m_name, e)

def get_cloudflared_exe_path():
    """cloudflared.exe dosyasını arar; yoksa resmi Cloudflare GitHub reposundan otomatik indirir."""
    cand_paths = [
        os.path.join(BASE_DIR, "cloudflared.exe"),
        r"F:\BkstSunucu\cloudflared.exe",
        r"C:\BkstSunucu\cloudflared.exe",
        "cloudflared.exe"
    ]
    import shutil
    w = shutil.which("cloudflared") or shutil.which("cloudflared.exe")
    if w:
        cand_paths.append(w)
    for p in cand_paths:
        if os.path.exists(p) and os.path.getsize(p) > 100000:
            return p

    target_path = os.path.join(BASE_DIR, "cloudflared.exe")
    dl_url = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
    log_event(f"cloudflared.exe bulunamadi. Resmi kaynaktan otomatik indiriliyor: {dl_url} ...", "WARNING")
    try:
        req = urllib.request.Request(dl_url, headers={'User-Agent': 'Mozilla/5.0'})
        ctx = ssl._create_unverified_context()
        with urllib.request.urlopen(req, timeout=35, context=ctx) as resp, open(target_path, 'wb') as out_f:
            out_f.write(resp.read())
        if os.path.exists(target_path) and os.path.getsize(target_path) > 100000:
            log_event(f"cloudflared.exe basariyla kuruldu: {target_path}")
            return target_path
    except Exception as e_dl:
        log_event(f"cloudflared.exe otomatik indirilemedi: {e_dl}", "WARNING")
    return None

def is_port_open(host='127.0.0.1', port=None, timeout=1.0):
    if port is None: port = PORT
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            return s.connect_ex((host, port)) == 0
    except Exception:
        return False

def open_server_gui():
    """Sunucu yöneticisi için bağımsız masaüstü kontrol paneli penceresini açar."""
    target_url = f"http://127.0.0.1:{PORT}/admin?server_dashboard=1"
    chrome_paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe")
    ]
    edge_paths = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"
    ]
    for browser_path in chrome_paths + edge_paths:
        if os.path.exists(browser_path):
            try:
                profile_dir = os.path.join(BASE_DIR, "data", "server_browser_profile")
                os.makedirs(profile_dir, exist_ok=True)
                browser_args = [
                    browser_path,
                    f"--app={target_url}",
                    f"--user-data-dir={profile_dir}",
                    "--start-maximized",
                    "--window-position=0,0",
                    "--no-first-run",
                    "--no-default-browser-check"
                ]
                subprocess.Popen(browser_args)
                log_event("Sunucu Ozel Kontrol Paneli Masaustu Penceresi baslatildi.")
                return True
            except Exception as e_launch:
                logger.warning("Sunucu paneli penceresi baslatilamadi, tarayiciya dusuluyor: %s", e_launch)
    try:
        import webbrowser
        webbrowser.open(target_url)
        return True
    except Exception as e_wb:
        log_event(f"Web tarayici acilamadi: {e_wb}", "WARNING")
        return False

def check_http_health(url=None, timeout=3.0):
    if url is None: url = f'http://127.0.0.1:{PORT}/api/saglik'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Supervisor-Watchdog/1.0'})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status in (200, 302, 401, 403)
    except Exception:
        try:
            req_fallback = urllib.request.Request(f'http://127.0.0.1:{PORT}/login', headers={'User-Agent': 'Supervisor-Watchdog/1.0'})
            with urllib.request.urlopen(req_fallback, timeout=timeout) as resp_fb:
                return resp_fb.status in (200, 302, 401, 403)
        except Exception:
            return False

def kill_previous_tunnel_proc():
    """
    Yalnızca bu ortama (PORT/BASE_DIR) ait önceki cloudflared sürecini sonlandırır.
    Farklı portlarda çalışan diğer sunucu/test tünellerini ASLA etkilemez (Kural 1.2 & 2.4).
    """
    global tunnel_proc
    if tunnel_proc and tunnel_proc.poll() is None:
        try:
            tunnel_proc.kill()
            tunnel_proc.wait(timeout=2.0)
        except Exception as e_tp:
            log_event(f"Onceki tunel sureci sonlandirma uyarisi: {e_tp}", "DEBUG")
        tunnel_proc = None

    pid_file = os.path.join(BASE_DIR, "cloudflared.pid")
    if os.path.exists(pid_file):
        try:
            with open(pid_file, "r", encoding="utf-8") as f:
                old_pid = f.read().strip()
            if old_pid.isdigit():
                if os.name == 'nt':
                    subprocess.run(["taskkill", "/F", "/PID", old_pid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
                else:
                    subprocess.run(["kill", "-9", old_pid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            os.remove(pid_file)
        except Exception as e_pid:
            log_event(f"Onceki tunel PID temizleme uyarisi: {e_pid}", "DEBUG")


def kill_stuck_server():
    """Asılı kalmış bu porta ait sunucu sürecini ve ortamın kendi tünelini sonlandırır."""
    log_event("Temizlik yapiliyor: Asili kalmis surecler kontrol ediliyor...")
    kill_previous_tunnel_proc()

    if os.name == 'nt':
        try:
            cmd = f"netstat -ano | findstr :{PORT}"
            out = subprocess.check_output(cmd, shell=True, text=True, creationflags=NO_WINDOW)
            for line in out.strip().splitlines():
                if "LISTENING" in line:
                    parts = line.strip().split()
                    pid = parts[-1]
                    if pid and pid != "0":
                        subprocess.run(["taskkill", "/F", "/PID", pid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
                        log_event(f"Port {PORT} kullanan onceki surec (PID: {pid}) temizlendi.", "WARNING")
        except Exception as e_pst:
            log_event(f"Port {PORT} tarama/temizleme uyarisi: {e_pst}", "DEBUG")
    else:
        try:
            subprocess.run(["pkill", "-f", f":{PORT}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e_pk:
            log_event(f"Linux surec sonlandirma uyarisi: {e_pk}", "DEBUG")
    time.sleep(1.0)

def push_url_to_firebase(tunnel_url, is_heartbeat=False, force=False):
    """Canlı tünel adresini Firebase Realtime Database'e yazar (Tünel adresi değişmedikçe istek atmaz, kotayı korur)."""
    global _last_pushed_url
    cleaned_url = (tunnel_url or "").strip().rstrip('/')
    
    # 🛡️ Değişiklik Yoksa Firebase İsteği Atma (Kota ve Ağ Tasarrufu)
    if not force and cleaned_url == _last_pushed_url:
        return True

    try:
        payload = json.dumps({
            'tunnel_url': cleaned_url,
            'updated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'status': 'ONLINE' if cleaned_url else 'OFFLINE'
        }).encode('utf-8')
        _auth = os.environ.get("FIREBASE_AUTH", "").strip()
        _yazma_url = FIREBASE_RELAY_URL
        if _auth:
            from urllib.parse import quote as _q
            _yazma_url += ("&" if "?" in _yazma_url else "?") + "auth=" + _q(_auth, safe="")
        req = urllib.request.Request(
            _yazma_url,
            data=payload,
            method='PUT',
            headers={'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0'}
        )
        # Gizli anahtar gonderilirken TLS dogrulamasi ZORUNLU (araya girilirse anahtar ele gecirilmesin)
        ctx = ssl.create_default_context() if _auth else ssl._create_unverified_context()
        with urllib.request.urlopen(req, timeout=5.0, context=ctx) as resp:
            ok = resp.status == 200
            if ok:
                if cleaned_url != _last_pushed_url:
                    _last_pushed_url = cleaned_url
                    if cleaned_url:
                        log_event(f"Firebase Senkronizasyonu Guncellendi (ONLINE): {cleaned_url}")
                logger.info(f"Firebase RTDB ok: {cleaned_url}")
            return ok
    except Exception as ex:
        if not is_heartbeat:
            log_event(f"Firebase guncelleme uyarisi: {ex}", "WARNING")
        logger.debug(f"Firebase publish error: {ex}")
        return False

def write_tunnel_files(tunnel_url):
    """sunucu_adresi.txt ve TUNEL_BAGLANTI_ADRESI.txt dosyalarını günceller."""
    try:
        with open(os.path.join(BASE_DIR, "sunucu_adresi.txt"), "w", encoding="utf-8") as f:
            f.write(tunnel_url)
    except Exception as e_addr:
        log_event(f"sunucu_adresi.txt dosyasina yazilamadi: {e_addr}", "ERROR")
    try:
        with open(os.path.join(BASE_DIR, "TUNEL_BAGLANTI_ADRESI.txt"), "w", encoding="utf-8") as f:
            f.write(f"CANLI CLOUDFLARE TUNELI:\n{tunnel_url}\nAdmin: {tunnel_url}/login\n")
    except Exception as e_tun:
        log_event(f"TUNEL_BAGLANTI_ADRESI.txt dosyasina yazilamadi: {e_tun}", "ERROR")

def start_tunnel_worker():
    """Supervisor bünyesinde bağımsız Cloudflare Tünel sürecini çalıştırır ve canlı izler."""
    global current_live_tunnel_url, tunnel_proc

    cf_exe = get_cloudflared_exe_path()
    if not cf_exe:
        log_event("cloudflared.exe bulunamadi! Tunel acilamiyor.", "ERROR")
        return

    def _worker():
        global current_live_tunnel_url, tunnel_proc
        consecutive_429 = 0
        tun_log_path = os.path.join(BASE_DIR, "cloudflared_output.log")

        while True:
            # Önce yalnızca bu ortama ait eski cloudflared sürecini sonlandır (DİĞER ORTAMLARI ASLA ETKİLEMEZ)
            kill_previous_tunnel_proc()

            cmd = [
                cf_exe, "tunnel",
                f"--url", f"http://127.0.0.1:{PORT}",
                "--protocol", "http2",
                "--edge-ip-version", "4",
                "--no-prechecks",
                "--metrics", "127.0.0.1:0",
                "--no-autoupdate"
            ]
            log_event(f"Cloudflare Tuneli baslatiliyor (Port {PORT}, HTTP/2 IPv4)...")

            try:
                with open(tun_log_path, "w", encoding="utf-8") as f_init:
                    f_init.write(f"--- Tunel Baslatildi: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ---\n")
            except Exception as e_tlog:
                log_event(f"Tunel log dosyasi baslatilamadi: {e_tlog}", "WARNING")

            flags = NO_WINDOW
            tunnel_proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                bufsize=1,
                creationflags=flags
            )

            if tunnel_proc and tunnel_proc.pid:
                try:
                    with open(os.path.join(BASE_DIR, "cloudflared.pid"), "w", encoding="utf-8") as pf:
                        pf.write(str(tunnel_proc.pid))
                except Exception as e_pidw:
                    log_event(f"cloudflared.pid yazilamadi: {e_pidw}", "WARNING")

            url_found = False
            session_429 = False
            last_activity = time.time()

            for line in iter(tunnel_proc.stdout.readline, ''):
                if not line:
                    break
                try:
                    with open(tun_log_path, "a", encoding="utf-8") as f_l:
                        f_l.write(line)
                except Exception as e_lapp:
                    logger.debug(f"Tunel log satiri eklenemedi: {e_lapp}")

                line_s = line.strip()
                if time.time() - last_activity > 5 and not url_found:
                    log_event("Cloudflare baglantisi kuruluyor, lutfen bekleyin...")
                    last_activity = time.time()

                if "429" in line_s or "Too Many Requests" in line_s:
                    session_429 = True
                    log_event("Cloudflare Hiz Siniri (429) algilandi, bekleniyor...", "WARNING")

                m = re.search(r'(https://[a-zA-Z0-9-]+\.trycloudflare\.com)', line_s)
                if m and not url_found:
                    c_url = m.group(1).strip()
                    if "api.trycloudflare.com" not in c_url:
                        url_found = True
                        consecutive_429 = 0
                        current_live_tunnel_url = c_url
                        write_tunnel_files(c_url)
                        fb_ok = push_url_to_firebase(c_url, is_heartbeat=False)
                        fb_tag = "ONLINE (Firebase Aktif)" if fb_ok else "Firebase Baglanti Hatasi"

                        border = "=" * 74
                        print(f"\n{border}", flush=True)
                        print(f" [TUNEL] CANLI CLOUDFLARE ADRESI : {c_url}", flush=True)
                        print(f" [FIREBASE] Durum                : {fb_tag}", flush=True)
                        print(f" [ADMIN] Yonetim Paneli          : {c_url}/login", flush=True)
                        print(f"{border}\n", flush=True)

                if "Tunnel not found" in line_s or "unregister tunnel" in line_s:
                    log_event("Cloudflare tunel oturumu sonlandi. Yeniden aciliyor...", "WARNING")
                    break

            kill_previous_tunnel_proc()

            current_live_tunnel_url = ""
            push_url_to_firebase("", is_heartbeat=False)

            if session_429:
                consecutive_429 += 1
                w_time = min(30 * consecutive_429, 120)
                log_event(f"Cloudflare 429 beklemesi: {w_time} sn...", "WARNING")
                time.sleep(w_time)
            else:
                consecutive_429 = 0
                time.sleep(3)

    t = threading.Thread(target=_worker, name="SupervisorTunnelWorker", daemon=True)
    t.start()

def run_supervisor():
    log_event("=" * 76)
    log_event("QR COMPARE SUNUCU KESINTISIZ GOZETMEN (SUPERVISOR v3.9) DEVREDE")
    log_event("    - Port 5000 & Cloudflare HTTP/2 Canli Tunel Otomasyonu")
    log_event("    - Firebase Realtime Database Kesintisiz Senkronizasyon")
    log_event("=" * 76)

    ensure_server_marker()
    get_cloudflared_exe_path()
    kill_stuck_server()

    py_exe = sys.executable
    target_script = "app.py"

    # Supervisor tarafından tünel yönetileceğini ve kesin Sunucu Modunda çalışacağını bildir
    server_env = os.environ.copy()
    server_env["SUPERVISOR_MANAGED_TUNNEL"] = "1"
    server_env["IS_SERVER"] = "1"
    server_env["QR_ROLE"] = "SERVER"

    tunnel_started = False

    while True:
        log_event(f"Merkez sunucu baslatiliyor ({target_script} --server)...")
        server_proc = subprocess.Popen([py_exe, target_script, "--server"], cwd=BASE_DIR, env=server_env)

        started = False
        for _ in range(30):
            time.sleep(0.5)
            if server_proc.poll() is not None:
                log_event(f"Sunucu beklenmedik sekilde kapandi! (Cikis Kodu: {server_proc.returncode})", "ERROR")
                break
            if is_port_open():
                started = True
                log_event(f"Sunucu Port {PORT} ({APP_ENV.upper()}) uzerinde aktiflesti ve istekleri kabul ediyor.")
                break

        if started and not tunnel_started:
            start_tunnel_worker()
            tunnel_started = True
            try:
                open_server_gui()
            except Exception as _e_gui:
                logger.debug(f"GUI baslatma bildirimi: {_e_gui}")

        consecutive_failures = 0
        last_fb_heartbeat = time.time()
        last_system_optimize = time.time()

        while True:
            time.sleep(6)
            if server_proc.poll() is not None:
                log_event(f"DIKKAT: Sunucu sureci kapandi! (Cikis Kodu: {server_proc.returncode})", "ERROR")
                break

            if not check_http_health(timeout=4.0):
                consecutive_failures += 1
                log_event(f"Sunucu HTTP yanit vermedi ({consecutive_failures}/3)", "WARNING")
                if consecutive_failures >= 3:
                    log_event("KRITIK: Sunucu dondu! Surec sifirlaniyor...", "ERROR")
                    try:
                        server_proc.kill()
                    except Exception as e_spk:
                        log_event(f"Sunucu sureci sonlandirma uyarisi: {e_spk}", "DEBUG")
                    kill_stuck_server()
                    break
            else:
                consecutive_failures = 0

            # Firebase Periyodik Nabız (Sessizce 3 dakikada bir arka planda, konsola spam basmaz)
            if current_live_tunnel_url and (time.time() - last_fb_heartbeat >= 180):
                push_url_to_firebase(current_live_tunnel_url, is_heartbeat=True)
                last_fb_heartbeat = time.time()

            # 🚀 Periyodik Sistem ve Bellek Optimizasyonu (Her 4 saatte bir otomatik RAM/Disk/Süreç Bakımı)
            if time.time() - last_system_optimize >= 14400:
                last_system_optimize = time.time()
                try:
                    from tools.server_optimizer import run_full_server_optimization
                    log_event("Periyodik sistem bakimi ve bellek optimizasyonu calistiriliyor...")
                    run_full_server_optimization()
                except Exception as _e_opt:
                    logger.debug(f"Sistem optimizasyon bildirimi: {_e_opt}")

        kill_stuck_server()
        time.sleep(2)
        log_event("Otomatik Kurtarma: Sunucu 2 saniye icinde ayaga kaldiriliyor...")

if __name__ == '__main__':
    run_supervisor()
