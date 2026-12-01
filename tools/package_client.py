# -*- coding: utf-8 -*-
"""
QR COMPARE - İSTEMCİ UYGULAMA PAKETLEME ARACI
Yeni bir istemci (bayi) cihazına yüklenecek temiz, izole ve sunucu dosyalarından arındırılmış
istemci paketini 'istemci uygulama' klasörüne derler.
"""

import os
import shutil
import stat
import sys

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_DIR = os.path.join(BASE_DIR, "istemci uygulama")

# Kopyalanacak temel modül ve dizinler
MODULE_DIRS = [
    "core",
    "blueprints",
    "services",
    "models",
    "repositories",
    "schemas",
    "clients",
    "workers",
    "templates",
    "static",
    "runtimes"
]

# Kopyalanacak kök dizin dosyaları
ROOT_FILES = [
    "app.py",
    "launcher.py",
    "guncelleme_kontrol.py",
    "version.json",
    "requirements.txt",
    "QR_Compare.exe",
    "QR_Compare.apk",
    "Microsoft.Web.WebView2.Core.dll",
    "Microsoft.Web.WebView2.WinForms.dll",
    "Guncelle.bat",
    "Kapat.bat"
]

# Kesinlikle istemciye girmeyecek yasaklı dosya ve desenler
FORBIDDEN_FILES = {
    "SUNUCU_CIHAZ.txt",
    "SERVER_MODE",
    "cloudflared.exe",
    "sunucu_app.py",
    "sunucu_supervisor.py",
    "qr_compare.jks",
    "ota_deploy.py"
}

