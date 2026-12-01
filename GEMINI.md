# QR COMPARE & BKST PROJE ANAYASASI (GEMINI.md)

Bu dosya, projede çalışan geliştiriciler ve yapay zeka asistanı için **bağlayıcı** ilkeleri tanımlar. Kod değişse de bu ilkeler kalıcıdır. Yapay zeka her görevden önce bu dosyayı okur ve ilkelere göre hareket eder.

> **Kapsam:** Yalnızca kalıcı mimari ve operasyonel ilkeler. Yol haritası, görev listesi ve "şu an neredeyiz" türü geçici bilgiler buraya yazılmaz (bkz. `README.md`).

**İçindekiler:** 1. Temel Değerler · 2. Kod Organizasyonu · 3. Kod Standartları · 4. Güvenlik · 5. Test Disiplini · 6. Dosya & Sürüm · 7. AI Davranışı · 8. Zorunlu Araçlar

---

## 1. TEMEL DEĞERLER VE MİMARİ VİZYON
Bu proje bir **SaaS ürünüdür**. Her mimari karar şu dört soruyla test edilir:
1. **Ölçeklenebilir mi?** 1 müşteri ile 1.000 müşteri aynı kodla, aynı performansla çalışır mı?
2. **İzole mi?** Bir müşterinin verisi, hatası veya yükü başka müşteriyi etkiler mi?
3. **Sürdürülebilir mi?** Yeni geliştirici projeyi makul sürede anlayabilir mi?
4. **Düşük Kaynak Tüketimi (Resource Efficiency):** Hedef sistemlerin CPU/RAM kapasitesi minimum seviyede olabilir. Uygulama, disk ve ağ G/Ç operasyonlarını en aza indirecek, sistemi darboğaza sokmayacak hafiflikte mi tasarlandı?

> Dört sorudan biri bile "hayır" ise o karar reddedilir.

---

## 2. KOD ORGANİZASYONU
### 2.1 Tek Sorumluluk
Her dosya, sınıf ve fonksiyon tek bir iş yapar. Bir dosya anlaşılamayacak kadar büyüdüğünde bölünür.
### 2.2 Katmanlı Yapı
Kod üç katmana ayrılır ve bağımlılık yönü her zaman **aşağı doğrudur** (Sunum → İş mantığı → Veri):

| Katman | Dizin |
| :--- | :--- |
| Sunum | `blueprints/`, `templates/`, `static/` |
| İş mantığı | `services/` |
| Veri | `core/` (database, schema, crypto) |
### 2.3 Tek Kaynak Kodu
Sunucu ve istemci **aynı kaynak kod tabanını** paylaşır. Kod kopyası yasaktır. Türetilmiş kopya dosyalar (`xxx_app.py`, `xxx_copy.py`) derhal silinir.
### 2.4 Bootstrap Ayrımı & Rol İzolasyonu
Uygulamanın başlatılması iş mantığından ayrıdır. Sunucuya ait hiçbir iş mantığı veya yetkili işlem istemci paketinde fiziksel olarak bulunamaz.

---

## 3. KOD YAZMA VE STANDARTLAR
### 3.1 İsim Sabitliği
Bir fonksiyon, sınıf, route, DB kolonu taşındığında adı değişmez. Taşıma sonrası eski isim yeni konumdan dışa açılır.
### 3.2 Sihirli Sayı Yasağı
Hiçbir sayı, isim veya varsayım koda gömülmez. Her değer veritabanından veya yapılandırmadan dinamik okunur.
### 3.3 Hata Yutma Yasağı
`except: pass` yasaktır. Her istisna ya anlamlı bir mesajla loglanır, ya üst katmana fırlatılır.
### 3.4 Yan Etkisiz Import
Bir modül import edildiğinde ağ bağlantısı, thread, dosya yazma veya dış servis çağrısı gibi hiçbir yan etki açılmaz.

---

