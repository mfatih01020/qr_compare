# -*- coding: utf-8 -*-
import os, sys, re, struct

target_file = os.path.join("tools", "build_native_apk.py")
with open(target_file, "r", encoding="utf-8") as f:
    code = f.read()

# --------------------------------------------------------------------------
# 1. ANDROID MANIFEST CAMERA PERMISSION DİNAMİK YAMASI (BINARY STRING 55)
# --------------------------------------------------------------------------
# build_and_sign_native_apk içerisinde AndroidManifest.xml yuklenirken
# String 55 (READ_MEDIA_AUDIO) -> android.permission.CAMERA yapilir.
old_mf_load = """    # AndroidManifest.xml: Her zaman 100% gecerli, temiz orijinal ikili manifest kullanilir
    clean_mf_p = os.path.join("tools", "AndroidManifest_clean.xml")
    if os.path.exists(clean_mf_p):
        with open(clean_mf_p, "rb") as f_cmf:
            files["AndroidManifest.xml"] = f_cmf.read()
        print("[OK] AndroidManifest.xml resmi temiz kaynaktan korundu (11112 byte)")"""

new_mf_load = """    # AndroidManifest.xml: android.permission.CAMERA ile yamalanmis ikili manifest kullanilir
    clean_mf_p = os.path.join("tools", "AndroidManifest_clean.xml")
    if os.path.exists(clean_mf_p):
        with open(clean_mf_p, "rb") as f_cmf:
            raw_mf = bytearray(f_cmf.read())
        # String 55 (android.permission.READ_MEDIA_AUDIO) -> android.permission.CAMERA donusumu
        try:
            string_count, style_count, flags, strings_start, styles_start = struct.unpack('<IIIII', raw_mf[16:36])
            offsets = struct.unpack(f'<{string_count}I', raw_mf[36:36 + string_count * 4])
            strings_base = 8 + strings_start
            p55 = strings_base + offsets[55]
            l55 = struct.unpack('<H', raw_mf[p55:p55+2])[0]
            target_str = "android.permission.CAMERA"
            new_bytes = struct.pack('<H', len(target_str)) + target_str.encode('utf-16le') + b'\\x00\\x00'
            old_bytes_len = 2 + l55 * 2 + 2
            diff = old_bytes_len - len(new_bytes)
            padded_new_bytes = new_bytes + b'\\x00' * diff
            raw_mf[p55:p55+old_bytes_len] = padded_new_bytes
            files["AndroidManifest.xml"] = bytes(raw_mf)
            print(f"[OK] AndroidManifest.xml android.permission.CAMERA ile basariyla yamalandi ({len(raw_mf)} byte)")
        except Exception as _e_mf:
            print(f"[UYARI] Manifest CAMERA yamasi yapilamadi, ham kullaniliyor: {_e_mf}")
            files["AndroidManifest.xml"] = bytes(raw_mf)"""

if old_mf_load in code:
    code = code.replace(old_mf_load, new_mf_load, 1)
    print("[OK] Manifest CAMERA yamalama kodu eklendi.")
else:
    print("[SKIP] old_mf_load bulunamadı.")

# --------------------------------------------------------------------------
# 2. ÇİFTÇİYE SATIŞTA SMS DOĞRULAMA ZORUNLULUĞUNUN KESİNLEŞTİRİLMESİ
# --------------------------------------------------------------------------
old_ciftci_submit = """  async function submitCiftciyeSatisNotification() {
    if (!SELECTED_FARMER || !SELECTED_FARMER.tc) {
      toastMsg("⚠️ Lütfen önce çiftçi seçiniz veya kaydediniz.");
      return;
    }
    if (!REAL_CIKIS_LIST.length) {
      toastMsg("⚠️ Satış için sepette en az 1 ürün bulunmalıdır.");
      return;
    }"""

new_ciftci_submit = """  async function submitCiftciyeSatisNotification() {
    if (!SELECTED_FARMER || !SELECTED_FARMER.tc) {
      toastMsg("⚠️ Lütfen önce çiftçi seçiniz veya kaydediniz.");
      return;
    }
    if (!REAL_CIKIS_LIST.length) {
      toastMsg("⚠️ Satış için sepette en az 1 ürün bulunmalıdır.");
      return;
    }
    // SMS DOĞRULAMA ZORUNLULUĞU KONTROLÜ
    if (!isFarmerSmsVerified) {
      toastMsg("⚠️ Çiftçi SMS doğrulaması ZORUNLUDUR! Lütfen önce telefona gelen 6 haneli SMS kodunu doğrulayınız.");
      document.getElementById('ciftci-sms-verification-card')?.scrollIntoView({ behavior: 'smooth' });
      document.getElementById('ciftci-sms-code-inp')?.focus();
      return;
    }"""

if old_ciftci_submit in code:
    code = code.replace(old_ciftci_submit, new_ciftci_submit, 1)
    print("[OK] Çiftçiye satışta SMS zorunluluğu kesinleştirildi.")
