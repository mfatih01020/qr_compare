# Konsept 2: Windows 11 / Fluent Design Desktop Uygulaması

## 📌 Tasarım Felsefesi
Bu konsept; Microsoft Windows 11 ve Fluent 2 Tasarım Sistemi ilkeleriyle geliştirilmiştir. 
Masaüstü işletim sistemiyle %100 bütünleşik, yerel bir Windows uygulaması (Native Windows 11 / WebView2 App) hissi verir.

Aşırı parlama, neon efektler veya çocuksu renkler yerine; **Mica ve Akrilik yüzey katmanları, 6-8px yumuşak köşeler, Fluent CommandBar yapısı ve Segoe UI Variable tipografisi** kullanılmıştır.

---

## 🎨 Tasarım Standartları
- **Varsayılan Tema:** Fluent Dark Mode (Koyu Mod) varsayılandır; CommandBar üzerinden tek tıkla açık moda geçirilebilir.
- **Yüzey Katmanları:** Koyu antrasit zemin (`#0f172a`), yarı saydam kart yüzeyleri (`rgba(30, 41, 59, 0.75)`), yüksek kontrastlı kenarlıklar (`rgba(255, 255, 255, 0.08)`).
- **Vurgu Rengi (Accent):** Orijinal Windows 11 Fluent Blue (`#0078d4` / `#60cdff`).
- **Gövde & Buton Yükseklikleri:**
  - Birincil Aksiyon Butonları (`.fluent-btn-primary`): `48px` (Fluent Blue dolgulu, belirgin sayaç rozetli).
  - Standart Butonlar (`.fluent-btn-secondary`): `40px` (yükseltilmiş yüzey konturlu).
  - Excel Aktarım Butonu (`.fluent-btn-excel`): `44px` (Fluent zümrüt yeşili vurgulu).
  - Yıkıcı / Tehlikeli Butonlar (`.fluent-btn-danger-soft`): `38px` (soft red outline, Windows ContentDialog ile onaylı).
  - Barkod Giriş Kutusu: `52px` yüksekliğinde, büyük yazı tipi, USB simgeli odak kutusu ve `[ ⏎ Enter ]` kısayol göstergeli.
- **Kamera Yok:** Masaüstü ortamında kamera donanımı ve önizlemesi devre dışıdır; yalnızca USB barkod okuyucuya odaklanılmıştır.

---

## 🖥️ Ekranlar ve Akış
1. **`cikis.html` (Barkod Okut & Çıkış Ekranı):**
   - Windows 11 CommandBar komut şeridi.
   - Sağ üstte en az 48px yüksekliğinde **"Sistemden Çıkacaklar Listesi (12)"** butonu.
   - Excel'den Aktar ikincil aksiyon butonu.
   - Tümünü Sil tıklandığında Windows 11 Fluent ContentDialog açılır.
2. **`cikis_listesi.html`:**
   - Sol üstte **"← Barkod Okutma Ekranına Dön"** butonu.
   - Sağ üstte Bakanlığa Bildir (12) birincil aksiyon butonu.
3. **`depo_stoklari.html`:**
   - 18 kalem gerçek Bakanlık depo verilerini listeleyen Fluent veri gridi.
4. **`istatistikler.html`:**
   - Aylık çıkış trendleri ve hatasızlık oranı KPI kartları.
5. **`index.html`:**
   - Genel bakış, operasyon kartları ve terminal bağlantı durumu.
