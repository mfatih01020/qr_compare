# -*- coding: utf-8 -*-
"""
Milestone 2 (Services, Workers & Clients Integrity) Unit Tests.
Verifies all M2 deliverables:
1. services/bkst_service.py: Positive validation for accept_received_notification and send_checkout_notification
2. services/bku_engine.py: Pass elimination and structured logging on decrypt failures
3. services/dealer_service.py: Pass elimination and logging on login JSON parse failure
4. services/gs1_parser.py: Pass elimination and debug logging on DataFrame caching failure
5. workers/server_pull_worker.py: Pass elimination and error logging on device session revocation failure
6. services/bkst_fetcher.py: Pass elimination and warning logging on GTIN detail fetch error
7. services/auth_service.py: Error logging on DB persistence errors during token/staff revocation
8. services/dealer_queue.py: Guarded DLQ persistence in worker loop preventing daemon thread crash
9. services/stock_service.py: Raises DatabaseError instead of empty fallback on DB failure
10. clients/bkst_client.py: Explicit HTML error response when non-JSON received
11. 1:1 Server mirror symmetry and UTF-8 without BOM verification
"""
import os
import sys
import json
import sqlite3
import hashlib
import unittest
from unittest.mock import patch, MagicMock

# Proje kok dizinini ekle
PROJ_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if PROJ_ROOT not in sys.path:
    sys.path.insert(0, PROJ_ROOT)

from core.exceptions import DatabaseError
from clients.bkst_client import BKSTClient


