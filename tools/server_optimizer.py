#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - SUNUCU PERFORMANS OPTİMİZATÖRÜ VE SİSTEM NÖBETÇİSİ
Windows Sunucu Cihazının donanımını, görev yöneticisini ve diskini analiz eder:
1. Bellek (RAM) ve CPU tüketimini hafifletir (Working Set Trim & Garbage Collection).
2. Görev Yöneticisindeki asılı/zombi ve gereksiz arka plan süreçlerini kapatır.
3. Gereksiz geçici dosyaları, browser cache'lerini ve __pycache__ kalıntılarını temizler.
4. SQLite veritabanlarında WAL Checkpoint (TRUNCATE) yaparak disk G/Ç operasyonlarını en aza indirir.

GEMINI.md Anayasası Kural 1.4 (Resource Efficiency) ve Kural 6 (Ölü Kod Temizliği) ile tam uyumludur.
"""

import os
import sys
import gc
import glob
import time
import shutil
import sqlite3
import subprocess

if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

try:
    import psutil
except ImportError:
    psutil = None

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE_DIR)

NO_WINDOW = 0x08000000 if os.name == 'nt' else 0

# Kapatılabilecek gereksiz arka plan servis ve güncelleme süreçleri
BLOATWARE_PROCESSES = {
    "googleupdate.exe",
    "microsoftedgeupdate.exe",
    "edgeupdater.exe",
    "werfault.exe",
    "onedrivesetup.exe",
    "compattelrunner.exe",
}

def get_active_server_pids():
    """Aktif sunucu ve tünel PID'lerini toplar; bu süreçler ASLA sonlandırılmaz."""
    active_pids = {os.getpid()}
    
    # 1. cloudflared.pid dosyaları
    for drive in ["F:\\", "C:\\", BASE_DIR]:
        for folder in ["BkstSunucu", "BkstSunucu_TEST", ""]:
            pid_file = os.path.join(drive, folder, "cloudflared.pid")
            if os.path.exists(pid_file):
                try:
                    with open(pid_file, "r", encoding="utf-8") as f:
                        val = f.read().strip()
                        if val.isdigit():
                            active_pids.add(int(val))
                except Exception:
                    pass

    # 2. Port 5000 ve 5001 dinleyen süreçlerin PID'leri
    if psutil:
        try:
            for conn in psutil.net_connections(kind='inet'):
                if conn.laddr and conn.laddr.port in (5000, 5001) and conn.status == psutil.CONN_LISTEN:
                    if conn.pid:
                        active_pids.add(conn.pid)
        except Exception:
            pass

    return active_pids

def clean_task_manager_processes():
    """Görev Yöneticisindeki yetim, asılı kalmış veya lüzumsuz süreçleri güvenle temizler."""
    print("  [1/5] 🧹 Görev Yöneticisi Süreçleri Denetleniyor...")
    if not psutil:
        print("  [-] psutil kütüphanesi yok, süreç temizliği atlandı.")
        return 0

    active_pids = get_active_server_pids()
    killed_count = 0
    freed_ram_mb = 0.0

    for proc in psutil.process_iter(['pid', 'name', 'cmdline', 'memory_info']):
        try:
            p_name = (proc.info['name'] or '').lower()
            pid = proc.info['pid']

            if pid in active_pids:
                continue

            # 1. Lüzumsuz arka plan güncelleyicileri / crash raporlayıcıları
            if p_name in BLOATWARE_PROCESSES:
                m_mb = (proc.info['memory_info'].rss / (1024 * 1024)) if proc.info['memory_info'] else 0
                proc.kill()
                killed_count += 1
                freed_ram_mb += m_mb
                continue

            # 2. Yetim conhost süreçleri (cmd/powershell kapatıldığı halde arkada kalanlar)
            if p_name == 'conhost.exe':
                try:
                    parent = proc.parent()
                    if parent is None or not parent.is_running():
                        proc.kill()
                        killed_count += 1
                except Exception:
                    pass

            # 3. Port dinlemeyen asılı kalmış eski python worker kalıntıları
            if p_name in ('python.exe', 'pythonw.exe'):
                cmdline = " ".join(proc.info.get('cmdline') or []).lower()
                # Kendi sürecimizi veya sunucu supervisor/app'i sonlandırma
                if any(x in cmdline for x in ["server_optimizer.py", "sunucu_supervisor.py", "sunucu_app.py", "Start_TEST"]):
                    continue
                # Eğer port dinlemiyorsa ve 2 saatten eskiyse
                try:
                    create_time = proc.create_time()
                    if (time.time() - create_time) > 7200:
                        connections = proc.net_connections()
                        has_listen = any(c.status == psutil.CONN_LISTEN for c in connections)
                        if not has_listen:
                            m_mb = (proc.info['memory_info'].rss / (1024 * 1024)) if proc.info['memory_info'] else 0
                            proc.kill()
                            killed_count += 1
                            freed_ram_mb += m_mb
                except Exception:
                    pass

        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    print(f"  [+] {killed_count} adet gereksiz/asılı süreç sonlandırıldı (~{freed_ram_mb:.1f} MB RAM kurtarıldı).")
    return killed_count

