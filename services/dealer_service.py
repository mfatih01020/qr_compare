# -*- coding: utf-8 -*-
"""
QR COMPARE & AKILLI STOK SISTEMI - BAYİ VE YÖNETİM SERVİSİ (DEALER SERVICE)
Çok bayili SaaS mimarisi: Bayi CRUD, kimlik doğrulama bağlamı (DealerContext),
Test Bayisi izolasyonu ve güvenli kimlik saklama işlemleri.
GEMINI.md Anayasası Kural 2.2, Kural 3.1 ve Kural 4.1 ile tam uyumlu.
"""

import sqlite3
import threading
import time
import logging
from datetime import datetime
from typing import Dict, Any, Optional, List, Tuple

from core.constants import DEFAULT_DB_PATH, DB_PATH
from core.crypto import encrypt_credential, decrypt_credential
from core.state import AppState
from core.database import get_sqlite_connection, DatabaseManager

logger = logging.getLogger("qr_compare.dealer")
_state = AppState.get_instance()

def clean_dealer_name(val: Any) -> str:
    """Bayi ünvanındaki gereksiz karakterleri ve Bakanlık GLN ön ekini temizler."""
    if not val:
        return ""
    name = str(val).strip()
    import re
    m = re.match(r'^\d{8,14}\s*[-–]\s*(.+)$', name)
    if m:
        name = m.group(1).strip()
    return name

clean_user_name = clean_dealer_name