class TestBkstServiceTruthfulness(unittest.TestCase):
    """services/bkst_service.py icinde sahte basari fallthrough engeli ve pozitif dogrulama testleri."""

    def test_accept_received_notification_rejects_non_explicit_success(self):
        """Bakanlik yaniti acikca Result=True/IsSuccess=True donmedikce islem basarisiz sayilmalidir."""
        from services.bkst_service import BKSTService
        bkst_svc = BKSTService.get_instance()

        mock_session = MagicMock()
        def mock_post(url, *args, **kwargs):
            m = MagicMock()
            m.status_code = 200
            if "GetFirmList" in url:
                m.json.return_value = {"Data": [{"StockCompanyAddressId": "supp_addr_1"}]}
            elif "MakeCheckInNotification" in url:
                m.json.return_value = {"Status": "PENDING", "Message": "Belirsiz Durum"}
            else:
                m.json.return_value = {"Data": []}
            return m

        mock_session.post.side_effect = mock_post
        mock_session.get.return_value = MagicMock(status_code=200, text='name="__RequestVerificationToken" type="hidden" value="tok123"')

        with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(mock_session, "gln1", "tok1", None)), \
             patch("services.stock_service.append_bkst_items_to_db") as mock_append:

            success, msg, count = bkst_svc.accept_received_notification(
                header_id="hdr_1",
                waybill_number="IRS1",
                products=[{"gtin": "0123", "karekod": "010123"}],
                sender_gln="GLN_SUPP",
                username="test_user"
            )
            self.assertFalse(success)
            self.assertEqual(count, 0)
            mock_append.assert_not_called()

    def test_accept_received_notification_accepts_positive_success(self):
        """Bakanlik Result=True donerse islem basarili sayilmali ve stok ekleme cagrilmalidir."""
        from services.bkst_service import BKSTService
        bkst_svc = BKSTService.get_instance()

        mock_session = MagicMock()
        def mock_post(url, *args, **kwargs):
            m = MagicMock()
            m.status_code = 200
            if "GetFirmList" in url:
                m.json.return_value = {"Data": [{"StockCompanyAddressId": "supp_addr_1"}]}
            elif "MakeCheckInNotification" in url:
                m.json.return_value = {"Result": True, "Message": "Onaylandi"}
            else:
                m.json.return_value = {"Data": []}
            return m

        mock_session.post.side_effect = mock_post
        mock_session.get.return_value = MagicMock(status_code=200, text='name="__RequestVerificationToken" type="hidden" value="tok123"')

        with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(mock_session, "gln1", "tok1", None)), \
             patch("services.stock_service.append_bkst_items_to_db", return_value=1) as mock_append, \
             patch("services.stock_service.invalidate_bkst_cache"):

            success, msg, count = bkst_svc.accept_received_notification(
                header_id="hdr_1",
                waybill_number="IRS1",
                products=[{"gtin": "0123", "karekod": "010123"}],
                sender_gln="GLN_SUPP",
                username="test_user"
            )
            self.assertTrue(success)
            self.assertEqual(count, 1)
            mock_append.assert_called_once()

    def test_send_checkout_notification_rejects_non_explicit_success(self):
        """send_checkout_notification Bakanlik acikca Result=True donmedikce basarili sayilamaz."""
        from services.bkst_service import BKSTService
        bkst_svc = BKSTService.get_instance()

        mock_session = MagicMock()
        mock_session.get.return_value = MagicMock(status_code=200, text='name="__RequestVerificationToken" type="hidden" value="tok123"')

        def mock_post(url, *args, **kwargs):
            m = MagicMock()
            m.status_code = 200
            if "GetFirmList" in url or "GetReceiverOrSenderAddressList" in url:
                m.json.return_value = {"Data": [{"StockCompanyAddressId": "addr1"}]}
            elif "MakeCheckOutNotification" in url:
                m.json.return_value = {"Result": None, "Status": "UNKNOWN"}
            else:
                m.json.return_value = {"Data": []}
            return m

        mock_session.post.side_effect = mock_post

        with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(mock_session, "gln1", "tok1", None)):
            success, msg, count = bkst_svc.send_checkout_notification(
                operation_type="SATIS",
                document_no="IRS123",
                document_date="15.11.2026",
                receiver_gln="GLN_RECV",
                items=[{"gtin": "123", "seri_no": "sn1"}],
                username="test_user"
            )
            self.assertFalse(success)
            self.assertEqual(count, 0)

    def test_bkst_service_parses_non_list_data_without_splitting_or_type_error(self):
        """BKST Data alani list, string, int veya dict geldiginde dogru parse edilmelidir (karakter bolunmesi veya TypeError olmamalidir)."""
        from services.bkst_service import _parse_bkst_error_message, _parse_gtin_response, _parse_karekod_response

        # String Data: Karakter karakter noktalı virgülle bölünmemelidir
        res_str = _parse_bkst_error_message({"Result": False, "Data": "Hata metni"})
        self.assertEqual(res_str, "Hata metni")
        self.assertNotIn("H; a; t; a", res_str)

        # Int Data: TypeError vermemeli, stringe donusturmelidir
        res_int = _parse_bkst_error_message({"Result": False, "Data": 500})
        self.assertEqual(res_int, "500")

        # Float / Bool Data
        res_bool = _parse_bkst_error_message({"Result": False, "Data": False})
        self.assertEqual(res_bool, "False")

        # List of dicts
        res_list_dict = _parse_bkst_error_message({"Result": False, "Data": [{"Message": "Urun gecersiz", "MessageData": "GTIN 123"}]})
        self.assertEqual(res_list_dict, "Urun gecersiz: GTIN 123")

        # List of dicts with non-string / None Message or MessageData (TypeError olmamali)
        res_int_dict = _parse_bkst_error_message({"Result": False, "Data": [{"Message": 500}, {"Message": 404, "MessageData": 123}]})
        self.assertEqual(res_int_dict, "500; 404: 123")

        res_none_dict = _parse_bkst_error_message({"Result": False, "Data": [{"Message": None, "MessageData": "Detay"}]})
        self.assertEqual(res_none_dict, "Detay")

        res_dict_msg = _parse_bkst_error_message({"Result": False, "Data": [{"Message": {"code": 1}}]})
        self.assertEqual(res_dict_msg, "{'code': 1}")

        # List of strings & ints
        res_list_mix = _parse_bkst_error_message({"Result": False, "Data": ["Hata 1", 404, "Hata 2"]})
        self.assertEqual(res_list_mix, "Hata 1; 404; Hata 2")

        # Dict Data
        res_dict = _parse_bkst_error_message({"Result": False, "Data": {"Message": "Tekil hata"}})
        self.assertEqual(res_dict, "Tekil hata")

        # None Data -> Message fallback
        res_none = _parse_bkst_error_message({"Result": False, "Data": None, "Message": "Genel hata mesaji"})
        self.assertEqual(res_none, "Genel hata mesaji")

        # Alias fonksiyonlari dogrula
        self.assertEqual(_parse_gtin_response({"Result": False, "Data": "GTIN Hata"}), "GTIN Hata")
        self.assertEqual(_parse_karekod_response({"Result": False, "Data": 101}), "101")

    def test_send_checkout_notification_handles_non_list_data(self):
        """send_checkout_notification servisi non-list Data (string ve int) ile cagirildiginda hatasiz yonetmelidir."""
        from services.bkst_service import BKSTService
        bkst_svc = BKSTService.get_instance()

        mock_session = MagicMock()
        mock_session.get.return_value = MagicMock(status_code=200, text='name="__RequestVerificationToken" type="hidden" value="tok123"')

        def make_mock_post(data_val):
            def mock_post(url, *args, **kwargs):
                m = MagicMock(status_code=200)
                if "MakeCheckOutNotification" in url:
                    m.json.return_value = {"Result": False, "Data": data_val}
                else:
                    m.json.return_value = {"Data": [{"StockCompanyAddressId": "addr_1"}]}
                return m
            return mock_post

        # 1. String Data donusu testi
        mock_session.post.side_effect = make_mock_post("Stok yetersiz")
        with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(mock_session, "gln1", "tok1", None)):
            success, msg, count = bkst_svc.send_checkout_notification(
                operation_type="SATIS", document_no="DOC1", document_date="15.11.2026",
                receiver_gln="GLN1", items=[{"karekod": "010869999999999921123456", "gtin": "08699999999999"}], username="u1"
            )
            self.assertFalse(success)
            self.assertEqual(msg, "Stok yetersiz")
            self.assertEqual(count, 0)

        # 2. Integer Data donusu testi (TypeError olmamali)
        mock_session.post.side_effect = make_mock_post(500)
        with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(mock_session, "gln1", "tok1", None)):
            success, msg, count = bkst_svc.send_checkout_notification(
                operation_type="SATIS", document_no="DOC1", document_date="15.11.2026",
                receiver_gln="GLN1", items=[{"karekod": "010869999999999921123456", "gtin": "08699999999999"}], username="u1"
            )
            self.assertFalse(success)
            self.assertEqual(msg, "500")
            self.assertEqual(count, 0)

        # 3. List of dicts with integer Message testi (TypeError olmamali)
        mock_session.post.side_effect = make_mock_post([{"Message": 500}])
        with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(mock_session, "gln1", "tok1", None)):
            success, msg, count = bkst_svc.send_checkout_notification(
                operation_type="SATIS", document_no="DOC1", document_date="15.11.2026",
                receiver_gln="GLN1", items=[{"karekod": "010869999999999921123456", "gtin": "08699999999999"}], username="u1"
            )
            self.assertFalse(success)
            self.assertEqual(msg, "500")
            self.assertEqual(count, 0)

    def test_accept_received_notification_handles_non_list_data(self):
        """accept_received_notification servisi non-list Data ile cagirildiginda hatasiz calismalidir."""
        from services.bkst_service import BKSTService
        bkst_svc = BKSTService.get_instance()

        mock_session = MagicMock()
        mock_session.get.return_value = MagicMock(status_code=200, text='name="__RequestVerificationToken" type="hidden" value="tok123"')

        def make_mock_post(data_val):
            def mock_post(url, *args, **kwargs):
                m = MagicMock(status_code=200)
                if "MakeCheckInNotification" in url:
                    m.json.return_value = {"Result": False, "Data": data_val}
                else:
                    m.json.return_value = {"Data": [{"StockCompanyAddressId": "supp_addr_1"}]}
                return m
            return mock_post

        # 1. String Data
        mock_session.post.side_effect = make_mock_post("Mal alim onaylanmadi")
        with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(mock_session, "gln1", "tok1", None)):
            success, msg, count = bkst_svc.accept_received_notification(
                header_id="hdr_1", waybill_number="IRS1", products=[{"gtin": "123", "karekod": "010123"}],
                sender_gln="GLN_SUPP", username="u1"
            )
            self.assertFalse(success)
            self.assertEqual(msg, "Mal alim onaylanmadi")
            self.assertEqual(count, 0)

        # 2. Integer Data
        mock_session.post.side_effect = make_mock_post(400)
        with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(mock_session, "gln1", "tok1", None)):
            success, msg, count = bkst_svc.accept_received_notification(
                header_id="hdr_1", waybill_number="IRS1", products=[{"gtin": "123", "karekod": "010123"}],
                sender_gln="GLN_SUPP", username="u1"
            )
            self.assertFalse(success)
            self.assertEqual(msg, "400")
            self.assertEqual(count, 0)

        # 3. List of dicts with integer Message testi (TypeError olmamali)
        mock_session.post.side_effect = make_mock_post([{"Message": 500}])
        with patch("services.bkst_service.get_bkst_authenticated_session", return_value=(mock_session, "gln1", "tok1", None)):
            success, msg, count = bkst_svc.accept_received_notification(
                header_id="hdr_1", waybill_number="IRS1", products=[{"gtin": "123", "karekod": "010123"}],
                sender_gln="GLN_SUPP", username="u1"
            )
            self.assertFalse(success)
            self.assertEqual(msg, "500")
            self.assertEqual(count, 0)

    def test_send_checkout_notification_local_persistence_uses_database_path(self):
        """send_checkout_notification basarili oldugunda core.database.DATABASE_PATH kullanarak cikis ve satis arsivine kayit yapmalidir."""
        import tempfile
        from services.bkst_service import BKSTService

        bkst_svc = BKSTService.get_instance()

        mock_session = MagicMock()
        mock_session.get.return_value = MagicMock(status_code=200, text='name="__RequestVerificationToken" type="hidden" value="tok123"')

        def mock_post(url, *args, **kwargs):
            m = MagicMock(status_code=200)
            if "GetFirmList" in url or "GetReceiverOrSenderAddressList" in url:
                m.json.return_value = {"Data": [{"StockCompanyAddressId": "addr1"}]}
            elif "MakeCheckOutNotification" in url:
                m.json.return_value = {"Result": True, "Message": "Bakanlık Onayladı"}
            else:
                m.json.return_value = {"Data": []}
            return m

        mock_session.post.side_effect = mock_post

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            test_db_path = tf.name

        try:
            with sqlite3.connect(test_db_path) as conn:
                conn.execute("""
                    CREATE TABLE cikis_kayitlari (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        tarih TEXT, urun_adi TEXT, barkod TEXT, koli_no TEXT, seri_no TEXT,
                        parti_no TEXT, palet_no TEXT, skt TEXT, ham_karekod TEXT,
                        kullanici_adi TEXT, bayi_kodu TEXT, sync_durum TEXT, cihaz_adi TEXT,
                        cihaz_id TEXT, silindi INTEGER
                    )
                """)
                conn.execute("""
                    CREATE TABLE satis_arsivi (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        tarih TEXT, urun_adi TEXT, barkod TEXT, koli_no TEXT, seri_no TEXT,
                        parti_no TEXT, palet_no TEXT, skt TEXT, ham_karekod TEXT,
                        kullanici_adi TEXT, durum TEXT, bayi_kodu TEXT, sync_durum TEXT, cihaz_adi TEXT
                    )
                """)

            with patch("core.database.DATABASE_PATH", test_db_path), \
                 patch("services.bkst_service.get_bkst_authenticated_session", return_value=(mock_session, "gln1", "tok1", None)):

                items = [{
                    "karekod": "010869999999999921123456",
                    "gtin": "08699999999999",
                    "BKUStokName": "Test Ilac",
                    "BARCODE": "8699999999999",
                    "CARRIERLABEL2": "KOLI1",
                    "SERIALNUMBER": "123456",
                    "LOTNUMBER": "LOT01",
                    "CARRIERLABEL1": "PALET1",
                    "SKT": "2028-12-31"
                }]

                success, msg, count = bkst_svc.send_checkout_notification(
                    operation_type="SATIS",
                    document_no="DOC_TEST_001",
                    document_date="15.11.2026",
                    receiver_gln="GLN_RECV_1",
                    items=items,
                    username="test_kullanici"
                )

                self.assertTrue(success)
                self.assertEqual(count, 1)

            with sqlite3.connect(test_db_path) as conn:
                cikis_rows = conn.execute("SELECT urun_adi, seri_no, sync_durum FROM cikis_kayitlari").fetchall()
                satis_rows = conn.execute("SELECT urun_adi, seri_no, durum FROM satis_arsivi").fetchall()

                self.assertEqual(len(cikis_rows), 1)
                self.assertEqual(cikis_rows[0][0], "Test Ilac")
                self.assertEqual(cikis_rows[0][1], "123456")
                self.assertEqual(cikis_rows[0][2], "BEKLIYOR")

                self.assertEqual(len(satis_rows), 1)
                self.assertEqual(satis_rows[0][0], "Test Ilac")
                self.assertEqual(satis_rows[0][1], "123456")
        finally:
            if os.path.exists(test_db_path):
                try:
                    os.remove(test_db_path)
                except Exception:
                    pass


