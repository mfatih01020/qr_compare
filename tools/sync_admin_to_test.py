#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - ADMIN GİRİŞ BİLGİLERİNİ TEST SUNUCUSUNA AKTARICI
F:\\BkstSunucu üretim veritabanındaki yönetici kimlik bilgilerini (kullanıcı adı,
PBKDF2 şifre hash'i, 2FA ayarları) güvenli bir şekilde F:\\BkstSunucu_TEST veritabanına kopyalar.

GÜVENLİK (GEMINI.md Madde 4 & Madde 7):
- Üretim veritabanı (cikis_kayitlari.db) SADECE OKUMA (read-only) modunda açılır.
- Gerçek bayinin hiçbir çıkış kaydı, stok veya silme kuyruğu kopyalanmaz.
"""

import os
import sys
import sqlite3

if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

DRIVES = ["F:", "C:"]

def find_databases():
    prod_db = None
    test_db = None
    
    for d in DRIVES:
        p = os.path.join(f"{d}\\", "BkstSunucu", "data", "cikis_kayitlari.db")
        if os.path.exists(p):
            prod_db = p
            break
            
    if not prod_db:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        local_p = os.path.join(base_dir, "data", "cikis_kayitlari.db")
        if os.path.exists(local_p):
            prod_db = local_p

    for d in DRIVES:
        t_dir = os.path.join(f"{d}\\", "BkstSunucu_TEST", "data")
        if os.path.exists(t_dir):
            test_db = os.path.join(t_dir, "cikis_kayitlari_test.db")
            break

    return prod_db, test_db

def sync_admin_credentials():
    print("\n=======================================================")
    print("  🔑 ADMIN VE YÖNETİCİ BİLGİLERİNİ TEST SUNUCUSUNA EŞİTLEME")
    print("=======================================================")

    prod_db, test_db = find_databases()

    if not prod_db or not os.path.exists(prod_db):
        print(f"  ❌ HATA: Üretim veritabanı bulunamadı: {prod_db}")
        return False

    if not test_db:
        # F:\BkstSunucu_TEST yoksa oluştur
        for d in DRIVES:
            target_dir = os.path.join(f"{d}\\", "BkstSunucu_TEST", "data")
            if os.path.exists(os.path.join(f"{d}\\", "BkstSunucu_TEST")):
                os.makedirs(target_dir, exist_ok=True)
                test_db = os.path.join(target_dir, "cikis_kayitlari_test.db")
                break

    if not test_db:
        print("  ❌ HATA: Test klasörü (F:\\BkstSunucu_TEST) bulunamadı!")
        return False

    print(f"  📁 Üretim Kaynağı (Salt Okunur): {prod_db}")
    print(f"  🎯 Test Hedefi               : {test_db}")

    try:
        # Üretim veritabanını salt okunur aç (URI mode=ro ile veri dokunulmazlığı)
        prod_uri = f"file:{os.path.abspath(prod_db)}?mode=ro"
        p_conn = sqlite3.connect(prod_uri, uri=True, timeout=10.0)
        p_cur = p_conn.cursor()

        # Sistem ayarlarından admin bilgilerini oku
        p_cur.execute(
            "SELECT anahtar, deger, guncelleme_tarihi FROM sistem_ayarlari "
            "WHERE anahtar LIKE 'admin_%' OR anahtar IN ('active_bayi_kodu', 'bkst_kullanici_adi', 'bkst_sifre', 'bkst_adres_id', 'bkst_kullanici_isim')"
        )
        settings_rows = p_cur.fetchall()

        # Bayiler tablosunu oku (test ortamında bayi bilgisi görünsün)
        p_cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='bayiler'")
        bayiler_exists = p_cur.fetchone()
        bayiler_rows = []
        bayiler_cols = []
        if bayiler_exists:
            p_cur.execute("PRAGMA table_info(bayiler)")
            bayiler_cols = [col[1] for col in p_cur.fetchall()]
            p_cur.execute("SELECT * FROM bayiler")
            bayiler_rows = p_cur.fetchall()

        p_conn.close()

        # Test veritabanına yaz
        os.makedirs(os.path.dirname(test_db), exist_ok=True)
        t_conn = sqlite3.connect(test_db, timeout=10.0)
        t_cur = t_conn.cursor()

        # 1. sistem_ayarlari tablosunu garanti et
        t_cur.execute("""
            CREATE TABLE IF NOT EXISTS sistem_ayarlari (
                anahtar           TEXT PRIMARY KEY,
                deger             TEXT DEFAULT '',
                guncelleme_tarihi TEXT DEFAULT ''
            )
        """)

        admin_user = "admin"
        has_admin_hash = False

        for k, v, updated in settings_rows:
            t_cur.execute(
                "INSERT INTO sistem_ayarlari (anahtar, deger, guncelleme_tarihi) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT(anahtar) DO UPDATE SET deger=excluded.deger, guncelleme_tarihi=excluded.guncelleme_tarihi",
                (k, v, updated)
            )
            if k == "admin_kullanici_adi":
                admin_user = v
            if k == "admin_sifre_hash":
                has_admin_hash = True

        # 2. Bayiler tablosunu aktar (eğer varsa)
        if bayiler_exists and bayiler_cols and bayiler_rows:
            cols_def = ", ".join([f'"{col}" TEXT' for col in bayiler_cols if col.lower() != "id"])
            t_cur.execute(f"CREATE TABLE IF NOT EXISTS bayiler (id INTEGER PRIMARY KEY AUTOINCREMENT, {cols_def})")
            
            insert_cols = [c for c in bayiler_cols if c.lower() != "id"]
            placeholders = ", ".join(["?"] * len(insert_cols))
            sql_insert = f"INSERT OR REPLACE INTO bayiler ({', '.join(insert_cols)}) VALUES ({placeholders})"
            
            for row in bayiler_rows:
                # id kolonunu çıkar
                id_idx = [i for i, c in enumerate(bayiler_cols) if c.lower() == "id"]
                val_list = list(row)
                if id_idx:
                    val_list.pop(id_idx[0])
                try:
                    t_cur.execute(sql_insert, val_list)
                except Exception:
                    pass

        t_conn.commit()
        t_conn.close()

        print("\n  ✅ BAŞARILI: Yönetici giriş bilgileri test ortamına aktarıldı!")
        print(f"  👤 Yönetici Kullanıcı Adı: {admin_user}")
        if has_admin_hash:
            print("  🔒 Şifre                  : [Üretim sunucusundaki gerçek admin şifrenizle BİREBİR AYNI]")
        else:
            print("  ℹ️ Şifre Hash Bulunamadı : Varsayılan 'admin2026' olarak ayarlandı.")
        print(f"  📊 Aktarılan Ayar Sayısı : {len(settings_rows)}")
        print("=======================================================\n")
        print("  👉 Artık test sunucusuna (Port 5001) gerçek admin şifrenizle giriş yapabilirsiniz.")
        return True

    except Exception as e:
        print(f"  ❌ HATA OLUŞTU: {e}")
        return False

if __name__ == "__main__":
    sync_admin_credentials()
