# -*- coding: utf-8 -*-
"""
QR COMPARE & AKILLI STOK SISTEMI - SAYFA VE ARAYÜZ BLUEPRINT'I (PAGES BP)
Tüm HTML sayfa yönlendirmeleri, PWA servis çalışanı ve statik APK indirme rotaları.
"""

import os
import sqlite3
import logging
from flask import (
    Blueprint, render_template, redirect, request, make_response,
    send_from_directory, jsonify, current_app, session as flask_session
)

from core.constants import BASE_DIR, DEFAULT_DB_PATH
from services.auth_service import is_admin_authenticated, clear_dealer_session, get_client_ip
from services.dealer_service import get_system_setting, clean_dealer_name

logger = logging.getLogger("qr_compare.pages")
pages_bp = Blueprint("pages_bp", __name__)


def _auto_login_candidate() -> str:
    """Otomatik bayi girişi için aday bayi kodu.
    Tenant izolasyonu: imzasız 'bkst_dealer_remember' çerezi ve sistem ayarı merkez sunucuda güvenilmez
    (aksi halde çerez sahteciliği ile başka bayi hesabına girilebilir). Yerel istemcide yalnızca
    makinenin kendi aktif bayisi kabul edilir."""
    try:
        from core.config import _is_server_host
        if _is_server_host():
            return ""
    except Exception as e_srv:
        logger.debug(f"auto login server check notice: {e_srv}")
        return ""
    active_b = get_system_setting("active_bayi_kodu", "").strip()
    rem = request.cookies.get("bkst_dealer_remember") or ""
    rem_b = rem.split(":")[0].strip() if rem else ""
    if rem_b and rem_b != active_b:
        return ""
    return active_b

@pages_bp.route("/")
def index():
    dev_id_chk = request.cookies.get("bkst_device_id") or request.headers.get("X-Device-Id") or ""
    from services.auth_service import AuthService
    if dev_id_chk and AuthService.get_instance().is_device_revoked(dev_id_chk):
        flask_session.clear()
        resp = make_response(redirect("/login?error=cihaz_oturum_kapatildi"))
        resp.set_cookie("bkst_dealer_remember", "", max_age=0, path="/")
        resp.set_cookie("session", "", max_age=0, path="/")
        return resp

    # Güvenlik Kuralı: Uygulama varsayılan olarak ASLA doğrudan admin paneline geçmemelidir.
    if flask_session.get("is_admin"):
        return redirect("/admin")
    if flask_session.get("dealer_logged_in"):
        return redirect("/cikis")
    # Bayi kalıcı oturumu varsa otomatik giriş yap
    cand_b = _auto_login_candidate()
    if cand_b and cand_b != "ADMIN":
        try:
            with sqlite3.connect(DEFAULT_DB_PATH, timeout=5.0) as conn:
                r = conn.execute("SELECT id, bayi_kodu, durum, bayi_adi, bkst_kullanici, bkst_adres_id FROM bayiler WHERE bayi_kodu = ?", (cand_b,)).fetchone()
                if r and str(r[2] or "").upper().strip() == "AKTIF":
                    from core.crypto import decrypt_credential
                    u_dec = decrypt_credential(r[4]) or r[4] or cand_b
                    flask_session['dealer_logged_in'] = True
                    flask_session['dealer_username'] = u_dec
                    flask_session['dealer_name'] = r[3] or u_dec
                    flask_session['dealer_gln'] = r[5] or ""
                    flask_session['active_bayi_kodu'] = r[1]
                    flask_session.permanent = True
                    return redirect("/cikis")
        except Exception as _e_auto:
            logger.debug(f"Auto dealer login error: {_e_auto}")
    return redirect("/login")

@pages_bp.route("/stok-esitleme")
def stok_esitleme_page():
    if flask_session.get("mobile_quick_login"):
        return render_template(
            "unauthorized_worker.html",
            title="Stok Eşitleme Yetkisi Bulunmamaktadır",
            message="Çalışan karekod oturumu ile Stok Eşitleme sayfasına erişilemez."
        )
    return render_template("index.html")

