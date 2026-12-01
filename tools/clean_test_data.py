import sqlite3

def clean_database(db_path="cikis_kayitlari.db"):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    
    print(f"--- Cleaning test artifacts from {db_path} ---")
    
    # 1. Bayiler
    cur.execute("""
        DELETE FROM bayiler 
        WHERE bayi_kodu LIKE 'iso_%'
           OR bayi_kodu LIKE 'sync_%'
           OR bayi_kodu LIKE 'perf_%'
           OR bayi_kodu LIKE 'integ_%'
           OR bayi_kodu LIKE 'api_%'
           OR bayi_kodu LIKE 'test_%'
           OR bayi_kodu LIKE 'unapproved_%'
           OR bayi_kodu LIKE '%--%'
           OR bayi_adi LIKE '%DROP TABLE%'
           OR bayi_adi LIKE '%--%'
           OR bayi_adi LIKE '%kayitsiz_kullanici%'
           OR bayi_adi LIKE 'Performans Test%'
           OR bayi_adi LIKE '%Test Bayi%'
           OR bayi_adi LIKE '%zole Bayi%'
    """)
    print(f"Cleaned bayiler: {cur.rowcount} rows removed.")
    
    # 2. Cikis Kayitlari
    cur.execute("""
        DELETE FROM cikis_kayitlari 
        WHERE bayi_kodu LIKE 'iso_%'
           OR bayi_kodu LIKE 'sync_%'
           OR bayi_kodu LIKE 'perf_%'
           OR bayi_kodu LIKE 'test_%'
           OR bayi_kodu LIKE 'integ_%'
           OR bayi_kodu LIKE 'api_%'
           OR urun_adi LIKE 'sync_%'
           OR urun_adi LIKE 'perf_%'
           OR urun_adi LIKE 'test_%'
    """)
    print(f"Cleaned cikis_kayitlari: {cur.rowcount} rows removed.")
    
    # 3. BKST Depo Verileri
    cur.execute("""
        DELETE FROM bkst_depo_verileri 
        WHERE kullanici_adi LIKE 'test_%'
           OR kullanici_adi LIKE 'integ_%'
           OR urun_adi LIKE 'test_%'
    """)
    print(f"Cleaned bkst_depo_verileri: {cur.rowcount} rows removed.")
    
    # 4. Satis Arsivi
    cur.execute("""
        DELETE FROM satis_arsivi 
        WHERE bayi_kodu LIKE 'iso_%'
           OR bayi_kodu LIKE 'test_%'
           OR bayi_kodu LIKE 'sync_%'
           OR bayi_kodu LIKE 'perf_%'
           OR urun_adi LIKE 'test_%'
    """)
    print(f"Cleaned satis_arsivi: {cur.rowcount} rows removed.")
    
    # 5. Senkron Silme Kuyrugu
    cur.execute("""
        DELETE FROM senkron_silme_kuyrugu 
        WHERE bayi_kodu LIKE 'iso_%'
           OR bayi_kodu LIKE 'sync_%'
           OR bayi_kodu LIKE 'perf_%'
           OR bayi_kodu LIKE 'test_%'
           OR bayi_kodu LIKE 'integ_%'
           OR bayi_kodu LIKE 'api_%'
    """)
    print(f"Cleaned senkron_silme_kuyrugu: {cur.rowcount} rows removed.")
    
    # 6. Debug Loglari
    cur.execute("""
        DELETE FROM debug_loglari 
        WHERE bayi_kodu LIKE 'iso_%'
           OR bayi_kodu LIKE 'sync_%'
           OR bayi_kodu LIKE 'perf_%'
           OR bayi_kodu LIKE 'test_%'
    """)
    print(f"Cleaned debug_loglari: {cur.rowcount} rows removed.")
    
    # 7. Mobile Quick Tokens
    cur.execute("""
        DELETE FROM mobile_quick_tokens 
        WHERE bayi_kodu LIKE 'test_%'
           OR dealer_name LIKE 'test_%'
    """)
    print(f"Cleaned mobile_quick_tokens: {cur.rowcount} rows removed.")
    
    # 8. BKST Ilac Rehberi
    cur.execute("""
        DELETE FROM bkst_ilac_rehberi 
        WHERE bku_adi LIKE 'test_%'
           OR bku_adi LIKE 'perf_%'
           OR bku_adi LIKE 'integ_%'
           OR clean_brand LIKE 'test_%'
           OR clean_brand LIKE 'perf_%'
           OR clean_brand LIKE 'integ_%'
    """)
    print(f"Cleaned bkst_ilac_rehberi: {cur.rowcount} rows removed.")
    
    # 9. Sistem Ayarlari
    cur.execute("""
        DELETE FROM sistem_ayarlari 
        WHERE anahtar LIKE 'perf_%'
           OR anahtar LIKE 'test_%'
    """)
    print(f"Cleaned sistem_ayarlari: {cur.rowcount} rows removed.")
    
    conn.commit()
    
    cur.execute("SELECT id, bayi_kodu, bayi_adi, durum FROM bayiler")
    remaining_dealers = cur.fetchall()
    print(f"\nRemaining legitimate bayiler ({len(remaining_dealers)}):")
    for d in remaining_dealers:
        print(f"  - ID: {d[0]} | Kodu: {d[1]} | Adı: {d[2]} | Durum: {d[3]}")
    
    cur.execute("SELECT COUNT(*) FROM cikis_kayitlari")
    print(f"Remaining cikis_kayitlari count: {cur.fetchone()[0]}")
    
    cur.execute("SELECT COUNT(*) FROM bkst_depo_verileri")
    print(f"Remaining bkst_depo_verileri count: {cur.fetchone()[0]}")
    
    conn.close()

if __name__ == "__main__":
    clean_database()
