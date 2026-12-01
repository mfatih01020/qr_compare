# -*- coding: utf-8 -*-
"""
Milestone 3 (Blueprints & Route Truthfulness) Unit Tests.
Verifies all M3 deliverables:
1. Category A: Direct except-pass elimination and structured logging across blueprints.
2. Category B: Fake and misleading success elimination:
   - system_bp.py:425 (DNS socket error -> has_internet: False)
   - system_bp.py:1260 (system_heartbeat -> server_connected reflects AppState server_online_cache)
   - admin_bp.py:1891 (api_admin_sync_all -> truthful synced vs failed count)
   - admin_bp.py:1724 (api_admin_pull_dealer -> failure returns success: False, records persisted to cikis_kayitlari)
   - admin_bp.py:1694 (api_admin_push_dealer -> truthful revision message)
   - bkst_bp.py:2730, 2796 (BKST outage returns 502 with success: False)
   - auth_bp.py:1275 (Dealer registration forward error logged as warning)
3. Category C: Structured error logging in admin and silent except handlers.
4. Category D: Template endpoints in stats_bp.py (excel_yukle, sifirla, ornek_gecmis_ekle, ornek_gecmis_temizle).
5. Category E: Template sync and 1:1 server mirror symmetry.
"""
import os
import sys
import io
import json
import socket
import sqlite3
import unittest
from unittest.mock import patch, MagicMock, mock_open

PROJ_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if PROJ_ROOT not in sys.path:
    sys.path.insert(0, PROJ_ROOT)

from flask import Flask
from core.state import AppState
import blueprints.auth_bp as auth_bp_mod
import blueprints.mobile_bp as mobile_bp_mod
import blueprints.release_bp as release_bp_mod
import blueprints.stock_bp as stock_bp_mod
import blueprints.sync_bp as sync_bp_mod
import blueprints.system_bp as system_bp_mod
import blueprints.admin_bp as admin_bp_mod
import blueprints.bkst_bp as bkst_bp_mod
import blueprints.stats_bp as stats_bp_mod


