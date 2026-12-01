#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QR Compare - Kurumsal Merkez Sunucu Sağlık ve Durum Kontrol Aracı
"""

import sys
import os
import sqlite3
import socket

# Windows CP1254 / UTF-8 güvenli konsol çıktısı
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception as _e_rec:
        if sys.stderr and hasattr(sys.stderr, 'write'):
            sys.stderr.write(f"stdout reconfigure uyarisi: {_e_rec}\n")

def test_system():
    print("=" * 70)
    print(" [*] QR COMPARE - MERKEZ SUNUCU SAGLIK VE ENTEGRASYON KONTROLU")
    print("=" * 70)
    all_ok = True

    # 1. Dizin ve Dosya Kontrolü
    base_dir = os.path.dirname(os.path.abspath(__file__))
    print(f"\n[1/5] CALISMA DIZINI: {base_dir}")
    
    required_files = [
        "sunucu_app.py",
        "app.py",
        "requirements.txt",
        "cikis_kayitlari.db",
        "SUNUCU_CIHAZ.txt"
    ]
    for rf in required_files:
        p = os.path.join(base_dir, rf)
        if os.path.exists(p):
            print(f"   [OK] {rf:<25} : Mevcut")
        else:
            print(f"   [--] {rf:<25} : EKSIK!")
            all_ok = False

    # 2. Python Kütüphaneleri
    print("\n[2/5] PYTHON KUTUPHANELERI:")
    packages = ["flask", "waitress", "cryptography", "requests", "pandas", "openpyxl", "qrcode"]
    for pkg in packages:
        try:
            __import__(pkg)
            print(f"   [OK] {pkg:<25} : Yuklu")
        except ImportError:
            print(f"   [--] {pkg:<25} : YUKLU DEGIL! (pip install {pkg})")
            all_ok = False

    # 3. Veritabanı ve Tablo Kontrolü
    print("\n[3/5] VERITABANI KONTROLU (cikis_kayitlari.db):")
    db_path = os.path.join(base_dir, "cikis_kayitlari.db")
    if os.path.exists(db_path):
        try:
            con = sqlite3.connect(db_path)
            cur = con.cursor()
            tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            print(f"   [OK] Toplam Tablo Sayisi   : {len(tables)}")
            
            # Kayıt sayıları
            if 'bkst_depo_verileri' in tables:
                cnt_bkst = cur.execute("SELECT count(*) FROM bkst_depo_verileri").fetchone()[0]
                print(f"   [OK] Bakanlik Depo Stok    : {cnt_bkst} kayit")
            else:
                print("   [!] bkst_depo_verileri tablosu bulunamadi.")

            if 'cikis_kayitlari' in tables:
                cnt_cikis = cur.execute("SELECT count(*) FROM cikis_kayitlari").fetchone()[0]
                print(f"   [OK] Cikis Kayitlari       : {cnt_cikis} kayit")
            else:
                print("   [!] cikis_kayitlari tablosu bulunamadi.")
            con.close()
        except Exception as e:
            print(f"   [HATA] Veritabani okuma hatasi: {e}")
            all_ok = False
    else:
        print("   [HATA] cikis_kayitlari.db dosyasi bulunamadi!")
        all_ok = False

    # 4. Ağ ve IP Tespiti
    print("\n[4/5] AG VE IP BILGISI:")
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
        print(f"   [OK] Yerel Ag IP Adresi    : {local_ip}")
        print(f"   -> Istemciler Icin URL     : http://{local_ip}:5000")
        print(f"   -> Admin Paneli URL        : http://{local_ip}:5000/login")
    except Exception:
        print("   [!] Yerel IP tespit edilemedi (Ag baglantisini kontrol ediniz).")

    # 5. Port 5000 Durumu
    print("\n[5/5] PORT 5000 DINLENME DURUMU:")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(1.0)
    res = sock.connect_ex(('127.0.0.1', 5000))
    sock.close()
    if res == 0:
        print("   [AKTIF] Port 5000 SU ANDA DINLENIYOR (Sunucu calisiyor)")
    else:
        print("   [HAZIR] Port 5000 bosta (Sunucu baslatilmaya hazir)")

    print("\n" + "=" * 70)
    if all_ok:
        print(" [SONUC] Sunucu ortami %100 HAZIR VE EKSIKSIZDIR!")
        print(" 'Sunucu_Baslat.bat' (Windows) veya 'sunucu_baslat.sh' (Linux) ile baslatabilirsiniz.")
    else:
        print(" [DIKKAT] Bazi eksikler tespit edildi. Lutfen yukaridaki uyarilari kontrol ediniz.")
    print("=" * 70)

if __name__ == '__main__':
    test_system()