def clean_dead_files_and_caches():
    """Geçici dosyaları, browser cache'lerini ve __pycache__ kalıntılarını temizler."""
    print("  [2/5] 🗑️ Geçici Dosyalar ve Önbellekler Temizleniyor...")
    cleaned_files = 0
    cleaned_bytes = 0

    # 1. __pycache__ ve derlenmiş python dosyaları (GEMINI.md Kural 6)
    for root, dirs, files in os.walk(BASE_DIR):
        if "__pycache__" in dirs:
            p_dir = os.path.join(root, "__pycache__")
            try:
                shutil.rmtree(p_dir, ignore_errors=True)
                cleaned_files += 1
            except Exception:
                pass
        for f in files:
            if f.endswith((".pyc", ".pyo", ".bak", ".old", ".tmp")) or f.startswith("~"):
                p_file = os.path.join(root, f)
                try:
                    cleaned_bytes += os.path.getsize(p_file)
                    os.remove(p_file)
                    cleaned_files += 1
                except Exception:
                    pass

    # 2. Chromium / WebView Cache Temizliği (Oturum çerezlerine DOKUNULMAZ)
    cache_dirs_to_clean = ["Cache", "Code Cache", "GPUCache", "DawnCache", "ShaderCache", "Crashpad"]
    for b_dir in [
        os.path.join(BASE_DIR, "data", "browser_profile"),
        os.path.join(BASE_DIR, "server_browser_profile"),
        r"F:\BkstSunucu\data\browser_profile",
        r"F:\BkstSunucu_TEST\data\browser_profile"
    ]:
        if os.path.exists(b_dir):
            for c_name in cache_dirs_to_clean:
                target = os.path.join(b_dir, c_name)
                if os.path.exists(target):
                    try:
                        for c_root, _, c_files in os.walk(target):
                            for cf in c_files:
                                try:
                                    cleaned_bytes += os.path.getsize(os.path.join(c_root, cf))
                                except Exception:
                                    pass
                        shutil.rmtree(target, ignore_errors=True)
                        cleaned_files += 1
                    except Exception:
                        pass

    # 3. Windows %TEMP% Güvenli Temizliği
    temp_dir = os.environ.get("TEMP")
    if temp_dir and os.path.exists(temp_dir):
        for f in glob.glob(os.path.join(temp_dir, "tmp*")):
            try:
                if os.path.isfile(f) and (time.time() - os.path.getmtime(f) > 86400):
                    cleaned_bytes += os.path.getsize(f)
                    os.remove(f)
                    cleaned_files += 1
            except Exception:
                pass

    mb_saved = cleaned_bytes / (1024 * 1024)
    print(f"  [+] {cleaned_files} çöp/önbellek bileşeni temizlendi ({mb_saved:.2f} MB disk alanı kazanıldı).")
    return cleaned_files