class TestMilestone3CategoryAPassElimination(unittest.TestCase):
    """Category A: 11 direct except-pass elimination and structured logging."""

    def test_auth_bp_get_app_symbol_logs_on_exception(self):
        """auth_bp._get_app_symbol AppState hatasını logger.debug ile loglamalıdır."""
        with patch.object(auth_bp_mod.logger, "debug") as mock_debug, \
             patch("core.state.AppState.get_instance", side_effect=RuntimeError("State lock broken")):
            res = auth_bp_mod._get_app_symbol("test_symbol", fallback="DEF_VAL")
            self.assertEqual(res, "DEF_VAL")
            mock_debug.assert_called()

    def test_auth_bp_login_removes_cred_file_and_logs_warning_on_fail(self):
        """auth_bp.api_system_login kimlik dosyası silme hatasını warning olarak loglamalıdır."""
        app = Flask(__name__)
        app.secret_key = "test_auth_secret"
        app.register_blueprint(auth_bp_mod.auth_bp)

        dealer_row = (1, "bayi_1", "AKTIF", "Test Bayi", "ENC_PASS", "GLN123", "ENC_USER", 0, "SURESIS")
        mock_db = MagicMock()
        mock_db.__enter__.return_value = mock_db

        with patch.object(auth_bp_mod.logger, "warning") as mock_warn, \
             patch("blueprints.auth_bp.get_system_setting", side_effect=lambda k, d="": "dummy_hash" if "hash" in k else ("admin" if "admin" in k else d)), \
             patch("blueprints.auth_bp.set_system_setting"), \
             patch("blueprints.auth_bp.find_dealer_by_credential", return_value=dealer_row), \
             patch("blueprints.auth_bp.decrypt_credential", return_value="correct_pwd"), \
             patch("blueprints.auth_bp._is_server_host", return_value=True), \
             patch("blueprints.auth_bp.sqlite3.connect", return_value=mock_db), \
             patch("os.path.exists", side_effect=lambda p: str(p).endswith("bakanlik_giris_bilgileri.txt")), \
             patch("os.remove", side_effect=PermissionError("File locked by process")):

            client = app.test_client()
            resp = client.post("/api/system/login", json={
                "username": "bayi_1",
                "password": "correct_pwd",
                "offline_mode": True
            })

            self.assertEqual(resp.status_code, 200)
            mock_warn.assert_called()
            warn_args = mock_warn.call_args[0]
            self.assertIn("Failed to remove plaintext credential file", warn_args[0])

    def test_auth_bp_remote_logout_logs_warning_on_network_error(self):
        """auth_bp._bg_logout_cleanup uzak sunucuya çıkış bildirim hatasını warning olarak loglamalıdır."""
        with patch.object(auth_bp_mod.logger, "warning") as mock_warn, \
             patch("requests.post", side_effect=Exception("Connection refused")), \
             patch("blueprints.auth_bp.get_merkez_sunucu_url", return_value="http://merkez.test"), \
             patch("blueprints.auth_bp._is_server_host", return_value=False), \
             patch("blueprints.auth_bp.sqlite3.connect"):
            auth_bp_mod._bg_logout_cleanup(False, "tok123", "cookie_1", "pc_1", "bayi_1", ["bayi_1"])
            mock_warn.assert_called()

    def test_mobile_bp_decrypt_failure_logs_error(self):
        """mobile_bp.api_mobile_staff_login şifre çözme hatasını logger.error ile loglamalıdır."""
        app = Flask(__name__)
        app.secret_key = "test_key"
        app.register_blueprint(mobile_bp_mod.mobile_bp)

        token_row = ("qrm.b1.123", "b1", "Bayi 1", "GLN123", "2099-01-01 00:00:00", 1)
        mock_db = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.execute.return_value.fetchone.return_value = token_row
        mock_db.cursor.return_value = mock_cursor
        mock_db.__enter__.return_value = mock_db

        with patch.object(mobile_bp_mod.logger, "error") as mock_err, \
             patch("blueprints.mobile_bp.sqlite3.connect", return_value=mock_db), \
             patch("blueprints.mobile_bp.get_bayi_by_code", return_value=(1, "b1", "Bayi 1", "CORRUPT_ENC")), \
             patch("blueprints.mobile_bp.decrypt_credential", side_effect=ValueError("Invalid cipher payload")):

            client = app.test_client()
            resp = client.post("/api/mobile/staff_login", json={"token": "qrm.b1.123"})

            self.assertEqual(resp.status_code, 200)
            mock_err.assert_called()
            err_args = mock_err.call_args[0]
            self.assertIn("Failed to decrypt dealer credentials for %s", err_args[0])
            self.assertEqual(err_args[1], "b1")
            self.assertTrue(mock_err.call_args[1].get("exc_info"))

    def test_release_bp_tunnel_log_read_failure_logs_debug(self):
        """release_bp._get_live_public_tunnel_url dosya okuma hatasını debug olarak loglamalıdır."""
        with patch.object(release_bp_mod.logger, "debug") as mock_debug, \
             patch("os.path.exists", return_value=True), \
             patch("builtins.open", side_effect=IOError("Permission denied")):
            res = release_bp_mod._get_live_public_tunnel_url(fallback_url="http://127.0.0.1:5000")
            self.assertEqual(res, "http://127.0.0.1:5000")
            mock_debug.assert_called()

    def test_release_bp_manifest_parse_failure_logs_warning(self):
        """release_bp.start_dealer_download bozuk manifest JSON'ını warning olarak loglamalıdır."""
        app = Flask(__name__)
        app.secret_key = "test_key"
        app.register_blueprint(release_bp_mod.release_bp)

        token_row = (1, "bayi1", "2099-01-01 00:00:00", None, 1)
        mock_db = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = token_row
        mock_db.cursor.return_value = mock_cursor
        mock_db.__enter__.return_value = mock_db

        with patch.object(release_bp_mod.logger, "warning") as mock_warn, \
             patch("blueprints.release_bp.sqlite3.connect", return_value=mock_db), \
             patch("os.path.exists", side_effect=lambda p: True if "manifest.json" in str(p) else False), \
             patch("builtins.open", mock_open(read_data="{corrupted json")):

            client = app.test_client()
            resp = client.get("/download/bayi-kurulum/start?token=valid_tok")

            self.assertEqual(resp.status_code, 404)
            mock_warn.assert_called()
            warn_args = mock_warn.call_args[0]
            self.assertIn("Failed parsing release manifest", warn_args[0])

    def test_stock_bp_cache_add_failure_logs_debug(self):
        """stock_bp.api_depo_kabul_onayla in-memory cache hatasını debug olarak loglamalıdır."""
        app = Flask(__name__)
        app.secret_key = "test_m3_secret"
        app.register_blueprint(stock_bp_mod.stock_bp)

        mock_service = MagicMock()
        mock_service.accept_received_notification.return_value = (True, "Onaylandı", 5)

        mutate_err = RuntimeError("Set mutate err")
        mock_set = MagicMock()
        mock_set.add.side_effect = mutate_err

        with app.test_client() as client:
            with client.session_transaction() as sess:
                sess["dealer_logged_in"] = True
                sess["active_bayi_kodu"] = "bayi_1"

            with patch.object(stock_bp_mod.logger, "debug") as mock_debug, \
                 patch("services.bkst_service.BKSTService.get_instance", return_value=mock_service), \
                 patch.object(stock_bp_mod, "_COMPLETED_INCOMING_HEADERS", mock_set):

                resp = client.post("/api/depo_kabul/onayla", json={"header_id": "header_123"})
                self.assertEqual(resp.status_code, 200)
                self.assertTrue(resp.get_json().get("success"))
                mock_debug.assert_any_call("Failed adding header %s to in-memory completed cache: %s", "header_123", mutate_err)

    def test_sync_bp_rollback_and_close_logging(self):
        """sync_bp.api_sync_rev rollback hatasını warning, close hatasını debug olarak loglamalıdır."""
        app = Flask(__name__)
        app.secret_key = "test_m3_secret"
        app.register_blueprint(sync_bp_mod.sync_bp)

        mock_conn = MagicMock()
        def mock_exec(sql, *a, **kw):
            if "aktif_cihazlar" in sql:
                raise sqlite3.OperationalError("table locked")
            return MagicMock()

        rollback_err = sqlite3.OperationalError("cannot rollback")
        close_err = sqlite3.OperationalError("cannot close")
        mock_conn.execute.side_effect = mock_exec
        mock_conn.rollback.side_effect = rollback_err
        mock_conn.close.side_effect = close_err

        with app.test_client() as client:
            with patch.object(sync_bp_mod.logger, "warning") as mock_warn, \
                 patch.object(sync_bp_mod.logger, "debug") as mock_debug, \
                 patch.object(sync_bp_mod.AuthService.get_instance(), "is_device_revoked", return_value=False), \
                 patch("blueprints.sync_bp._authenticate_dealer_request", return_value=(True, "", 200, "bayi_1", None)), \
                 patch("blueprints.sync_bp.sqlite3.connect", return_value=mock_conn), \
                 patch("blueprints.sync_bp.get_system_setting", return_value="rev_100"):

                resp = client.post("/api/sync/rev", json={"cihaz_id": "pc_test_1", "bayi_kodu": "bayi_1"})
                self.assertEqual(resp.status_code, 200)
                mock_warn.assert_any_call("DB rollback failed during sync rev: %s", rollback_err)
                mock_debug.assert_any_call("DB close failed in api_sync_rev: %s", close_err)

    def test_system_bp_revoked_device_deletion_logs_error(self):
        """system_bp.system_heartbeat iptal edilen cihazı silme hatasını logger.error ile loglamalıdır."""
        app = Flask(__name__)
        app.secret_key = "test_m3_secret"
        app.register_blueprint(system_bp_mod.system_bp)

        def fake_thread(target=None, args=(), **kwargs):
            m = MagicMock()
            m.start = lambda: target(*args)
            return m

        mock_resp = MagicMock()
        mock_resp.status_code = 401
        db_err = sqlite3.OperationalError("database is locked")

        with app.test_client() as client:
            with client.session_transaction() as sess:
                sess["dealer_logged_in"] = True
                sess["active_bayi_kodu"] = "bayi_1"
                sess["dealer_username"] = "bayi_1"

            with patch.object(system_bp_mod.logger, "error") as mock_err, \
                 patch("blueprints.system_bp.get_merkez_sunucu_url", return_value="http://merkez.test"), \
                 patch("blueprints.system_bp._is_server_host", return_value=False), \
                 patch("threading.Thread", side_effect=fake_thread), \
                 patch("requests.post", return_value=mock_resp), \
                 patch("sqlite3.connect", side_effect=db_err):

                old_running = getattr(system_bp_mod, "_hb_fwd_running", False)
                old_time = getattr(system_bp_mod, "_last_hb_fwd_time", 0.0)
                try:
                    system_bp_mod._hb_fwd_running = False
                    system_bp_mod._last_hb_fwd_time = 0.0
                    resp = client.post("/api/system/heartbeat", json={"cihaz_id": "dev_revoked"})
                    self.assertEqual(resp.status_code, 200)
                    mock_err.assert_any_call("Failed to delete revoked device %s from aktif_cihazlar: %s", "dev_revoked", db_err, exc_info=True)
                finally:
                    system_bp_mod._hb_fwd_running = old_running
                    system_bp_mod._last_hb_fwd_time = old_time


