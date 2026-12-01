# QR COMPARE & BKST — TAM ÇALIŞIR KURUMSAL ERP DEMO RAPORU

Bu rapor; mevcut "asım iş" projesinin amatör, oyun menüsü hissi veren ve görsel disiplinden uzak arayüzünü profesyonel bir **Kurumsal SaaS / Masaüstü ERP** düzeyine taşımak amacıyla üretilen ve tüm sayfaları birbirine bağlı **11 ekrandan oluşan tam çalışır prototip sistemini** tanıtır.

> **Önemli Not:** Mevcut projenin canlı kodlarına (`templates/`, `static/`, `app.py` vb.) **kesinlikle dokunulmamış**, hiçbir iş mantığı bozulmamıştır. Tüm prototipler tamamen statik, bağımsız ve doğrudan tarayıcıda çalışabilir şekilde `demo_tasarimlar/` klasöründe hazırlanmıştır.

---

## 1. YENİ EKLENEN VE TAMAMLANAN KRİTİK EKRANLAR

| Ekran Dosyası | Başlık | İşlev & Bağlantılar |
| :--- | :--- | :--- |
| **`kullaniciya_satis.html`** | 🌾 Çiftçiye Satış (Perakende Reçetesiz / ÇKS) | • 11 haneli T.C. Kimlik sorgulama ve ÇKS belgesi kontrolü.<br>• Mahsul seçim kartları (Buğday, Pamuk, Mısır, Domates, Narenciye, Zeytin).<br>• Hedef zararlı / dozaj beyanı ve sepetteki karekodların çiftçiye satışı.<br>• Bakanlık onayından sonra doğrudan `bildirim_listesi.html` sayfasına aktarım. |
| **`bayiye_cikis.html`** | 🏢 Bayiye Çıkış & Toptancıya İade (GLN) | • 13 haneli GLN ile bayi unvanı, vergi no ve resmi yetki doğrulaması.<br>• Resmi Sevk İrsaliyesi No, Sevk Tarihi, Taşıyıcı Plaka bilgileri.<br>• Toplu koli ve palet karekod çıkışı ve Bakanlık toptan sevk bildirimi. |
| **`bildirim_listesi.html`** | 📋 Resmi Bakanlık Bildirim Listesi (BKST) | • Çiftçiye satış, bayiye sevk ve depo kabulü bildirimlerinin tek merkezde takibi.<br>• Onaylanan (122), Bekleyen (2), Hatalı (0) filtreleme sekmeleri.<br>• Tıklandığında açılan **Resmi BKST Bildirim Makbuzu Modalı** (yazdırılabilir). |

---

## 2. TAM DOĞRULANMIŞ SAYFA VE BUTON YÖNLENDİRMELERİ

Tüm butonlar ve bağlantılar (11 HTML dosyası) otomatik link doğrulama testinden geçirilmiş, 0 kırık link tespit edilmiştir:

```
[cikis.html (Barkod Okut)]
       │
       ├── Tablo Altındaki Büyük Buton ──► [cikis_listesi.html (Bakanlık Çıkış Onayı)]
       │                                            │
       │                                            └── "Bakanlığa Gönder" ──► [bildirim_listesi.html]
       │
[cikis_islemleri.html (Çıkış Hub'ı)]
       │
       ├── "Çiftçiye Satış" ──► [kullaniciya_satis.html] ──► Onayla ──► [bildirim_listesi.html]
       │
       └── "Bayiye Çıkış"   ──► [bayiye_cikis.html]       ──► Onayla ──► [bildirim_listesi.html]
```

### Sol Sidebar Navigasyon Haritası (Tüm sayfalarda ortaktır):
1. **Barkod Okut & Çıkış** &rarr; `cikis.html`
2. **Çıkış Listesi (Onay)** &rarr; `cikis_listesi.html`
3. **Çıkış İşlemleri (Satış)** &rarr; `cikis_islemleri.html`
4. **Bildirim Listesi** &rarr; `bildirim_listesi.html`
5. **Depo Kabul & Alış** &rarr; `depo_kabul.html`
6. **Depomdaki Stoklar** &rarr; `depo_stoklari.html`
7. **İstatistik & Raporlar** &rarr; `istatistikler.html`
8. **Sistem Ayarları** &rarr; `ayarlar.html`
9. **👑 Yönetim Paneli** &rarr; `index.html`

---

## 3. NASIL TEST EDİLİR?

Hiçbir sunucu çalıştırmadan, doğrudan dosya yöneticisinden veya tarayıcınızdan çift tıklayarak açabilirsiniz:
* **Barkod Okutma Ekranı:** `demo_tasarimlar/konsept_1_kurumsal_erp/cikis.html`
* **Çıkış İşlemleri Hub'ı:** `demo_tasarimlar/konsept_1_kurumsal_erp/cikis_islemleri.html`
* **Çiftçiye Satış:** `demo_tasarimlar/konsept_1_kurumsal_erp/kullaniciya_satis.html`
* **Bayiye Sevk:** `demo_tasarimlar/konsept_1_kurumsal_erp/bayiye_cikis.html`
* **Bildirim Listesi:** `demo_tasarimlar/konsept_1_kurumsal_erp/bildirim_listesi.html`
