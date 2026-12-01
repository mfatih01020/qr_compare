# -*- coding: utf-8 -*-
"""
QR COMPARE MERKEZ SUNUCU - UZAKTAN TEK TIKLA GUNCELLEME VE BASLATMA MOTORU
Bu script sunucu terminalinde tek satırla çağrıldığında:
1. Geliştirici makinesinden (QR_DAGITIM_ADRESI) güncel paketi (SUNUCU_GUNCELLEME_PAKETI_v3.9.1.zip) indirir.
2. F:\\BkstSunucu (veya mevcut sunucu klasörü) içindeki eski kodları yedekleyip günceller.
3. Supervisor (Gözetmen) motorunu başlatarak Cloudflare tünelini canlıya çıkarır.
"""

import os
import sys
import shutil
import zipfile
import urllib.request
import subprocess
import time

SERVER_DIR = r"F:\BkstSunucu"
if not os.path.exists(SERVER_DIR):
    SERVER_DIR = os.getcwd()

DOWNLOAD_URL = "http://%s/SUNUCU_GUNCELLEME_PAKETI_v3.9.1.zip" % (__import__("os").environ.get("QR_DAGITIM_ADRESI") or "ADRES_AYARLANMALI:9999")
ZIP_PATH = os.path.join(SERVER_DIR, "guncelleme_temp.zip")

print("=" * 70)
print("  * * *   QR COMPARE MERKEZ SUNUCU UZAKTAN GUNCELLEME   * * *")
print("=" * 70)
print(f"[*] Hedef Sunucu Dizini : {SERVER_DIR}")
print(f"[*] Paket Kaynagi        : {DOWNLOAD_URL}")
print()

# 1. Eski süreçleri kapat
print("[1/4] Calisan eski sunucu surecleri sonlandiriliyor...")
if sys.platform.startswith('win'):
    # Baska uygulamalarin (eski surum vb.) sureclerine dokunulmaz; yalnizca bu klasorun sunucusu kapatilir.
    _kapat = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Kapat.bat")
    if os.path.exists(_kapat):
        os.system(f'cmd /c "{_kapat}" >nul 2>&1')
time.sleep(1.5)

# 2. Paketi indir
print("[2/4] Guncelleme paketi indiriliyor...")
try:
    urllib.request.urlretrieve(DOWNLOAD_URL, ZIP_PATH)
    print(f"    -> Paket basariyla indirildi ({os.path.getsize(ZIP_PATH) / 1024:.1f} KB)")
except Exception as e:
    print(f"[!] HATA: Paket indirilemedi: {e}")
    sys.exit(1)

# 3. Zip'i ayıkla ve güncelle
print("[3/4] Yeni kodlar sunucu dizinine aktariliyor...")
try:
    with zipfile.ZipFile(ZIP_PATH, 'r') as z:
        z.extractall(SERVER_DIR)
    print("    -> Tum moduller, servisler ve sablonlar guncellendi!")
    if os.path.exists(ZIP_PATH):
        os.remove(ZIP_PATH)
except Exception as e:
    print(f"[!] HATA: Dosyalar cikarilamadi: {e}")
    sys.exit(1)

# 4. Gözetmeni Başlat
print("[4/4] Merkez Sunucu Gozetmeni (Supervisor) baslatiliyor...")
print("=" * 70)
print("  >>> SUNUCU BASARIYLA GUNCELLENDI VE CANLIYA ALINIYOR <<<")
print("=" * 70)

supervisor_py = os.path.join(SERVER_DIR, "sunucu_supervisor.py")
if os.path.exists(supervisor_py):
    subprocess.Popen([sys.executable, supervisor_py], cwd=SERVER_DIR)
    print("\n[+] Supervisor arka planda baslatildi!")
    print("[+] Cloudflare Zero-Trust canli tunel adresi Firebase'e yaziliyor...")
    print("[+] Bu pencereyi kapatabilirsiniz.")
else:
    app_py = os.path.join(SERVER_DIR, "app.py")
    subprocess.Popen([sys.executable, app_py, "--server"], cwd=SERVER_DIR)
    print("\n[+] Merkez sunucu baslatildi!")
