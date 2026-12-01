import sqlite3, os

for db_path in ['cikis_kayitlari.db', 'barkodlar.db', 'depo.db']:
    if os.path.exists(db_path):
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [t[0] for t in cur.fetchall()]
        print(f"=== DB: {db_path} ===")
        print("Tables:", tables)
        for t in tables:
            try:
                cur.execute(f"SELECT COUNT(*) FROM [{t}]")
                cnt = cur.fetchone()[0]
                print(f"  {t}: {cnt} rows")
            except Exception as e:
                print(f"  {t}: error {e}")
        conn.close()
