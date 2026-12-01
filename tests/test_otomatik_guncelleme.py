# -*- coding: utf-8 -*-
"""otomatik_guncelleme: dogrulama, koruma, yedek ve geri alma davranislari (ag kullanmaz)."""
import io
import json
import os
import zipfile

import pytest

import otomatik_guncelleme as g


def _zip(dosyalar):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for ad, veri in dosyalar.items():
            z.writestr('qr_compare-main/' + ad, veri)
    return buf.getvalue()


@pytest.fixture()
def bayi(tmp_path, monkeypatch):
    monkeypatch.setattr(g, 'BASE_DIR', str(tmp_path))
    (tmp_path / 'version.json').write_text(json.dumps({'version': 'v1.0.0'}), encoding='utf-8')
    (tmp_path / 'app.py').write_text('ESKI = 1\n', encoding='utf-8')
    (tmp_path / '.env').write_text('GIZLI', encoding='utf-8')
    (tmp_path / 'cikis_kayitlari.db').write_text('DB', encoding='utf-8')
    return tmp_path


def _yeni(**ek):
    d = {'app.py': 'YENI = 2\n', 'version.json': json.dumps({'version': 'v1.1.0'}), 'blueprints/yeni.py': 'X = 1\n'}
    d.update(ek)
    return d


def test_gelistirici_ve_sunucu_kopyalari_guncellenmez(bayi):
    assert g.guncelleme_uygun_mu()[0] is True
    (bayi / '.git').mkdir()
    assert g.guncelleme_uygun_mu()[0] is False
    (bayi / '.git').rmdir()
    (bayi / 'SERVER_MODE').write_text('1')
    assert g.guncelleme_uygun_mu()[0] is False


def test_saglam_paket_uygulanir_ve_veriler_korunur(bayi, monkeypatch):
    monkeypatch.setattr(g, '_http_get', lambda *a, **k: _zip(_yeni(**{'.env': 'DEPO', 'x.db': 'DEPO'})))
    ok, mesaj, yedek = g.guncelle({'version': 'v1.1.0'})
    assert ok, mesaj
    assert g.yerel_surum() == 'v1.1.0'
    assert (bayi / 'app.py').read_text(encoding='utf-8') == 'YENI = 2\n'
    assert (bayi / '.env').read_text() == 'GIZLI'
    assert (bayi / 'cikis_kayitlari.db').read_text() == 'DB'
    assert not (bayi / 'x.db').exists()
    assert (bayi / 'blueprints' / 'yeni.py').exists()


@pytest.mark.parametrize('mut', ['sozdizimi', 'surum', 'eksik'])
def test_bozuk_paket_reddedilir(bayi, monkeypatch, mut):
    d = _yeni()
    istenen = 'v1.1.0'
    if mut == 'sozdizimi':
        d['app.py'] = 'def (:\n'
    elif mut == 'surum':
        istenen = 'v9.9.9'
    else:
        del d['app.py']
    monkeypatch.setattr(g, '_http_get', lambda *a, **k: _zip(d))
    ok, _, _ = g.guncelle({'version': istenen})
    assert ok is False
    assert g.yerel_surum() == 'v1.0.0'
    assert (bayi / 'app.py').read_text(encoding='utf-8') == 'ESKI = 1\n'


def test_geri_alma_eski_surumu_dondurur_ve_tekrar_denemez(bayi, monkeypatch):
    monkeypatch.setattr(g, '_http_get', lambda *a, **k: _zip(_yeni()))
    ok, _, yedek = g.guncelle({'version': 'v1.1.0'})
    assert ok
    assert g.geri_al(yedek, surum='v1.1.0')
    assert g.yerel_surum() == 'v1.0.0'
    assert (bayi / 'app.py').read_text(encoding='utf-8') == 'ESKI = 1\n'
    assert not (bayi / 'blueprints' / 'yeni.py').exists()
    monkeypatch.setattr(g, '_http_get', lambda *a, **k: json.dumps({'version': 'v1.1.0'}).encode())
    var, _ = g.guncelleme_var_mi(zorla=True)
    assert var is False


def test_depoda_yeni_surum_yoksa_guncelleme_yok(bayi, monkeypatch):
    monkeypatch.setattr(g, '_http_get', lambda *a, **k: json.dumps({'version': 'v1.0.0'}).encode())
    var, _ = g.guncelleme_var_mi(zorla=True)
    assert var is False