else:
    print("[SKIP] old_ciftci_submit bulunamadı.")

# --------------------------------------------------------------------------
# 3. BAYİYE SATIŞTA BAKANLIKTAKİ TÜM BAYİLERİN CANLI ARANMASI (query=)
# --------------------------------------------------------------------------
old_firm_search = """  async function searchBkstFirms() {
    const q = (document.getElementById('sale-firm-search-inp')?.value || "").trim();
    const sel = document.getElementById('sale-firm-select');
    if (!q || q.length < 2) {
      toastMsg("⚠️ Firma aramak için en az 2 harf veya GLN yazınız");
      return;
    }
    if (sel) sel.innerHTML = `<option value="">Bakanlıktan aranıyor...</option>`;
    const res = await apiCall("/api/bkst/bayiye_cikis/firmalar?q=" + encodeURIComponent(q));
    if (res.ok && res.data && Array.isArray(res.data.firms) && res.data.firms.length) {
      sel.innerHTML = res.data.firms.map(f => {
        const val = (f.id || "") + "|||" + (f.gln || "") + "|||" + (f.name || "");
        return `<option value="${val.replace(/"/g, '&quot;')}">${f.name} (${f.gln || '-'})</option>`;
      }).join('');
      toastMsg("🟢 " + res.data.firms.length + " firma bulundu");
    } else {
      if (sel) sel.innerHTML = `<option value="">Eşleşen firma bulunamadı</option>`;
      toastMsg("⚠️ " + ((res.data && res.data.error) || "Firma bulunamadı"));
    }
  }"""

new_firm_search = """  async function searchBkstFirms() {
    const q = (document.getElementById('sale-firm-search-inp')?.value || document.getElementById('bayi-firm-search-inp')?.value || "").trim();
    const sel = document.getElementById('sale-firm-select');
    if (!q || q.length < 2) {
      toastMsg("⚠️ Bakanlıktan aramak için en az 2 harf veya GLN No yazınız");
      return;
    }
    if (sel) sel.innerHTML = `<option value="">Bakanlık GetFirmList aranıyor...</option>`;
    // Bakanlık canlı API'si ?query= parametresi bekler
    const res = await apiCall("/api/bkst/bayiye_cikis/firmalar?query=" + encodeURIComponent(q));
    const firms = (res.ok && res.data && (res.data.firmalar || res.data.firms)) || [];
    if (firms.length > 0) {
      ALL_MINISTRY_FIRMS = firms;
      renderBayiFirmsList(firms, q);
      if (sel) {
        sel.innerHTML = firms.map(f => {
          const gln = f.gln_no || f.bayi_kodu || f.gln || '-';
          const name = f.bayi_adi || f.name || 'Bayi';
          const val = (f.id || gln) + "|||" + gln + "|||" + name;
          return `<option value="${val.replace(/"/g, '&quot;')}">${name} (${gln})</option>`;
        }).join('');
      }
      toastMsg("🟢 Bakanlıktan " + firms.length + " bayi/firma listelendi");
    } else {
      if (sel) sel.innerHTML = `<option value="">Eşleşen bayi bulunamadı</option>`;
      renderBayiFirmsList([], q);
      toastMsg("⚠️ " + ((res.data && res.data.error) || "Bakanlıkta eşleşen bayi bulunamadı"));
    }
  }"""

if old_firm_search in code:
    code = code.replace(old_firm_search, new_firm_search, 1)
    print("[OK] searchBkstFirms Bakanlık canlı arama motoruna bağlandı.")
else:
    print("[SKIP] old_firm_search bulunamadı.")

# --------------------------------------------------------------------------
# 4. loadInitialBayiFirms FONKSİYONUNUN GÜNCELLENMESİ
# --------------------------------------------------------------------------
old_load_firms = """  async function loadInitialBayiFirms(force = false) {
    if (ALL_MINISTRY_FIRMS.length && !force) return;
    const badge = document.getElementById('bayi-firm-count-badge');
    const box = document.getElementById('bayi-firms-scroll-box');
    if (badge) badge.textContent = "Yükleniyor...";
    if (box) box.innerHTML = '<div style="padding:18px; text-align:center; color:#94a3b8;"><i class="fa-solid fa-spinner fa-spin"></i> Bakanlıktan bayiler çekiliyor...</div>';
    const res = await apiCall("/api/bkst/bayiye_cikis/firmalar?q=");
    if (res.ok && res.data && Array.isArray(res.data.firmalar)) {
      ALL_MINISTRY_FIRMS = res.data.firmalar;
      if (badge) badge.textContent = ALL_MINISTRY_FIRMS.length + " Bayi Kayıtlı";
      renderBayiFirmsList(ALL_MINISTRY_FIRMS);
    } else {
      box.innerHTML = `<div style="padding:16px; text-align:center; color:var(--danger); font-size:0.8rem;">Bakanlık firma listesi alınamadı: ${(res.data && res.data.error) || 'Bilinmeyen hata'}</div>`;
    }
  }"""

