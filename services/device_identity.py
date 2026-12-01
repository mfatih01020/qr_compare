# -*- coding: utf-8 -*-
"""
QR COMPARE - CIHAZ KIMLIK YARDIMCILARI
Ayni fiziksel cihazin IPv4 ve IPv6 adresleriyle iki ayri satir olarak gorunmesini onlemek icin
IP normallestirme ve "ayni cihaz mi?" kararini veren saf (yan etkisiz) fonksiyonlar.
"""

import ipaddress
import re
from typing import Any, Dict

_IPV4_RE = re.compile(r'\b\d{1,3}(?:\.\d{1,3}){3}\b')
_IPV6_RE = re.compile(r'(?<![0-9A-Za-z])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?![0-9A-Za-z])')


def normalize_ip(ip: str) -> str:
    """IP'yi tek bicime indirger: IPv4-mapped IPv6 -> IPv4, her turlu loopback -> 127.0.0.1, bolge (%eth0) atilir."""
    s = str(ip or '').strip().strip('[]')
    if '%' in s:
        s = s.split('%', 1)[0]
    try:
        addr = ipaddress.ip_address(s)
    except ValueError:
        return s
    if addr.version == 6 and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    if addr.is_loopback:
        return '127.0.0.1'
    return str(addr)


def ip_family(ip: str) -> int:
    """4, 6 veya (gecersiz/bos ise) 0 dondurur."""
    try:
        return ipaddress.ip_address(normalize_ip(ip)).version
    except ValueError:
        return 0


def strip_ip_from_name(name: str) -> str:
    """Cihaz adi icine gomulu IP adreslerini ('Masaustu (Windows PC - 192.168.1.5)') ayiklar ve normallestirir."""
    s = _IPV6_RE.sub(' ', str(name or ''))
    s = _IPV4_RE.sub(' ', s)
    s = re.sub(r'\(\s*[-\u2013:@,]*\s*\)', '', s)      # bos parantez
    s = re.sub(r'\s*[-\u2013:@,]\s*\)', ')', s)         # ' - )' -> ')'
    s = re.sub(r'\(\s*[-\u2013:@,]\s*', '(', s)         # '( - ' -> '('
    s = re.sub(r'\s+', ' ', s).strip(' -\u2013:@,')
    return s.lower()


def same_device_across_ip_families(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """
    Iki kayit ayni cihaza ait mi? Yalnizca IP ailesi FARKLI (biri IPv4, digeri IPv6) olan, ayni bayi ve
    ayni cihaz turundeki kayitlar, IP'den arindirilmis adlari birebir esitse ayni cihaz sayilir.
    Mobil cihazlar asla birlestirilmez (her telefon kendi kimligiyle tekildir).
    """
    id_a, id_b = str(a.get('device_id') or ''), str(b.get('device_id') or '')
    if id_a.startswith('mob_') or id_b.startswith('mob_'):
        return False
    fa, fb = ip_family(a.get('ip') or ''), ip_family(b.get('ip') or '')
    if not fa or not fb or fa == fb:
        return False
    name_a = strip_ip_from_name(a.get('device_name') or '')
    name_b = strip_ip_from_name(b.get('device_name') or '')
    if len(name_a) < 4 or name_a != name_b:
        return False
    # Bayi kodu / cihaz turu iki tarafta da biliniyorsa esit olmali (bellek kayitlarinda bu alanlar bos olabilir)
    dealer_a, dealer_b = str(a.get('dealer_code') or '').strip(), str(b.get('dealer_code') or '').strip()
    if dealer_a and dealer_b and dealer_a != dealer_b:
        return False
    type_a, type_b = str(a.get('device_type') or '').strip().lower(), str(b.get('device_type') or '').strip().lower()
    if type_a and type_b and type_a != type_b:
        return False
    return True
