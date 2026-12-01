import sys
sys.path.insert(0, '.')
from app import app
import json

client = app.test_client()

# 1. Admin login and check admin exit list for bayi_ornek
with client.session_transaction() as sess:
    sess['is_admin'] = True

resp = client.get('/api/admin/bayi/bayi_ornek/cikis_listesi')
print("--- ADMIN EXIT LIST ENDPOINT ---")
print("Status code:", resp.status_code)
d = resp.get_json()
print("Success:", d.get('success'))
print("Items count:", len(d.get('items', [])))
print("Deleted count:", len(d.get('deleted_items', [])))
if d.get('items'):
    print("First item sample:", d['items'][0])

# 2. Dealer session login and check /api/cikis/listesi
client2 = app.test_client()
with client2.session_transaction() as sess:
    sess['dealer_logged_in'] = True
    sess['active_bayi_kodu'] = 'bayi_ornek'
    sess['dealer_username'] = '10000000146'

resp2 = client2.get('/api/cikis/listesi')
print("\n--- DEALER /api/cikis/listesi ENDPOINT ---")
print("Status code:", resp2.status_code)
d2 = resp2.get_json()
print("Success:", d2.get('success'))
print("Toplam:", d2.get('toplam'))
print("Kayitlar count:", len(d2.get('kayitlar', [])))
if d2.get('kayitlar'):
    print("First kayit sample:", d2['kayitlar'][0])
