# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - SÜRÜM YÖNETİMİ VE GÜVENLİ DAĞITIM BLUEPRINT (RELEASE BP)
Sürüm sorgulama, paket indirme, tek kullanımlık süreli bayi kurulum token yönetimi.
GEMINI.md Anayasası Kural 2.1 ve Kural 4 ile tam uyumlu.
"""

import os
import sys
import json
import sqlite3
import secrets
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, Optional

from flask import (
    Blueprint, request, jsonify, render_template,
    send_from_directory, abort, current_app
)

from core.constants import DB_PATH, BASE_DIR
from services.auth_service import is_admin_authenticated
from core.config import AppConfig

logger = logging.getLogger("qr_compare.release_bp")
release_bp = Blueprint('release_bp', __name__)

RELEASES_DIR = os.path.join(BASE_DIR, "releases")
MANIFEST_FILE = os.path.join(RELEASES_DIR, "release-manifest.json")

def _ensure_token_table(conn: sqlite3.Connection):
    """Bayi indirme token tablosunun varlığını garanti eder."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS dealer_download_tokens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            token TEXT UNIQUE NOT NULL,
            bayi_kodu TEXT NOT NULL,
            bayi_adi TEXT DEFAULT '',
            expires_at TEXT NOT NULL,
            used_at TEXT DEFAULT '',
            is_active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL
        )
    """)
    conn.commit()

@release_bp.route('/api/system/release/latest', methods=['GET'])
def get_latest_release():
    """
    En güncel kararlı sürüm manifestini ve paket bilgilerini döner.
    İstemciler bu uçtan güncelleme kontrolü yapar.
    """
    if os.path.exists(MANIFEST_FILE):
        try:
            with open(MANIFEST_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            pkg_name = data.get("package_file", "")
            download_url = f"/api/system/release/download/{pkg_name}" if pkg_name else ""
            return jsonify({
                "version": data.get("version", "v4.6.4"),
                "channel": data.get("channel", "stable"),
                "download_url": download_url,
                "sha256": data.get("sha256", ""),
                "signature": data.get("signature", ""),
                "release_notes": data.get("release_notes", "QR Compare Kararlı Sürüm"),
                "minimum_client_version": data.get("minimum_client_version", "v3.9.0"),
                "published_at": data.get("created_at", "")
            }), 200
        except Exception as e:
            logger.error("Manifest okuma hatası: %s", e)

    # Manifest yoksa version.json'dan dinamik üret
    cfg = AppConfig.get_instance()
    return jsonify({
        "version": cfg.app_version,
        "channel": "stable",
        "download_url": "",
        "sha256": "",
        "signature": "",
        "release_notes": "Sistem Güncel",
        "minimum_client_version": "v3.9.0",
        "published_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }), 200

@release_bp.route('/api/system/release/download/<filename>', methods=['GET'])
def download_release_file(filename: str):
    """Releases klasöründeki doğrulanmış sürüm paketini servis eder."""
    safe_filename = os.path.basename(filename)
    if not safe_filename.endswith((".zip", ".sha256", ".sig")):
        return abort(403)
        
    target_path = os.path.join(RELEASES_DIR, safe_filename)
    if not os.path.exists(target_path):
        return jsonify({"success": False, "error": "İstenen sürüm paketi sunucuda bulunamadı."}), 404

    return send_from_directory(RELEASES_DIR, safe_filename, as_attachment=True)

def _get_live_public_tunnel_url(fallback_url: str = "") -> str:
    """
    Antalya'daki veya Türkiye'nin herhangi bir yerindeki bayinin doğrudan erişebileceği
    canlı Cloudflare tünel adresini tespit eder (Asla yerel IP 192.168.x döndürmez).
    """
    for f_name in ("sunucu_adresi.txt", "TUNEL_BAGLANTI_ADRESI.txt"):
        p = os.path.join(BASE_DIR, f_name)
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if "trycloudflare.com" in line:
                            import re
                            m = re.search(r'(https://[a-zA-Z0-9-]+\.trycloudflare\.com)', line)
                            if m:
                                return m.group(1).rstrip('/')
            except Exception as e_log:
                logger.debug("Failed reading Cloudflare tunnel log file %s: %s", p, e_log)

    if fallback_url:
        clean_fb = fallback_url.rstrip('/')
        if not any(loc in clean_fb for loc in ("127.0.0.1", "localhost", "192.168.")):
            return clean_fb

    return fallback_url.rstrip('/')

@release_bp.route('/api/admin/release/create_token', methods=['POST'])
def create_dealer_download_token():
    """Admin yetkisiyle bayi için tek kullanımlık süreli indirme bağlantısı üretir."""
    if not is_admin_authenticated():
        return jsonify({"success": False, "error": "Yetkisiz işlem: Yönetici yetkisi gereklidir."}), 401

    data = request.get_json(silent=True) or {}
    bayi_kodu = str(data.get("bayi_kodu") or "bayi_1").strip()
    bayi_adi = str(data.get("bayi_adi") or "Yetkili Bayi").strip()
    hours_valid = int(data.get("hours_valid") or 24)

    token = secrets.token_urlsafe(32)
    now = datetime.now()
    expires = now + timedelta(hours=hours_valid)
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")
    exp_str = expires.strftime("%Y-%m-%d %H:%M:%S")

    try:
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            _ensure_token_table(conn)
            conn.execute("""
                INSERT INTO dealer_download_tokens (token, bayi_kodu, bayi_adi, expires_at, created_at, is_active)
                VALUES (?, ?, ?, ?, ?, 1)
            """, (token, bayi_kodu, bayi_adi, exp_str, now_str))
            conn.commit()

        # Kesinlikle canlı internete açık tünel adresini kullan
        base_public_url = _get_live_public_tunnel_url(request.host_url)
        download_url = f"{base_public_url}/download/bayi-kurulum?token={token}"

        return jsonify({
            "success": True,
            "token": token,
            "download_url": download_url,
            "bayi_kodu": bayi_kodu,
            "bayi_adi": bayi_adi,
            "expires_at": exp_str
        }), 200
    except Exception as e:
        logger.error("Token oluşturma hatası: %s", e)
        return jsonify({"success": False, "error": str(e)}), 500

@release_bp.route('/api/admin/release/list_tokens', methods=['GET'])
def list_dealer_tokens():
    """Üretilmiş indirme linklerini ve durumlarını listeler."""
    if not is_admin_authenticated():
        return jsonify({"success": False, "error": "Yetkisiz işlem."}), 401

    try:
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            _ensure_token_table(conn)
            c = conn.cursor()
            c.execute("""
                SELECT id, token, bayi_kodu, bayi_adi, expires_at, used_at, is_active, created_at
                FROM dealer_download_tokens
                ORDER BY id DESC LIMIT 50
            """)
            rows = c.fetchall()

        token_list = []
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for r in rows:
            is_expired = r[4] < now_str
            is_used = bool(r[5])
            status = "KULLANILDI" if is_used else ("SÜRESİ DOLDU" if is_expired else ("AKTİF" if r[6] else "İPTAL"))
            token_list.append({
                "id": r[0],
                "token": r[1],
                "bayi_kodu": r[2],
                "bayi_adi": r[3],
                "expires_at": r[4],
                "used_at": r[5],
                "status": status,
                "created_at": r[7]
            })

        return jsonify({"success": True, "tokens": token_list}), 200
    except Exception as e:
        logger.error("Failed to list dealer download tokens: %s", e, exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500

@release_bp.route('/download/bayi-kurulum', methods=['GET'])
def dealer_download_page():
    """Bayi indirme sayfasını gösterir."""
    token = request.args.get("token", "").strip()
    if not token:
        return render_template("dealer_download.html", is_valid=False, error_msg="İndirme bağlantısı geçersiz (Token eksik).")

    try:
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            _ensure_token_table(conn)
            c = conn.cursor()
            c.execute("""
                SELECT bayi_kodu, bayi_adi, expires_at, used_at, is_active
                FROM dealer_download_tokens
                WHERE token = ? LIMIT 1
            """, (token,))
            row = c.fetchone()

        if not row:
            return render_template("dealer_download.html", is_valid=False, error_msg="Bu indirme linki sistemde kayıtlı değil.")

        bayi_kodu, bayi_adi, expires_at, used_at, is_active = row
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if not is_active:
            return render_template("dealer_download.html", is_valid=False, error_msg="Bu indirme bağlantısı yönetici tarafından iptal edilmiş.")
        if used_at:
            return render_template("dealer_download.html", is_valid=False, error_msg="Bu tek kullanımlık indirme linki daha önce kullanılmış.")
        if expires_at < now_str:
            return render_template("dealer_download.html", is_valid=False, error_msg="Bu indirme bağlantısının geçerlilik süresi dolmuş.")

        cfg = AppConfig.get_instance()
        return render_template(
            "dealer_download.html",
            is_valid=True,
            token=token,
            bayi_kodu=bayi_kodu,
            bayi_adi=bayi_adi,
            release_version=cfg.app_version,
            expires_in=expires_at
        )
    except Exception as e:
        logger.error("Download sayfası hatası: %s", e)
        return render_template("dealer_download.html", is_valid=False, error_msg=f"Sunucu hatası: {e}")

@release_bp.route('/download/bayi-kurulum/start', methods=['GET'])
def start_dealer_download():
    """İndirmeyi başlatır ve token'ı tek kullanımlık olarak işaretleyip kapatır."""
    token = request.args.get("token", "").strip()
    if not token:
        return abort(403)

    try:
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            _ensure_token_table(conn)
            c = conn.cursor()
            c.execute("""
                SELECT id, bayi_kodu, expires_at, used_at, is_active
                FROM dealer_download_tokens
                WHERE token = ? LIMIT 1
            """, (token,))
            row = c.fetchone()

            if not row:
                return abort(404)

            t_id, bayi_kodu, expires_at, used_at, is_active = row
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            if not is_active or used_at or expires_at < now_str:
                return jsonify({"success": False, "error": "Bağlantı süresi dolmuş veya kullanılmış."}), 403

            # Token'ı kullanıldı olarak işaretle
            conn.execute("""
                UPDATE dealer_download_tokens
                SET used_at = ?, is_active = 0
                WHERE id = ?
            """, (now_str, t_id))
            conn.commit()

        # En güncel sürüm paketini bul
        cand_pkg = None
        if os.path.exists(MANIFEST_FILE):
            try:
                with open(MANIFEST_FILE, "r", encoding="utf-8") as f:
                    cand_pkg = json.load(f).get("package_file")
            except Exception as e_man:
                logger.warning("Failed parsing release manifest %s: %s", MANIFEST_FILE, e_man)

        if not cand_pkg or not os.path.exists(os.path.join(RELEASES_DIR, cand_pkg)):
            # Releases altındaki ilk .zip dosyasını bul
            if os.path.exists(RELEASES_DIR):
                zips = [f for f in os.listdir(RELEASES_DIR) if f.endswith(".zip")]
                if zips:
                    zips.sort(key=lambda x: os.path.getmtime(os.path.join(RELEASES_DIR, x)), reverse=True)
                    cand_pkg = zips[0]

        if not cand_pkg:
            return jsonify({"success": False, "error": "Sunucuda henüz yayınlanmış bir bayi kurulum paketi bulunmuyor."}), 404

        return send_from_directory(RELEASES_DIR, cand_pkg, as_attachment=True, download_name=f"QRCompare-Kurulum-{cand_pkg}")

    except Exception as e:
        logger.error("Download start hatası: %s", e)
        return jsonify({"success": False, "error": str(e)}), 500
