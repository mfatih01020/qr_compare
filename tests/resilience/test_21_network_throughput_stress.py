import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# -*- coding: utf-8 -*-
import unittest
import sqlite3
import os
import json
import time
from core.constants import DB_PATH
from core.database import DatabaseManager

class TestNetworkThroughputAndDatabaseOptimization(unittest.TestCase):
    def setUp(self):
        from app import app
        self.app = app
        self.client = app.test_client()

    def test_01_speedtest_ping(self):
        resp = self.client.get('/api/speedtest/ping')
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get('success'))
        self.assertTrue(data.get('pong'))

    def test_02_speedtest_download_stream(self):
        resp = self.client.get('/api/speedtest/download?size_mb=2')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get('Content-Length'), str(2 * 1024 * 1024))
        content = resp.data
        self.assertEqual(len(content), 2 * 1024 * 1024)

    def test_03_speedtest_upload_stream(self):
        payload = b'X' * (2 * 1024 * 1024)
        resp = self.client.post('/api/speedtest/upload', data=payload, headers={'Content-Type': 'application/octet-stream'})
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get('success'))
        self.assertEqual(data.get('bytes_received'), 2 * 1024 * 1024)
        self.assertGreater(data.get('speed_mb_s'), 0)

    def test_04_database_checkpoint_and_vacuum(self):
        with DatabaseManager.get_instance().get_connection() as conn:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.execute("VACUUM")
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.execute("PRAGMA optimize")
            row = conn.execute("PRAGMA integrity_check").fetchone()
            self.assertEqual(row[0].lower(), 'ok')

    def test_05_bku_scan_running_indicator(self):
        from blueprints.bkst_bp import is_bku_scan_running
        # Varsayılan durumda tarama arka planda takılı kalmamalıdır
        self.assertFalse(is_bku_scan_running())

if __name__ == '__main__':
    unittest.main()
