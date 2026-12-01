# -*- coding: utf-8 -*-
"""
QR COMPARE - GITHUB'DAN OTOMATIK GUNCELLEME (BAYI/ISTEMCI BILGISAYARLARI)

Calisma sekli:
  * Baslaticida (launcher.py) ve admin panelindeki "guncelle" dugmesinde cagrilir.
  * Depodaki version.json, yerel version.json'dan YUKSEKSE guncellenir. Depoya yalnizca kod gondermek
    guncelleme baslatmaz; yayin kararini version.json'daki surum numarasini artirmak verir.
  * Yeni paket once bellekte dogrulanir (zip butunlugu, app.py + version.json, surum eslesmesi, .py sozdizimi),
    ezilecek dosyalar yedeklenir, sonra yazilir. Yeni surum acilmazsa launcher geri_al() ile eski surume doner
    ve o surumu "hatali" isaretler (tekrar denenmez).

Asla guncellenmeyen: veritabanlari, .env, anahtarlar, loglar, sunucu/tunel adresleri, tarayici profilleri.
Guncelleme yapilmayan makineler: .git klasoru olan (gelistirici), .dev_mode / SERVER_MODE / SUNUCU_CIHAZ.txt olan
(sunucu cihaz), OTOMATIK_GUNCELLEME_KAPALI dosyasi olan veya QR_OTOMATIK_GUNCELLEME=0 ortami olan.
"""

import io
import json
import os
import re
import shutil
import time
import zipfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DEPO = os.environ.get("QR_GUNCELLEME_DEPO", "mfatih01020/qr_compare")
DAL = os.environ.get("QR_GUNCELLEME_DAL", "main")
VERSION_URL = f"https://raw.githubusercontent.com/{DEPO}/{DAL}/version.json"
ZIP_URL = f"https://github.com/{DEPO}/archive/refs/heads/{DAL}.zip"

MAX_PAKET_BAYT = 150 * 1024 * 1024
KONTROL_ARALIK_SN = 1800
YEDEK_SAKLA = 3

KORUNAN_DOSYALAR = {
    '.env', '.master_key', '.flask_secret', '.session_token', '.mobile_qr_salt', 'sunucu_adresi.txt',
    'tunel_baglanti_adresi.txt', 'sunucu_cihaz.txt', 'server_mode', 'cloudflared.exe', 'cloudflared.pid',
    'instance.pid', 'bakanlik_giris_bilgileri.txt', 'ilk_admin_sifresi.txt', 'otomatik_guncelleme_kapali',
    '.dev_mode', 'qr_compare.exe',
}
KORUNAN_UZANTILAR = ('.db', '.db-wal', '.db-shm', '.sqlite', '.sqlite3', '.log', '.pid')
KORUNAN_KLASORLER = ('.git/', 'logs/', 'backups/', 'releases/', 'data/browser_profile/', 'data/server_browser_profile/',
                     'runtimes/', '__pycache__/')


def _yol(*p):
    return os.path.join(BASE_DIR, *p)


def _surum_tuple(s):
    try:
        return tuple(int(x) for x in re.sub(r'[^0-9.]', '', str(s)).split('.') if x.isdigit())
    except Exception:
        return (0,)


def yerel_surum():
    try:
        with open(_yol('version.json'), 'r', encoding='utf-8-sig') as f:
            return str(json.load(f).get('version', 'v0')).strip()
    except Exception:
        return 'v0'


def _korunuyor_mu(rel):
    r = rel.replace('\\', '/')
    low = r.lower()
    if os.path.basename(low) in KORUNAN_DOSYALAR or low.endswith(KORUNAN_UZANTILAR):
        return True
    return any(low.startswith(k) or ('/' + k) in ('/' + low) for k in KORUNAN_KLASORLER)


def guncelleme_uygun_mu():
    """(uygun, neden). Gelistirici ve sunucu makinelerinde False doner."""
    if os.environ.get('QR_OTOMATIK_GUNCELLEME', '1') == '0':
        return False, 'QR_OTOMATIK_GUNCELLEME=0'
    if os.path.isdir(_yol('.git')):
        return False, 'gelistirici kopyasi (.git var)'
    for ad in ('.dev_mode', 'SERVER_MODE', 'SUNUCU_CIHAZ.txt', 'OTOMATIK_GUNCELLEME_KAPALI'):
        if os.path.exists(_yol(ad)):
            return False, f'{ad} dosyasi var'
    return True, ''


