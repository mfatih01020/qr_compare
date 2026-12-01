# -*- coding: utf-8 -*-
"""Admin erisim denetimi: giris, islem, cikis ve sure kaydi (gecici veritabaniyla)."""
import os
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import services.admin_audit_service as svc


def _req(path='/admin', method='GET', cookies=None):
    return SimpleNamespace(path=path, method=method, cookies=cookies or {'bkst_device_id': 'dsk_test1', 'bkst_device_name': 'Test PC'},
                           headers={'User-Agent': 'pytest'})


class AdminAuditTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, 'a.db')
        from core.schema import _apply_schema_and_migrations
        conn = sqlite3.connect(self.db)
        _apply_schema_and_migrations(conn, conn.cursor(), target_db=self.db)
        conn.commit()
        conn.close()
        self._p1 = mock.patch.object(svc, 'DB_PATH', self.db)
        self._p2 = mock.patch.object(svc, '_device_audit')
        self._p1.start()
        self.audit_mock = self._p2.start()
        svc._state.clear()

    def tearDown(self):
        self._p1.stop()
        self._p2.stop()

    def test_giris_islem_cikis_ve_sure(self):
        sess = {'is_admin': True, 'admin_user': 'admin'}
        svc.on_request_finished(sess, _req('/admin'), 200)                      # sayfa acilisi = giris + 1 islem
        svc.on_request_finished(sess, _req('/api/admin/security/devices'), 200)  # GET yoklamasi islem sayilmaz
        svc.on_request_finished(sess, _req('/api/admin/security/ip_ban', 'POST'), 200)
        self.assertIn('admin_audit_id', sess)
        liste = svc.list_sessions()
        self.assertEqual(len(liste), 1)
        o = liste[0]
        self.assertEqual(o['cihaz_id'], 'dsk_test1')
        self.assertEqual(o['islem_sayisi'], 2)
        self.assertEqual(o['durum'], 'AKTIF')
        self.assertIn('dsk_test1', svc.active_admin_device_ids())

        svc.on_before_request(sess, _req('/logout'))
        o = svc.list_sessions()[0]
        self.assertEqual(o['durum'], 'KAPANDI')
        self.assertNotIn('dsk_test1', svc.active_admin_device_ids())
        tipler = [c.args[0] for c in self.audit_mock.call_args_list]
        self.assertEqual(tipler.count('YONETICI_GIRIS'), 1)
        self.assertEqual(tipler.count('YONETICI_ISLEM'), 2)
        self.assertEqual(tipler.count('YONETICI_CIKIS'), 1)

    def test_admin_olmayan_istek_kayit_olusturmaz(self):
        svc.on_request_finished({}, _req('/admin'), 200)
        self.assertEqual(svc.list_sessions(), [])

    def test_gizlilik_sorgu_ve_govde_saklanmaz(self):
        sess = {'is_admin': True}
        svc.on_request_finished(sess, _req('/api/admin/security/ip_ban', 'POST'), 200)
        conn = sqlite3.connect(self.db)
        yol = conn.execute("SELECT yol FROM admin_islem_gunlugu").fetchone()[0]
        conn.close()
        self.assertEqual(yol, '/api/admin/security/ip_ban')

    def test_sure_bicimi(self):
        self.assertEqual(svc.format_duration(45), '45 sn')
        self.assertEqual(svc.format_duration(125), '2 dk 5 sn')
        self.assertEqual(svc.format_duration(3900), '1 sa 5 dk')


if __name__ == '__main__':
    unittest.main()