## 4. VERİ İZOLASYONU VE GÜVENLİK
### 4.1 Tenant Filtresi
Bir müşteriye ait tüm veriler, o müşterinin tenant/bayi kimliğiyle filtrelenir.
### 4.2 Credential Güvenliği
Hiçbir credential (şifre, token, API key) plain-text olarak loglanmaz, ekrana basılmaz, commit'e girmez.
### 4.3 Merkezi Sunucu & Self-Healing Firewall
Sistem, anormallikleri tespit eden kendi kendini iyileştiren (self-healing) güvenlik duvarları ve sıfır güven (zero-trust) prensibiyle çalışır.

---

## 5. TEST DİSİPLİNİ (TOKEN & KAYNAK OPTİMİZASYONU)
- **Hedefli Test (Targeted Testing):** Geliştirme sürecinde **asla tüm test suite'ini birden çalıştırma**. Yalnızca değişiklik yapılan spesifik modüle ait tekil test dosyasını veya metodunu çalıştır (ör. `python -m unittest testler.<test_modulu>`).
- **Gürültü Kısıtlaması:** Test çıktılarını bütünüyle okumak yasaktır. Konsol çıktısındaki binlerce satırı bağlama (context) almamak için test hatalarını `grep` veya `tail` gibi filtreleme komutlarıyla sadece hatalı kısmı (Fail/Error) alacak şekilde incele.
- **Toplu Çalıştırma Kısıtı:** `run_all_tests.py` komutu yalnızca tüm görevler tamamen bitip uzak sunucuya dağıtım (OTA Deploy) yapılmadan hemen önce, nihai doğrulama için **tek bir kez** çalıştırılabilir.
- **Kapsam:** Her modülün testi olmalıdır. Testler sabit verilerle değil, kendi hazırladıkları verilerle çalışır ve temizler.

---

## 6. DOSYA İŞLEMLERİ VE SÜRÜM KONTROL
- **Encoding:** Tüm metin dosyaları **UTF-8 BOM'suz** yazılır. Türkçe karakterler kesinlikle bozulmaz.
- **Ölü Kod Temizliği:** Kullanılmayan geçici dosyalar (`*.bak`, `*_old`, `__pycache__`) derhal silinir.
- **Push Onayı ve Yıkıcı Komutlar:** Kullanıcı açıkça talep etmeden remote'a push yapılmaz. `git push --force` yasaktır.

---

## 7. AI DAVRANIŞ KURALLARI
### 7.1 Anlama ve Refactor'da Dokunulmazlık
AI asistan, bir dosyayı değiştirmeden önce bağımlılıklarını inceler. Refactor sırasında hiçbir iş mantığı, algoritma, JSON şeması, HTTP status kodu veya DB kolonu değiştirilmez; olduğu gibi taşınır.
### 7.2 Raporlu Çalışma ve Doğrulama
Büyük refactor'larda her adımda kısa rapor verilir. Belirsizlik durumunda tahmin edilmez, kullanıcıya sorulur.

---

## 8. ZORUNLU GELİŞTİRİCİ VE TOKEN KORUMA ARAÇLARI
Yapay zeka asistanı, token limitlerini korumak için aşağıdaki kısıtlamalara **kesinlikle** uyar:
1. **Tam Dosya Okuma Yasağı:** `app.py`, `app.js` gibi devasa dosyaları baştan sona yazdırmak veya okumak yasaktır. Kod incelemelerinde zorunlu olarak `python tools/ast_repo_map.py <dosya> <fonksiyon_adi>` veya spesifik satır aralıkları kullanılır.
2. **Ruff ile Sözdizimi Denetimi:** Her düzenleme sonrası kod çalıştırılmadan önce `python tools/fast_linter.py <dosya>` çalıştırılır.
3. **Kod Haritası ve OTA Dağıtım:** Yeni rota/tablo eklendiğinde `docs/architecture_map.md` güncel tutulur. Hazır olduğunda `python tools/ota_deploy.py` ile sunucuya dağıtılır.