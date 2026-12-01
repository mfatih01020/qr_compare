import os
import sys
import subprocess
import shutil
import json
import time
import re
from datetime import datetime

# Çalışma dizinini script'in bulunduğu klasöre sabitle
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE_DIR)

NO_WINDOW = 0x08000000 if os.name == 'nt' else 0

SSL_VERIFY = os.environ.get("QR_SSL_VERIFY", "1") == "1"

# Windows Konsolu için ANSI Renk ve UTF-8 Türkçe Karakter Desteğini Aktifleştir
if os.name == 'nt':
    try:
        os.system('')  # Windows VT100 / ANSI escape sequence modunu açar
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception as e_console:
        if sys.stderr and hasattr(sys.stderr, 'write'):
            try: sys.stderr.write(f"Konsol yapılandırma uyarısı: {e_console}\n")
            except Exception: pass

GREEN = '\033[92m'
CYAN = '\033[96m'
YELLOW = '\033[93m'
RED = '\033[91m'
WHITE = '\033[97m'
BOLD = '\033[1m'
DIM = '\033[2m'
RESET = '\033[0m'

def clear_pycache():
    for dirpath, dirnames, filenames in os.walk(BASE_DIR):
        if "__pycache__" in dirnames:
            try:
                shutil.rmtree(os.path.join(dirpath, "__pycache__"), ignore_errors=True)
            except Exception as e_rm:
                print(f"  {YELLOW}• __pycache__ temizleme uyarısı: {e_rm}{RESET}")

def get_unified_version_info():
    v_code = "v1.0"
    v_commit = ""
    v_date = datetime.now().strftime("%d.%m.%Y")
    v_msg = "Sistem Güncel"

    v_path = os.path.join(BASE_DIR, "version.json")
    if os.path.exists(v_path):
        try:
            with open(v_path, "r", encoding="utf-8") as f:
                v_data = json.load(f)
                v_code = str(v_data.get("version", "v1.0")).strip()
                v_commit = str(v_data.get("commit", "")).strip()
                v_date = str(v_data.get("date", "")).strip()
                v_msg = str(v_data.get("message", "Sistem Güncel")).strip()
        except Exception as e_v:
            print(f"  {YELLOW}• Sürüm bilgisi okunamadı: {e_v}{RESET}")

    full_ver = f"{v_code} ({v_commit})" if v_commit else v_code
    return full_ver, v_date, v_msg

def install_dependencies():
    print(f"  {CYAN}[3/3] Gerekli Python kütüphaneleri kontrol ediliyor...{RESET}")
    required_modules = ['waitress', 'flask', 'pandas', 'openpyxl', 'requests', 'cryptography', 'qrcode', 'xlrd']
    missing_modules = []
    for mod in required_modules:
        try:
            __import__(mod)
        except ImportError:
            missing_modules.append(mod)

    if not missing_modules:
        print(f"  {GREEN}  ✓ Tüm temel Python paketleri sistemde hazır, ekstra pip kurulumuna gerek yok.{RESET}")
        return

    print(f"  {YELLOW}  • Eksik Python paketleri tespit edildi ({', '.join(missing_modules)}), kuruluyor...{RESET}")
    try:
        res = subprocess.run(
            [sys.executable, "-m", "pip", "install"] + missing_modules,
            capture_output=True, text=True, cwd=BASE_DIR, creationflags=NO_WINDOW
        )
        if res.returncode == 0:
            print(f"  {GREEN}  ✓ Eksik paketler başarıyla yüklendi.{RESET}")
        else:
            print(f"  {YELLOW}  • Paket yükleme uyarısı (çevrimdışı modda olabilir): {res.stderr[:200] if res.stderr else ''}{RESET}")
    except Exception as e:
        print(f"  {YELLOW}  • Paket yükleme atlandı (çevrimdışı mod): {e}{RESET}")

def recompile_exe_if_possible():
    ps1_file = os.path.join(BASE_DIR, "build_exe.ps1")
    if os.path.exists(ps1_file) and os.name == 'nt':
        try:
            subprocess.run(
                ["powershell", "-ExecutionPolicy", "Bypass", "-File", "build_exe.ps1"],
                capture_output=True, text=True, cwd=BASE_DIR, creationflags=NO_WINDOW
            )
        except Exception as e:
            print(f"  {YELLOW}  • EXE yeniden derleme atlandı: {e}{RESET}")

def is_dev_mode():
    return False

def parse_version_tuple(v_str):
    try:
        clean = re.sub(r'[^0-9.]', '', str(v_str))
        parts = [int(p) for p in clean.split('.') if p.isdigit()]
        return tuple(parts)
    except Exception:
        return (0, 0, 0)

