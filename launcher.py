import os
import sys
import subprocess
import time
import socket
import webbrowser
import logging

logger = logging.getLogger('qr_compare.launcher')

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE_DIR)

NO_WINDOW = 0x08000000 if os.name == 'nt' else 0


def _port_coz():
    """Port onceligi: PORT ortam degiskeni > .env icindeki PORT > core.constants.DEFAULT_PORT."""
    v = (os.environ.get("PORT") or "").strip()
    if not v:
        try:
            with open(os.path.join(BASE_DIR, ".env"), "r", encoding="utf-8-sig") as f:
                for satir in f:
                    if satir.strip().startswith("PORT="):
                        v = satir.split("=", 1)[1].strip().strip('"').strip("'")
                        break
        except OSError:
            pass
    try:
        return int(v)
    except (TypeError, ValueError):
        try:
            from core.constants import DEFAULT_PORT
            return int(DEFAULT_PORT)
        except Exception:
            return 5050


PORT = _port_coz()

if os.name == 'nt':
    try:
        import ctypes
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception as e_dpi3:
                if sys.stderr and hasattr(sys.stderr, 'write'):
                    try: sys.stderr.write(f"DPI yapılandırması atlandı: {e_dpi3}\n")
                    except Exception: pass



def is_port_in_use(port=None):
    port = port or PORT
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            return s.connect_ex(('127.0.0.1', port)) == 0
    except Exception:
        return False

def klasor_kimligi():
    """Bu kopyanin klasorune ozel kisa kimlik (ayni portta calisan baska kopyayi ayirt etmek icin)."""
    import hashlib
    return hashlib.sha256(os.path.abspath(BASE_DIR).lower().encode("utf-8")).hexdigest()[:16]


def port_bizim_mi(port=None):
    """
    Portu dinleyen uygulama BU klasordeki kopya mi? Baska bir kopya (ornegin gelistirici kopyasi) ayni portu
    tutuyorsa False doner; kimlik bilgisi vermeyen eski surumler 'bizim' sayilir.
    """
    port = port or PORT
    try:
        import json
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/system/version", timeout=3) as r:
            kimlik = json.loads(r.read().decode("utf-8", "replace")).get("klasor_kimligi")
        return (not kimlik) or kimlik == klasor_kimligi()
    except Exception:
        return True


def bos_port_sec(baslangic):
    for p in range(int(baslangic) + 1, int(baslangic) + 30):
        if not is_port_in_use(p):
            return p
    return None


def baska_kopya_varsa_port_degistir():
    """Port baska bir kopyaya aitse bos bir port secer ve .env'e yazar (Kapat.bat de ayni portu kullansin)."""
    global PORT
    if not is_port_in_use(PORT) or port_bizim_mi(PORT):
        return
    yeni = bos_port_sec(PORT)
    if not yeni:
        return
    logger.warning("Port %s baska bir kopya tarafindan kullaniliyor; %s kullanilacak.", PORT, yeni)
    try:
        yol = os.path.join(BASE_DIR, ".env")
        satirlar = []
        if os.path.exists(yol):
            with open(yol, "r", encoding="utf-8-sig") as f:
                satirlar = [x for x in f.read().splitlines() if not x.strip().startswith("PORT=")]
        satirlar.append(f"PORT={yeni}")
        with open(yol, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(satirlar) + "\n")
    except OSError as e:
        logger.warning(".env'e PORT yazilamadi: %s", e)
    os.environ["PORT"] = str(yeni)
    PORT = yeni



def _profil_surec_idleri():
    """Bu klasorun tarayici profilini (data/browser_profile) kullanan tarayici sureclerinin PID kumesi."""
    profil = os.path.join(BASE_DIR, "data", "browser_profile").replace("'", "''")
    try:
        cikti = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe' OR Name='msedge.exe'\" | "
             f"Where-Object {{ $_.CommandLine -like '*{profil}*' }} | ForEach-Object {{ $_.ProcessId }}"],
            capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW).stdout
        return {int(x) for x in cikti.split() if x.strip().isdigit()}
    except Exception:
        return set()


