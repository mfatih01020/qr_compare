import sys
sys.path.insert(0, '.')
import sqlite3
from app import decrypt_credential

conn = sqlite3.connect('cikis_kayitlari.db')
c = conn.cursor()
c.execute("SELECT id, bayi_kodu, bkst_kullanici, bkst_sifre, gln_no FROM bayiler WHERE bayi_kodu='bayi_ornek'")
row = c.fetchone()
print("Bayi row:", row)
if row:
    print("Decrypted user:", decrypt_credential(row[2]) if row[2] else "")
    print("Has password:", bool(row[3]))

# Check if there are exit list items for other dealers or silindi=0
c.execute("SELECT bayi_kodu, count(*) FROM cikis_kayitlari WHERE silindi=0 GROUP BY bayi_kodu")
print("Active exit counts by dealer:", c.fetchall())

# Check all items in cikis_kayitlari for bayi_ornek
c.execute("SELECT count(*), silindi, sync_durum FROM cikis_kayitlari WHERE bayi_kodu='bayi_ornek' GROUP BY silindi, sync_durum")
print("bayi_ornek exit items breakdown:", c.fetchall())