class TestPassEliminationAndLogging(unittest.TestCase):
    """services ve workers icinde sessiz pass bloklarinin loglama ile degistirildigini test eder."""

    def test_dealer_service_login_json_parse_failure_logged(self):
        """dealer_service.py:75 JSON parse hatasi sessizce yutulmayip log.warning yazilmalidir."""
        from services.dealer_service import fetch_official_ministry_dealer_info
        import services.dealer_service as ds

        mock_session = MagicMock()
        mock_tok_res = MagicMock(status_code=200, text='name="__RequestVerificationToken" type="hidden" value="tok1"')
        mock_login_res = MagicMock(status_code=200)
        mock_login_res.json.side_effect = ValueError("Invalid JSON in test")
        mock_stock_res = MagicMock(status_code=200, text='name="__RequestVerificationToken" type="hidden" value="tok2"')

        mock_session.get.side_effect = [mock_tok_res, mock_stock_res]
        mock_session.post.return_value = mock_login_res

        with patch("requests.Session", return_value=mock_session), \
             patch.object(ds.logger, "warning") as mock_warn:
            fetch_official_ministry_dealer_info("11111111111", "pwd")
            mock_warn.assert_any_call("BKST login response JSON parsing failed: %s", unittest.mock.ANY)

    def test_gs1_parser_dataframe_attrs_fallback_logged(self):
        """gs1_parser.py:264, 268 df.attrs atama hatasi logger.debug ile kaydedilmelidir."""
        from services.gs1_parser import _set_cache_for_df

        class BrokenAttrsDf:
            class BrokenAttrs:
                def __setitem__(self, k, v):
                    raise RuntimeError("attrs write disabled")
            attrs = BrokenAttrs()

            def __setattr__(self, k, v):
                if k != "attrs":
                    raise AttributeError("setattr blocked")
                super().__setattr__(k, v)

        df = BrokenAttrsDf()
        with patch("services.gs1_parser.logger.debug") as mock_dbg:
            _set_cache_for_df(df, "test_k", "test_v")
            self.assertTrue(mock_dbg.called)
            call_msg = mock_dbg.call_args[0][0]
            self.assertIn("DataFrame attribute caching not supported", call_msg)

    def test_bku_engine_decrypt_failure_logged(self):
        """services/bku_engine.py credential cozme hatasinda pass etmeyip logger.warning yazmalidir."""
        from services.bku_engine import _get_bku_rehber_rows

        mock_bayi_inf = (1, "bayi_kodu_1", "clear_pass", "encrypted_blob_data")

        with patch("services.bku_engine.get_bayi_by_code", return_value=mock_bayi_inf), \
             patch("services.bku_engine.decrypt_credential", side_effect=ValueError("Invalid cipher padding")), \
             patch("services.bku_engine.logger.warning") as mock_warn, \
             patch("services.bku_engine.get_local_inventory_drugs", return_value=["İlaç A"]), \
             patch("services.bku_engine.get_local_inventory_brands", return_value=["Marka B"]):

            _get_bku_rehber_rows(bayi_kodu="test_bayi_kodu")

            mock_warn.assert_called()
            warn_calls = [call[0] for call in mock_warn.call_args_list]
            self.assertTrue(any("failed to decrypt dealer credentials" in call_args[0] for call_args in warn_calls))

    def test_server_pull_worker_revoke_failure_logged(self):
        """workers/server_pull_worker.py:143 local oturum kapatma sirasindaki hata logger.error ile loglanmalidir."""
        from workers.server_pull_worker import handle_revocation_response

        mock_resp = MagicMock()
        mock_resp.status_code = 401
        mock_resp.json.return_value = {"unauthorized": True}

        dev_id = "DEV_TEST_123"
        with patch("workers.server_pull_worker.logger.error") as mock_err, \
             patch("services.auth_service.AuthService.get_instance") as mock_auth_inst:

            mock_auth_inst.return_value.revoke_device_session.side_effect = RuntimeError("DB locked during revoke")

            handle_revocation_response(mock_resp, dev_id)

            mock_err.assert_called_once()
            call_args = mock_err.call_args[0]
            self.assertIn("Failed to revoke local device session for %s: %s", call_args[0])
            self.assertEqual(call_args[1], dev_id)
            self.assertIsInstance(call_args[2], RuntimeError)

    def test_bkst_fetcher_gtin_detail_error_logged(self):
        """services/bkst_fetcher.py:414 GTIN detay hatasinda logger.warning yazildigini test eder."""
        from services.bkst_fetcher import _fetch_single_gtin_detail

        mock_session = MagicMock()
        mock_session.post.side_effect = ConnectionResetError("Remote server closed connection")

        with patch("services.bkst_fetcher.logger.warning") as mock_warn:
            idx, rows, has_err = _fetch_single_gtin_detail(
                mock_session, "test_gln", "test_tok", (2, {"BARKOD": "0869999999999", "URUNADI": "Test Urun"})
            )
            self.assertTrue(has_err)
            self.assertIsNone(rows)
            self.assertEqual(idx, 2)
            mock_warn.assert_called_once()
            call_args = mock_warn.call_args[0]
            self.assertIn("BKST GTIN detail fetch error for gtin=%s idx=%s: %s", call_args[0])
            self.assertEqual(call_args[1], "0869999999999")
            self.assertEqual(call_args[2], 2)