def find_and_bring_window_to_front():
    if os.name != 'nt':
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        found_hwnd = None

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def enum_windows_callback(hwnd, extra):
            nonlocal found_hwnd
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buff = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buff, length + 1)
                    if "QR Compare" in buff.value:
                        found_hwnd = hwnd
                        return False
            return True

        izinli_pid = _profil_surec_idleri()
        if not izinli_pid:
            return False  # bu klasore ait pencere yok; baska uygulamanin penceresine dokunma

        def enum_windows_callback(hwnd, extra):
            nonlocal found_hwnd
            if user32.IsWindowVisible(hwnd):
                pid = ctypes.c_ulong(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value not in izinli_pid:
                    return True
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buff = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buff, length + 1)
                    if "QR Compare" in buff.value:
                        found_hwnd = hwnd
                        return False
            return True

        user32.EnumWindows(WNDENUMPROC(enum_windows_callback), 0)
        if found_hwnd:
            user32.ShowWindow(found_hwnd, 9)  # SW_RESTORE
            user32.ShowWindow(found_hwnd, 3)  # SW_MAXIMIZE
            user32.SetForegroundWindow(found_hwnd)
            return True
    except Exception as e_wnd:
        if sys.stderr and hasattr(sys.stderr, 'write'):
            try: sys.stderr.write(f"Mevcut pencere arama uyarısı: {e_wnd}\n")
            except Exception: pass
    return False

def open_as_desktop_app(url=None):
    url = url or f"http://127.0.0.1:{PORT}"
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
                profile_dir = os.path.join(BASE_DIR, "data", "browser_profile")
                os.makedirs(profile_dir, exist_ok=True)
                browser_args = [
                    browser_path,
                    f"--app={url}",
                    f"--user-data-dir={profile_dir}",
                    "--start-maximized",
                    "--window-position=0,0",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-features=Translate"
                ]
                subprocess.Popen(browser_args)
                return True
            except Exception as e_launch:
                if sys.stderr and hasattr(sys.stderr, 'write'):
                    try: sys.stderr.write(f"Tarayıcı başlatma denemesi atlandı ({browser_path}): {e_launch}\n")
                    except Exception: pass

    webbrowser.open(url)
    return False

def ensure_dependencies():
    deps_ok_file = os.path.join(BASE_DIR, "data", ".deps_ok")
    if os.path.exists(deps_ok_file):
        try:
            if (time.time() - os.path.getmtime(deps_ok_file)) < 86400 * 7:
                return  # Bağımlılıklar zaten doğrulanmış, açılışı yavaşlatma
        except Exception as _e_l:
            logger.warning("Bagimlilik dogrulama zaman damgasi okunamadi: %s", _e_l)

    packages = ["flask", "waitress", "pandas", "openpyxl", "requests", "cryptography", "qrcode", "xlrd"]
    missing = []
    for pkg in packages:
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)
    if missing:
        try:
            subprocess.run([sys.executable, "-m", "pip", "install", *missing], check=True, creationflags=NO_WINDOW)
        except Exception as e:
            sys.stderr.write(f"Paket kurulum uyarısı: {e}\n")
    else:
        try:
            os.makedirs(os.path.join(BASE_DIR, "data"), exist_ok=True)
            with open(deps_ok_file, "w") as f_ok:
                f_ok.write("OK")
        except Exception as _e_l:
            logger.warning("Bagimlilik dogrulama isareti yazilamadi: %s", _e_l)

def is_url_accessible(url, timeout=3.0):
    try:
        import urllib.request
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status in (200, 302, 401, 403)
    except Exception as e:
        sys.stderr.write(f"URL erişim denetimi ({url}): {e}\n")
        return False

FIREBASE_RELAY_URL = "https://qr-stok-64d79-default-rtdb.europe-west1.firebasedatabase.app/server_info.json"

def _log_dosyasi():
    d = os.path.join(BASE_DIR, "logs")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return os.path.join(d, "baslatma_hata.log")


def _log_son_satirlar(n=12):
    try:
        with open(_log_dosyasi(), "r", encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-n:]).strip()
    except Exception:
        return ""


def baslat_sunucu_guvenli(bekleme_sn=90):
    """app.py'yi arka planda baslatir; hatalari logs/baslatma_hata.log'a yazar. (basari, hata_metni)"""
    py_dir = os.path.dirname(sys.executable)
    pythonw_cand = os.path.join(py_dir, "pythonw.exe")
    target_py = pythonw_cand if os.path.exists(pythonw_cand) else sys.executable
    flags = NO_WINDOW
    if os.name == 'nt':
        flags |= 0x00000008  # DETACHED_PROCESS
    try:
        with open(_log_dosyasi(), "wb") as lf:
            proc = subprocess.Popen([target_py, "app.py"], cwd=BASE_DIR, creationflags=flags,
                                    stdout=lf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                    env=dict(os.environ, PORT=str(PORT)))
    except Exception as e:
        return False, f"Sunucu baslatilamadi: {e}"
    bitis = time.time() + bekleme_sn
    while time.time() < bitis:
        if is_port_in_use(PORT):
            return True, ""
        if proc.poll() is not None:
            time.sleep(0.3)
            return False, _log_son_satirlar() or f"Sunucu kapandi (cikis kodu {proc.returncode})"
        time.sleep(0.5)
    return False, _log_son_satirlar() or "Sunucu zamaninda acilmadi."


