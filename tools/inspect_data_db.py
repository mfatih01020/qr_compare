import sqlite3, os

db_path = os.path.join('data', 'cikis_kayitlari.db')
if os.path.exists(db_path):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [t[0] for t in cur.fetchall()]
    print("Tables in data/cikis_kayitlari.db:")
    for t in tables:
        cur.execute(f"SELECT COUNT(*) FROM [{t}]")
        cnt = cur.fetchone()[0]
        print(f"  {t}: {cnt}")
    
    # Check bkst_depo_verileri
    if 'bkst_depo_verileri' in tables:
        cur.execute("SELECT COUNT(*), COUNT(DISTINCT urun_adi) FROM bkst_depo_verileri")
        print("bkst_depo_verileri:", cur.fetchone())
        cur.execute("SELECT urun_adi, COUNT(*) FROM bkst_depo_verileri GROUP BY urun_adi LIMIT 10")
        print("Sample products:", cur.fetchall())
        
    conn.close()
