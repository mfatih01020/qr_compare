# -*- coding: utf-8 -*-
"""
OTA Remote Deploy Script
Bu araç, istemcide yapılan güncel kodları (app.py, templates, static)
Cloudflare üzerinden çalışan uzak merkez sunucuya canlı olarak yükler (deploy eder).
"""

import os
import sys
import base64
import hmac
import hashlib
import json
import requests

if sys.platform.startswith('win'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
SUNUCU_ADRESI_TXT = os.path.join(BASE_DIR, "sunucu_adresi.txt")
SECRET_PATH = os.path.join(BASE_DIR, ".flask_secret")

FIREBASE_RELAY_URL = "https://qr-stok-64d79-default-rtdb.europe-west1.firebasedatabase.app/server_info.json"

def get_remote_url():
    if os.path.exists(SUNUCU_ADRESI_TXT):
        with open(SUNUCU_ADRESI_TXT, "r", encoding="utf-8") as f:
            url = f.read().strip()
            if url:
                try:
                    r = requests.get(f"{url}/api/system/version", timeout=3.0)
                    if r.status_code == 200:
                        return url
                except Exception:
                    pass

    # Firebase üzerinden canlı URL'yi al
    try:
        r = requests.get(FIREBASE_RELAY_URL, timeout=4.0)
        if r.status_code == 200:
            data = r.json()
            f_url = data.get("tunnel_url", "").strip()
            if f_url:
                with open(SUNUCU_ADRESI_TXT, "w", encoding="utf-8") as fw:
                    fw.write(f_url)
                return f_url
    except Exception:
        pass

    # Yerel ağ (192.168.1.X:5000) kontrolü
    for local_cand in ["http://127.0.0.1:5000"]:
        try:
            r = requests.get(f"{local_cand}/api/system/version", timeout=1.5)
            if r.status_code == 200:
                return local_cand
        except Exception:
            pass

    return None

def get_deploy_secret():
    candidate_paths = [
        os.path.join(BASE_DIR, "data", ".flask_secret"),
        os.path.join(BASE_DIR, ".flask_secret"),
        os.path.join(BASE_DIR, "sunucu dosyaları", "data", ".flask_secret"),
        os.path.join(BASE_DIR, "sunucu dosyaları", ".flask_secret")
    ]
    for p in candidate_paths:
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    secret = f.read().strip()
                    if secret:
                        return hmac.new(secret.encode("utf-8"), b"OTA_REMOTE_DEPLOY_V1", hashlib.sha256).hexdigest()
            except Exception:
                pass
    return None

def deploy():
    target_url = get_remote_url()
    if not target_url:
        print("❌ Hata: sunucu_adresi.txt bulunamadı veya boş.")
        return False

    print(f"📡 Uzak Sunucu Adresi: {target_url}")
    deploy_secret = get_deploy_secret()
    if not deploy_secret:
        print("❌ Hata: .flask_secret bulunamadı.")
        return False

    files_to_send = [
        'app.py',
        'sunucu_app.py',
        'sunucu_supervisor.py',
        'version.json',
    ]
    for sub in ['core', 'blueprints', 'services', 'models', 'workers', 'templates', 'static', 'repositories', 'schemas', 'clients', 'tools']:
        sub_path = os.path.join(BASE_DIR, sub)
        if os.path.exists(sub_path):
            for r, _, fls in os.walk(sub_path):
                if '__pycache__' in r:
                    continue
                for f_name in fls:
                    if f_name.endswith(('.py', '.html', '.js', '.css', '.json', '.txt')):
                        rel = os.path.relpath(os.path.join(r, f_name), BASE_DIR).replace('\\', '/')
                        if rel not in files_to_send:
                            files_to_send.append(rel)

    files_payload = {}
    for rel in files_to_send:
        fpath = os.path.join(BASE_DIR, *rel.split('/'))
        if not os.path.exists(fpath) and os.path.exists(os.path.join(BASE_DIR, 'sunucu dosyaları', *rel.split('/'))):
            fpath = os.path.join(BASE_DIR, 'sunucu dosyaları', *rel.split('/'))
        if os.path.exists(fpath):
            with open(fpath, 'rb') as f_in:
                files_payload[rel] = base64.b64encode(f_in.read()).decode('ascii')

    from services.two_factor_service import TwoFactorAuthService
    tfa_deploy = TwoFactorAuthService()
    plain_2fa_sec = tfa_deploy.get_decrypted_secret() if tfa_deploy.is_2fa_enabled() else ""

    payload = {
        'deploy_secret': deploy_secret,
        'files': files_payload,
        'restart_tunnel': False,
        'restart_server': True,
        'sync_2fa_secret': plain_2fa_sec,
        'reset_2fa': not bool(plain_2fa_sec)
    }
    # Gerekirse ortam değişkeni verilirse yönetici oturumu denenir (hızlı deneme)
    admin_u = os.environ.get('OTA_ADMIN_USER', 'admin')
    admin_p = os.environ.get('OTA_ADMIN_PASS', '')
    if not admin_p:
        print("❌ OTA_ADMIN_PASS ortam değişkeni tanımlı değil (kaynak koda gömülü varsayılan parola kaldırıldı).")
        return False
    http = requests.Session()
    http.headers.update({
        'X-Device-Id': 'ota_deploy_runner',
        'X-Deploy-Secret': deploy_secret
    })
    try:
        print("🔐 Uzak sunucuya yönetici kimliği doğrulanıyor...")
        r_lg = http.post(f"{target_url}/api/system/login", json={
            'username': admin_u,
            'password': admin_p
        }, timeout=5.0)
        if r_lg.status_code == 200:
            lg_data = r_lg.json() if r_lg.text else {}
            tok = lg_data.get('admin_token') or lg_data.get('token')
            if tok:
                http.headers.update({
                    'Authorization': f'Bearer {tok}',
                    'X-Admin-Token': tok
                })
            print("🔑 Yönetici oturumu ve yetki belirteci başarıyla alındı.")
        else:
            print(f"⚠️ Yönetici girişi HTTP {r_lg.status_code}: {r_lg.text[:100]}")
    except Exception as e_login:
        print(f"⚠️ Yönetici girişi sırasında uyarı: {e_login}")

    print(f"📦 {len(files_payload)} dosya paketlendi, uzak sunucuya gönderiliyor...")
    try:
        resp = http.post(
            f"{target_url}/api/sync/remote_deploy",
            json=payload,
            timeout=60.0
        )
        if resp.status_code == 200:
            print("✅ OTA Deploy Başarılı:")
            print(resp.json())
            return True
        else:
            print(f"❌ Deploy Başarısız (HTTP {resp.status_code}): {resp.text}")
            return False
    except Exception as e:
        print(f"❌ Sunucu bağlantı hatası: {e}")
        return False

if __name__ == "__main__":
    success = deploy()
    sys.exit(0 if success else 1)
