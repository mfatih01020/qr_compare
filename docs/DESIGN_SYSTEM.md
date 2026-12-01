# QR COMPARE & BKST - DESIGN SYSTEM & UI STYLE GUIDE (DESIGN_SYSTEM.md)
> Sürüm: v1.0.0 (Pilot: /login & /cikis)  
> Hedef: Modern Windows 11 / Fluent Design masaüstü hissi, koyu tema uyumu, yüksek yoğunluklu veri ergonomisi.

---

## 1. Temel Felsefe & İlkeler
1. **Kurumsal & Masaüstü Ergonomisi:** Web sayfası gibi değil; yerleşik bir Windows 11 / Fluent uygulaması gibi stabil, net ve göz yormayan arayüz.
2. **Sıfır İşlevsellik Kaybı (Non-Destructive UI):** Hiçbir DOM kimliği (`id`), form elemanı adı (`name`), global fonksiyon (`esc()`, `logoutUser()`, `window.showNetworkToast`) veya API uç noktası değiştirilmez.
3. **Tutarlı Katmanlaşma & Kontrast:** Zemin renginden öne doğru hiyerarşik yükselme (Elevation / Layering):
   - Arka plan (Base): `#090d16` (Çok koyu derin lacivert/antrasit)
   - Kart / Panel (Layer 1): `#0f172a` veya `rgba(15, 23, 42, 0.75)` (1px yarı saydam sınır, yumuşak gölge)
   - Yükseltilmiş / Hover (Layer 2): `#1e293b`
   - Vurgu / Aktif Elemanlar (Layer 3): `#2563eb` (Mavi) ve `#0284c7` (Açık Mavi)

---

## 2. Renk Paleti (Color Tokens)

```css
:root {
    /* ─── Zemin & Katmanlar ─── */
    --fluent-bg-canvas: #090d16;          /* En alt tuval rengi */
    --fluent-bg-surface: #0f172a;         /* Kart ve panel zemini */
    --fluent-bg-surface-glass: rgba(15, 23, 42, 0.75);
    --fluent-bg-subtle: #131c31;          /* Giriş kutusu, pasif buton zemini */
    --fluent-bg-hover: #1e293b;           /* Satır ve buton hover */
    --fluent-bg-active: #334155;          /* Tıklanma / basılma durumu */

    /* ─── Kenarlıklar (Borders) ─── */
    --fluent-border-subtle: rgba(148, 163, 184, 0.12);
    --fluent-border-default: rgba(148, 163, 184, 0.20);
    --fluent-border-accent: rgba(56, 189, 248, 0.40);
    --fluent-border-focus: #38bdf8;

    /* ─── Vurgu Renkleri (Accents) ─── */
    --fluent-accent-primary: #0284c7;     /* Birincil işlem mavisi */
    --fluent-accent-hover: #0369a1;
    --fluent-accent-light: #38bdf8;       /* İnce vurgular, sayaçlar, ikonlar */
    --fluent-accent-glow: rgba(56, 189, 248, 0.25);

    /* ─── Durum Renkleri (Semantics) ─── */
    --fluent-success: #10b981;            /* Başarı yeşili */
    --fluent-success-bg: rgba(16, 185, 129, 0.12);
    --fluent-success-border: rgba(16, 185, 129, 0.35);

    --fluent-warning: #f59e0b;            /* Uyarı sarısı/amber */
    --fluent-warning-bg: rgba(245, 158, 11, 0.12);
    --fluent-warning-border: rgba(245, 158, 11, 0.35);

    --fluent-danger: #ef4444;             /* Hata/Tehlike kırmızısı */
    --fluent-danger-bg: rgba(239, 68, 68, 0.12);
    --fluent-danger-border: rgba(239, 68, 68, 0.35);

    /* ─── Tipografi Renkleri ─── */
    --fluent-text-primary: #f8fafc;       /* Yüksek kontrast metin */
    --fluent-text-secondary: #cbd5e1;     /* Etiketler, başlık yardımcıları */
    --fluent-text-muted: #94a3b8;         /* Pasif açıklamalar, meta veri */
    --fluent-text-disabled: #64748b;
}
```

---

## 3. Tipografi Sistemi (Typography)
- **Ana Aile:** `font-family: 'Segoe UI Variable', 'Segoe UI', -apple-system, BlinkMacSystemFont, 'Inter', Roboto, sans-serif;`
- **Başlık Ailesi:** `'Outfit', 'Segoe UI Variable', sans-serif;` (Görsel kimliği korumak için)
- **Ölçek:**
  - `Hero / Title`: 28-32px, 800 weight, letter-spacing -0.02em
  - `H1 / Section Header`: 20-24px, 700 weight
  - `H2 / Card Title`: 16-18px, 600 weight
  - `Body / Standard`: 14px (0.875rem), 400-500 weight, line-height 1.5
  - `Caption / Meta`: 12px (0.75rem), 500-600 weight, line-height 1.4
  - `Monospace / Kod / QR / Seri No`: `'JetBrains Mono', 'Cascadia Code', Consolas, monospace;` (okunabilirlik ve karakter hizası için)

---

## 4. Boşluk (Spacing) & Yarıçap (Radii)
- **Spacing Scale:** 4px (xs), 8px (sm), 12px (md), 16px (lg), 24px (xl), 32px (2xl).
- **Border Radii:**
  - Rozet ve tag: 6px
  - Buton ve input: 8-10px
  - Kart ve panel: 14-16px
  - Modal ve overlay dialog: 18-20px