def http_update():
    if is_dev_mode():
        print(f"\n{YELLOW}{BOLD} =============================================================={RESET}")
        print(f"{YELLOW}{BOLD}  🔧 [GELİŞTİRİCİ MODU AKTİF] (.dev_mode dosyası mevcut){RESET}")
        print(f"{WHITE}  Yerel kodlar korunuyor, GitHub'dan indirme/ezme yapılmayacak.{RESET}")
        print(f"{YELLOW}{BOLD} =============================================================={RESET}\n")
        install_dependencies()
        return False

    # 🛡️ GITHUB OTOMATIK GUNCELLEMESI DEVRE DISI: Guncellemeler Merkez Sunucudan kontrollu yapilir.
    server_addr = ""
    addr_file = os.path.join(BASE_DIR, "sunucu_adresi.txt")
    if os.path.exists(addr_file):
        try:
            with open(addr_file, "r", encoding="utf-8") as f:
                server_addr = f.read().strip()
        except Exception as e_addr:
            print(f"  {YELLOW}• sunucu_adresi.txt okunamadi ({e_addr}), varsayilan adrese donuluyor.{RESET}")
    if not server_addr:
        server_addr = os.environ.get("SERVER_URL", "http://127.0.0.1:5000")
    server_addr = server_addr.rstrip('/')

    print(f"  {CYAN}[1/3] Merkez sunucudan en güncel sürüm bilgisi sorgulanıyor ({server_addr})...{RESET}")
    try:
        import requests
        import urllib3
        import zipfile
        import io
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    except ImportError:
        print(f"  {YELLOW}  • requests kütüphanesi yükleniyor...{RESET}")
        subprocess.run([sys.executable, "-m", "pip", "install", "requests", "urllib3"], capture_output=True, creationflags=NO_WINDOW)
        import requests
        import urllib3
        import zipfile
        import io

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Cache-Control": "no-cache, no-store, must-revalidate",
        "Pragma": "no-cache"
    }

    timestamp = time.time_ns()
    remote_vurl = f"{server_addr}/api/system/release/latest?t={timestamp}"

    try:
        try:
            resp = requests.get(remote_vurl, verify=SSL_VERIFY, timeout=10, headers=headers)
        except Exception as e_srv:
            print(f"  {YELLOW}• Merkez sunucuya bağlanılamadı ({e_srv}), yerel sürümle devam ediliyor.{RESET}")
            install_dependencies()
            return False

        if resp.status_code != 200:
            print(f"  {YELLOW}• Güncelleme sunucusu yanıt vermedi (HTTP {resp.status_code}), mevcut sürüm korunuyor.{RESET}")
            install_dependencies()
            return False

        remote_data = resp.json()
        remote_version = str(remote_data.get("version", "")).strip()
        remote_commit = str(remote_data.get("signature", "")).strip()[:16]
        remote_date = str(remote_data.get("published_at", "")).strip()
        remote_msg = str(remote_data.get("release_notes", "Sistem Güncel")).strip()
        download_rel_url = str(remote_data.get("download_url", "")).strip()
        expected_sha256 = str(remote_data.get("sha256", "")).strip()

        local_vpath = os.path.join(BASE_DIR, "version.json")
        local_commit = ""
        local_version = "v1.0"
        if os.path.exists(local_vpath):
            try:
                with open(local_vpath, "r", encoding="utf-8") as f:
                    v_raw = json.load(f)
                    local_commit = str(v_raw.get("commit", "")).strip()
                    local_version = str(v_raw.get("version", "v1.0")).strip()
            except Exception as e_lv:
                print(f"  {YELLOW}• Yerel sürüm dosyası ayrıştırılamadı: {e_lv}{RESET}")

        # Sürüm karşılaştırması: Uzak sürüm yerel sürümden büyük değilse güncelleme yapma!
        remote_tup = parse_version_tuple(remote_version)
        local_tup = parse_version_tuple(local_version)

        if remote_tup <= local_tup or (local_commit and local_commit == remote_commit):
            print(f"\n{GREEN}{BOLD} =============================================================={RESET}")
            print(f"{GREEN}{BOLD}  🟢 [GÜNCEL] Sisteminiz zaten en son sürümde ({local_version}).{RESET}")
            print(f"{WHITE}  📦 Yerel Sürüm: {local_version} | Uzak Sürüm: {remote_version}{RESET}")
            print(f"{GREEN}{BOLD} =============================================================={RESET}\n")
            install_dependencies()
            return False

        print(f"\n  {YELLOW}{BOLD}[2/3] [🔄 YENİ SÜRÜM TESPİT EDİLDİ: {remote_version}] Dosyalar indiriliyor...{RESET}")

        if not download_rel_url:
            print(f"  {YELLOW}• İndirilebilir güncelleme paketi mevcut değil.{RESET}")
            install_dependencies()
            return False

        zip_url = download_rel_url if download_rel_url.startswith("http") else f"{server_addr}{download_rel_url}"
        zip_resp = requests.get(zip_url, verify=SSL_VERIFY, timeout=60, headers=headers)

        if zip_resp.status_code != 200:
            print(f"  {RED}[HATA] Güncelleme zip paketi indirilemedi (HTTP {zip_resp.status_code}){RESET}")
            return False

        # SHA-256 Checksum Doğrulama
        if expected_sha256:
            import hashlib
            calc_sha = hashlib.sha256(zip_resp.content).hexdigest()
            if calc_sha.lower() != expected_sha256.lower():
                print(f"  {RED}[HATA] Güncelleme paketi bozuk veya değiştirilmiş! SHA-256 uyuşmazlığı.{RESET}")
                return False
            print(f"  {GREEN}  ✓ Paket SHA-256 özeti başarıyla doğrulandı.{RESET}")

        # Asla ezilmeyecek kullanıcı dosyaları (Zero-Loss Koruması)
        ignored_extensions = ('.db', '.db-wal', '.db-shm', '.sqlite', '.sqlite3', '.log')
        ignored_filenames = (
            'cikis_kayitlari.db', 'stok.db', 'stok_takip.db', 
            'bakanlik_giris_bilgileri.txt', 'günlük satışlar.txt',
            '.session_token'
        )

        with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                parts = member.filename.split('/', 1)
                if len(parts) < 2:
                    continue
                rel_path = parts[1]

                filename = os.path.basename(rel_path)
                if filename in ignored_filenames or filename.endswith(ignored_extensions) or rel_path.startswith('.git/'):
                    continue

                dest_path = os.path.abspath(os.path.join(BASE_DIR, rel_path.replace('/', os.sep)))
                # Zip-Slip / Dizin Dışına Çıkma (Path Traversal) Koruması
                if not dest_path.startswith(os.path.abspath(BASE_DIR) + os.sep):
                    continue

                os.makedirs(os.path.dirname(dest_path), exist_ok=True)
                try:
                    with zf.open(member) as source, open(dest_path, "wb") as target:
                        target.write(source.read())
                except PermissionError as pe:
                    # Dosya o an kullanımda ise (örneğin Calistir.exe açık ise) atla
                    print(f"  {YELLOW}  • Dosya kullanımda olduğu için güncellenmedi ({filename}): {pe}{RESET}")
                except Exception as ef:
                    print(f"  {YELLOW}  • Dosya yazma uyarısı ({filename}): {ef}{RESET}")

        with open(local_vpath, "w", encoding="utf-8") as f:
            json.dump(remote_data, f, ensure_ascii=False, indent=2)

        clear_pycache()
        install_dependencies()
        recompile_exe_if_possible()

        print(f"\n{GREEN}{BOLD} =============================================================={RESET}")
        print(f"{GREEN}{BOLD}  🟢 [BAŞARILI] Sistem başarıyla {remote_version} sürümüne güncellendi!{RESET}")
        print(f"{WHITE}{BOLD}  📦 Sürüm: {remote_version} ({remote_commit}) | {remote_date}{RESET}")
        print(f"{WHITE}  📝 Not  : {remote_msg}{RESET}")
        print(f"{GREEN}{BOLD} =============================================================={RESET}\n")
        return True

    except Exception as e:
        print(f"  {RED}[HATA] Güncelleme işlemi sırasında beklenmeyen hata: {e}{RESET}")
        return False

def force_update():
    print(f"\n{CYAN}{BOLD} =============================================================={RESET}")
    print(f"{WHITE}{BOLD}       QR STOK YÖNETİM SİSTEMİ - GÜNCELLEME KONTROLÜ{RESET}")
    print(f"{CYAN}{BOLD} =============================================================={RESET}\n")

    cur_hash, cur_date, cur_msg = get_unified_version_info()
    print(f"  {WHITE}{BOLD}📌 MEVCUT YÜKLÜ SÜRÜM:{RESET}")
    print(f"  {DIM}  • Sürüm Kodu: {RESET}{WHITE}{cur_hash}{RESET}")
    print(f"  {DIM}  • Tarih     : {RESET}{WHITE}{cur_date}{RESET}")
    print(f"  {DIM}  • Not       : {RESET}{WHITE}{cur_msg}{RESET}\n")

    return http_update()

if __name__ == "__main__":
    success = force_update()