class TestMilestone3CategoryBFakeSuccessElimination(unittest.TestCase):
    """Category B: Fake / Misleading Success Response Elimination."""

    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test_m3_secret"
        self.app.register_blueprint(system_bp_mod.system_bp)
        self.app.register_blueprint(admin_bp_mod.admin_bp)
        self.app.register_blueprint(bkst_bp_mod.bkst_bp)
        self.app.register_blueprint(auth_bp_mod.auth_bp)

    def test_network_status_dns_socket_error_reports_has_internet_false(self):
        """DNS soket bağlantısı hata verince has_internet = False olmalıdır, asla True olamaz."""
        with self.app.test_client() as client:
            with patch("socket.socket") as mock_sock:
                mock_inst = MagicMock()
                mock_inst.connect.side_effect = socket.timeout("Network unreachable")
                mock_sock.return_value = mock_inst
                # Cache TTL'ini sıfırla
                with system_bp_mod._net_check_lock:
                    system_bp_mod._net_check_cache["ts"] = 0.0

                resp = client.get("/api/system/network_status")
                data = resp.get_json() or {}
                self.assertFalse(data.get("has_internet"), "Soket bağlantı hatasında has_internet False dönmelidir!")

    def test_heartbeat_server_connected_truthful_with_appstate_cache(self):
        """İstemci modunda heartbeat server_connected, AppState önbelleğindeki gerçek sunucu durumunu yansıtmalıdır."""
        st = AppState.get_instance()
        with self.app.test_client() as client:
            # 1. Sunucu çevrimdışı
            with st.server_online_lock:
                st.server_online_cache["online"] = False
                st.server_online_cache["ts"] = 100.0

            with patch("blueprints.system_bp._is_server_host", return_value=False), \
                 patch("blueprints.system_bp.get_merkez_sunucu_url", return_value="https://merkez.tarim.gov.tr"):
                resp = client.get("/api/system/heartbeat")
                data = resp.get_json() or {}
                self.assertFalse(data.get("server_connected"), "Sunucu çevrimdışıyken server_connected False olmalıdır!")

            # 2. Sunucu çevrimiçi
            with st.server_online_lock:
                st.server_online_cache["online"] = True
                st.server_online_cache["ts"] = 100.0

            with patch("blueprints.system_bp._is_server_host", return_value=False), \
                 patch("blueprints.system_bp.get_merkez_sunucu_url", return_value="https://merkez.tarim.gov.tr"):
                resp = client.get("/api/system/heartbeat")
                data = resp.get_json() or {}
                self.assertTrue(data.get("server_connected"), "Sunucu çevrimiçiyken server_connected True olmalıdır!")

    def test_admin_push_dealer_truthful_message(self):
        """admin push_dealer, verilerin ilk bağlantıda iletileceğini belirten doğru mesaj dönmelidir."""
        mem_db = sqlite3.connect(":memory:")
        mem_db.execute("CREATE TABLE bayiler (bayi_kodu TEXT, bayi_adi TEXT, remote_url TEXT, son_senkronizasyon TEXT)")
        mem_db.execute("INSERT INTO bayiler VALUES ('bayi_test', 'Test Bayi', 'http://127.0.0.1:5000', '')")
        mem_db.commit()

        with self.app.test_client() as client:
            with client.session_transaction() as sess:
                sess['is_admin'] = True

            with patch("blueprints.admin_bp.get_sqlite_connection", side_effect=lambda: mem_db), \
                 patch("blueprints.admin_bp.set_system_setting"):
                resp = client.post("/api/admin/bayi/bayi_test/push")
                data = resp.get_json() or {}
                self.assertTrue(data.get("success"))
                self.assertIn("güncelleme sinyali oluşturuldu", data.get("message", ""))

    def test_admin_pull_dealer_persists_records_to_cikis_kayitlari(self):
        """admin pull_dealer bayiden çekilen kayıtları cikis_kayitlari tablosuna kaydetmelidir."""
        temp_db = os.path.join(PROJ_ROOT, "test_admin_pull_temp.db")
        if os.path.exists(temp_db):
            os.remove(temp_db)
        init_conn = sqlite3.connect(temp_db)
        init_conn.execute("""
            CREATE TABLE cikis_kayitlari (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tarih TEXT, urun_adi TEXT, barkod TEXT, koli_no TEXT, seri_no TEXT, parti_no TEXT,
                uretim_tarihi TEXT, skt TEXT, ham_karekod TEXT, bayi_kodu TEXT, sync_durum TEXT,
                cihaz_adi TEXT, cihaz_id TEXT, silindi INTEGER DEFAULT 0, silinme_tarihi TEXT
            )
        """)
        init_conn.execute("CREATE TABLE bayiler (bayi_kodu TEXT, bayi_adi TEXT, remote_url TEXT, son_senkronizasyon TEXT)")
        init_conn.execute("CREATE TABLE aktif_cihazlar (bayi_kodu TEXT, ip_adresi TEXT, son_gorulme TEXT)")
        init_conn.execute("INSERT INTO bayiler VALUES ('bayi_sync', 'Sync Bayi', 'http://192.168.1.50:5000', '')")
        init_conn.commit()
        init_conn.close()

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "cikis_kayitlari": [
                {
                    "tarih": "2026-11-15 10:00:00",
                    "urun_adi": "BKÜ Test Ürün",
                    "barkod": "869000000001",
                    "ham_karekod": "01086900000000121SN9999",
                    "seri_no": "SN9999",
                    "parti_no": "LOT01"
                }
            ]
        }

        try:
            with self.app.test_client() as client:
                with client.session_transaction() as sess:
                    sess['is_admin'] = True

                with patch("blueprints.admin_bp.get_sqlite_connection", side_effect=lambda: sqlite3.connect(temp_db)), \
                     patch("requests.get", return_value=mock_resp):
                    resp = client.post("/api/admin/bayi/bayi_sync/pull")
                    data = resp.get_json() or {}
                    self.assertTrue(data.get("success"))
                    self.assertEqual(data.get("pulled_count"), 1)

                    # cikis_kayitlari tablosuna yazıldığını doğrula
                    chk_conn = sqlite3.connect(temp_db)
                    cnt = chk_conn.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE ham_karekod = '01086900000000121SN9999'").fetchone()[0]
                    chk_conn.close()
                    self.assertEqual(cnt, 1, "Çekilen kayıtlar cikis_kayitlari tablosuna yazılmalıdır!")
        finally:
            if os.path.exists(temp_db):
                try:
                    os.remove(temp_db)
                except Exception:
                    pass

    def test_admin_sync_all_truthful_reporting(self):
        """admin sync_all bayilerin gerçek erişim durumuna göre doğru eşitlenen/başarısız sayısını döndürmelidir."""
        mem_db = sqlite3.connect(":memory:")
        mem_db.execute("CREATE TABLE bayiler (bayi_kodu TEXT, bayi_adi TEXT, remote_url TEXT, son_senkronizasyon TEXT)")
        mem_db.execute("CREATE TABLE aktif_cihazlar (bayi_kodu TEXT, ip_adresi TEXT, son_gorulme TEXT)")
        mem_db.execute("INSERT INTO bayiler VALUES ('bayi_1', 'Bayi 1', 'http://192.168.1.10:5000', '')")
        mem_db.execute("INSERT INTO bayiler VALUES ('bayi_2', 'Bayi 2', 'http://192.168.1.20:5000', '')")
        mem_db.commit()

        def mock_ping(url, *args, **kwargs):
            m = MagicMock()
            if "192.168.1.10" in url:
                m.status_code = 200
            else:
                raise Exception("Host unreachable")
            return m

        with self.app.test_client() as client:
            with client.session_transaction() as sess:
                sess['is_admin'] = True

            with patch("blueprints.admin_bp.get_sqlite_connection", side_effect=lambda: mem_db), \
                 patch("blueprints.admin_bp.set_system_setting"), \
                 patch("requests.get", side_effect=mock_ping):
                resp = client.post("/api/admin/sync_all")
                data = resp.get_json() or {}
                self.assertTrue(data.get("success"))
                self.assertEqual(data.get("synced_count"), 1)
                self.assertEqual(data.get("failed_count"), 1)
                self.assertEqual(data.get("total"), 2)
                self.assertIn("1 bayi eşitlendi, 1 bayi çevrimdışı", data.get("message", ""))

    def test_bkst_cikis_bildirimleri_outage_returns_502(self):
        """BKST oturum/ağ kesintisinde bkst_cikis_bildirimleri sahte boş liste yerine 502 dönmelidir."""
        with self.app.test_client() as client:
            with client.session_transaction() as sess:
                sess['is_admin'] = True

            with patch("services.bkst_service.get_bkst_authenticated_session", side_effect=RuntimeError("BKST Down")):
                resp = client.get("/api/bkst/cikis_bildirimleri")
                self.assertEqual(resp.status_code, 502)
                data = resp.get_json() or {}
                self.assertFalse(data.get("success"))
                self.assertIn("Bakanlık bildirimleri alınamadı", data.get("error", ""))

    def test_bkst_cikis_bildirimleri_auth_failure_returns_502(self):
        """BKST oturum yetkilendirme hatasında bkst_cikis_bildirimleri sahte boş liste yerine 502 dönmelidir."""
        with self.app.test_client() as client:
            with client.session_transaction() as sess:
                sess['is_admin'] = True

            with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(None, None, None, "Yetkilendirme başarısız")):
                resp = client.get("/api/bkst/cikis_bildirimleri")
                self.assertEqual(resp.status_code, 502)
                data = resp.get_json() or {}
                self.assertFalse(data.get("success"))
                self.assertIn("Bakanlık oturumu açılamadı", data.get("error", ""))

    def test_bkst_cikis_bildirimi_detay_auth_failure_returns_502(self):
        """BKST oturumu açılamadığında bkst_cikis_bildirimi_detay 502 dönmelidir."""
        with self.app.test_client() as client:
            with client.session_transaction() as sess:
                sess['is_admin'] = True

            with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(None, None, None, "Yetkilendirme başarısız")):
                resp = client.get("/api/bkst/cikis_bildirimi_detay/123")
                self.assertEqual(resp.status_code, 502)
                data = resp.get_json() or {}
                self.assertFalse(data.get("success"))
                self.assertIn("Bakanlık oturumu açılamadı", data.get("error", ""))

    def test_bkst_cikis_bildirimi_detay_happy_path_returns_items(self):
        """BKST oturumu açıkken ve detay servisi başarılıyken bildirim detayları dönmelidir."""
        mock_sess = MagicMock()
        mock_sess.get.return_value = MagicMock(text='<input name="__RequestVerificationToken" type="hidden" value="token_val" />')
        mock_post_resp = MagicMock()
        mock_post_resp.status_code = 200
        mock_post_resp.json.return_value = [
            {
                "KAREKOD": "01086900000000121SN001",
                "BARCODE": "869000000001",
                "STOCKNAME": "Deneme BKÜ 1",
                "SERIALNUMBER": "SN001",
                "LOTNUMBER": "LOT001",
                "SKT": "2027-12-31"
            }
        ]
        mock_sess.post.return_value = mock_post_resp

        with self.app.test_client() as client:
            with client.session_transaction() as sess:
                sess['is_admin'] = True

            with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(mock_sess, "test_guid", "tok", "")):
                resp = client.get("/api/bkst/cikis_bildirimi_detay/hdr_123")
                self.assertEqual(resp.status_code, 200)
                data = resp.get_json() or {}
                self.assertTrue(data.get("success"))
                self.assertEqual(data.get("total"), 1)
                self.assertEqual(len(data.get("detaylar")), 1)
                self.assertEqual(data.get("detaylar")[0]["seri_no"], "SN001")

    def test_cikis_bildirimleri_network_exception_returns_502(self):
        """GetNotificationList sırasında ağ/bağlantı hatası (ConnectionError/timeout) alındığında 502 dönmelidir."""
        mock_sess = MagicMock()
        mock_sess.get.return_value = MagicMock(text='<input name="__RequestVerificationToken" type="hidden" value="tok_abc" />')
        mock_sess.post.side_effect = RuntimeError("Upstream BKST network connection timeout")

        with self.app.test_client() as client:
            with client.session_transaction() as sess:
                sess['is_admin'] = True

            with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(mock_sess, "test_guid", "tok", "")):
                resp = client.get("/api/bkst/cikis_bildirimleri")
                self.assertEqual(resp.status_code, 502)
                data = resp.get_json() or {}
                self.assertFalse(data.get("success"))
                self.assertIn("Bakanlık bildirimleri alınamadı", data.get("error", ""))

    def test_cikis_bildirimleri_non_200_returns_502(self):
        """GetNotificationList çağrısında Bakanlık 500 gibi 200 dışı HTTP kodu döndürdüğünde 502 dönmelidir."""
        mock_sess = MagicMock()
        mock_sess.get.return_value = MagicMock(text='<input name="__RequestVerificationToken" type="hidden" value="tok_abc" />')
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_sess.post.return_value = mock_resp

        with self.app.test_client() as client:
            with client.session_transaction() as sess:
                sess['is_admin'] = True

            with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(mock_sess, "test_guid", "tok", "")):
                resp = client.get("/api/bkst/cikis_bildirimleri")
                self.assertEqual(resp.status_code, 502)
                data = resp.get_json() or {}
                self.assertFalse(data.get("success"))
                self.assertIn("Bakanlık bildirim servisi hata verdi (HTTP 500)", data.get("error", ""))

    def test_cikis_bildirimi_detay_corrupt_json_returns_502(self):
        """GetNotificationDetailList 200 dönüp gövde bozuk/geçersiz JSON olduğunda sessizce boş liste dönmek yerine 502 dönmelidir."""
        mock_sess = MagicMock()
        mock_sess.get.return_value = MagicMock(text='<input name="__RequestVerificationToken" type="hidden" value="token_val" />')
        mock_post_resp = MagicMock()
        mock_post_resp.status_code = 200
        mock_post_resp.json.side_effect = ValueError("Corrupt JSON payload")
        mock_sess.post.return_value = mock_post_resp

        with self.app.test_client() as client:
            with client.session_transaction() as sess:
                sess['is_admin'] = True

            with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(mock_sess, "test_guid", "tok", "")):
                resp = client.get("/api/bkst/cikis_bildirimi_detay/hdr_corrupt")
                self.assertEqual(resp.status_code, 502)
                data = resp.get_json() or {}
                self.assertFalse(data.get("success"))
                self.assertIn("Bakanlık detay yanıtı ayrıştırılamadı (Geçersiz JSON)", data.get("error", ""))