def remove_readonly(func, path, excinfo):
    """Windows read-only dosya silme yardımcısı."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        pass

def ignore_patterns(path, names):
    """Gereksiz ve geçici dosyaları atla."""
    ignored = set()
    for name in names:
        if name in ("__pycache__", ".pytest_cache", ".ruff_cache", ".git"):
            ignored.add(name)
        elif name.endswith((".pyc", ".pyo", ".pyd", ".bak", ".old", ".tmp", ".log")):
            ignored.add(name)
        elif name in FORBIDDEN_FILES:
            ignored.add(name)
    return ignored

def create_client_package():
    print("=" * 70)
    print("📦 QR COMPARE - İSTEMCİ UYGULAMA PAKETİ OLUŞTURULUYOR")
    print("=" * 70)
    print(f"[*] Kaynak Dizin : {BASE_DIR}")
    print(f"[*] Hedef Klasör : {OUTPUT_DIR}\n")

    # 1. Eski klasör varsa temizle
    if os.path.exists(OUTPUT_DIR):
        print("[1/5] Mevcut 'istemci uygulama' klasörü temizleniyor...")
        shutil.rmtree(OUTPUT_DIR, onerror=remove_readonly)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 2. Modül Dizinlerini Kopyala
    print("[2/5] Modül dizinleri kopyalanıyor...")
    for mod in MODULE_DIRS:
        src = os.path.join(BASE_DIR, mod)
        dst = os.path.join(OUTPUT_DIR, mod)
        if os.path.exists(src):
            shutil.copytree(src, dst, ignore=ignore_patterns)
            print(f"  -> {mod}/")

    # 3. Kök Dosyalarını Kopyala
    print("\n[3/5] Kök dosyaları kopyalanıyor...")
    for f in ROOT_FILES:
        src = os.path.join(BASE_DIR, f)
        dst = os.path.join(OUTPUT_DIR, f)
        if os.path.exists(src):
            shutil.copy2(src, dst)
            print(f"  -> {f}")

    # 4. İstemci Başlatıcı ve Kurulum Scriptlerini Oluştur
    print("\n[4/5] İstemci 'Calistir.bat', 'Kurulum.bat' ve rehber oluşturuluyor...")

    # Calistir.bat
    calistir_content = (
        "@echo off\r\n"
        "setlocal\r\n"
        "cd /d \"%~dp0\"\r\n"
        "chcp 65001 > nul\r\n"
        "title QR Compare - Akıllı Karekod & BKST Sistemi\r\n"
        "\r\n"
        ":: 1. Önceden açık kalmış 5000 portunu temizle\r\n"
        "for /f \"tokens=5\" %%a in ('netstat -aon ^| findstr :5000 ^| findstr LISTENING') do (\r\n"
        "    taskkill /F /PID %%a >nul 2>&1\r\n"
        ")\r\n"
        "\r\n"
        ":: 2. Native Masaüstü Yürütücüsü (QR_Compare.exe) Varsa Başlat\r\n"
        "if exist \"QR_Compare.exe\" (\r\n"
        "    start \"\" \"QR_Compare.exe\"\r\n"
        "    exit /b 0\r\n"
        ")\r\n"
        "\r\n"
        ":: 3. Python Launcher ile Başlat\r\n"
        "where python >nul 2>&1\r\n"
        "if %ERRORLEVEL% NEQ 0 (\r\n"
        "    echo.\r\n"
        "    echo [!] HATA: Python bulunamadı!\r\n"
        "    echo     Lütfen önce 'Kurulum.bat' dosyasını çalıştırarak gerekli kurulumu yapınız.\r\n"
        "    echo.\r\n"
        "    pause\r\n"
        "    exit /b 1\r\n"
        ")\r\n"
        "\r\n"
        "where pythonw >nul 2>&1\r\n"
        "if %ERRORLEVEL% EQU 0 (\r\n"
        "    start \"\" pythonw launcher.py\r\n"
        ") else (\r\n"
        "    start \"\" python launcher.py\r\n"
        ")\r\n"
        "exit /b 0\r\n"
    )
    with open(os.path.join(OUTPUT_DIR, "Calistir.bat"), "w", encoding="utf-8") as f:
        f.write(calistir_content)

    # Kurulum.bat
    kurulum_content = (
        "@echo off\r\n"
        "setlocal\r\n"
        "cd /d \"%~dp0\"\r\n"
        "chcp 65001 > nul\r\n"
        "title QR Compare - Yeni Cihaz Otomatik Kurulum Sihirbazı\r\n"
        "\r\n"
        "echo ============================================================\r\n"
        "echo      QR COMPARE - YENİ CİHAZ OTOMATİK KURULUM SİHİRBAZI\r\n"
        "echo ============================================================\r\n"
        "echo.\r\n"
        "\r\n"
        ":: 1. Python Kontrolü\r\n"
        "echo [1/3] Python kontrol ediliyor...\r\n"
        "where python >nul 2>&1\r\n"
        "if %ERRORLEVEL% NEQ 0 (\r\n"
        "    echo.\r\n"
        "    echo [!] HATA: Sistemde Python yüklü bulunamadı!\r\n"
        "    echo     Lütfen https://www.python.org/downloads/ adresinden\r\n"
        "    echo     Python 3.11 veya üzeri sürümü indirip kurunuz.\r\n"
        "    echo     (Kurulum sırasında 'Add python.exe to PATH' kutusunu MUTLAKA işaretleyin!)\r\n"
        "    echo.\r\n"
        "    pause\r\n"
        "    exit /b 1\r\n"
        ")\r\n"
        "python --version\r\n"
        "\r\n"
        ":: 2. Kütüphaneleri Yükle\r\n"
        "echo.\r\n"
        "echo [2/3] Gerekli Python kütüphaneleri yükleniyor (requirements.txt)...\r\n"
        "python -m pip install --upgrade pip >nul 2>&1\r\n"
        "python -m pip install -r requirements.txt\r\n"
        "if %ERRORLEVEL% NEQ 0 (\r\n"
        "    echo.\r\n"
        "    echo [!] UYARI: Kütüphaneler yüklenirken hata oluştu.\r\n"
        "    echo     İnternet bağlantınızı kontrol edip tekrar deneyiniz.\r\n"
        "    pause\r\n"
        "    exit /b 1\r\n"
        ")\r\n"
        "\r\n"
        ":: 3. Çalışma Dizinlerini Hazırla\r\n"
        "echo.\r\n"
        "echo [3/3] Çalışma dizinleri hazırlanıyor...\r\n"
        "if not exist \"data\" mkdir \"data\"\r\n"
        "if not exist \"logs\" mkdir \"logs\"\r\n"
        "\r\n"
        "echo.\r\n"
        "echo ============================================================\r\n"
        "echo  [BAŞARILI] Kurulum eksiksiz tamamlandı!\r\n"
        "echo  Uygulamayı başlatmak için 'Calistir.bat' veya 'QR_Compare.exe'\r\n"
        "echo  dosyasını çalıştırabilirsiniz.\r\n"
        "echo ============================================================\r\n"
        "echo.\r\n"
        "pause\r\n"
        "exit /b 0\r\n"
    )
    with open(os.path.join(OUTPUT_DIR, "Kurulum.bat"), "w", encoding="utf-8") as f:
        f.write(kurulum_content)

    # KURULUM_REHBERI.md
    rehber_content = """# QR COMPARE - YENİ CİHAZ KURULUM REHBERİ

Bu klasör, QR Compare uygulamasını yeni bir bayi veya çalışan bilgisayarına yüklemek için gerekli tüm dosyaları içerir.

---