def _http_get(url, timeout, max_bayt=None):
    import requests
    r = requests.get(url, timeout=timeout, headers={'User-Agent': 'QR-Compare-Updater', 'Cache-Control': 'no-cache'},
                     stream=True)
    r.raise_for_status()
    parcalar, toplam = [], 0
    for chunk in r.iter_content(65536):
        if not chunk:
            continue
        toplam += len(chunk)
        if max_bayt and toplam > max_bayt:
            raise ValueError('paket cok buyuk')
        parcalar.append(chunk)
    return b''.join(parcalar)


def uzak_surum_bilgisi(timeout=5):
    """Depodaki version.json (dict) ya da None."""
    try:
        return json.loads(_http_get(f"{VERSION_URL}?t={time.time_ns()}", timeout, 1_000_000).decode('utf-8-sig'))
    except Exception:
        return None


def _hatali_surumler():
    try:
        with open(_yol('data', '.guncelleme_hatali'), 'r', encoding='utf-8') as f:
            return {x.strip() for x in f.read().split() if x.strip()}
    except Exception:
        return set()


def _hatali_isaretle(surum):
    try:
        os.makedirs(_yol('data'), exist_ok=True)
        with open(_yol('data', '.guncelleme_hatali'), 'a', encoding='utf-8') as f:
            f.write(str(surum) + '\n')
    except Exception:
        pass


def guncelleme_var_mi(zorla=False):
    """(var_mi, uzak_bilgi). Aralik/uygunluk/hatali surum kontrolleri dahil."""
    ok, _ = guncelleme_uygun_mu()
    if not ok:
        return False, None
    zaman_dosyasi = _yol('data', '.guncelleme_son_kontrol')
    if not zorla:
        try:
            if time.time() - os.path.getmtime(zaman_dosyasi) < KONTROL_ARALIK_SN:
                return False, None
        except OSError:
            pass
    uzak = uzak_surum_bilgisi()
    try:
        os.makedirs(_yol('data'), exist_ok=True)
        with open(zaman_dosyasi, 'w') as f:
            f.write(str(int(time.time())))
    except Exception:
        pass
    if not uzak:
        return False, None
    uv = str(uzak.get('version', '')).strip()
    if _surum_tuple(uv) <= _surum_tuple(yerel_surum()) or uv in _hatali_surumler():
        return False, uzak
    return True, uzak


def _paketi_dogrula_ve_oku(zip_bytes, beklenen_surum):
    """Zip'i bellekte dogrular. {goreli_yol: bytes} doner. Hata durumunda ValueError."""
    zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    if zf.testzip() is not None:
        raise ValueError('zip bozuk')
    dosyalar = {}
    for m in zf.infolist():
        if m.is_dir():
            continue
        parca = m.filename.split('/', 1)
        if len(parca) < 2 or not parca[1]:
            continue
        rel = parca[1]
        if rel.startswith('/') or '..' in rel.split('/') or ':' in rel:
            continue
        if _korunuyor_mu(rel):
            continue
        dosyalar[rel] = zf.read(m)
    if 'app.py' not in dosyalar or 'version.json' not in dosyalar:
        raise ValueError('paket eksik (app.py/version.json yok)')
    pv = str(json.loads(dosyalar['version.json'].decode('utf-8-sig')).get('version', '')).strip()
    if pv != beklenen_surum:
        raise ValueError(f'surum uyusmuyor (beklenen {beklenen_surum}, paket {pv})')
    for rel, veri in dosyalar.items():
        if rel.endswith('.py'):
            compile(veri, rel, 'exec')
    return dosyalar


def _yedekleri_buda():
    kok = _yol('backups', 'otomatik_guncelleme')
    try:
        klasorler = sorted(d for d in os.listdir(kok) if os.path.isdir(os.path.join(kok, d)))
        for d in klasorler[:-YEDEK_SAKLA]:
            shutil.rmtree(os.path.join(kok, d), ignore_errors=True)
    except OSError:
        pass


