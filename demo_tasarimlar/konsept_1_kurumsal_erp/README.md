# Konsept 1: Kurumsal SaaS & ERP Tasarımı

## 📌 Tasarım Felsefesi
Bu konsept; SAP Fiori, Microsoft Dynamics 365, Linear ve Datadog gibi küresel kurumsal SaaS uygulamalarının görsel disiplini ve bilgi mimarisi örnek alınarak geliştirilmiştir.

Uygulamanın önceki "oyun menüsü", "parlayan neon efektler" veya "aşırı yuvarlatılmış kartlar" içeren amatör görünümü tamamen kaldırılarak; **soğukkanlı, kurumsal, net tipografi hiyerarşisine ve 8pt katı boşluk ızgarasına dayalı** bir arayüz oluşturulmuştur.

---

## 🎨 Tasarım Standartları
- **Spacing Sistemi:** 8pt katı kuralı (`4px`, `8px`, `12px`, `16px`, `24px`, `32px`, `48px`).
- **Gövde & Buton Yükseklikleri:**
  - Birincil Aksiyon Butonları (`.btn-primary`): `48px` (koyu lacivert `#1e40af` dolgulu, belirgin sayaç rozetli).
  - İkincil Butonlar (`.btn-secondary`): `40px` (sade konturlu).
  - Excel Aktarım Butonu (`.btn-excel`): `44px` (hafif yeşil arka plan `#ecfdf5`, yeşil kenarlık ve metin).
  - Yıkıcı / Tehlikeli Butonlar (`.btn-danger-soft`): `38px` (soft red outline, dikkat çekmeyen konum, onay modallı).
  - Barkod Giriş Kutusu: `52px` yüksekliğinde, büyük yazı tipi ve USB simgeli odak kutusu.
- **Renk Paleti:**
  - Birincil: Derin Kurumsal Mavi/Lacivert (`#1e40af`)
  - Başarı: Zümrüt Yeşili (`#059669`)
  - Uyarı: Amber Sarısı (`#d97706`)
  - Hata / Tehlike: Kırmızı (`#dc2626`)
  - Arka Plan: Kırık Açık Gri (`#f8fafc`) ve Koyu Mod için Gece Mavisi/Antrasit (`#090d16`)

---

## 🖥️ Ekranlar ve Akış
1. **`cikis.html` (Barkod Okut & Çıkış Ekranı):**
   - **Kamera Yok:** Masaüstü WebView2 gereği kamera paneli, açma/kapatma butonları, flaş ve zoom kontrolleri tamamen kaldırılmıştır.
   - **Masaüstü USB Odaklı:** Sayfa açılır açılmaz barkod giriş kutusu odaklanır. Barkod okutulduğunda Enter tuşuyla satır anında tabloya eklenir.
   - **Belirgin Ara Sayfa Geçişi:** Sağ üstte en az 48px yüksekliğinde, lacivert dolgulu **"Sistemden Çıkacaklar Listesi (12)"** butonu yer alır.
   - **Güvenli Silme:** "Tümünü Sil" butonu başlıkta küçük ve soft-danger stilindedir; tıklandığında kaç kutunun silineceğini belirten onay modalı açılır.
2. **`cikis_listesi.html` (Sistemden Çıkacaklar Listesi):**
   - Sol üstte en belirgin şekilde **"← Barkod Okutma Ekranına Dön"** butonu bulunur.
   - Sağ üstte Excel İndir ve **"Bakanlığa Çıkışı Bildir (12 Adet)"** birincil aksiyon butonu yer alır.
3. **`depo_stoklari.html`:**
   - 18 kalem gerçek Bakanlık depo stoklarını listeleyen, filtre sekmeleri ve kritik stok rozetleri içeren kurumsal envanter ekranı.
4. **`istatistikler.html`:**
   - Harici CDN gerektirmeden saf CSS ve SVG ile çalışan günlük çıkış hacmi grafiği, KPI kartları ve hata analizleri.
5. **`index.html`:**
   - Hızlı işlem başlatma kartları, sistem sağlık göstergesi ve son operasyonel hareketleri özetleyen genel bakış kokpiti.

---

## 🚀 Nasıl Test Edilir?
Doğrudan tarayıcınızda (Chrome, Edge vb.) herhangi bir HTML dosyasını çift tıklayarak açabilirsiniz.
- `cikis.html` içinde barkod kutusuna bir değer yazıp Enter'a basarak okutma simülasyonunu test edebilirsiniz.
- "Tümünü Sil" butonuna tıklayarak onay modalını görebilirsiniz.
- "Excel'den Veri Aktar" butonuna basarak yeşil bildirim toast'ını inceleyebilirsiniz.
- Sağ üstteki "Koyu Tema" butonuna basarak kurumsal koyu mod geçişini test edebilirsiniz.
