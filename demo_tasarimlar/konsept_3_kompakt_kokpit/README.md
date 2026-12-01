# Konsept 3: Kompakt Sıfır-Kaydırma (100vh Zero-Scroll) Depo Kokpiti

## 📌 Tasarım Felsefesi
Bu konsept; yüksek tempolu lojistik depolarında, paketleme masalarında, dokunmatik masaüstü monitörlerde ve el barkod okuyucu istasyonlarında çalışan operatörler için geliştirilmiştir.

Temel hedef: **Kullanıcının sayfayı asla aşağı veya yukarı kaydırmak zorunda kalmamasıdır (`100vh overflow: hidden`).**
Tüm kritik veriler, sayaçlar, son okutulan kutu ve aksiyon butonları aynı anda göz önündedir. Yalnızca sağdaki veri listesi kendi içinde kayar.

---

## 🎨 Tasarım Standartları
- **İki Sütunlu Bölünmüş Kokpit:**
  - **Sol Panel (Giriş & Canlı Bilgi):** USB Barkod Okuyucu Hero Input (52px), son okutulan ilacın kartı (ad, seri no, parti, SKT), anlık koli ve oturum sayaçları, Excel Aktar butonu.
  - **Sağ Panel (Veri & Aksiyon):** En az 48px yüksekliğinde **"Sistemden Çıkacaklar Listesi (12)"** birincil aksiyon butonu, tehlikeli işlemler için soft-danger "Tümünü Sil" butonu, içten kayan canlı okuma tablosu.
- **Kamera Yok:** Masaüstü cihazda kamera paneli, izin istekleri veya video önizleme bulunmaz; yalnızca USB barkod okuyucuya ve Enter tetiklemesine odaklanılmıştır.
- **Renk ve Kontrast:** Koyu endüstriyel antrasit (`#090e17`) ve lacivert paneller (`#111a28`), yüksek kontrastlı beyaz metinler ve zümrüt yeşili başarı durumları.

---

## 🖥️ Ekranlar
1. **`cikis.html` (Sıfır-Kaydırma Barkod Kokpiti):** İki sütunlu, sabit ekranlı, hızlı seri okutma odaklı ana istasyon.
2. **`cikis_listesi.html`:** Sol üstte belirgin geri dönüş butonu ve Bakanlığa gönderim onayı.
3. **`depo_stoklari.html`:** Envanter tablosu ve sayaçlar.
4. **`istatistikler.html`:** Hacim göstergeleri ve analitik.
5. **`index.html`:** Operasyonel genel bakış.
