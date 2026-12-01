from services.exit_service import is_recently_deleted
from core.crypto import decrypt_credential, encrypt_credential
from services.dealer_service import set_system_setting
try:
    from services.auth_service import _revoked_dealers_lock, _revoked_dealers
except ImportError:
    try:
        from services.auth_service import AuthService
        _revoked_dealers_lock = AuthService._lock
        _revoked_dealers = AuthService._revoked_dealers
    except Exception:
        import threading
        _revoked_dealers_lock = threading.Lock()
        _revoked_dealers = set()
from core.database import get_sqlite_connection, ensure_db_schema, DatabaseManager
from services.bku_engine import get_local_inventory_brands, get_local_inventory_drugs
# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - SENKRONİZASYON ZAMANLAYICISI VE İŞÇİSİ (SYNC WORKER)
İnternet kesintisi sırasında birikmiş çıkış kayıtlarını güvenle sunucuya iletir.
"""
import os
import sys
import time
import logging
import threading
import sqlite3
import requests
from datetime import datetime

from core.constants import DB_PATH

logger = logging.getLogger("qr_compare.sync_worker")
SSL_VERIFY = True

def _get_app_symbol(name, fallback=None):
    app_m = sys.modules.get('app')
    if app_m and hasattr(app_m, name):
        return getattr(app_m, name)
    try:
        import app
        return getattr(app, name, fallback)
    except Exception:
        return fallback

class _LockProxy:
    def __init__(self, name):
        self.name = name
    def __enter__(self):
        lock = _get_app_symbol(self.name)
        if lock and hasattr(lock, '__enter__'):
            return lock.__enter__()
        return self
    def __exit__(self, *args):
        lock = _get_app_symbol(self.name)
        if lock and hasattr(lock, '__exit__'):
            return lock.__exit__(*args)

_db_write_lock = _LockProxy('_db_write_lock')
_sync_lock = _LockProxy('_sync_lock')

get_dealer_write_lock = lambda *a, **kw: _get_app_symbol('get_dealer_write_lock', lambda b=None: _db_write_lock)(*a, **kw)
log_debug = lambda *a, **kw: _get_app_symbol('log_debug', lambda *args, **kwargs: None)(*a, **kw)
_merge_bku_rehber_rows = lambda *a, **kw: _get_app_symbol('_merge_bku_rehber_rows', lambda *args, **kwargs: None)(*a, **kw)
_set_bkst_state = lambda *a, **kw: _get_app_symbol('_set_bkst_state', lambda *args, **kwargs: None)(*a, **kw)
def _local_item_count(user=""):
    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM bkst_depo_verileri")
        r = c.fetchone()
        conn.close()
        return r[0] if r else 0
    except Exception:
        return 0
_local_count_lock = threading.Lock()
_local_count_cache_by_user = {}

get_bkst_authenticated_session = lambda *a, **kw: _get_app_symbol('get_bkst_authenticated_session', lambda *args, **kwargs: (None, None))(*a, **kw)
get_bkst_cache = lambda *a, **kw: _get_app_symbol('get_bkst_cache', lambda: {'session': None})(*a, **kw)
bkst_fetch_api_start = lambda *a, **kw: _get_app_symbol('bkst_fetch_api_start', lambda *args, **kwargs: None)(*a, **kw)
resolve_product_from_cache = lambda *a, **kw: _get_app_symbol('resolve_product_from_cache', lambda *args, **kwargs: None)(*a, **kw)

get_current_active_bayi = lambda *a, **kw: _get_app_symbol('get_current_active_bayi')(*a, **kw)
get_bayi_by_code = lambda *a, **kw: _get_app_symbol('get_bayi_by_code')(*a, **kw)
read_bkst_credentials = lambda *a, **kw: _get_app_symbol('read_bkst_credentials')(*a, **kw)
get_system_setting = lambda *a, **kw: _get_app_symbol('get_system_setting', lambda k, d='': d)(*a, **kw)
get_merkez_sunucu_url = lambda *a, **kw: _get_app_symbol('get_merkez_sunucu_url')(*a, **kw)
_is_server_host = lambda *a, **kw: _get_app_symbol('_is_server_host')(*a, **kw)
is_internet_available = lambda *a, **kw: _get_app_symbol('is_internet_available')(*a, **kw)
def _set_sync_flag(key: str, value: str, conn=None):
    """Senkronizasyon ayar/bayrak degerini kaydeder."""
    own = conn is None
    if own:
        conn = get_sqlite_connection()
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS senkron_ayar (k TEXT PRIMARY KEY, v TEXT)")
        conn.execute("INSERT OR REPLACE INTO senkron_ayar (k, v) VALUES (?, ?)", (key, value))
        if own:
            conn.commit()
    except Exception as e:
        logger.warning("_set_sync_flag hatası (%s): %s", key, e)
    finally:
        if own:
            conn.close()

def _flush_pending_deletes(merkez_url: str):
    """Istemcide yapilan silmeleri sunucuya iletir. Basarisizsa kuyrukta kalir (internet gelince tekrar denenir)."""
    if not merkez_url:
        return True
    conn = None
    try:
        import requests
        conn = get_sqlite_connection()
        conn.execute("CREATE TABLE IF NOT EXISTS senkron_silme_kuyrugu (id INTEGER PRIMARY KEY AUTOINCREMENT, bayi_kodu TEXT, ham_karekod TEXT)")
        rows = conn.execute("SELECT id, bayi_kodu, ham_karekod FROM senkron_silme_kuyrugu ORDER BY id LIMIT 1000").fetchall()
        if not rows:
            conn.close()
            return True
        c_user, c_pass, c_gln, c_name = read_bkst_credentials()
        groups, drop_ids = {}, []
        for rid, bk, hk in rows:
            exists = conn.execute(
                "SELECT 1 FROM cikis_kayitlari WHERE ham_karekod = ? AND COALESCE(silindi, 0) = 0 AND (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1')) LIMIT 1",
                (hk, bk, bk)).fetchone()
            if exists:
                drop_ids.append(rid)
            else:
                groups.setdefault(bk, []).append((rid, hk))
        all_ok = True
        for bk, items in groups.items():
            b_info = get_bayi_by_code(bk)
            bk_user = (decrypt_credential(b_info[3]) if (b_info and b_info[3]) else "") or c_user
            bk_pass = (decrypt_credential(b_info[4]) if (b_info and b_info[4]) else "") or c_pass
            try:
                resp = requests.post(f"{merkez_url.rstrip('/')}/api/sync/delete",
                                     json={"bayi_kodu": bk, "bkst_kullanici": bk_user, "bkst_sifre": bk_pass, "ham_karekodlar": [h for _, h in items]},
                                     timeout=8.0)
                if resp.status_code == 200 and resp.json().get('success'):
                    drop_ids += [r for r, _ in items]
                else:
                    all_ok = False
            except Exception as e_del:
                logger.warning("Bekleyen silmeler sunucuya iletilemedi (%s), kuyrukta kalıyor: %s", bk, e_del)
                all_ok = False
        if drop_ids:
            ph = ','.join('?' for _ in drop_ids)
            conn.execute(f"DELETE FROM senkron_silme_kuyrugu WHERE id IN ({ph})", tuple(int(i) for i in drop_ids))
            conn.commit()
        conn.close()
        return all_ok
    except Exception as e_fl:
        logger.warning("flush pending deletes hatası: %s", e_fl, exc_info=True)
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error as e_cl:
                logger.warning("flush deletes bağlantısı kapatılamadı: %s", e_cl)
        return False
clean_dealer_name = lambda *a, **kw: _get_app_symbol('clean_dealer_name', lambda x: str(x or '').strip())(*a, **kw)
clean_user_name = lambda *a, **kw: _get_app_symbol('clean_user_name', lambda x: str(x or '').strip())(*a, **kw)

_push_in_progress_lock = threading.Lock()

def sync_pending_records_to_server():
    """İnternet kesintisi sırasında birikmiş veya henüz sunucuya ulaşmamış çıkış kayıtlarını iletir."""
    # NEDEN: Zamanlayıcı ve pull worker aynı anda çağırırsa aynı bekleyen kayıtlar çift push edilir.
    if not _push_in_progress_lock.acquire(blocking=False):
        return
    try:
        _sync_pending_records_impl()
    finally:
        _push_in_progress_lock.release()

def _sync_pending_records_impl():
    if _is_server_host():
        return
    active_b_now = get_system_setting("active_bayi_kodu", "").strip()
    if not active_b_now:
        return
    merkez_url = get_merkez_sunucu_url()
    if not merkez_url:
        return

    conn = None
    try:
        import requests
        conn = get_sqlite_connection()
        c = conn.cursor()

        c_user, c_pass, c_gln, c_name = read_bkst_credentials()

        # ── 1. ÇEVRİMDISI GİRİŞ YAPILMIŞSA: İNTERNET GELDİĞİNDE BAKANLIK & SUNUCU DOĞRULAMASI ──
        if c_user and c_pass:
            row_chk = c.execute("SELECT id, durum, bayi_kodu FROM bayiler WHERE bkst_kullanici = ? OR bkst_kullanici = ? LIMIT 1", (c_user, encrypt_credential(c_user))).fetchone()
            if row_chk and str(row_chk[1] or '').upper() == 'OFFLINE_GIRIS':
                try:
                    session_auth, gln_auth, token_auth, err_auth = get_bkst_authenticated_session()
                    if session_auth and gln_auth:
                        c_gln = gln_auth or c_gln
                        set_system_setting("bkst_adres_id", c_gln)

                    r_stat = requests.post(
                        f"{merkez_url.rstrip('/')}/api/sync/dealer_status",
                        json={"username": c_user, "password": c_pass, "gln": c_gln, "bayi_kodu": row_chk[2]},
                        timeout=4.0
                    )
                    if r_stat.status_code == 200:
                        stat_js = r_stat.json()
                        durum_srv = str(stat_js.get('durum') or '').upper().strip()
                        if durum_srv == 'AKTIF':
                            c.execute("UPDATE bayiler SET durum = 'AKTIF', gln_no = ? WHERE id = ?", (c_gln, row_chk[0]))
                            conn.commit()
                        else:
                            # Sunucuda AKTİF değilse (ONAY_BEKLIYOR, PASIF veya bulunamadı)
                            # Sunucuya üyelik talebi / bildirim ilet
                            try:
                                requests.post(
                                    f"{merkez_url.rstrip('/')}/api/sync/dealer_registration",
                                    json={
                                        "bayi_kodu": row_chk[2],
                                        "bayi_adi": c_name or c_user,
                                        "bkst_kullanici": c_user,
                                        "bkst_sifre": c_pass,
                                        "gln_no": c_gln,
                                        "tc_no": c_user,
                                        "notif_msg": f"Çevrimdışı giriş yapan bayi (TC: {c_user}) internet bağlantısı sağlandıktan sonra üyelik talebi oluşturdu.",
                                        "durum": "ONAY_BEKLIYOR"
                                    },
                                    timeout=5.0
                                )
                            except Exception as e_reg_fwd:
                                logger.warning("Çevrimdışı bayi üyelik talebi sunucuya iletilemedi: %s", e_reg_fwd)
                            c.execute("UPDATE bayiler SET durum = 'ONAY_BEKLIYOR', gln_no = ? WHERE id = ?", (c_gln, row_chk[0]))
                            conn.commit()
                            with _revoked_dealers_lock:
                                _revoked_dealers.add(row_chk[2])
                                _revoked_dealers.add(c_user)
                except Exception as e_auth:
                    logger.warning("Çevrimdışı bayi otomatik doğrulaması başarısız: %s", e_auth)

        # ── 2. ÇEVRİMDISI OKUTULMUŞ QR'LARI BAKANLIK DEPOSUYLA DÜZELTME & ZENGİNLEŞTİRME ──
        c.execute("""
            SELECT id, ham_karekod, barkod, seri_no 
            FROM cikis_kayitlari 
            WHERE (urun_adi IS NULL OR urun_adi = '' OR urun_adi LIKE 'Çevrimdışı%' OR urun_adi LIKE 'Ürün (GTIN:%' OR urun_adi = 'Tanımsız Ürün' OR urun_adi LIKE 'Excel Ürünü%')
              AND COALESCE(silindi, 0) = 0
            LIMIT 200
        """)
        unverified_rows = c.fetchall()
        if unverified_rows:
            df_cache, qr_map, gtin_map, koli_map = get_bkst_cache()
            if df_cache is None or df_cache.empty:
                try:
                    bkst_fetch_api_start()
                except Exception as _ignored_err:
                    logger.warning("BKST önbellek başlatma başarısız: %s", _ignored_err)
            else:
                updated_any = False
                for uv_id, uv_hk, uv_barkod, uv_seri in unverified_rows:
                    m_row = resolve_product_from_cache(uv_hk, df_cache, qr_map, gtin_map)
                    if m_row:
                        u_ad = str(m_row.get('Ürün Adı') or '').strip()
                        g_num = str(m_row.get('Gtin Numarası') or m_row.get('gtin') or uv_barkod or '').strip()
                        k_no = str(m_row.get('Koli Numarası') or '').strip()
                        s_no = str(m_row.get('Seri Numarası') or uv_seri or '').strip()
                        p_no = str(m_row.get('Parti Numarası') or '').strip()
                        pal_no = str(m_row.get('Palet Numarası') or '').strip()
                        ur_t = str(m_row.get('Üretim Tarihi') or '').strip()
                        sk_t = str(m_row.get('Son Kullanma Tarihi') or '').strip()
                        c.execute("""
                            UPDATE cikis_kayitlari SET 
                                urun_adi = ?, barkod = ?, koli_no = ?, seri_no = ?, parti_no = ?, palet_no = ?, uretim_tarihi = ?, skt = ?
                            WHERE id = ?
                        """, (u_ad, g_num, k_no, s_no, p_no, pal_no, ur_t, sk_t, uv_id))
                        c.execute("""
                            UPDATE satis_arsivi SET 
                                urun_adi = ?, barkod = ?, koli_no = ?, seri_no = ?, parti_no = ?, palet_no = ?, uretim_tarihi = ?, skt = ?
                            WHERE ham_karekod = ?
                        """, (u_ad, g_num, k_no, s_no, p_no, pal_no, ur_t, sk_t, uv_hk))
                        updated_any = True
                if updated_any:
                    conn.commit()
                    log_debug("SENKRON", "✨ Çevrimdışı okutulan karekodlar Bakanlık depo bilgileriyle otomatik düzeltildi.", seviye="INFO")

        # ── 3. SUNUCUYA BEKLEYEN KAYITLARI AKTARMA (PUSH) ──
        # Sadece aktif bayiye ait bekleyen kayıtlar gönderilir (Diğer bayiler için ağ bloke edilmez)
        c.execute("""
            SELECT id, tarih, urun_adi, barkod, koli_no, seri_no, parti_no, uretim_tarihi, skt, ham_karekod, cihaz_adi, cihaz_id,
                   COALESCE(silindi, 0), COALESCE(silinme_tarihi, ''), COALESCE(bayi_kodu, 'bayi_1')
            FROM cikis_kayitlari
            WHERE (bayi_kodu = ? OR (bayi_kodu IS NULL AND ? = 'bayi_1'))
              AND (sync_durum IS NULL OR sync_durum != 'ESITLENDI')
            ORDER BY id ASC LIMIT 300
        """, (active_b_now, active_b_now))
        pending_rows = c.fetchall()
        conn.close() # ⚡ Ağ çağrısından önce veritabanı serbest bırakılır
        if not pending_rows:
            return

        from collections import defaultdict
        bayi_records = defaultdict(list)
        bayi_row_ids = defaultdict(list)
        for r in pending_rows:
            b_kod = r[14] or 'bayi_1'
            bayi_row_ids[b_kod].append(int(r[0]))
            bayi_records[b_kod].append({
                'id': r[0], 'tarih': r[1], 'urun_adi': r[2], 'barkod': r[3],
                'koli_no': r[4], 'seri_no': r[5], 'parti_no': r[6],
                'uretim_tarihi': r[7], 'skt': r[8], 'ham_karekod': r[9],
                'cihaz_adi': r[10] or 'Masaüstü PC', 'cihaz_id': r[11] or '',
                'silindi': r[12], 'silinme_tarihi': r[13],
                'bayi_kodu': b_kod,
                'restored': True if r[12] == 0 else False,
                'has_restored': True if r[12] == 0 else False
            })

        for b_kod, items in bayi_records.items():
            b_info = get_bayi_by_code(b_kod)
            if b_info:
                c_user = decrypt_credential(b_info[3]) or b_kod
                c_pass = decrypt_credential(b_info[4]) or ""
                c_gln = b_info[5] or ""
                c_name = clean_user_name(b_info[2]) or ""
            else:
                c_user, c_pass, c_gln, c_name = read_bkst_credentials()

            try:
                push_resp = _sync_http_post(
                    f"{merkez_url.rstrip('/')}/api/sync/push",
                    json={
                        "bayi_kodu": b_kod,
                        "bkst_kullanici": c_user or "",
                        "bkst_sifre": c_pass or "",
                        "gln_no": c_gln or "",
                        "bayi_adi": c_name or "",
                        "cikis_kayitlari": items
                    },
                    headers={"X-Forwarded-From-Client": "true", "X-Requested-With": "XMLHttpRequest"},
                    timeout=10.0
                )
                push_ok = push_resp.status_code == 200
                if push_ok:
                    try:
                        push_ok = (push_resp.json() or {}).get('success', True) is not False
                    except ValueError:
                        push_ok = True
                if not push_ok:
                    logger.warning("Sunucu push'u reddetti (%s): HTTP %s, kayıtlar kuyrukta kalıyor", b_kod, push_resp.status_code)
                else:
                    if items:
                        # NEDEN: Ağ çağrısı sırasında yerelde silinen/değişen kayıt gönderilen durumla eşleşmiyorsa ESITLENDI yapılmaz, sonraki turda tekrar gönderilir.
                        with DatabaseManager.get_instance().sync_transaction() as conn_up:
                            conn_up.executemany(
                                "UPDATE cikis_kayitlari SET sync_durum = 'ESITLENDI' WHERE id = ? AND COALESCE(silindi, 0) = ?",
                                [(int(it['id']), int(it['silindi'] or 0)) for it in items]
                            )
                    log_debug("SENKRON_OTOMATIK", f"🌐 İnternet Bağlantısı Aktif: [{b_kod}] Bayisine ait {len(items)} adet ürün başarıyla sunucuya iletildi.", seviye="INFO")
            except Exception as e_push:
                logger.warning(f"Push to server failed for {b_kod}: {e_push}")

        import gc
        gc.collect()
    except Exception as _ignored_err:
        logger.warning("sync_pending_records_to_server hatası: %s", _ignored_err, exc_info=True)
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error as e_cl:
                logger.warning("Push bağlantısı kapatılamadı: %s", e_cl)
# ── 1 SAATLİK CANLI BAYİ SENKRONİZASYON MOTORU & KESİNTİ KURTARMA ───────────────
def _start_sync_scheduler():
    def _worker():
        time.sleep(10) # Başlangıçta 10 saniye bekle
        counter = 0
        while True:
            try:
                # Her 15 saniyede bir bekleyen yerel kayıt varsa sunucuya iletmeyi dene (İnternet geldiğinde otomatik eşitleme)
                sync_pending_records_to_server()
                try:
                    from blueprints.mobile_bp import retry_pending_mobile_tokens
                    retry_pending_mobile_tokens()
                except Exception as e_tok_retry:
                    logger.warning(f"Mobil token yeniden deneme hatası: {e_tok_retry}")

                counter += 1
                if counter >= 240: # Yaklaşık 1 saatte bir (240 x 15s = 3600s)
                    counter = 0
                    ensure_db_schema()
                    conn = get_sqlite_connection()
                    c = conn.cursor()
                    now_dt_calc = datetime.now()
                    c.execute("SELECT DISTINCT bayi_kodu, son_gorulme FROM aktif_cihazlar WHERE durum = 'ONLINE'")
                    rows = c.fetchall()
                    active_dealers = set()
                    for bk, seen in rows:
                        if bk and seen:
                            try:
                                diff = (now_dt_calc - datetime.strptime(seen, '%Y-%m-%d %H:%M:%S')).total_seconds()
                                diff_s = diff
                                if diff_s <= 45:
                                    active_dealers.add(bk)
                            except Exception as _ignored_err:
                                logger.debug(f"Suppressed notice: {_ignored_err}")
                    now_dt = now_dt_calc.strftime('%Y-%m-%d %H:%M:%S')
                    for bk in active_dealers:
                        c.execute("UPDATE bayiler SET son_senkronizasyon = ? WHERE bayi_kodu = ?", (now_dt, bk))
                        log_debug("SENKRON_OTOMATIK", f"⏰ Canlı Bayi Senkronizasyonu Tamamlandı ({bk})", seviye="DEBUG", bayi_kodu=bk)
                    conn.commit()
                    conn.close()
            except Exception as e_sync:
                logger.warning(f"Scheduler worker error: {e_sync}")
            time.sleep(15)

    t = threading.Thread(target=_worker, name="AutoSyncScheduler", daemon=True)
    t.start()



def _auto_pull_exit_list_from_server(merkez_url, bayi_kodu='', username='', password=''):
    """
    Sunucudaki güncel çıkış listesini çeker, yerel veri tabanını sunucu ile tam eşitler
    (sunucuda silinenler yerelden de silinir, yeni eklenenler yerel db'ye yazılır, alan güncellemeleri senkronize edilir).
    """
    if not merkez_url:
        return False
    # 🧪 Geliştirici / Test Bayisi & Sandbox Koruma Kilidi (Gerçek bayilerin çıkış listesini ASLA etkilemez)
    if bayi_kodu in ('bayi_test', 'test') or str(username).lower() in ('test', 'demo', 'deneme'):
        return True
    try:
        c_u, c_p, c_g, c_n = read_bkst_credentials()
        target_bk = bayi_kodu
        target_u = username or c_u
        target_p = password or c_p

        if not target_bk and target_u:
            b_info = get_bayi_by_code(target_u)
            if b_info:
                target_bk = b_info[1]
                target_p = target_p or decrypt_credential(b_info[4])
        elif target_bk and (not target_u or not target_p):
            b_info = get_bayi_by_code(target_bk)
            if b_info:
                target_u = target_u or decrypt_credential(b_info[3])
                target_p = target_p or decrypt_credential(b_info[4])

        if not target_bk:
            logger.warning("Sunucudan çekim atlandı: aktif bayi belirlenemedi (başka bayi adına çekim yapılmaz).")
            return False

        _flush_pending_deletes(merkez_url)   # önce bu cihazdaki silmeleri sunucuya ilet
        local_brands = get_local_inventory_brands(target_u or target_bk)
        local_drugs = get_local_inventory_drugs(target_u or target_bk)
        last_bku_ts = get_system_setting("last_bku_pool_pull_ts", "")
        pull_url = f"{merkez_url.rstrip('/')}/api/sync/pull"
        resp = _sync_http_post(
            pull_url,
            json={
                "bayi_kodu": target_bk,
                "bkst_kullanici": target_u,
                "bkst_sifre": target_p,
                "brands": local_brands,
                "drugs": local_drugs,
                "bku_since_ts": last_bku_ts
            },
            timeout=10.0
        )
        if resp.status_code != 200:
            return False
        remote_data = resp.json()
        if not remote_data.get('success'):
            return False

        remote_cikis_list = remote_data.get('cikis_kayitlari', [])

        with DatabaseManager.get_instance().sync_transaction() as conn:
            c = conn.cursor()
            _set_sync_flag('ayna_modu', '1', conn)  # sunucuya uyum için yapılan silmeleri tekrar kuyruğa girmesin
            now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

            # Yerel silme kuyruğundaki bekleyen karekodları ve yerelde silinmiş tüm kayıtları al:
            # İstemcide silinmiş olan kayıtlar ASLA sunucudan tekrar eklenemez / aktif edilemez!
            c.execute("SELECT ham_karekod FROM senkron_silme_kuyrugu WHERE bayi_kodu = ?", (target_bk,))
            pending_local_deletes = set(r[0] for r in c.fetchall() if r[0])
            c.execute("SELECT ham_karekod FROM cikis_kayitlari WHERE bayi_kodu = ? AND COALESCE(silindi, 0) = 1", (target_bk,))
            locally_deleted_hks = set(r[0] for r in c.fetchall() if r[0])

            # 1. Sunucudan gelen kayıtları En Son Değişiklik Kuralına (LWW) göre birleştir
            for itm in remote_cikis_list:
                hk = itm.get('ham_karekod') or ''
                if not hk:
                    continue
                r_silindi = 1 if itm.get('silindi') in (1, '1', True) else 0
                r_del_time = itm.get('silinme_tarihi') or ''
                r_tarih = itm.get('tarih') or ''
                # rem_ts unused

                # Eğer kullanıcı bu ürünü yerelde sildiyse (kuyrukta, DB'de veya hafıza kalkanında), sunucudan tekrar eklenmesini KESİNLİKLE engelle
                if r_silindi == 0 and (hk in pending_local_deletes or hk in locally_deleted_hks or is_recently_deleted(hk, 60)):
                    continue
                
                c.execute("SELECT id, tarih, COALESCE(silindi, 0), COALESCE(silinme_tarihi, ''), sync_durum FROM cikis_kayitlari WHERE ham_karekod = ? AND bayi_kodu = ?", (hk, target_bk))
                loc_row = c.fetchone()
                if not loc_row:
                    # Yerelde hiç yoksa sunucudaki durumuyla ekle (Silinmiş olanlar silindi=1 olarak gelir)
                    c.execute("""
                        INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, koli_no, seri_no, parti_no, uretim_tarihi, skt, ham_karekod, bayi_kodu, sync_durum, cihaz_adi, cihaz_id, silindi, silinme_tarihi)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ESITLENDI', ?, ?, ?, ?)
                    """, (
                        r_tarih,
                        itm.get('urun_adi'),
                        itm.get('barkod'),
                        itm.get('koli_no'),
                        itm.get('seri_no'),
                        itm.get('parti_no'),
                        itm.get('uretim_tarihi'),
                        itm.get('skt'),
                        hk,
                        target_bk,
                        itm.get('cihaz_adi') or 'Masaüstü PC',
                        itm.get('cihaz_id') or '',
                        r_silindi,
                        r_del_time
                    ))
                else:
                    loc_id, loc_tarih, loc_silindi, loc_del_time, loc_sync = loc_row
                    
                    # Eğer yerelde silinmiş ama sunucuda hala aktif görünüyorsa:
                    # Yereldeki silinme KESİNLİKLE korunur ve sunucudan da silinmesi için silme kuyruğuna yazılır!
                    if loc_silindi == 1:
                        if r_silindi == 0:
                            if r_tarih and loc_del_time and r_tarih > loc_del_time:
                                c.execute("""
                                    UPDATE cikis_kayitlari 
                                    SET silindi = 0, silinme_tarihi = NULL, tarih = ?, sync_durum = 'ESITLENDI'
                                    WHERE id = ?
                                """, (r_tarih, loc_id))
                            else:
                                c.execute("INSERT OR IGNORE INTO senkron_silme_kuyrugu (bayi_kodu, ham_karekod, ts) VALUES (?, ?, ?)", (target_bk, hk, now_dt))
                        continue

                    # Eğer sunucuda silinmişse, yerelde de kesinlikle silinir (BEKLIYOR olan taze okutmalar hariç):
                    if r_silindi == 1:
                        if loc_sync == 'BEKLIYOR' or (loc_tarih and r_del_time and loc_tarih > r_del_time):
                            continue
                        c.execute("UPDATE cikis_kayitlari SET silindi = 1, silinme_tarihi = ?, sync_durum = 'ESITLENDI' WHERE id = ?", (r_del_time or now_dt, loc_id))
                    else:
                        # Alan güncellemeleri (ürün adı, barkod, parti vb.) senkronize edilir
                        c.execute("""
                            UPDATE cikis_kayitlari 
                            SET urun_adi = COALESCE(NULLIF(?, ''), urun_adi),
                                barkod = COALESCE(NULLIF(?, ''), barkod),
                                koli_no = COALESCE(NULLIF(?, ''), koli_no),
                                seri_no = COALESCE(NULLIF(?, ''), seri_no),
                                parti_no = COALESCE(NULLIF(?, ''), parti_no),
                                uretim_tarihi = COALESCE(NULLIF(?, ''), uretim_tarihi),
                                skt = COALESCE(NULLIF(?, ''), skt),
                                sync_durum = 'ESITLENDI'
                            WHERE id = ?
                        """, (
                            itm.get('urun_adi'),
                            itm.get('barkod'),
                            itm.get('koli_no'),
                            itm.get('seri_no'),
                            itm.get('parti_no'),
                            itm.get('uretim_tarihi'),
                            itm.get('skt'),
                            loc_id
                        ))

            # 2. Sunucuda açıkça silindiği bildirilen kayıtları yerelde de silindi olarak işaretle
            # DİKKAT (Veri Bütünlüğü Kuralı): Yerelde henüz eşitlenmemiş (sync_durum = 'BEKLIYOR') olan kayıtlar KESİNLİKLE silinmez!
            remote_deleted_map = {}
            for itm in remote_cikis_list:
                if itm.get('ham_karekod') and itm.get('silindi') in (1, '1', True):
                    remote_deleted_map[itm['ham_karekod']] = itm.get('silinme_tarihi') or ''
            if remote_data.get('deleted_items'):
                for d_itm in remote_data.get('deleted_items', []):
                    if d_itm.get('ham_karekod'):
                        remote_deleted_map[d_itm['ham_karekod']] = d_itm.get('silinme_tarihi') or ''

            for del_hk, r_del_time in remote_deleted_map.items():
                c.execute("""
                    UPDATE cikis_kayitlari 
                    SET silindi = 1, silinme_tarihi = ?, sync_durum = 'ESITLENDI' 
                    WHERE ham_karekod = ? 
                      AND bayi_kodu = ?
                      AND (sync_durum IS NULL OR sync_durum != 'BEKLIYOR')
                      AND (tarih <= ? OR (silinme_tarihi IS NOT NULL AND silinme_tarihi != ''))
                """, (r_del_time or now_dt, del_hk, target_bk, r_del_time or now_dt))

            c.execute("UPDATE bayiler SET son_senkronizasyon = ? WHERE bayi_kodu = ?", (now_dt, target_bk))

            # 3. Bayi Depo Stok Verileri (bkst_depo_verileri) sunucuya/sunucudan iletilmez; her bayi verilerini doğrudan Bakanlık'tan (BKST) alır.
            _set_sync_flag('ayna_modu', '0', conn)

        # 4. Sunucudan gelen Yol Haritası (BKU Rehber) rotalarını yerel havuz ile birleştir
        remote_bku_list = remote_data.get('bku_rehber_items', [])
        if remote_bku_list and isinstance(remote_bku_list, list):
            try:
                _merge_bku_rehber_rows(remote_bku_list, source_label="MERKEZ_LOGIN_PULL")
                set_system_setting("last_bku_pool_pull_ts", now_dt)
            except Exception as e_bku_merge:
                logger.warning("Auto-pull BKU rehber birleştirme hatası: %s", e_bku_merge)
        if remote_data.get('bku_pool_rev'):
            try:
                set_system_setting("bku_pool_rev", str(remote_data['bku_pool_rev']))
            except Exception as _e_ign:
                logger.warning("bku_pool_rev kaydedilemedi: %s", _e_ign)

        total_stk_cnt = _local_item_count(target_u)
        with _local_count_lock:
            if target_u:
                _local_count_cache_by_user[target_u] = (total_stk_cnt, time.monotonic())
            if target_bk:
                _local_count_cache_by_user[target_bk] = (total_stk_cnt, time.monotonic())
        logger.info(f"Auto-pull success: {len(remote_cikis_list)} cikis for {target_bk}")
        return True
    except Exception as e_ap:
        try:
            _set_sync_flag('ayna_modu', '0')
        except Exception as _e_ayna:
            logger.warning("Ayna modu sıfırlanamadı: %s", _e_ayna)
        logger.warning(f"_auto_pull_exit_list_from_server error: {e_ap}")
        return False




_sync_http_session = None
_sync_http_session_lock = threading.Lock()

def _get_sync_http_session():
    """İstemci-Sunucu senkronizasyonu için TCP/TLS Keep-Alive bağlantı havuzu (Connection Pool)."""
    global _sync_http_session
    if _sync_http_session is None:
        with _sync_http_session_lock:
            if _sync_http_session is None:
                s = requests.Session()
                adapter = requests.adapters.HTTPAdapter(pool_connections=25, pool_maxsize=25, max_retries=0)
                s.mount("http://", adapter)
                s.mount("https://", adapter)
                s.headers.update({
                    "Connection": "keep-alive",
                    "Accept-Encoding": "gzip, deflate",
                    "User-Agent": "BKST-Sync-FastClient/2.0"
                })
                _sync_http_session = s
    return _sync_http_session

def _sync_http_post(url, **kwargs):
    if getattr(requests.post, '__module__', '') != 'requests.api':
        return requests.post(url, **kwargs)
    return _get_sync_http_session().post(url, **kwargs)

def _sync_http_get(url, **kwargs):
    if getattr(requests.get, '__module__', '') != 'requests.api':
        return requests.get(url, **kwargs)
    return _get_sync_http_session().get(url, **kwargs)