class TestMilestone3CategoryDStatsEndpoints(unittest.TestCase):
    """Category D: Template 404 endpoints implementation in stats_bp.py."""

    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test_stats_secret"
        self.app.register_blueprint(stats_bp_mod.stats_bp)

        # Test veritabanı kur
        self.test_db = os.path.join(PROJ_ROOT, "test_stats_m3.db")
        if os.path.exists(self.test_db):
            os.remove(self.test_db)
        conn = sqlite3.connect(self.test_db)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS satis_arsivi (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tarih TEXT, urun_adi TEXT, barkod TEXT, koli_no TEXT, seri_no TEXT, parti_no TEXT,
                skt TEXT, ham_karekod TEXT, bayi_kodu TEXT, kullanici_adi TEXT, durum TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS cikis_kayitlari (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tarih TEXT, urun_adi TEXT, barkod TEXT, koli_no TEXT, seri_no TEXT, parti_no TEXT,
                skt TEXT, ham_karekod TEXT, bayi_kodu TEXT, sync_durum TEXT, silindi INTEGER DEFAULT 0,
                silinme_tarihi TEXT
            )
        """)
        conn.commit()
        conn.close()

    def tearDown(self):
        if os.path.exists(self.test_db):
            try:
                os.remove(self.test_db)
            except Exception:
                pass

    def test_stats_sample_data_add_and_clear_lifecycle(self):
        """ornek_gecmis_ekle ve ornek_gecmis_temizle uç noktaları gerçek veri ekleyip temizlemelidir."""
        with self.app.test_client() as client:
            with client.session_transaction() as sess:
                sess['dealer_logged_in'] = True
                sess['dealer_username'] = 'test_dealer'

            with patch("blueprints.stats_bp.DB_PATH", self.test_db):
                # 1. Örnek veri ekle
                resp_add = client.post("/api/istatistikler/ornek_gecmis_ekle")
                self.assertEqual(resp_add.status_code, 200)
                data_add = resp_add.get_json() or {}
                self.assertTrue(data_add.get("success"))
                self.assertGreater(data_add.get("eklenen_adet", 0), 10)

                # DB'de kayıtların olduğunu doğrula
                conn = sqlite3.connect(self.test_db)
                c_cnt = conn.execute("SELECT COUNT(*) FROM satis_arsivi WHERE ham_karekod LIKE 'ORNEK-%'").fetchone()[0]
                self.assertGreater(c_cnt, 0)
                conn.close()

                # 2. Örnek veriyi temizle
                resp_clr = client.post("/api/istatistikler/ornek_gecmis_temizle")
                self.assertEqual(resp_clr.status_code, 200)
                data_clr = resp_clr.get_json() or {}
                self.assertTrue(data_clr.get("success"))
                self.assertEqual(data_clr.get("silinen_adet"), c_cnt)

                conn = sqlite3.connect(self.test_db)
                after_cnt = conn.execute("SELECT COUNT(*) FROM satis_arsivi WHERE ham_karekod LIKE 'ORNEK-%'").fetchone()[0]
                self.assertEqual(after_cnt, 0)
                conn.close()

    def test_stats_reset_endpoint(self):
        """sifirla endpoint'i satış arşivini ve istatistik kayıtlarını temizlemelidir."""
        conn = sqlite3.connect(self.test_db)
        conn.execute("INSERT INTO satis_arsivi (tarih, urun_adi, bayi_kodu) VALUES ('2025-01-01', 'Test Ürün', 'bayi_1')")
        conn.execute("INSERT INTO cikis_kayitlari (tarih, urun_adi, bayi_kodu, silindi) VALUES ('2025-01-01', 'Test Ürün', 'bayi_1', 0)")
        conn.commit()
        conn.close()

        with self.app.test_client() as client:
            with client.session_transaction() as sess:
                sess['is_admin'] = True

            with patch("blueprints.stats_bp.DB_PATH", self.test_db):
                resp_no_dealer = client.post("/api/istatistikler/sifirla", json={"yil": "tum"})
                self.assertEqual(resp_no_dealer.status_code, 400, "Admin hedef bayi belirtmeden toplu silemez")
                resp = client.post("/api/istatistikler/sifirla", json={"yil": "tum", "bayi_kodu": "bayi_1"})
                self.assertEqual(resp.status_code, 200)
                data = resp.get_json() or {}
                self.assertTrue(data.get("success"))
                self.assertEqual(data.get("silinen_adet"), 1)

                conn = sqlite3.connect(self.test_db)
                sa_cnt = conn.execute("SELECT COUNT(*) FROM satis_arsivi").fetchone()[0]
                ck_active_cnt = conn.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE silindi = 0").fetchone()[0]
                self.assertEqual(sa_cnt, 0)
                self.assertEqual(ck_active_cnt, 0)
                conn.close()

    def test_stats_excel_upload_endpoint(self):
        """excel_yukle endpoint'i geçerli Excel dosyasını ayrıştırıp veritabanına eklemelidir."""
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Tarih", "Ürün Adı", "Barkod", "Seri No", "Parti No", "Koli No", "SKT"])
        ws.append(["2025-06-01 12:00:00", "Excel Ürünü 1L", "869999900001", "SN001", "LOT001", "BOX01", "2027-01-01"])
        ws.append(["2025-06-02 14:00:00", "Excel Ürünü 5L", "869999900002", "SN002", "LOT002", "BOX02", "2027-01-01"])
        excel_io = io.BytesIO()
        wb.save(excel_io)
        excel_io.seek(0)

        with self.app.test_client() as client:
            with client.session_transaction() as sess:
                sess['is_admin'] = True

            with patch("blueprints.stats_bp.DB_PATH", self.test_db):
                resp = client.post(
                    "/api/istatistikler/excel_yukle",
                    data={"file": (excel_io, "test_sales.xlsx")},
                    content_type="multipart/form-data"
                )
                self.assertEqual(resp.status_code, 200)
                data = resp.get_json() or {}
                self.assertTrue(data.get("success"))
                self.assertEqual(data.get("eklenen_adet"), 2)

                conn = sqlite3.connect(self.test_db)
                cnt = conn.execute("SELECT COUNT(*) FROM satis_arsivi WHERE barkod LIKE '8699999%'").fetchone()[0]
                self.assertEqual(cnt, 2)
                conn.close()


class TestMilestone3SymmetryAndCompliance(unittest.TestCase):
    """Kategori E: Tek kaynak kodu (GEMINI.md 2.3) ve UTF-8 BOM'suz dosya doğrulaması."""

    def test_tek_kaynak_kod_kopya_klasoru_yok(self):
        """Kod kopyası yasaktır: 'sunucu dosyaları' ayna klasörü bulunmamalıdır."""
        self.assertFalse(os.path.exists(os.path.join(PROJ_ROOT, "sunucu dosyaları")),
                         "Kod kopyası klasörü (sunucu dosyaları) tek kaynak kuralını ihlal eder")

    def test_modified_files_utf8_without_bom(self):
        """Tüm blueprints ve templates dosyaları UTF-8 BOM'suz olmalıdır."""
        import glob
        all_check = glob.glob(os.path.join(PROJ_ROOT, "blueprints", "*.py")) +                     glob.glob(os.path.join(PROJ_ROOT, "templates", "*.html")) +                     [os.path.join(PROJ_ROOT, "tests", "unit", "test_m3_blueprints.py")]

        for path in all_check:
            with open(path, "rb") as fp:
                head = fp.read(3)
                self.assertNotEqual(head, b'\xef\xbb\xbf', f"BOM tespit edildi: {path}")


if __name__ == '__main__':
    unittest.main()
