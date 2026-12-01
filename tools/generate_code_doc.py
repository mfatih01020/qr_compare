# -*- coding: utf-8 -*-
"""
Tüm proje kaynak kodlarını ve mimari dokümantasyonu 'docs/PROJE_KODLARI_VE_MIMARI.md' dosyasına güncel olarak döker.
"""
import os
import datetime

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
OUTPUT_PATH = os.path.join(BASE_DIR, 'docs', 'PROJE_KODLARI_VE_MIMARI.md')

FILE_LIST = [
    'app.py', 'sunucu_app.py', 'build_exe.ps1', 'guncelleme_kontrol.py', 'launcher.py', 'sunucu_supervisor.py',
    'requirements.txt', 'version.json', 'core/constants.py', 'core/config.py', 'core/database.py', 'core/exceptions.py',
    'core/crypto.py', 'core/logging_setup.py', 'core/state.py', 'core/app_factory.py', 'core/security_shield.py',
    'models/dealer.py', 'models/bku_route.py', 'models/device.py', 'repositories/dealer_repository.py',
    'repositories/settings_repository.py', 'repositories/sync_repository.py', 'schemas/auth_schemas.py',
    'schemas/cikis_schemas.py', 'schemas/dealer_schemas.py', 'clients/bkst_client.py', 'clients/firebase_client.py',
    'services/auth_service.py', 'services/bkst_fetcher.py', 'services/bkst_service.py', 'services/bku_engine.py',
    'services/carrier_detector.py', 'services/dealer_queue.py', 'services/dealer_service.py', 'services/exit_service.py',
    'services/gs1_parser.py', 'services/log_service.py', 'services/stock_service.py', 'services/sync_service.py',
    'services/tunnel_service.py', 'services/two_factor_service.py', 'workers/bku_crawler_worker.py',
    'workers/memory_guardian.py', 'workers/server_pull_worker.py', 'workers/sync_worker.py', 'workers/tunnel_worker.py',
    'blueprints/admin_bp.py', 'blueprints/auth_bp.py', 'blueprints/bkst_bp.py', 'blueprints/cikis_bp.py',
    'blueprints/compare_bp.py', 'blueprints/mobile_bp.py', 'blueprints/pages_bp.py', 'blueprints/stats_bp.py',
    'blueprints/stock_bp.py', 'blueprints/sync_bp.py', 'blueprints/system_bp.py', 'static/app.js',
    'static/device_tracker.js', 'static/style.css', 'static/sw.js', 'static/manifest.json',
    'static/modules/01_core_utils.js', 'static/modules/02_auth_session.js', 'static/modules/03_network_badge.js',
    'static/modules/04_bkst_notifier.js', 'templates/admin_panel.html', 'templates/ayarlar.html',
    'templates/aydinlatma_metni.html', 'templates/bayiye_cikis.html', 'templates/cikis.html',
    'templates/cikis_islemleri.html', 'templates/cikis_listesi.html', 'templates/depo_kabul.html',
    'templates/depo_stoklari.html', 'templates/index.html', 'templates/istatistikler.html',
    'templates/kayit_ol.html', 'templates/kullaniciya_satis.html', 'templates/login.html',
    'templates/mobil_sayim.html', 'templates/mobil_uygulama.html', 'templates/mobile_login_expired.html',
    'templates/unauthorized_worker.html'
]

def get_lang(fn):
    if fn.endswith('.py'): return 'python'
    if fn.endswith('.js'): return 'javascript'
    if fn.endswith('.html'): return 'html'
    if fn.endswith('.css'): return 'css'
    if fn.endswith('.json'): return 'json'
    if fn.endswith('.ps1'): return 'powershell'
    return 'text'

def main():
    print("PROJE_KODLARI_VE_MIMARI.md dosyasi guncelleniyor...")
    now_str = datetime.datetime.now().strftime('%d.%m.%Y %H:%M:%S')
    
    files_info = []
    for rel_path in FILE_LIST:
        full_path = os.path.join(BASE_DIR, rel_path)
        if not os.path.exists(full_path):
            continue
        size = os.path.getsize(full_path)
        with open(full_path, 'r', encoding='utf-8', errors='replace') as f:
            lines = f.readlines()
        files_info.append((rel_path, size, len(lines)))

    with open(OUTPUT_PATH, 'w', encoding='utf-8') as out:
        out.write("# QR COMPARE & AKILLI STOK SISTEMI - MIMARI VE TUM PROJE KODLARI\n\n")
        out.write(f"> **Son Güncelleme:** {now_str}\n")
        out.write("> **Sürüm:** v3.9.1 Enterprise SaaS\n")
        out.write(f"> **Dosya Kapsamı:** {len(files_info)} adet kaynak kod, servis, blueprint, frontend ve şablon dosyası\n\n")
        out.write("## 1. Sistem Mimarisi Ozeti\n")
        out.write("- **Backend:** Python Flask + Waitress (64 thread, 1000 connection limit, SQLite WAL modu + hafif 8MB cache + mmap korumasi).\n")
        out.write("- **Masaustu Uygulama:** C# WinForms + WebView2 (QR_Compare.exe / launcher.py), tek surec ve dahili Python motoru.\n")
        out.write("- **Mobil & PWA:** iOS Safari ve Android Chrome uyumlu PWA (manifest.json, sw.js), WebRTC Kamera & Flas (torch kontrolu), Canli internet tuneli uzerinden dogrudan sifresiz QR ve baglanti girisi, Bagli Cihazlar ekraninda belirgin Personel Girisi rozeti.\n")
        out.write("- **Guvenlik & Yetkilendirme:** 2FA (Google/Microsoft Authenticator), Dinamik AES-256 master key, PBKDF2 parola ozeti, rastgele 16-byte IV, sifreleme hatasinda asla duz metin kaydetmeme, Bakanlik SSL_VERIFY guvenli dogrulama, yetkisiz API rotalarinin tam kriptografik ve oturum korumasi.\n\n")
        out.write("## 2. Dosya Listesi ve Boyutlari\n")
        for rel_path, size, line_cnt in files_info:
            out.write(f"- {rel_path} ({size:,} byte, {line_cnt:,} satir)\n")
        out.write("\n---\n\n")

        for rel_path, size, line_cnt in files_info:
            full_path = os.path.join(BASE_DIR, rel_path)
            with open(full_path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
            lang = get_lang(rel_path)
            out.write(f"# ========================================================\n")
            out.write(f"# DOSYA: {rel_path}\n")
            out.write(f"# ========================================================\n\n")
            out.write(f"```{lang}\n")
            out.write(content)
            if not content.endswith('\n'):
                out.write('\n')
            out.write("```\n\n")

    print(f"Basariyla olusturuldu: {OUTPUT_PATH} ({os.path.getsize(OUTPUT_PATH):,} bayt)")

if __name__ == '__main__':
    main()