## 🚀 Hızlı Başlangıç (3 Adım)

### 1. Adım: Python Kurulumu (Eğer bilgisayarda yüklü değilse)
- [python.org/downloads](https://www.python.org/downloads/) adresinden **Python 3.11** veya üzerini indirin.
- Kurulum sihirbazını başlatırken en altta bulunan **"Add python.exe to PATH"** seçeneğini **mutlaka işaretleyin**.
- Kurulumu tamamlayın.

### 2. Adım: Tek Tıkla Kurulum
- Klasör içerisindeki **`Kurulum.bat`** dosyasına çift tıklayın.
- Gerekli kütüphaneler (`Flask`, `Waitress`, `Pandas`, `Cryptography`, vb.) otomatik olarak yüklenecektir.
- Ekranda `[BAŞARILI] Kurulum eksiksiz tamamlandı!` yazısını gördüğünüzde pencereyi kapatabilirsiniz.

### 3. Adım: Uygulamayı Başlatma
- Masaüstünden veya klasörden **`QR_Compare.exe`** (veya **`Calistir.bat`**) dosyasına çift tıklayın.
- Uygulama penceresi açılacak ve doğrudan Bayi Giriş ekranı (`/login`) gelecektir.

---

## 📁 Dosya ve Klasör Düzeni

| Dosya / Klasör | Açıklama |
|---|---|
| **`QR_Compare.exe`** | Windows yerel masaüstü başlatıcısı (WebView2 destekli) |
| **`Calistir.bat`** | Tek tıkla uygulamayı başlatan komut dosyası |
| **`Kurulum.bat`** | İlk kurulum sihirbazı (Python bağımlılıklarını kurar) |
| **`Guncelle.bat`** | Merkez sunucudan en güncel sürümü indiren güncelleme aracı |
| **`Kapat.bat`** | Uygulama ve tüm arka plan servislerini güvenle sonlandırır |
| **`QR_Compare.apk`** | Depo ve barkod sayımı yapacak personel için Android mobil uygulama paketi |
| **`app.py`** | İstemci Flask/Waitress yerel motoru |
| **`launcher.py`** | Açılış ekranı (splash screen) ve tarayıcı başlatıcısı |
| **`blueprints/`** | Web arayüz rotaları |
| **`services/`** | BKST, GS1 çözücü ve senkronizasyon iş mantığı |
| **`templates/`** | HTML ekran şablonları |
| **`static/`** | CSS, JS, ses ve görsel varlıklar |

---

## 🔒 Güvenlik ve İzolasyon Notları
- Bu paket tamamen **istemci (client)** modunda çalışır.
- Merkez sunucu yetkisi veya tünel sağlayıcı dosyaları içermez.
- İlk açılışta yerel SQLite veritabanı otomatik olarak oluşturulur.
- Bakanlık (BKST) şifreleri ve oturum anahtarları cihaz üzerinde PBKDF2 + AES-256 (GCM) ile şifrelenir.
"""
    with open(os.path.join(OUTPUT_DIR, "KURULUM_REHBERI.md"), "w", encoding="utf-8") as f:
        f.write(rehber_content)

    # 5. Güvenlik ve İzolasyon Doğrulaması
    print("[5/5] Güvenlik ve sunucu izolasyonu denetleniyor...")
    forbidden_found = []
    for root, dirs, files in os.walk(OUTPUT_DIR):
        for f in files:
            if f in FORBIDDEN_FILES:
                forbidden_found.append(os.path.join(root, f))
    if forbidden_found:
        print(f"[!] HATA: İstemci paketinde yasaklı dosyalar tespit edildi: {forbidden_found}")
        for p in forbidden_found:
            os.remove(p)
            print(f"    -> Kaldırıldı: {p}")
    else:
        print("  ✅ Sıfır sızıntı: Sunucu işaretçisi veya yetkili dosya bulunamadı!")

    # Özet Rapor
    total_files = sum(len(files) for _, _, files in os.walk(OUTPUT_DIR))
    total_size_mb = sum(
        os.path.getsize(os.path.join(root, f))
        for root, _, files in os.walk(OUTPUT_DIR)
        for f in files
    ) / (1024 * 1024)

    print("\n" + "=" * 70)
    print(f"🎉 İSTEMCİ UYGULAMA PAKETİ BAŞARIYLA OLUŞTURULDU!")
    print(f"[*] Konum        : {OUTPUT_DIR}")
    print(f"[*] Toplam Dosya : {total_files}")
    print(f"[*] Toplam Boyut : {total_size_mb:.2f} MB")
    print("=" * 70)

if __name__ == "__main__":
    create_client_package()