def guncelle_ve_baslat(durum_yaz=None):
    """Depo surumu yeniyse guncelle, sunucuyu baslat; acilmazsa eski surume don. (basari, hata_metni)"""
    guncellendi, yedek, yeni_surum, _mesaj = False, None, None, ""
    try:
        from otomatik_guncelleme import otomatik_guncelle
        if durum_yaz:
            durum_yaz("Guncellemeler denetleniyor...")
        guncellendi, yedek, yeni_surum, _mesaj = otomatik_guncelle()
    except Exception as e_gun:
        logger.warning("Otomatik guncelleme atlandi: %s", e_gun)
    ensure_dependencies()
    if durum_yaz:
        durum_yaz("Yerel sunucu baslatiliyor...")
    ok, hata = baslat_sunucu_guvenli()
    if not ok and guncellendi:
        try:
            from otomatik_guncelleme import geri_al
            geri_al(yedek, surum=yeni_surum)
        except Exception as e_gb:
            logger.error("Geri alma hatasi: %s", e_gb)
        ok, hata2 = baslat_sunucu_guvenli()
        if not ok:
            hata = hata2 or hata
    return ok, hata


def hata_goster(metin):
    try:
        import tkinter
        from tkinter import messagebox
        r = tkinter.Tk()
        r.withdraw()
        messagebox.showerror("QR Compare baslatilamadi",
                             "Uygulama baslatilamadi."+chr(10)*2+(metin or "Bilinmeyen hata")[-900:]+
                             chr(10)*2+"Ayrintilar: logs"+chr(92)+"baslatma_hata.log")
        r.destroy()
    except Exception:
        sys.stderr.write((metin or "") + chr(10))


def start_local_server():
    """Yerel app.py sunucusunu arka planda baslatir."""
    if is_port_in_use(PORT):
        return True
    ok, hata = guncelle_ve_baslat()
    if not ok:
        print(f"Sunucu baslatilamadi: {hata}")
    return ok

def is_server_machine():
    """Yalnızca klasöründe SUNUCU_CIHAZ.txt dosyası bulunan veya sunucu rolündeki makine ana sunucudur."""
    return (
        os.path.exists(os.path.join(BASE_DIR, "SUNUCU_CIHAZ.txt"))
        or os.path.exists(os.path.join(BASE_DIR, "SERVER_MODE"))
        or os.environ.get("IS_SERVER") == "1"
        or os.environ.get("QR_ROLE") == "SERVER"
    )