- **Gölgeler (Shadows):**
  - `Card`: `0 8px 24px -4px rgba(0, 0, 0, 0.45), 0 2px 6px -1px rgba(0, 0, 0, 0.3)`
  - `Hover`: `0 12px 32px -4px rgba(0, 0, 0, 0.6), 0 0 0 1px rgba(56, 189, 248, 0.2)`
  - `Modal`: `0 25px 60px -12px rgba(0, 0, 0, 0.85), 0 0 0 1px rgba(255, 255, 255, 0.1)`

---

## 5. Bileşen Standartları (Components)

### 5.1 Butonlar (Buttons)
- **Yükseklik:** Standart 38-40px, kompakt 32px, büyük birincil 42-44px.
- **İç Boşluk:** Yatayda 14-18px, simge ile metin arası 8px.
- **Varyantlar:**
  - `Primary (.fluent-btn-primary)`: Mavi gradient veya düz `#0284c7`, beyaz yazı, hafif mavi alt gölge.
  - `Secondary / Outline (.fluent-btn-secondary)`: Yarı saydam zemin `rgba(255,255,255,0.04)`, 1px border `rgba(148,163,184,0.2)`.
  - `Success (.fluent-btn-success)`: Zümrüt yeşili zemin/kenar, Excel ve kabul butonları için.
  - `Danger (.fluent-btn-danger)`: Kırmızı zemin/kenar, Silme, sonlandırma butonları için.
  - `Ghost (.fluent-btn-ghost)`: Kenarlıksız, sadece hover'da dolgu alan butonlar.

### 5.2 Giriş Kutuları (Inputs & Forms)
- **Yükseklik:** Tam 40px (yoğun masaüstü standardı).
- **Dolgu:** 0 12px, font 14px.
- **Zemin:** `#131c31`, kenarlık `rgba(148,163,184,0.18)`.
- **Focus:** `border-color: #38bdf8; box-shadow: 0 0 0 3px rgba(56, 189, 248, 0.25);`

### 5.3 Tablolar (Data Grids)
- **Başlık Satırı (`thead`):** `sticky top: 0`, z-index 10, koyu zemin `#0b1120`, metin 12px büyük harf ve 700 ağırlık.
- **Satır Yüksekliği (`tr`):** 40-44px. Satır bazlı ince alt çizgi (`rgba(148,163,184,0.08)`).
- **Zebra & Hover:** Çift satırlar için hafif zemin ayrımı, satır üzerine gelindiğinde anında `#17233f` tonuna geçiş.
- **İşlem Kolonu:** Sağda sabit genişlikte, butonlar arası 6px boşluk.

### 5.4 Kartlar & Sayaçlar (Metrics & Cards)
- Metrik kutuları: Üstte küçük soluk başlık, ortada 24-28px kalın parlak sayı (`#38bdf8`), altta trend veya açıklama.
- Kenarlık: 1px Fluent Acrylic bordür (`rgba(255,255,255,0.08)`).

### 5.5 Modallar & Toast Bildirimleri
- **Modal Overlay:** `background: rgba(4, 7, 15, 0.82); backdrop-filter: blur(10px);`
- **Animasyon:** 180ms ease-out ölçekleme (`scale(0.96) -> scale(1)` ve `opacity: 0 -> 1`).
- **Kapat Butonu:** Sağ üstte net, 32x32px boyutunda tıklama alanı geniş kapatma butonu.
- **Toast:** Sağ altta, `transform: translateY(12px) -> translateY(0)`, 4 saniyede kendiliğinden kaybolan hafif yükseltilmiş bildirim.

---

## 6. Animasyon & Performans İlkeleri
- Sayfa ve bileşen geçişlerinde yalnızca donanım ivmeli (GPU-accelerated) CSS özellikleri (`transform`, `opacity`) kullanılır.
- Süreler:
  - Buton hover / click: `120ms - 150ms ease`
  - Sayfa içeriği belirmesi (Fade-in): `180ms ease-out`
  - Modal / Popup: `160ms cubic-bezier(0.16, 1, 0.3, 1)`
- **Erişilebilirlik:** `@media (prefers-reduced-motion: reduce)` ile tüm geçiş animasyonları kapatılır / anlık yapılır.

---

## 7. Pilot Uygulama Kapsamı
- **`templates/login.html`**:
  - Kurumsal Fluent Login Card: Giriş formu, 2FA Modal ekranı ve Personel QR Tarama modalı tam uyumlu hale getirildi.
  - Tüm DOM id'leri (`username`, `password`, `loginForm`, `btnLoginSubmit`, `modalAdmin2FA`, `admin-2fa-input`) eksiksiz korundu.
- **`templates/cikis.html`**:
  - Fluent Header, Sol Panel (Barkod okutma kutusu, kamera kontrolü, durum kartı) ve Sağ Panel (Canlı çıkış listesi, sayaçlar, işlem butonları) Windows 11 Fluent tasarımına kavuşturuldu.
  - Tüm DOM id'leri (`barkod-input`, `cnt-toplam`, `recent-tbody`, `btn-excel-upload`, `excel-cikis-file`, vb.) ve tüm fonksiyonlar (`okutBarkod`, `loadRecent`, `geriAl`, `logoutUser`, `window.esc`) %100 korundu.