def guncelle(uzak):
    """Paketi indirir, dogrular, yedekler ve uygular. (basari, mesaj, yedek_klasoru)"""
    uv = str(uzak.get('version', '')).strip()
    try:
        zip_bytes = _http_get(ZIP_URL, 90, MAX_PAKET_BAYT)
        dosyalar = _paketi_dogrula_ve_oku(zip_bytes, uv)
    except Exception as e:
        return False, f'Paket indirilemedi/dogrulanamadi: {e}', None

    yedek = _yol('backups', 'otomatik_guncelleme', f"{time.strftime('%Y%m%d_%H%M%S')}_{yerel_surum()}")
    olusturulan, yazilan = [], []
    try:
        os.makedirs(yedek, exist_ok=True)
        for rel, veri in dosyalar.items():
            hedef = os.path.abspath(_yol(*rel.split('/')))
            if not hedef.startswith(os.path.abspath(BASE_DIR) + os.sep):
                continue
            if os.path.exists(hedef):
                if os.path.isfile(hedef):
                    with open(hedef, 'rb') as f:
                        eski = f.read()
                    if eski == veri:
                        continue
                    yd = os.path.join(yedek, *rel.split('/'))
                    os.makedirs(os.path.dirname(yd), exist_ok=True)
                    shutil.copy2(hedef, yd)
            else:
                olusturulan.append(rel)
            os.makedirs(os.path.dirname(hedef), exist_ok=True)
            gecici = hedef + '.yeni'
            with open(gecici, 'wb') as f:
                f.write(veri)
            os.replace(gecici, hedef)
            yazilan.append(rel)
        with open(os.path.join(yedek, 'manifest.json'), 'w', encoding='utf-8') as f:
            json.dump({'olusturulan': olusturulan, 'surum_once': yerel_surum(), 'surum_sonra': uv}, f)
    except Exception as e:
        geri_al(yedek, olusturulan)
        return False, f'Dosyalar yazilamadi, geri alindi: {e}', None

    for dp, dn, _ in os.walk(BASE_DIR):
        if '__pycache__' in dn:
            shutil.rmtree(os.path.join(dp, '__pycache__'), ignore_errors=True)
            dn.remove('__pycache__')
    _yedekleri_buda()
    return True, f'{uv} surumune guncellendi ({len(yazilan)} dosya)', yedek


def geri_al(yedek, olusturulan=None, surum=None):
    """Yedekten eski dosyalari geri yazar, yeni eklenenleri siler, surumu hatali isaretler."""
    if not yedek or not os.path.isdir(yedek):
        return False
    try:
        mf = {}
        try:
            with open(os.path.join(yedek, 'manifest.json'), 'r', encoding='utf-8') as f:
                mf = json.load(f)
        except Exception:
            pass
        for rel in (olusturulan if olusturulan is not None else mf.get('olusturulan', [])):
            try:
                os.remove(_yol(*rel.split('/')))
            except OSError:
                pass
        for dp, _, fn in os.walk(yedek):
            for ad in fn:
                if ad == 'manifest.json' and dp == yedek:
                    continue
                kaynak = os.path.join(dp, ad)
                rel = os.path.relpath(kaynak, yedek)
                hedef = _yol(rel)
                os.makedirs(os.path.dirname(hedef), exist_ok=True)
                shutil.copy2(kaynak, hedef)
        _hatali_isaretle(surum or mf.get('surum_sonra', ''))
        return True
    except Exception:
        return False


def otomatik_guncelle():
    """Launcher'dan cagrilir. (guncellendi_mi, yedek_klasoru, yeni_surum, mesaj)"""
    try:
        var, uzak = guncelleme_var_mi()
        if not var:
            return False, None, None, ''
        ok, mesaj, yedek = guncelle(uzak)
        return ok, yedek, str(uzak.get('version', '')) if ok else None, mesaj
    except Exception as e:
        return False, None, None, f'Guncelleme atlandi: {e}'
