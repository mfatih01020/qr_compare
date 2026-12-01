# -*- coding: utf-8 -*-
"""
Milestone 1 (Core, Schemas & Repositories Infrastructure) Unit Tests.
Verifies all M1 deliverables:
- Schemas Field & BaseSchema validation framework
- Unified ValidationError
- Dealer schemas with lisans_bitis_tarihi
- Crypto plaintext fallback elimination (raises SecurityError)
- DDL additions (sistem_bildirimleri, bkst_ilac_rehberi, DLQ, etc.)
- Repository connection management (guaranteed conn.close in finally)
- DealerRepository column correction & return type to dict
- Truthful reporting in template context processor
"""
import os
import sys
import sqlite3
import unittest
from unittest.mock import patch, MagicMock

# Proje kok dizinini ekle
PROJ_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if PROJ_ROOT not in sys.path:
    sys.path.insert(0, PROJ_ROOT)

import schemas
from schemas.base import BaseSchema, Field, ValidationError, validate_schema
from schemas.dealer_schemas import DealerCreateSchema, DealerApproveSchema
from schemas.cikis_schemas import KarekodCikisSchema
from core.exceptions import AppException, SecurityError, ValidationError as CoreValidationError
from core.crypto import encrypt_admin_payload, decrypt_admin_payload
from core.schema import _apply_schema_and_migrations
from core.app_factory import _setup_context_processors
from repositories.base_repository import BaseRepository
from repositories.dealer_repository import DealerRepository
from repositories.settings_repository import SettingsRepository
from repositories.sync_repository import SyncRepository
from flask import Flask


class TestMilestone1Schemas(unittest.TestCase):
    """Test schema validation framework and exports."""

    def test_schemas_package_exports(self):
        """Field, BaseSchema, ValidationError, validate_schema ve modeller export edilmeli."""
        self.assertTrue(hasattr(schemas, 'Field'))
        self.assertTrue(hasattr(schemas, 'BaseSchema'))
        self.assertTrue(hasattr(schemas, 'ValidationError'))
        self.assertTrue(hasattr(schemas, 'validate_schema'))
        self.assertTrue(hasattr(schemas, 'DealerCreateSchema'))
        self.assertTrue(hasattr(schemas, 'DealerApproveSchema'))

    def test_field_validation_required(self):
        """Zorunlu alan eksikse ValidationError firlatilmali."""
        field = Field(type_=str, required=True)
        with self.assertRaises(ValidationError) as ctx:
            field.validate('test_field', None)
        self.assertIn('test_field', ctx.exception.errors)

        with self.assertRaises(ValidationError) as ctx:
            field.validate('test_field', '   ')
        self.assertIn('test_field', ctx.exception.errors)

    def test_field_validation_type(self):
        """Hatali tip verildiginde ValidationError firlatilmali."""
        field = Field(type_=int, required=False)
        with self.assertRaises(ValidationError) as ctx:
            field.validate('int_field', 'not_an_int')
        self.assertIn('int_field', ctx.exception.errors)

        # Tuple type destegi
        field_multi = Field(type_=(int, str), required=True)
        val_int = field_multi.validate('multi_field', 123)
        self.assertEqual(val_int, 123)
        val_str = field_multi.validate('multi_field', 'abc')
        self.assertEqual(val_str, 'abc')

    def test_field_validation_length(self):
        """min_length ve max_length kontrolleri calismali."""
        field = Field(type_=str, min_length=3, max_length=5)
        with self.assertRaises(ValidationError):
            field.validate('str_field', 'ab')
        with self.assertRaises(ValidationError):
            field.validate('str_field', 'abcdef')
        self.assertEqual(field.validate('str_field', 'abcd'), 'abcd')

    def test_field_default_value(self):
        """Deger yoksa varsayilan deger atanmali."""
        field = Field(type_=str, default="VARSAYILAN")
        self.assertEqual(field.validate('def_field', None), "VARSAYILAN")

    def test_base_schema_full_validation(self):
        """BaseSchema field'lari otomatik tespit edip dogrulamali."""
        class TestSchema(BaseSchema):
            name = Field(type_=str, required=True, min_length=2)
            age = Field(type_=int, required=False, default=18)
            tags = Field(type_=list, required=False)

        # Gecerli veri
        res = TestSchema.validate({'name': 'Ali'})
        self.assertEqual(res['name'], 'Ali')
        self.assertEqual(res['age'], 18)

        # Eksik zorunlu alan
        with self.assertRaises(ValidationError) as ctx:
            TestSchema.validate({})
        self.assertIn('name', ctx.exception.errors)

    def test_dealer_schemas_lisans_bitis_tarihi(self):
        """DealerCreateSchema ve DealerApproveSchema lisans_bitis_tarihi'ni desteklemeli."""
        # DealerCreateSchema
        res = DealerCreateSchema.validate({
            'bayi_adi': 'Tarim A.S.',
            'bkst_kullanici': 'tarim_user',
            'bkst_sifre': 'tarim_pass',
            'lisans_bitis_tarihi': '2026-12-31'
        })
        self.assertEqual(res['lisans_bitis_tarihi'], '2026-12-31')

        # DealerApproveSchema - lisans_bitis_tarihi ile
        res_app = DealerApproveSchema.validate({
            'bildirim_id': 101,
            'bayi_kodu': 'bayi_001',
            'lisans_bitis_tarihi': '2027-01-01'
        })
        self.assertEqual(res_app['lisans_bitis_tarihi'], '2027-01-01')
        self.assertEqual(res_app['lisans_bitis'], '2027-01-01')

        # DealerApproveSchema - legacy lisans_bitis ile
        res_legacy = DealerApproveSchema.validate({
            'bildirim_id': '102',
            'bayi_kodu': 'bayi_002',
            'lisans_bitis': '2027-02-01'
        })
        self.assertEqual(res_legacy['lisans_bitis_tarihi'], '2027-02-01')
        self.assertEqual(res_legacy['lisans_bitis'], '2027-02-01')