@pages_bp.route("/login")
def login_page():
    dev_id_chk = request.cookies.get("bkst_device_id") or request.headers.get("X-Device-Id") or ""
    from services.auth_service import AuthService
    is_dev_revoked = bool(dev_id_chk and AuthService.get_instance().is_device_revoked(dev_id_chk))
    err_param = request.args.get("error", "")
    is_revoked_req = bool(is_dev_revoked or err_param in ("cihaz_oturum_kapatildi", "cihaz_silindi", "oturum_sonlandi"))
    is_logout_req = bool(request.args.get("logout") or is_revoked_req)

    if is_logout_req:
        flask_session.pop('is_admin', None)
        flask_session.pop('dealer_logged_in', None)
        flask_session.clear()
    
    # Kullanıcı açıkça çıkış yapmadıysa, cihaz silinmediyse ve admin oturumu yoksa: En son aktif bayiyi hatırla
    if not is_logout_req and not flask_session.get("is_admin"):
        if flask_session.get("dealer_logged_in"):
            return redirect("/cikis")
        cand_b = _auto_login_candidate()
        if cand_b and cand_b != "ADMIN":
            try:
                with sqlite3.connect(DEFAULT_DB_PATH, timeout=5.0) as conn:
                    r = conn.execute("SELECT id, bayi_kodu, durum, bayi_adi, bkst_kullanici, bkst_adres_id FROM bayiler WHERE bayi_kodu = ?", (cand_b,)).fetchone()
                    if r and str(r[2] or "").upper().strip() == "AKTIF":
                        from core.crypto import decrypt_credential
                        u_dec = decrypt_credential(r[4]) or r[4] or cand_b
                        flask_session['dealer_logged_in'] = True
                        flask_session['dealer_username'] = u_dec
                        flask_session['dealer_name'] = r[3] or u_dec
                        flask_session['dealer_gln'] = r[5] or ""
                        flask_session['active_bayi_kodu'] = r[1]
                        flask_session.permanent = True
                        return redirect("/cikis")
            except Exception as _e_auto:
                logger.debug(f"Auto dealer login in login_page error: {_e_auto}")

    req_dev_id = str(request.cookies.get("bkst_device_id") or "").strip()
    if is_logout_req:
        try:
            import socket
            import threading
            from core.config import _is_server_host
            from services.dealer_service import get_canonical_desktop_device_id, get_merkez_sunucu_url, get_local_ip
            canon_cid = ""
            try:
                canon_cid = get_canonical_desktop_device_id()
            except Exception as _e_ign:
                logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
            pc_host = f"pc_{socket.gethostname() or 'PC'}"
            client_ip = get_client_ip()
            all_cids = [c for c in (req_dev_id, canon_cid, pc_host) if c]
            try:
                from core.security_shield import SecurityShield
                shield = SecurityShield.get_instance()
                for cid_item in all_cids:
                    shield.set_device_offline(cid_item, ip=client_ip, clear_admin=True)
                if client_ip:
                    shield.set_device_offline("", ip=client_ip, clear_admin=True)
            except Exception as _e_sh_log:
                logger.debug(f"SecurityShield clear on logout error: {_e_sh_log}")
            try:
                with sqlite3.connect(DEFAULT_DB_PATH, timeout=3.0) as conn_off:
                    for cid_item in all_cids:
                        conn_off.execute(
                            "UPDATE aktif_cihazlar SET durum = 'OFFLINE', aktif_sayfa = 'Çıkış Yapıldı', son_gorulme = '2000-01-01 00:00:00' WHERE cihaz_id = ?",
                            (cid_item,)
                        )
                    if not _is_server_host():
                        conn_off.execute(
                            "UPDATE aktif_cihazlar SET durum = 'OFFLINE', aktif_sayfa = 'Çıkış Yapıldı', son_gorulme = '2000-01-01 00:00:00' WHERE bayi_kodu = 'ADMIN'"
                        )
                    conn_off.commit()
            except Exception as e_off:
                logger.debug(f"Cihaz offline güncelleme hatası: {e_off}")
            if not _is_server_host():
                def _notify_central_logout(cids_list):
                    try:
                        m_url = get_merkez_sunucu_url()
                        if not m_url:
                            return
                        import requests
                        requests.post(
                            f"{m_url.rstrip('/')}/api/system/cihaz_kapat",
                            json={
                                "cihaz_id": cids_list[0] if cids_list else "",
                                "cihaz_ids": list(dict.fromkeys(cids_list)),
                                "ip_adresi": get_local_ip(),
                                "clear_admin": True
                            },
                            headers={"X-Forwarded-From-Client": "true", "X-Requested-With": "XMLHttpRequest"},
                            timeout=2.5
                        )
                    except Exception as _e_cnt:
                        logger.debug(f"Central logout notify notice: {_e_cnt}")
                threading.Thread(target=_notify_central_logout, args=(all_cids,), daemon=True).start()
        except Exception as _e_logout_outer:
            logger.debug(f"Login page logout cleanup notice: {_e_logout_outer}")

    resp = make_response(render_template("login.html"))
    if is_logout_req:
        cookie_name = current_app.config.get("SESSION_COOKIE_NAME") or "session"
        for cn in (cookie_name, "session", "local_session_token", "bkst_staff_token", "bkst_admin_token", "admin_token", "bkst_dealer_remember"):
            try:
                resp.set_cookie(cn, "", expires=0, max_age=0, path="/", httponly=True, samesite="Lax")
                resp.delete_cookie(cn, path="/")
            except Exception as _e_ck:
                logger.debug(f"Login logout cookie clear notice: {_e_ck}")
    return resp