class TestAuthAndQueueResilience(unittest.TestCase):
    """services/auth_service.py ve dealer_queue.py dayaniklilik testleri."""

    def test_auth_service_revocation_db_failure_logged(self):
        """auth_service.py DB yazma hatasi aldığında logger.error cagrilmalidir."""
        from services.auth_service import AuthService
        auth = AuthService.get_instance()

        with patch("services.auth_service.logger.error") as mock_err, \
             patch("services.auth_service.get_sqlite_connection", side_effect=sqlite3.OperationalError("disk I/O error")):

            auth.revoke_mobile_token("sample_tok_123")
            mock_err.assert_called_with("Failed to persist token revocation to database: %s", unittest.mock.ANY, exc_info=True)

            mock_err.reset_mock()
            auth.revoke_dealer_staff("sample_bayi_123")
            mock_err.assert_called_with("Failed to persist token revocation to database: %s", unittest.mock.ANY, exc_info=True)

            mock_err.reset_mock()
            auth.unrevoke_dealer_staff("sample_bayi_123")
            mock_err.assert_called_with("Failed to persist token revocation to database: %s", unittest.mock.ANY, exc_info=True)

    def test_dealer_queue_worker_dlq_resilience(self):
        """dealer_queue.py DLQ yazma sirasinda DB hatasi olsa dahi isci thread'i cokmemelidir."""
        from services.dealer_queue import DealerQueueManager, SyncJob
        from queue import Queue

        sync_repo = MagicMock()
        sync_repo.add_to_dlq.side_effect = sqlite3.OperationalError("database is locked")

        mgr = DealerQueueManager(sync_repo=sync_repo)
        bayi = "test_dlq_bayi"
        q = Queue()
        mgr.queues[bayi] = q

        def failing_job_fn(payload):
            mgr._is_running = False
            raise RuntimeError("Permanent API error")

        job = SyncJob(
            bayi_kodu=bayi,
            is_turu="STOK_CIKIS",
            payload={"id": 1},
            execute_fn=failing_job_fn,
            max_retries=0
        )
        q.put(job)

        with patch("services.dealer_queue.logger.error") as mock_err:
            mgr._dealer_worker_loop(bayi)

            mock_err.assert_called()
            dlq_calls = [c for c in mock_err.call_args_list if "Failed to add job to DLQ" in str(c[0][0])]
            self.assertTrue(len(dlq_calls) > 0, f"Expected DLQ failure log not found in: {mock_err.call_args_list}")
            self.assertEqual(dlq_calls[0][0][1], bayi)


