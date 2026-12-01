# -*- coding: utf-8 -*-
import os, sys, re

target_file = os.path.join("tools", "build_native_apk.py")
with open(target_file, "r", encoding="utf-8") as f:
    code = f.read()

# --------------------------------------------------------------------------
# A. KOKPİT (ANASAYFA) 6 BUTONU (op-bento-grid)
# --------------------------------------------------------------------------
# Eski bento grid yapısını bul
bento_pattern = r'<!-- Operasyon Bento Izgarası[^\>]*-->\s*<div class="op-bento-grid">[\s\S]*?</div>\s*</div>'

new_bento_grid = '''<!-- 6'lı Ana Operasyon Buton Izgarası -->
      <div class="op-bento-grid" style="display:grid; grid-template-columns: repeat(2, 1fr); gap: 10px; margin-bottom: 16px;">
        <button type="button" class="op-tile" onclick="openCamScanner('cikis')">
          <div class="op-tile-icon t-blue"><i class="fa-solid fa-qrcode"></i></div>
          <div class="op-tile-body">
            <span class="op-tile-title">Barkod Okut Çıkış</span>
            <span class="op-tile-sub">Karekod Kamera / Oku</span>
          </div>
        </button>
        <button type="button" class="op-tile" onclick="syncBkstDepoStok(true)">
          <div class="op-tile-icon t-emerald"><i class="fa-solid fa-rotate"></i></div>
          <div class="op-tile-body">
            <span class="op-tile-title">Stok & Eşitleme</span>
            <span class="op-tile-sub">Bakanlık Canlı Stok Çek</span>
          </div>
        </button>
        <button type="button" class="op-tile" onclick="switchTabScreen('cikis')">
          <div class="op-tile-icon t-purple"><i class="fa-solid fa-truck-fast"></i></div>
          <div class="op-tile-body">
            <span class="op-tile-title">Çıkış İşlemleri</span>
            <span class="op-tile-sub">Çiftçi & Bayi Çıkışı</span>
          </div>
        </button>
        <button type="button" class="op-tile" onclick="switchTabScreen('stoklar')">
          <div class="op-tile-icon t-amber"><i class="fa-solid fa-boxes-stacked"></i></div>
          <div class="op-tile-body">
            <span class="op-tile-title">Depomdaki Stoklar</span>
            <span class="op-tile-sub">Envanter & SKT & Arama</span>
          </div>
        </button>
        <button type="button" class="op-tile" onclick="switchTabScreen('bildirimler')">
          <div class="op-tile-icon t-rose"><i class="fa-solid fa-clipboard-list"></i></div>
          <div class="op-tile-body">
            <span class="op-tile-title">Bildirim Listesi</span>
            <span class="op-tile-sub">Kabul & Çıkış Belgeleri</span>
          </div>
        </button>
        <button type="button" class="op-tile" onclick="switchHomeFeedTab('stokozet'); document.getElementById('home-feed-section')?.scrollIntoView({ behavior: 'smooth' });">
          <div class="op-tile-icon t-blue"><i class="fa-solid fa-chart-pie"></i></div>
          <div class="op-tile-body">
            <span class="op-tile-title">İstatistikler</span>
            <span class="op-tile-sub">Lider Stoklar & MİAT</span>
          </div>
        </button>
      </div>'''

# Bento grid başlangıcını bulalım
idx_bento = code.find('<!-- Operasyon Bento Izgarası')
if idx_bento != -1:
    idx_feed = code.find('<!-- Alt Canlı Akış', idx_bento)
    if idx_feed != -1:
        code = code[:idx_bento] + new_bento_grid + "\n\n      " + code[idx_feed:]
        print("[OK] Kokpit 6 ana butonla yenilendi.")
    else:
        print("[UYARI] idx_feed bulunamadı.")
else:
    print("[UYARI] idx_bento bulunamadı.")

# --------------------------------------------------------------------------
# B. ALT NAVİGASYON BARI (BOTTOM DOCK) 5 SEKME
# --------------------------------------------------------------------------
old_bottom_nav_pattern = r'<nav class="bottom-nav-dock"[^>]*>[\s\S]*?</nav>'

new_bottom_nav = '''<nav class="bottom-nav-dock" id="bottom-nav-dock" style="display:grid; grid-template-columns: repeat(5, 1fr); gap: 2px;">
    <button type="button" class="bnav-item active" id="bnav-home" onclick="switchTabScreen('home')">
      <i class="fa-solid fa-house"></i>
      <span>Anasayfa</span>
    </button>
    <button type="button" class="bnav-item" id="bnav-cikis" onclick="switchTabScreen('cikis')">
      <i class="fa-solid fa-truck-fast"></i>
      <span>Çıkış</span>
    </button>
    <button type="button" class="bnav-item" id="bnav-bildirimler" onclick="switchTabScreen('bildirimler')">
      <i class="fa-solid fa-clipboard-list"></i>
      <span>Bildirimler</span>
    </button>
    <button type="button" class="bnav-item" id="bnav-stoklar" onclick="switchTabScreen('stoklar')">
      <i class="fa-solid fa-boxes-stacked"></i>
      <span>Stoklar</span>
    </button>
    <button type="button" class="bnav-item" id="bnav-ayarlar" onclick="switchTabScreen('ayarlar')">
      <i class="fa-solid fa-gear"></i>
      <span>Ayarlar</span>
    </button>
  </nav>'''

if re.search(old_bottom_nav_pattern, code):
    code = re.sub(old_bottom_nav_pattern, new_bottom_nav, code, count=1)
    print("[OK] Alt navigasyon barı 5 resmi sekme ile yenilendi.")
else:
    print("[UYARI] old_bottom_nav_pattern eşleşmedi.")

with open(target_file, "w", encoding="utf-8") as f:
    f.write(code)

print("[TAMAMLANDI] Adım A ve B uygulandı.")