@pages_bp.route("/cikis")
def cikis_page():
    if not flask_session.get("dealer_logged_in") and not flask_session.get("is_admin"):
        return redirect("/login")
    if flask_session.get("dealer_logged_in") and not flask_session.get("is_admin"):
        saved_u = get_system_setting("bkst_kullanici_adi", "").strip()
        is_worker = bool(flask_session.get("mobile_quick_login") or flask_session.get("is_staff"))
        dealer_u = (flask_session.get("dealer_username") or flask_session.get("active_bayi_kodu") or saved_u or "").strip()
        if not dealer_u and not is_worker:
            flask_session.clear()
            flask_session.modified = True
            resp = make_response(redirect("/login?logout=1"))
            cookie_name = current_app.config.get("SESSION_COOKIE_NAME") or "session"
            for cn in [cookie_name, "session", "local_session_token", "bkst_staff_token", "bkst_device_id"]:
                try:
                    resp.set_cookie(cn, "", expires=0, max_age=0, path="/", httponly=True, samesite="Lax")
                    resp.delete_cookie(cn, path="/")
                except Exception as e_ck:
                    logger.debug(f"Çıkış çerez temizleme hatası: {e_ck}")
            return resp
    return render_template("cikis.html")

@pages_bp.route("/cikis-listesi")
@pages_bp.route("/cikis_listesi")
def cikis_listesi_page():
    if not flask_session.get("dealer_logged_in") and not flask_session.get("is_admin"):
        return redirect("/login")
    return render_template("cikis_listesi.html")

@pages_bp.route("/depo_stoklari")
@pages_bp.route("/depo-stoklari")
def depo_stoklari_page():
    return render_template("depo_stoklari.html")

@pages_bp.route("/depo_kabul")
def depo_kabul_page():
    if flask_session.get("mobile_quick_login"):
        return render_template(
            "unauthorized_worker.html",
            title="Depo Kabul Yetkisi Bulunmamaktadır",
            message="Çalışan karekod oturumu ile resmi Depo Kabul işlemi yapılamaz. Bu işlem yalnızca yetkili bayi tarafından yapılabilir."
        )
    return render_template("depo_kabul.html")