class TestStockServiceDatabaseError(unittest.TestCase):
    """services/stock_service.py DB hatalarinda sahte bos liste donmek yerine DatabaseError firlatmalidir."""

    def test_get_local_inventory_drugs_raises_database_error(self):
        """get_local_inventory_drugs veritabani hatasinda sessizce [] donmeyip DatabaseError firlatmalidir."""
        from services.stock_service import get_local_inventory_drugs

        with patch("services.stock_service.get_sqlite_connection", side_effect=sqlite3.OperationalError("no such table: bkst_depo_verileri")):
            with self.assertRaises(DatabaseError):
                get_local_inventory_drugs(username="bayi_test")

    def test_get_bkst_cache_raises_database_error(self):
        """get_bkst_cache veritabani hatasinda sahte bos tuple donmeyip DatabaseError firlatmalidir."""
        from services.stock_service import get_bkst_cache

        with patch("services.stock_service.get_sqlite_connection", side_effect=sqlite3.OperationalError("disk failure")):
            with self.assertRaises(DatabaseError):
                get_bkst_cache(custom_user="bayi_test_cache_fail")


class TestBkstClientHtmlHandling(unittest.TestCase):
    """clients/bkst_client.py icinde HTML yanitlarin ozel olarak yonetilmesi."""

    def test_bkst_client_login_returns_html_error_dict(self):
        """Giris cagrilarinda 200 OK ile HTML gelirse sahte basari yerine error ve is_html donmelidir."""
        client = BKSTClient()

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.headers = {"Content-Type": "text/html; charset=utf-8"}
        mock_resp.text = "<html><head><title>Giriş Yap</title></head><body>Oturum aciniz</body></html>"

        with patch.object(client.session, "post", return_value=mock_resp):
            result = client.login("test_user", "test_pass")
            self.assertEqual(result.get("status"), 200)
            self.assertTrue(result.get("is_html"))
            self.assertIn("Invalid Content-Type", result.get("error"))

    def test_bkst_client_login_returns_json_on_application_json(self):
        """Content-Type application/json oldugunda json verisi donmelidir."""
        client = BKSTClient()

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.headers = {"Content-Type": "application/json; charset=utf-8"}
        mock_resp.json.return_value = {"token": "jwt_token_123", "success": True}

        with patch.object(client.session, "post", return_value=mock_resp):
            result = client.login("test_user", "test_pass")
            self.assertEqual(result.get("token"), "jwt_token_123")
            self.assertTrue(result.get("success"))