new_load_firms = """  async function loadInitialBayiFirms(force = false) {
    if (ALL_MINISTRY_FIRMS.length && !force) return;
    const badge = document.getElementById('bayi-firm-count-badge');
    const box = document.getElementById('bayi-firms-scroll-box');
    if (badge) badge.textContent = "Bakanlık aranıyor...";
    if (box) box.innerHTML = '<div style="padding:18px; text-align:center; color:#94a3b8;"><i class="fa-solid fa-spinner fa-spin"></i> Bakanlık GetFirmList bağlanıyor...</div>';
    const res = await apiCall("/api/bkst/bayiye_cikis/firmalar?query=");
    const firms = (res.ok && res.data && (res.data.firmalar || res.data.firms)) || [];
    if (firms.length > 0) {
      ALL_MINISTRY_FIRMS = firms;
      if (badge) badge.textContent = firms.length + " Bayi Kayıtlı";
      renderBayiFirmsList(firms);
    } else {
      if (badge) badge.textContent = "Canlı Arama Hazır";
      if (box) box.innerHTML = `<div style="padding:18px; text-align:center; color:var(--text-sub); font-size:0.82rem;"><i class="fa-solid fa-building" style="color:var(--brand-light); margin-bottom:6px; display:inline-block;"></i><br>Bakanlıkta kayıtlı tüm Türkiye bayilerini aramak için yukarıdaki kutuya <b>Bayi Adı</b> veya <b>13 haneli GLN No</b> yazınız.</div>`;
    }
  }"""

if old_load_firms in code:
    code = code.replace(old_load_firms, new_load_firms, 1)
    print("[OK] loadInitialBayiFirms güncellendi.")
else:
    print("[SKIP] old_load_firms bulunamadı.")

# --------------------------------------------------------------------------
# 5. onLiveFirmSearchInput DEBOUNCE ARAMASI
# --------------------------------------------------------------------------
old_search_inp = """  function onLiveFirmSearchInput(q) {
    const query = (q || "").trim().toLowerCase();
    if (!query) {
      renderBayiFirmsList(ALL_MINISTRY_FIRMS);
      return;
    }
    const filtered = ALL_MINISTRY_FIRMS.filter(f =>
      (f.bayi_adi || "").toLowerCase().includes(query) ||
      (f.gln_no || "").toLowerCase().includes(query) ||
      (f.il || "").toLowerCase().includes(query) ||
      (f.ilce || "").toLowerCase().includes(query)
    );
    renderBayiFirmsList(filtered, q);
  }"""

new_search_inp = """  let _firmSearchTimer = null;
  function onLiveFirmSearchInput(q) {
    const query = (q || "").trim();
    if (!query) {
      renderBayiFirmsList(ALL_MINISTRY_FIRMS);
      return;
    }
    // Yerel önbellekte filtrele
    const qLower = query.toLowerCase();
    const localFiltered = ALL_MINISTRY_FIRMS.filter(f =>
      (f.bayi_adi || f.name || "").toLowerCase().includes(qLower) ||
      (f.gln_no || f.bayi_kodu || f.gln || "").toLowerCase().includes(qLower) ||
      (f.il || "").toLowerCase().includes(qLower) ||
      (f.ilce || "").toLowerCase().includes(qLower)
    );
    if (localFiltered.length > 0) {
      renderBayiFirmsList(localFiltered, query);
    }
    // Bakanlıktan canlı sorgula (250ms debounce)
    if (query.length >= 2) {
      clearTimeout(_firmSearchTimer);
      _firmSearchTimer = setTimeout(async () => {
        const box = document.getElementById('bayi-firms-scroll-box');
        const res = await apiCall("/api/bkst/bayiye_cikis/firmalar?query=" + encodeURIComponent(query));
        const firms = (res.ok && res.data && (res.data.firmalar || res.data.firms)) || [];
        if (firms.length > 0) {
          ALL_MINISTRY_FIRMS = firms;
          renderBayiFirmsList(firms, query);
          const badge = document.getElementById('bayi-firm-count-badge');
          if (badge) badge.textContent = firms.length + " Bakanlık Bayisi";
        } else if (localFiltered.length === 0 && box) {
          box.innerHTML = `<div style="padding:16px; text-align:center; color:var(--text-muted); font-size:0.8rem;">Bakanlıkta "${query}" adına uygun bayi bulunamadı.</div>`;
        }
      }, 250);
    }
  }"""

if old_search_inp in code:
    code = code.replace(old_search_inp, new_search_inp, 1)
    print("[OK] onLiveFirmSearchInput debounce Bakanlık araması eklendi.")
else:
    print("[SKIP] old_search_inp bulunamadı.")

with open(target_file, "w", encoding="utf-8") as f:
    f.write(code)

print("[TAMAMLANDI] Adım 1-5 build_native_apk.py'ye uygulandı.")