@pages_bp.route("/cikis-islemleri")
@pages_bp.route("/cikis_islemleri")
def cikis_islemleri_page():
    if not flask_session.get("dealer_logged_in") and not flask_session.get("is_admin"):
        return redirect("/login")
    if flask_session.get("mobile_quick_login"):
        return render_template(
            "unauthorized_worker.html",
            title="Satış Yetkisi Bulunmamaktadır",
            message="Çalışan karekod oturumu ile resmi Bakanlık satışı yapılamaz. Bu işlem yalnızca bayi sahibi tarafından yapılabilir."
        )
    return render_template("cikis_islemleri.html")

@pages_bp.route("/kullaniciya-satis")
@pages_bp.route("/kullaniciya_satis")
def kullaniciya_satis_page():
    if flask_session.get("mobile_quick_login"):
        return render_template(
            "unauthorized_worker.html",
            title="Satış Yetkisi Bulunmamaktadır",
            message="Çalışan karekod oturumu ile resmi Bakanlık satışı yapılamaz. Bu işlem yalnızca bayi sahibi tarafından yapılabilir."
        )
    return render_template("kullaniciya_satis.html")

@pages_bp.route("/bayiye-cikis")
@pages_bp.route("/bayiye_cikis")
def bayiye_cikis_page():
    if not flask_session.get("dealer_logged_in") and not flask_session.get("is_admin"):
        return redirect("/login")
    if flask_session.get("mobile_quick_login"):
        return render_template(
            "unauthorized_worker.html",
            title="Bayi Çıkış Yetkisi Bulunmamaktadır",
            message="Çalışan oturumu ile resmi Bayiye Çıkış bildirimi yapılamaz. Bu işlem yalnızca yetkili bayi tarafından yapılabilir."
        )
    return render_template("bayiye_cikis.html")

@pages_bp.route("/ayarlar")
def ayarlar_page():
    if not flask_session.get("dealer_logged_in") and not flask_session.get("is_admin"):
        return redirect("/login")
    if flask_session.get("mobile_quick_login"):
        return render_template(
            "unauthorized_worker.html",
            title="Ayarlar Yetkisi Bulunmamaktadır",
            message="Çalışan karekod oturumu ile sistem ayarlarına erişilemez."
        )
    return render_template("ayarlar.html")

@pages_bp.route("/istatistikler")
@pages_bp.route("/raporlar")
def istatistikler_page():
    if flask_session.get("mobile_quick_login"):
        return render_template(
            "unauthorized_worker.html",
            title="İstatistik Yetkisi Bulunmamaktadır",
            message="Çalışan karekod oturumu ile finansal ve stok istatistiklerine erişilemez."
        )
    return render_template("istatistikler.html")

@pages_bp.route("/mobil_sayim")
def route_mobil_sayim():
    return render_template("mobil_sayim.html")

@pages_bp.route("/kayit_ol")
@pages_bp.route("/kayit-ol")
def kayit_ol_page():
    return render_template("kayit_ol.html")

@pages_bp.route("/aydinlatma_metni")
@pages_bp.route("/aydinlatma-metni")
def aydinlatma_metni_page():
    return render_template("aydinlatma_metni.html")

@pages_bp.route("/sw.js")
def service_worker_root():
    static_dir = os.path.join(BASE_DIR, "static")
    response = make_response(send_from_directory(static_dir, "sw.js"))
    response.headers["Content-Type"] = "application/javascript; charset=utf-8"
    response.headers["Service-Worker-Allowed"] = "/"
    return response

@pages_bp.route("/manifest.json")
def manifest_json_root():
    static_dir = os.path.join(BASE_DIR, "static")
    response = make_response(send_from_directory(static_dir, "manifest.json"))
    response.headers["Content-Type"] = "application/manifest+json; charset=utf-8"
    return response