class TestMilestone2ServerSymmetry(unittest.TestCase):
    """Milestone 2 dosyalari tek kaynak olmali (kopya klasoru yok) ve UTF-8 BOM'suz olmalidir."""

    def test_all_m2_files_single_source_and_no_bom(self):
        self.assertFalse(os.path.exists(os.path.join(PROJ_ROOT, 'sunucu dosyaları')), 'Kod kopyası klasörü bulunmamalıdır')
        target_files = [
            'services/bkst_service.py',
            'services/bku_engine.py',
            'services/dealer_service.py',
            'services/gs1_parser.py',
            'workers/server_pull_worker.py',
            'services/bkst_fetcher.py',
            'services/auth_service.py',
            'services/dealer_queue.py',
            'services/stock_service.py',
            'clients/bkst_client.py'
        ]

        for rel_path in target_files:
            root_p = os.path.join(PROJ_ROOT, rel_path)
            self.assertTrue(os.path.exists(root_p), f"Kok dosya eksik: {rel_path}")
            with open(root_p, 'rb') as f_r:
                b_root = f_r.read()
            self.assertFalse(b_root.startswith(b'\xef\xbb\xbf'), f"{rel_path} kok dosyasinda UTF-8 BOM var!")


if __name__ == '__main__':
    unittest.main()