def get_app_version_info():
    """Sürüm bilgisini tek merkezden (version.json / core.config) dinamik olarak çeker."""
    try:
        from core.config import AppConfig
        info = AppConfig.get_instance().version_info
        return info["version"], info["short_version"]
    except Exception as _e_l:
        logger.warning("Surum bilgisi AppConfig'ten okunamadi: %s", _e_l)
    try:
        import json
        v_path = os.path.join(BASE_DIR, "version.json")
        if os.path.exists(v_path):
            with open(v_path, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
                ver = str(data.get("version", "v3.9.0")).strip()
                if not ver.startswith("v"):
                    ver = f"v{ver}"
                nums = [p for p in ver.lstrip("vV").split(".") if p.isdigit()]
                short_ver = f"v{nums[0]}.{nums[1]}" if len(nums) >= 2 else ver
                return ver, short_ver
    except Exception as _e_l:
        logger.warning("Surum bilgisi dosyadan okunamadi: %s", _e_l)
    return "v3.9.0", "v3.9"

APP_VERSION, APP_SHORT_VERSION = get_app_version_info()

def create_splash_screen():
    try:
        import tkinter as tk
        from tkinter import ttk
        
        app_ver, app_short_ver = get_app_version_info()
        
        root = tk.Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg="#030712")
        
        w, h = 520, 290
        ws = root.winfo_screenwidth()
        hs = root.winfo_screenheight()
        x = (ws - w) // 2
        y = (hs - h) // 2
        root.geometry(f"{w}x{h}+{x}+{y}")

        # DWM Drop Shadow (Windows)
        if os.name == 'nt':
            try:
                import ctypes
                hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
                class MARGINS(ctypes.Structure):
                    _fields_ = [("cxLeftWidth", ctypes.c_int),
                                ("cxRightWidth", ctypes.c_int),
                                ("cyTopHeight", ctypes.c_int),
                                ("cyBottomHeight", ctypes.c_int)]
                margins = MARGINS(1, 1, 1, 1)
                ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))
            except Exception as _e_l:
                logger.warning("DWM cerceve genisletme basarisiz: %s", _e_l)
        
        card = tk.Frame(root, bg="#0b1329", highlightbackground="#1e293b", highlightthickness=1)
        card.place(relx=0.015, rely=0.025, relwidth=0.97, relheight=0.95)

        # Üst parlak mavi şerit
        top_strip = tk.Frame(card, bg="#0ea5e9", height=3)
        top_strip.pack(side="top", fill="x")

        # Marka Başlığı
        header_box = tk.Frame(card, bg="#0b1329")
        header_box.pack(pady=(22, 4))

        lbl_icon = tk.Label(header_box, text="⚡", fg="#38bdf8", bg="#0b1329", font=("Segoe UI", 20, "bold"))
        lbl_icon.pack(side="left", padx=(0, 6))

        lbl_title = tk.Label(header_box, text="QR COMPARE", fg="#f8fafc", bg="#0b1329", font=("Segoe UI", 20, "bold"))
        lbl_title.pack(side="left")

        lbl_ver = tk.Label(header_box, text=app_ver, fg="#38bdf8", bg="#0f172a", font=("Segoe UI", 8, "bold"), padx=6, pady=2)
        lbl_ver.pack(side="left", padx=(8, 0))

        lbl_sub = tk.Label(card, text="AKILLI KAREKOD & BAKANLIK BKST STOK YÖNETİM SİSTEMİ", fg="#64748b", bg="#0b1329", font=("Segoe UI", 8, "bold"))
        lbl_sub.pack(pady=(0, 18))
        
        style = ttk.Style(card)
        style.theme_use('clam')
        style.configure("Modern.Horizontal.TProgressbar", troughcolor='#0f172a', background='#0284c7', thickness=6, borderwidth=0)
        
        prog = ttk.Progressbar(card, style="Modern.Horizontal.TProgressbar", mode="indeterminate", length=420)
        prog.pack(pady=(0, 14))
        prog.start(10)
        
        # Durum Kutusu
        status_box = tk.Frame(card, bg="#0f172a", highlightbackground="#1e293b", highlightthickness=1)
        status_box.pack(fill="x", padx=30, pady=(0, 16), ipady=5)

        lbl_dot = tk.Label(status_box, text="●", fg="#10b981", bg="#0f172a", font=("Segoe UI", 9))
        lbl_dot.pack(side="left", padx=(12, 6))

        lbl_status = tk.Label(status_box, text="QR Compare servisleri ve güvenlik motoru başlatılıyor...", fg="#94a3b8", bg="#0f172a", font=("Segoe UI", 9))
        lbl_status.pack(side="left")

        # Rozetler
        footer_box = tk.Frame(card, bg="#0b1329")
        footer_box.pack(side="bottom", pady=(0, 10))

        for badge in ["🔒 PBKDF2 + AES-256", "⚡ SQLite WAL", f"🏛️ Bakanlık BKST {app_short_ver}"]:
            pill = tk.Label(footer_box, text=badge, fg="#475569", bg="#0f172a", font=("Segoe UI", 7, "bold"), padx=7, pady=2)
            pill.pack(side="left", padx=4)
        
        root.update()
        return root, lbl_status
    except Exception:
        return None, None

def launch():
    baska_kopya_varsa_port_degistir()
    target_url = f"http://127.0.0.1:{PORT}/login"
    # Halihazırda açıksa doğrudan pencereyi öne getir
    if is_port_in_use(PORT):
        if find_and_bring_window_to_front():
            return
        open_as_desktop_app(target_url)
        return

    splash_root, lbl_status = create_splash_screen()
    
    def update_splash(text):
        if splash_root and lbl_status:
            try:
                lbl_status.config(text=text)
                splash_root.update()
            except Exception as e:
                logger.debug("Splash ekranı metin güncellemesi yapılamadı: %s", e)

    update_splash("Çekirdek servisler kontrol ediliyor...")
    sunucu_ok, sunucu_hata = guncelle_ve_baslat(update_splash)
    if sunucu_ok:
        update_splash("Arayüz açılıyor...")

    if splash_root:
        try:
            splash_root.destroy()
        except Exception as e:
            logger.debug("Splash ekranı kapatılırken hata oluştu: %s", e)

    if not sunucu_ok:
        hata_goster(sunucu_hata)
        return
    if find_and_bring_window_to_front():
        return
    target_url = f"http://127.0.0.1:{PORT}/login"
    open_as_desktop_app(target_url)

if __name__ == "__main__":
    launch()