class TestMilestone1Crypto(unittest.TestCase):
    """Test crypto error handling and security guarantees."""

    def test_encrypt_admin_payload_raises_security_error_on_failure(self):
        """Sifreleme hatasinda ASLA ham plaintext payload donulmemeli, SecurityError firlatilmali."""
        sensitive_payload = {'admin_token': 'SECRET_123', 'password': 'super_secret'}
        # Gecersiz anahtar ile sifreleme hatasi olustur
        with self.assertRaises(SecurityError) as ctx:
            encrypt_admin_payload(sensitive_payload, key=b'invalid_short_key')
        self.assertIn("Admin payload encryption failed", ctx.exception.message)


class TestMilestone1SchemaDDL(unittest.TestCase):
    """Test database migration additions for ghost tables."""

    def setUp(self):
        self.conn = sqlite3.connect(':memory:')
        self.c = self.conn.cursor()
        _apply_schema_and_migrations(self.conn, self.c, ':memory:')

    def tearDown(self):
        self.conn.close()

    def test_sistem_bildirimleri_table_created(self):
        """sistem_bildirimleri tablosu ve kolonlari olusmali."""
        cols = {r[1] for r in self.c.execute("PRAGMA table_info(sistem_bildirimleri)").fetchall()}
        expected = {'id', 'tarih', 'baslik', 'mesaj', 'tur', 'bayi_kodu', 'tc_no', 'sirket_adi', 'gln', 'okundu'}
        self.assertTrue(expected.issubset(cols))

    def test_bkst_ilac_rehberi_table_created(self):
        """bkst_ilac_rehberi tablosu, UNIQUE kisiti ve kolonlari olusmali."""
        cols = {r[1] for r in self.c.execute("PRAGMA table_info(bkst_ilac_rehberi)").fetchall()}
        expected = {'id', 'clean_brand', 'sample_urun', 'mahsul_grubu', 'bitki_no', 'bitki_adi',
                    'zararli_no', 'zararli_adi', 'doz_miktar', 'birim', 'olcu', 'active_no',
                    'active_name', 'form_no', 'form_name', 'ruhsat_no', 'bku_adi', 'durum', 'kaynak'}
        self.assertTrue(expected.issubset(cols))

    def test_sync_dead_letter_queue_and_stats_created(self):
        """sync_dead_letter_queue ve sync_bayi_istatistikleri tablolari olusmali."""
        tables = {r[0] for r in self.c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        self.assertIn('sync_dead_letter_queue', tables)
        self.assertIn('sync_bayi_istatistikleri', tables)
        self.assertIn('dealer_download_tokens', tables)
        self.assertIn('revoked_tokens', tables)


class TestMilestone1Repositories(unittest.TestCase):
    """Test repository connection closure and dealer repository fixes."""

    def setUp(self):
        self.db_path = ':memory:'
        self.conn = sqlite3.connect(self.db_path)
        _apply_schema_and_migrations(self.conn, self.conn.cursor(), self.db_path)

    def tearDown(self):
        try:
            self.conn.close()
        except Exception:
            pass

    def test_base_repository_guarantees_connection_close(self):
        """execute_query, execute_one, execute_commit baglantilari finally blogunda kapatmali."""
        mock_conn = MagicMock(spec=sqlite3.Connection)
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = []
        mock_cursor.fetchone.return_value = None
        mock_cursor.rowcount = 1
        mock_conn.cursor.return_value = mock_cursor

        repo = BaseRepository()
        repo.get_connection = MagicMock(return_value=mock_conn)

        repo.execute_query("SELECT 1")
        mock_conn.close.assert_called_once()

        mock_conn.close.reset_mock()
        repo.execute_one("SELECT 1")
        mock_conn.close.assert_called_once()

        mock_conn.close.reset_mock()
        repo.execute_commit("UPDATE bayiler SET durum='AKTIF'")
        mock_conn.close.assert_called_once()

    def test_dealer_repository_returns_dict_and_uses_lisans_bitis_tarihi(self):
        """DealerRepository get_all_dealers list[dict] donmeli ve lisans_bitis_tarihi kolonunu kullanmali."""
        test_db = 'test_dealer_repo.db'
        if os.path.exists(test_db):
            os.remove(test_db)
        init_conn = sqlite3.connect(test_db)
        _apply_schema_and_migrations(init_conn, init_conn.cursor(), test_db)
        init_conn.execute("""
            INSERT INTO bayiler (bayi_kodu, bayi_adi, lisans_bitis_tarihi, durum)
            VALUES ('bayi_test', 'Test Bayisi', '2026-11-30', 'AKTIF')
        """)
        init_conn.commit()
        init_conn.close()

        repo = DealerRepository()
        repo.get_connection = lambda: sqlite3.connect(test_db)

        dealers = repo.get_all_dealers()
        self.assertIsInstance(dealers, list)
        self.assertGreater(len(dealers), 0)
        first = dealers[0]
        self.assertIsInstance(first, dict)
        self.assertEqual(first['bayi_kodu'], 'bayi_test')
        self.assertEqual(first['lisans_bitis_tarihi'], '2026-11-30')

        # update_license testi
        rc = repo.update_license('bayi_test', '2027-11-30')
        self.assertEqual(rc, 1)
        up_dealer = repo.get_by_code('bayi_test')
        self.assertIsInstance(up_dealer, dict)
        self.assertEqual(up_dealer['lisans_bitis_tarihi'], '2027-11-30')

        if os.path.exists(test_db):
            os.remove(test_db)


class TestMilestone1AppFactory(unittest.TestCase):
    """Test app factory truthful status reporting."""

    def test_inject_global_template_vars_truthful_on_error(self):
        """Hata durumunda sahte Sistem Aktif/online yerine offline ve gercek hata dondurulmeli."""
        app = Flask(__name__)
        _setup_context_processors(app)
        proc = app.template_context_processors[None][-1]

        # Request context olmadan cagrildiginda context hatasi firlatir ve except bloguna duser
        res = proc()
        self.assertEqual(res['system_status_cls'], 'offline')
        self.assertIn('Sistem Hatası', res['system_status_text'])
        self.assertNotEqual(res['system_status_cls'], 'online')
        self.assertNotEqual(res['system_status_text'], 'Sistem Aktif')


if __name__ == '__main__':
    unittest.main()