def fetch_official_ministry_dealer_info(tc: str, sifre: str) -> Tuple[Optional[str], str, str]:
    """
    Bakanlık (BKST) sistemine güvenle sorgu atarak
    resmi bayi ünvanını, GLN numarasını ve yetkili adını çeker:
    (resmi_unvan, gln_no, yetkili_ad_soyad)
    """
    if not tc or not sifre:
        return None, "", ""
    try:
        import requests
        import re
        try:
            from core.constants import SSL_VERIFY
        except ImportError:
            SSL_VERIFY = True

        session = requests.Session()
        session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "*/*",
            "X-Requested-With": "XMLHttpRequest"
        })

        # 1. Ana sayfadan CSRF token al
        r_home = session.get("https://bkst.tarbil.gov.tr/", verify=SSL_VERIFY, timeout=(3.0, 5.0))
        token_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_home.text)
        token1 = token_match.group(1) if token_match else ""

        # 2. Kullanıcı bilgisi ve oturum doğrulama
        login_payload = {"tcNo": tc, "sifre": sifre, "__RequestVerificationToken": token1}
        res_login = session.post("https://bkst.tarbil.gov.tr/UserOperation/GetUserInf", data=login_payload, verify=SSL_VERIFY, timeout=(3.0, 6.0))

        official_title = None
        gln_val = ""
        person_name = ""

        if res_login.status_code == 200:
            try:
                jdata = res_login.json()
                if isinstance(jdata, dict):
                    person_name = str(jdata.get("NameSurname") or jdata.get("UserName") or jdata.get("Name") or "").strip()
            except Exception as exc:
                logger.warning("BKST login response JSON parsing failed: %s", exc)

            # 3. GLN ve Resmi Ünvanı çek
            try:
                r_stock = session.get("https://bkst.tarbil.gov.tr/Main/StockList", verify=SSL_VERIFY, timeout=(3.0, 5.0))
                token2_match = re.search(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"', r_stock.text)
                token2 = token2_match.group(1) if token2_match else token1

                for f_type in ["0", "1", "2"]:
                    r_gln = session.post(
                        "https://bkst.tarbil.gov.tr/Partial/GetGLN",
                        data={"FirmType": f_type, "__RequestVerificationToken": token2},
                        verify=SSL_VERIFY,
                        timeout=(3.0, 5.0)
                    )
                    if r_gln.status_code == 200:
                        gln_data = r_gln.json()
                        if isinstance(gln_data, list) and len(gln_data) > 0:
                            raw_val = str(gln_data[0].get("Value") or "").strip()
                            raw_text = str(gln_data[0].get("Text") or "").strip()
                            if raw_val:
                                gln_val = raw_val
                            if raw_text:
                                c_name = clean_dealer_name(raw_text)
                                if c_name and not c_name.isdigit():
                                    official_title = c_name
                                    break
            except Exception as _e_gln:
                logger.debug(f"fetch_official_ministry_dealer_info GetGLN notice: {_e_gln}")

        return official_title, gln_val, person_name
    except Exception as e:
        logger.debug(f"fetch_official_ministry_dealer_info error: {e}")
        return None, "", ""

# ── 1. Sistem Ayarları Yönetimi ───────────────────────────────────────────────

def _is_dev_context() -> bool:
    return False

_MISSING = object()

def get_system_setting(key: str, default: str = "", conn: Optional[sqlite3.Connection] = None) -> str:
    """Veritabanındaki sistem_ayarlari tablosundan anahtar-değer çiftini güvenle okur."""
    try:
        now_m = datetime.now().timestamp()
        if conn is None:
            with _state.settings_mem_lock:
                cached_entry = _state.settings_mem_cache.get(key)
                if cached_entry is not None and (now_m - cached_entry[1]) < 1.0:
                    return cached_entry[0] if cached_entry[0] is not _MISSING else default

        if conn is not None:
            c = conn.cursor()
            c.execute("SELECT deger FROM sistem_ayarlari WHERE anahtar = ?", (key,))
            row = c.fetchone()
            if row and row[0] is not None:
                val = str(row[0]).strip()
                with _state.settings_mem_lock:
                    _state.settings_mem_cache[key] = (val, now_m)
                return val
        else:
            from core.database import get_sqlite_connection, DatabaseManager
            with DatabaseManager.get_instance().get_connection() as local_conn:
                c = local_conn.cursor()
                c.execute("SELECT deger FROM sistem_ayarlari WHERE anahtar = ?", (key,))
                row = c.fetchone()
                if row and row[0] is not None:
                    val = str(row[0]).strip()
                    with _state.settings_mem_lock:
                        _state.settings_mem_cache[key] = (val, now_m)
                    return val
                with _state.settings_mem_lock:
                    _state.settings_mem_cache[key] = (_MISSING, now_m)
    except Exception as e:
        logger.warning(f"get_system_setting error ({key}): {e}")
    return default

def set_system_setting(key: str, value: Any, conn: Optional[sqlite3.Connection] = None) -> bool:
    """Sistem ayarını atomik olarak veritabanına yazar."""
    try:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        str_val = str(value or "")
        now_m = datetime.now().timestamp()
        if conn is not None:
            c = conn.cursor()
            c.execute("""
                INSERT INTO sistem_ayarlari (anahtar, deger, guncelleme_tarihi)
                VALUES (?, ?, ?)
                ON CONFLICT(anahtar) DO UPDATE SET
                deger = excluded.deger,
                guncelleme_tarihi = excluded.guncelleme_tarihi
            """, (key, str_val, now_str))
            with _state.settings_mem_lock:
                _state.settings_mem_cache[key] = (str_val.strip(), now_m)
            return True
        else:
            from core.database import get_sqlite_connection, DatabaseManager
            with _state.db_write_lock:
                with DatabaseManager.get_instance().get_connection() as local_conn:
                    c = local_conn.cursor()
                    c.execute("""
                        INSERT INTO sistem_ayarlari (anahtar, deger, guncelleme_tarihi)
                        VALUES (?, ?, ?)
                        ON CONFLICT(anahtar) DO UPDATE SET
                        deger = excluded.deger,
                        guncelleme_tarihi = excluded.guncelleme_tarihi
                    """, (key, str_val, now_str))
                    local_conn.commit()
            with _state.settings_mem_lock:
                _state.settings_mem_cache[key] = (str_val.strip(), now_m)
            return True
    except Exception as e:
        logger.error(f"set_system_setting error ({key}): {e}")
        return False

def delete_system_setting(key: str) -> bool:
    """Sistem ayarını veritabanından siler."""
    with _state.db_write_lock:
        try:
            from core.database import get_sqlite_connection, DatabaseManager
            with DatabaseManager.get_instance().get_connection() as conn:
                c = conn.cursor()
                c.execute("DELETE FROM sistem_ayarlari WHERE anahtar = ?", (key,))
                conn.commit()
            with _state.settings_mem_lock:
                _state.settings_mem_cache.pop(key, None)
            return True
        except Exception as e:
            logger.error(f"delete_system_setting error ({key}): {e}")
            return False

def is_demo_mode() -> bool:
    val = get_system_setting("demo_mode_aktif", "0")
    return str(val).strip() in ("1", "true", "True")

def get_canonical_desktop_device_id() -> str:
    """Masaüstü istemci uygulaması için veritabanında saklanan veya deterministik üretilen tekil cihaz kimliği."""
    cid = get_system_setting("client_device_id", "").strip()
    if cid and cid.startswith("dsk_"):
        return cid
    import socket
    import hashlib
    h = hashlib.md5(f"DESKTOP_{socket.gethostname().upper()}".encode("utf-8")).hexdigest()[:16]
    gen_id = f"dsk_{h}"
    set_system_setting("client_device_id", gen_id)
    return gen_id

def get_local_ip() -> str:
    """Yerel ağ IPv4 adresini güvenle döndürür."""
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return '127.0.0.1'

# ── 2. Bayi Kodu ve Bağlamı Çözümleme (Context Resolution) ────────────────────

def resolve_dealer_code(bayi_kodu: str = "", username: str = "") -> str:
    """Verilen bayi kodu veya kullanıcı adı üzerinden sistemdeki geçerli bayi_kodu'nu bulur."""
    bk = str(bayi_kodu or "").strip()
    un = str(username or "").strip()
    if bk and bk not in ("bayi_1", "default", "None", ""):
        return bk

    try:
        with get_sqlite_connection() as conn:
            c = conn.cursor()
            if un:
                # NEDEN: encrypt_credential rastgele IV kullandığından veritabanında eşitlik aranamaz; tüm bayiler taranıp decrypt_credential ile eşleştirilir.
                c.execute("SELECT bayi_kodu, bkst_kullanici FROM bayiler")
                for kodu, enc_u in c.fetchall():
                    if kodu == un:
                        return kodu
                    if enc_u:
                        try:
                            if enc_u == un or decrypt_credential(enc_u) == un:
                                return kodu
                        except Exception as _e_ign:
                            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
                # NEDEN: un belirtilmiş ancak bulunamamışsa yanlış bayiye ait aktif kayda düşmemek için doğrudan default döndürülür.
                return "bayi_1"

            # Sistem ayarlarında aktif kayıt var mı? (Sadece un boşsa)
            active_bk = get_system_setting("active_bayi_kodu", "").strip()
            if active_bk:
                return active_bk

            # Sunucu modunda veya tek bayili yerel kurulumda fallback; istemcide çıkış yapılmışsa aktif bayiye düşme
            from core.config import _is_server_host
            if _is_server_host():
                c.execute("SELECT bayi_kodu FROM bayiler WHERE UPPER(COALESCE(durum, '')) = 'AKTIF' ORDER BY id ASC LIMIT 1")
                row = c.fetchone()
                if row and row[0]:
                    return row[0]
    except Exception as e:
        logger.debug(f"resolve_dealer_code error: {e}")

    return "bayi_1"

def get_dealer_bkst_context(bayi_kodu: Optional[str] = None, username: Optional[str] = None) -> Dict[str, Any]:
    """
    Bayi için Bakanlık kimlik doğrulama bilgilerini ve yerel veri saklama kimliğini belirler.
    Test Bayisi ise:
      - auth_user, auth_pass, auth_gln: Seçilen hedef bayinin (ör. DOĞU DAYANIKLI) resmi Bakanlık bilgileri
      - storage_user, dealer_kodu: Test bayisinin kendi yerel kimliği ('test', 'bayi_test')
      - is_test: True
      - target_bayi_kodu, target_bayi_name: Hedef bayinin kodu ve adı
    Gerçek Bayi ise:
      - auth_user = storage_user = Bayinin kendi kullanıcı adı
      - auth_pass = Bayinin şifresi
      - is_test = False
    """
    ctx = {
        "auth_user": "",
        "auth_pass": "",
        "auth_gln": "",
        "storage_user": "",
        "dealer_kodu": "",
        "is_test": False,
        "target_bayi_kodu": "",
        "target_bayi_name": ""
    }
    try:
        from flask import session as flask_session, has_request_context
        active_b = (bayi_kodu or "").strip()
        dealer_u = (username or "").strip()

        if has_request_context():
            if not active_b:
                active_b = (flask_session.get("active_bayi_kodu") or "").strip()
            if not dealer_u:
                dealer_u = (flask_session.get("dealer_username") or "").strip()

        if not active_b and not dealer_u:
            active_b = get_system_setting("active_bayi_kodu", "").strip()
            dealer_u = decrypt_credential(get_system_setting("bkst_kullanici_adi", "")).strip()

        if not active_b and not dealer_u:
            return ctx

        with get_sqlite_connection() as conn_b:
            c_b = conn_b.cursor()
            row_b = None
            if active_b:
                c_b.execute("""
                    SELECT id, bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, 
                           COALESCE(test_modu, 0), COALESCE(test_hedef_bayi, '') 
                    FROM bayiler WHERE bayi_kodu = ?
                """, (active_b,))
                row_b = c_b.fetchone()
            if not row_b and dealer_u:
                # NEDEN: encrypt_credential rastgele IV urettiginden SQL esitligi yerine decrypt_credential ile duz metin karsilastirilir.
                c_b.execute("""
                    SELECT id, bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, 
                           COALESCE(test_modu, 0), COALESCE(test_hedef_bayi, '') 
                    FROM bayiler
                """)
                for r_cand in c_b.fetchall():
                    c_kodu, c_raw_u = r_cand[1], r_cand[3]
                    if c_kodu == dealer_u:
                        row_b = r_cand
                        break
                    if c_raw_u:
                        dec_cand_u = decrypt_credential(c_raw_u) if str(c_raw_u).startswith("ENC:") else str(c_raw_u).strip()
                        if dec_cand_u and dec_cand_u == dealer_u:
                            row_b = r_cand
                            break

            if row_b:
                b_id, b_kodu, b_adi, b_usr_raw, b_pwd_raw, b_gln, b_tmod, b_thdf = row_b
                dec_u = (decrypt_credential(b_usr_raw) or b_usr_raw or "").strip()
                dec_p = (decrypt_credential(b_pwd_raw) or b_pwd_raw or "").strip()

                is_test = bool(b_tmod == 1 or b_kodu == "bayi_test")
                ctx["is_test"] = is_test
                ctx["storage_user"] = dec_u or b_kodu
                ctx["dealer_kodu"] = b_kodu

                # Bayinin kendi kimlik bilgileri varsa her zaman kendi kimliğini kullanır (Kiracı İzolasyonu)
                if dec_u and dec_p:
                    ctx["auth_user"] = dec_u
                    ctx["auth_pass"] = dec_p
                    ctx["auth_gln"] = (b_gln or "").strip()
                    return ctx

                # Yalnızca bayinin kendi kimliği yoksa ve açıkça bir test_hedef_bayi belirtilmişse hedef bayiyi bağla
                if is_test and b_thdf:
                    target_kodu = str(b_thdf).strip()
                    if target_kodu:
                        c_b.execute("SELECT bkst_kullanici, bkst_sifre, gln_no, bayi_adi FROM bayiler WHERE bayi_kodu = ?", (target_kodu,))
                        row_t = c_b.fetchone()
                        if row_t:
                            ctx["target_bayi_kodu"] = target_kodu
                            ctx["target_bayi_name"] = clean_dealer_name(row_t[3])
                            ctx["auth_user"] = (decrypt_credential(row_t[0]) or row_t[0] or "").strip()
                            ctx["auth_pass"] = (decrypt_credential(row_t[1]) or row_t[1] or "").strip()
                            ctx["auth_gln"] = (row_t[2] or "").strip()
                            return ctx

                ctx["auth_user"] = dec_u
                ctx["auth_pass"] = dec_p
                ctx["auth_gln"] = (b_gln or "").strip()
                return ctx
    except Exception as _e_ctx:
        logger.debug(f"get_dealer_bkst_context notice: {_e_ctx}")
    return ctx

def read_bkst_credentials() -> Tuple[str, str, str, str]:
    """Aktif bayi oturumunun Bakanlık (BKST) kullanıcı adı, şifresi, GLN ve API anahtarını döndürür."""
    try:
        from flask import session as flask_session, has_request_context
        ctx = get_dealer_bkst_context()
        if ctx.get("auth_user") and ctx.get("auth_pass"):
            return ctx["auth_user"], ctx["auth_pass"], ctx.get("auth_gln", ""), ""
    except Exception as _ignored_err:
        logger.debug(f"read_bkst_credentials notice: {_ignored_err}")

    # Tenant izolasyonu: bayi oturumu açıkken kendi kimliği yoksa başka bayinin veya sistemin kimliğine düşülmez
    try:
        from flask import session as _fs_iso, has_request_context as _hrc_iso
        if _hrc_iso() and _fs_iso.get('dealer_logged_in') and not _fs_iso.get('is_admin') and _fs_iso.get('active_bayi_kodu'):
            from core.config import _is_server_host as _srv_iso
            if _srv_iso():
                return "", "", "", ""
    except Exception as _e_iso:
        logger.debug(f"read_bkst_credentials isolation notice: {_e_iso}")

    active_bk_sys = get_system_setting("active_bayi_kodu", "").strip()
    try:
        with get_sqlite_connection() as conn:
            c = conn.cursor()
            if active_bk_sys:
                c.execute("""
                    SELECT bkst_kullanici, bkst_sifre, gln_no 
                    FROM bayiler WHERE bayi_kodu = ? LIMIT 1
                """, (active_bk_sys,))
                row = c.fetchone()
                if row:
                    u = decrypt_credential(row[0]) or row[0] or ""
                    p = decrypt_credential(row[1]) or row[1] or ""
                    g = row[2] or ""
                    if u.strip() and p.strip():
                        return u.strip(), p.strip(), g.strip(), ""

            # Sunucu Arka Plan / Admin Modu Fallback: Yalnızca sunucu modunda veya aktif oturum varken gerçek bayiyi al
            from core.config import _is_server_host
            from flask import has_request_context as _hrc_fb, session as _fs_fb
            # HTTP isteği içinde oturumsuz/bayisiz çağrı hiçbir bayinin kimliğine düşmez; yalnızca arka plan işleri veya admin
            _fb_allowed = (not _hrc_fb()) or bool(_fs_fb.get('is_admin'))
            if _fb_allowed and (_is_server_host() or active_bk_sys):
                c.execute("""
                    SELECT bkst_kullanici, bkst_sifre, gln_no 
                    FROM bayiler 
                    WHERE COALESCE(test_modu, 0) = 0 
                      AND UPPER(COALESCE(durum, '')) = 'AKTIF'
                      AND bkst_kullanici IS NOT NULL AND bkst_kullanici != ''
                      AND bkst_sifre IS NOT NULL AND bkst_sifre != ''
                    ORDER BY id ASC LIMIT 1
                """)
                row_real = c.fetchone()
                if row_real:
                    u = decrypt_credential(row_real[0]) or row_real[0] or ""
                    p = decrypt_credential(row_real[1]) or row_real[1] or ""
                    g = row_real[2] or ""
                    if u.strip() and p.strip():
                        return u.strip(), p.strip(), g.strip(), ""

            # Sistem ayarlarında şifrelenmiş kimlik bilgisi var mı kontrol et
            u_sys = decrypt_credential(get_system_setting("bkst_kullanici_adi", "")).strip()
            p_sys = decrypt_credential(get_system_setting("bkst_sifre", "")).strip()
            g_sys = get_system_setting("bkst_gln_no", "").strip() or get_system_setting("bkst_address_id", "").strip()
            if u_sys and p_sys:
                return u_sys, p_sys, g_sys, ""
    except Exception as e:
        logger.error(f"read_bkst_credentials DB error: {e}")

    return "", "", "", ""

def save_bkst_credentials(username: str, password: str, address_id: str = "", api_key: str = "") -> bool:
    """Bakanlık kimlik bilgilerini şifreleyerek sisteme kaydeder."""
    u = (username or "").strip()
    p = (password or "").strip()
    a = (address_id or "").strip()
    if not u:
        return False
    enc_u = encrypt_credential(u)
    enc_p = encrypt_credential(p)
    set_system_setting("bkst_kullanici_adi", enc_u)
    set_system_setting("bkst_sifre", enc_p)
    if a:
        set_system_setting("bkst_address_id", a)
    return True

def clear_bkst_credentials() -> bool:
    """Oturum kapatıldığında sistemdeki geçici kimlik bilgilerini temizler."""
    delete_system_setting("bkst_kullanici_adi")
    delete_system_setting("bkst_sifre")
    delete_system_setting("active_bayi_kodu")
    return True


def get_bayi_by_code(bayi_kodu):
    """
    Bayi koduna (veya BKST kullanıcı adına) göre bayiler tablosundan bayi bilgilerini döner:
    (id, bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum)
    """
    if not bayi_kodu:
        return None
    code_str = str(bayi_kodu).strip()
    try:
        with get_sqlite_connection() as conn:
            c = conn.cursor()
            # 1. Doğrudan bayi_kodu ile arama
            c.execute("""
                SELECT id, bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum
                FROM bayiler WHERE bayi_kodu = ? LIMIT 1
            """, (code_str,))
            row = c.fetchone()
            if row:
                return row
            
            # 2. BKST kullanıcı adı ile arama (duz metin cozumlu karsilastirma)
            target_norm = (decrypt_credential(code_str) or code_str).strip()
            c.execute("""
                SELECT id, bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no, durum
                FROM bayiler
            """)
            for r_cand in c.fetchall():
                b_raw_u = r_cand[3]
                if b_raw_u:
                    dec_cand_u = decrypt_credential(b_raw_u) if str(b_raw_u).startswith("ENC:") else str(b_raw_u).strip()
                    if dec_cand_u and dec_cand_u == target_norm:
                        return r_cand
    except Exception as e:
        logger.error(f"get_bayi_by_code error: {e}")
    return None


_revoked_dealers = set()
_revoked_dealers_lock = threading.Lock()
_revoked_mobile_tokens = set()
_revoked_staff_dealers = set()



def find_dealer_by_credential(username: str, gln: str = ""):
    """
    Veritabanındaki bayiler tablosunda bayiyi bulur.
    KULLANICI ADI (TC) eşleşmesi MUTLAK ÖNCELİKLİDİR.
    'OFFLINE' gibi genel ibareler asla GLN eşleşmesi olarak kabul edilmez.
    """
    try:
        conn = get_sqlite_connection()
        c = conn.cursor()
        c.execute("""
            SELECT id, bayi_kodu, durum, bayi_adi, bkst_sifre, gln_no, bkst_kullanici, COALESCE(test_modu, 0), COALESCE(lisans_bitis_tarihi, '')
            FROM bayiler 
            ORDER BY (CASE WHEN UPPER(COALESCE(durum, '')) = 'AKTIF' THEN 0 ELSE 1 END) ASC, id ASC
        """)
        rows = c.fetchall()
        conn.close()
    except Exception as e:
        logger.error(f"find_dealer_by_credential query failed: {e}")
        return None

    target_u = (username or "").strip().lower()
    target_gln = (gln or "").strip()
    is_valid_gln = bool(target_gln and target_gln.upper() not in ('OFFLINE', 'NONE', 'NULL', '', '0', 'DEFAULT'))

    # 1. Aşama: Kullanıcı adı (TC) ile KESİN BİREBİR EŞLEŞME (Asla başka bayiyi getirmez)
    if target_u:
        for r in rows:
            r_id, r_kodu, r_durum, r_ad, r_sifre_raw, r_gln, r_u_raw, r_test, r_lisans = r
            if not r_u_raw:
                continue
            # NEDEN: decrypt_credential basarisizsa kaydi atla ve logla (Madde 20)
            if str(r_u_raw).startswith("ENC:"):
                dec_u = decrypt_credential(r_u_raw)
                if not dec_u:
                    logger.warning(f"find_dealer_by_credential: Bayi {r_kodu} kullanici adi cozulemedi, atlaniyor.")
                    continue
            else:
                dec_u = str(r_u_raw).strip()

            if dec_u.lower() == target_u:
                # NEDEN: find_dealer_by_credential şeması 9 elemanlıdır (indeks 6: şifreli kullanıcı adı, indeks 7: test_modu, indeks 8: lisans_bitis_tarihi).
                return (r_id, r_kodu, r_durum, r_ad, r_sifre_raw, r_gln, r_u_raw, r_test, r_lisans)

    # 2. Aşama: Kullanıcı adı bulunamadıysa ve GLN gerçek bir numara ise GLN ile eşleştirme
    if is_valid_gln:
        for r in rows:
            r_id, r_kodu, r_durum, r_ad, r_sifre_raw, r_gln, r_u_raw, r_test, r_lisans = r
            if r_gln and str(r_gln).strip() == target_gln:
                # NEDEN: find_dealer_by_credential şeması 9 elemanlıdır (indeks 6: şifreli kullanıcı adı, indeks 7: test_modu, indeks 8: lisans_bitis_tarihi).
                return (r_id, r_kodu, r_durum, r_ad, r_sifre_raw, r_gln, r_u_raw, r_test, r_lisans)

    return None



def get_current_active_bayi():
    """
    Oturumdaki aktif bayinin kodunu ve kullanıcı adını döndürür.
    Admin modu ve Bayi oturumlarını eksiksiz destekler.
    Asla başka bir bayinin verisini sızdırmaz!
    """
    from flask import session as flask_session, has_request_context
    b_kodu = None
    u_name = ''
    if has_request_context():
        b_kodu = flask_session.get('active_bayi_kodu')
        u_name = flask_session.get('dealer_username', '')
        if not b_kodu and u_name:
            b_cand = find_dealer_by_credential(u_name)
            if b_cand:
                b_kodu = b_cand[1]
                flask_session['active_bayi_kodu'] = b_kodu
        if b_kodu and not u_name:
            try:
                b_info = get_bayi_by_code(b_kodu)
                if b_info and b_info[3]:
                    u_name = decrypt_credential(b_info[3])
                    flask_session['dealer_username'] = u_name
            except Exception as _ignored_err:
                logger.debug(f"Suppressed notice: {_ignored_err}")
        if b_kodu:
            return b_kodu, u_name
        if not flask_session.get('dealer_logged_in') and not flask_session.get('is_admin'):
            return '__YETKISIZ__', ''

    # Sadece arka plan görevleri veya yerel tekil istemci oturumu için sistem_ayarlari'ndaki aktif bayiye bak:
    if not b_kodu:
        saved_kodu = get_system_setting("active_bayi_kodu", "")
        saved_user = decrypt_credential(get_system_setting("bkst_kullanici_adi", ""))
        if saved_kodu and saved_kodu not in ('__YETKISIZ__', '__NONE__'):
            b_kodu = saved_kodu
            u_name = u_name or saved_user
        elif saved_user:
            b_cand = find_dealer_by_credential(saved_user)
            if b_cand:
                b_kodu = b_cand[1]
                u_name = u_name or saved_user

    if not b_kodu and (flask_session.get('dealer_logged_in') or has_request_context()):
        saved_kodu = get_system_setting("active_bayi_kodu", "")
        saved_u = decrypt_credential(get_system_setting("bkst_kullanici_adi", ""))
        if saved_kodu and saved_kodu not in ('__YETKISIZ__', '__NONE__'):
            b_kodu = saved_kodu
            u_name = u_name or saved_u
        elif saved_u:
            b_cand = find_dealer_by_credential(saved_u)
            if b_cand:
                b_kodu = b_cand[1]
                u_name = u_name or saved_u

    # Admin oturumunda veya aktif bayisi henüz seçilmemiş yerel istemcide ilk geçerli bayiye bağlan
    if not b_kodu and has_request_context() and (flask_session.get('is_admin') or flask_session.get('dealer_logged_in')):
        try:
            with get_sqlite_connection() as conn_adm:
                row_adm = conn_adm.execute("SELECT bayi_kodu, bkst_kullanici FROM bayiler WHERE UPPER(COALESCE(durum, '')) = 'AKTIF' ORDER BY id ASC LIMIT 1").fetchone()
                if row_adm:
                    b_kodu = row_adm[0]
                    u_name = (decrypt_credential(row_adm[1]) or row_adm[1] or '').strip()
                    flask_session['active_bayi_kodu'] = b_kodu
                    if u_name:
                        flask_session['dealer_username'] = u_name
                    return b_kodu, u_name
        except Exception as _e_adm:
            logger.debug(f"Admin active bayi fallback notice: {_e_adm}")

    if not b_kodu:
        return '__YETKISIZ__', u_name
    return b_kodu, u_name



def set_demo_mode(enabled: bool):
    """Demo modunu aktif veya pasif yapar."""
    set_system_setting("demo_mode_aktif", "1" if enabled else "0")


_cached_merkez_url = {'url': '', 'expires': 0.0}

# Tum cozum yollari basarisiz olunca son bilinen adres bu sure kadar tekrar sorgulanmadan doner
# (her istekte 3 ag denemesi x ~5 sn bekleyip is parcacigi havuzunu tikamayi onler)
MERKEZ_URL_NEGATIVE_TTL_SEC = 8.0


def is_private_or_local_host_url(url: str) -> bool:
    """URL'nin ana bilgisayari LAN/loopback ise True doner (alt dize eslesmesi 'x10.trycloudflare.com' gibi gecerli adresleri yanlis reddederdi)."""
    import ipaddress
    from urllib.parse import urlparse
    try:
        host = (urlparse(url if '://' in url else 'http://' + url).hostname or '').lower()
    except ValueError:
        return True
    if not host or host == 'localhost' or host.endswith('.local') or host.endswith('.localhost'):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local


def get_merkez_sunucu_url(force_refresh: bool = False, *args, **kwargs) -> str:
    """Merkez sunucu baglanti adresini dinamik ve tünel oncelikli olarak cozer ve dondurur."""
    import time, os
    import urllib.request
    now = time.time()
    if not force_refresh and _cached_merkez_url['url'] and now < _cached_merkez_url['expires']:
        return _cached_merkez_url['url']

    cfg_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sunucu_adresi.txt")

    # 1. MUTLAK ÖNCELİK: Canlı Cloudflare Tünelini Firebase RTDB üzerinden çöz
    fb_url = 'https://qr-stok-64d79-default-rtdb.europe-west1.firebasedatabase.app/server_info.json'
    try:
        import urllib.request, json
        req = urllib.request.Request(fb_url, headers={'User-Agent': 'QRNet/1.0'})
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            if data and data.get('tunnel_url') and data.get('status') != 'OFFLINE':
                tun = str(data['tunnel_url']).strip().rstrip('/')
                if tun.startswith('http') and '192.168.' not in tun and '127.0.0.1' not in tun:
                    if get_system_setting("merkez_sunucu_url", "") != tun:
                        set_system_setting("merkez_sunucu_url", tun)
                    _cached_merkez_url['url'] = tun
                    _cached_merkez_url['expires'] = now + 45.0
                    try:
                        with open(cfg_file, "w", encoding="utf-8") as f_out:
                            f_out.write(tun)
                    except Exception as _e_ign:
                        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
                    return tun
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
    # 2. Dosyadan canlı tünel adresini oku ve doğrula (sunucu_adresi.txt)
    if os.path.exists(cfg_file):
        try:
            with open(cfg_file, "r", encoding="utf-8") as f:
                f_url = f.read().strip()
                if f_url and f_url.startswith("http") and "192.168." not in f_url:
                    try:
                        chk_req = urllib.request.Request(f_url + '/api/system/version', headers={'User-Agent': 'QRNet/1.0'})
                        with urllib.request.urlopen(chk_req, timeout=1.5) as chk_resp:
                            if chk_resp.status in (200, 302, 401, 403):
                                _cached_merkez_url['url'] = f_url
                                _cached_merkez_url['expires'] = now + 60.0
                                set_system_setting("merkez_sunucu_url", f_url)
                                return f_url
                    except Exception as _e_ign:
                        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

    # 3. Kayitli URL gecerliyse dogrula (Yalnizca Cloudflare / dis erisim tunelleri kabul edilir; LAN IP kesinlikle yasaktir)
    db_url = get_system_setting("merkez_sunucu_url", "").strip()
    if db_url and 'my-tunnel' not in db_url and not is_private_or_local_host_url(db_url):
        try:
            import urllib.request
            target = db_url.rstrip('/')
            req = urllib.request.Request(target + '/api/system/version', headers={'User-Agent': 'QRNet/1.0'})
            with urllib.request.urlopen(req, timeout=0.8) as resp:
                if resp.status in (200, 302, 401, 403):
                    _cached_merkez_url['url'] = db_url
                    _cached_merkez_url['expires'] = now + 20.0
                    return db_url
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

    # Hicbir yol dogrulanamadi: son bilinen adresi dondur ama kisa sure tekrar sorgulama (negatif onbellek)
    if _cached_merkez_url.get('url'):
        _cached_merkez_url['expires'] = time.time() + MERKEZ_URL_NEGATIVE_TTL_SEC
    return _cached_merkez_url.get('url', '')