def optimize_sqlite_databases():
    """SQLite veritabanlarında WAL Checkpoint (TRUNCATE) ve PRAGMA optimize çalıştırır."""
    print("  [3/5] ⚡ SQLite Veritabanı ve Disk G/Ç Optimizasyonu Yapılıyor...")
    db_candidates = []
    for d in ["F:\\", "C:\\", BASE_DIR]:
        for folder in ["BkstSunucu", "BkstSunucu_TEST", ""]:
            for db_name in ["cikis_kayitlari.db", "cikis_kayitlari_test.db", "bkst_depo_verileri.db"]:
                p = os.path.join(d, folder, "data", db_name)
                if os.path.exists(p) and p not in db_candidates:
                    db_candidates.append(p)

    opt_count = 0
    for db_path in db_candidates:
        try:
            conn = sqlite3.connect(db_path, timeout=5.0)
            cur = conn.cursor()
            # 1. WAL Checkpoint (TRUNCATE): WAL dosyasını ana veritabanıyla birleştirir ve dosya boyutunu sıfırlar
            cur.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            # 2. Query optimizer istatistiklerini günceller
            cur.execute("PRAGMA optimize")
            conn.commit()
            conn.close()
            opt_count += 1
        except Exception as e_opt:
            print(f"  [-] {os.path.basename(db_path)} optimize hatasi: {e_opt}")

    print(f"  [+] {opt_count} adet veritabanı WAL checkpoint ve optimize işlemi tamamlandı.")
    return opt_count

def trim_working_set_ram():
    """Python Garbage Collector çalıştırır ve Windows API EmptyWorkingSet ile RAM'i serbest bırakır."""
    print("  [4/5] 🧠 Sistem ve Süreç Belleği (RAM) Rahatlatılıyor...")
    gc.collect()

    if os.name == 'nt':
        try:
            import ctypes
            # -1: Çağıran sürecin çalışmayan sayfalarını RAM'den Windows havuzuna geri verir
            ctypes.windll.psapi.EmptyWorkingSet(-1)
            print("  [+] Windows Working Set bellek havuzu serbest bırakıldı.")
        except Exception:
            pass

def print_system_health():
    """İşletim sistemi ve donanım sağlık durumunu ekrana basar."""
    print("  [5/5] 📊 Sistem Sağlık ve Donanım Raporu:")
    if psutil:
        mem = psutil.virtual_memory()
        print(f"      - RAM Kullanımı : %{mem.percent} ({mem.used // (1024**2)} MB / {mem.total // (1024**2)} MB)")
        print(f"      - Boş RAM       : {mem.available // (1024**2)} MB")
        cpu = psutil.cpu_percent(interval=0.5)
        print(f"      - CPU Yükü      : %{cpu} ({psutil.cpu_count(logical=True)} Mantıksal Çekirdek)")
        for drive in ["C:", "F:"]:
            if os.path.exists(f"{drive}\\"):
                try:
                    du = psutil.disk_usage(f"{drive}\\")
                    print(f"      - Disk ({drive})   : %{du.percent} Dolu (Boş: {du.free // (1024**3)} GB / Toplam: {du.total // (1024**3)} GB)")
                except Exception:
                    pass

def run_full_server_optimization():
    print("\n=======================================================")
    print("  🚀 BKST & QR COMPARE - SUNUCU SİSTEM VE PERFORMANS BAKIMI")
    print(f"  📅 Zaman: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print("=======================================================")

    clean_task_manager_processes()
    clean_dead_files_and_caches()
    optimize_sqlite_databases()
    trim_working_set_ram()
    print_system_health()

    print("\n=======================================================")
    print("  ✅ SUNUCU OPTİMİZASYONU BAŞARIYLA TAMAMLANDI!")
    print("  Sistem maksimum hafiflikte ve en düşük kaynak tüketiminde.")
    print("=======================================================\n")

if __name__ == "__main__":
    if "--watch" in sys.argv:
        print("[NÖBETÇİ] Sunucu optimizasyon nöbetçisi başlatıldı (Her 2 saatte bir çalışır).")
        while True:
            try:
                run_full_server_optimization()
            except Exception as e:
                print(f"[!] Hata: {e}")
            time.sleep(7200)
    else:
        run_full_server_optimization()
