# -*- coding: utf-8 -*-
import unittest

from services.device_identity import normalize_ip, ip_family, strip_ip_from_name, same_device_across_ip_families


class DeviceIdentityTest(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize_ip('::ffff:192.168.1.5'), '192.168.1.5')
        self.assertEqual(normalize_ip('::1'), '127.0.0.1')
        self.assertEqual(normalize_ip('[fe80::1%eth0]'), 'fe80::1')
        self.assertEqual(normalize_ip(''), '')

    def test_family(self):
        self.assertEqual(ip_family('192.168.1.5'), 4)
        self.assertEqual(ip_family('2a01:db8::5'), 6)
        self.assertEqual(ip_family('-'), 0)

    def test_strip_name(self):
        a = strip_ip_from_name('Masa\u00fcst\u00fc Uygulama (Windows PC - 192.168.1.5)')
        b = strip_ip_from_name('Masa\u00fcst\u00fc Uygulama (Windows PC - 2a01:db8::102)')
        self.assertEqual(a, b)

    def test_same_device_v4_v6(self):
        d4 = {'device_id': 'dsk_1', 'device_name': 'Fatih-PC (192.168.1.5)', 'ip': '192.168.1.5', 'dealer_code': 'b1', 'device_type': 'Windows PC'}
        d6 = {'device_id': 'web_9', 'device_name': 'Fatih-PC (2a01:db8::5)', 'ip': '2a01:db8::5', 'dealer_code': 'b1', 'device_type': 'Windows PC'}
        self.assertTrue(same_device_across_ip_families(d4, d6))

    def test_not_same_when_same_family_or_other_dealer_or_mobile(self):
        base = {'device_id': 'dsk_1', 'device_name': 'Fatih-PC', 'ip': '192.168.1.5', 'dealer_code': 'b1', 'device_type': 'PC'}
        same_family = dict(base, device_id='dsk_2', ip='192.168.1.6')
        other_dealer = dict(base, device_id='dsk_3', ip='2a01:db8::5', dealer_code='b2')
        mobile = dict(base, device_id='mob_4', ip='2a01:db8::5')
        self.assertFalse(same_device_across_ip_families(base, same_family))
        self.assertFalse(same_device_across_ip_families(base, other_dealer))
        self.assertFalse(same_device_across_ip_families(base, mobile))


if __name__ == '__main__':
    unittest.main()
