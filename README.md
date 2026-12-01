# 🚀 QR Compare & Akıllı Stok Yönetim Sistemi

Bitki Koruma Ürünleri Takip Sistemi (BKST) entegrasyonlu, çok bayili (multi-tenant), masaüstü ve mobil PWA destekli kurumsal stok ve karekod karşılaştırma platformu.

---

## 📑 İçindekiler
- [1. Sistem Mimarisi](#1-sistem-mimarisi)
- [2. Güvenlik ve Şifreleme Modeli](#2-güvenlik-ve-şifreleme-modeli)
- [3. Kurulum ve Çalıştırma](#3-kurulum-ve-çalıştırma)
- [4. Mobil PWA ve Personel Girişi](#4-mobil-pwa-ve-personel-girişi)
- [5. Senkronizasyon ve Çok Bayili Mimari](#5-senkronizasyon-ve-çok-bayili-mimari)
- [6. Mimari İyileştirme ve Refaktör Yol Haritası](#6-mimari-iyileştirme-ve-refaktör-yol-haritası)
- [7. Dokümantasyon Haritası](#7-dokümantasyon-haritası)

---

## 1. Sistem Mimarisi

```
+--------------------------------------------------------------------------+
|                            MERKEZ BULUT SUNUCU                           |
|       (Python Flask + Waitress 64 Threads + SQLite WAL / PostgreSQL)     |
+--------------------------------------------------------------------------+
                                    ▲
                                    │ HTTPS (Cloudflare Argo Tunnel / LAN)
                                    ▼
+-------------------------------------+  +---------------------------------+
|       BAYİ MASAÜSTÜ İSTEMCİSİ       |  |      MOBİL PWA & DEPO SAYIM     |
|   (C# WebView2 + Dahili Python)     |  |   (iOS Safari & Android Chrome) |
|   - Barkod / Karekod Okutma         |  |   - WebRTC Kamera & Flaş        |
|   - Bakanlık (BKST) Canlı Satış     |  |   - Şifresiz İmzalı QR Giriş    |
|   - Stok Karşılaştırma & Excel      |  |   - Çevrimdışı Çalışma (SW)     |
+-------------------------------------+  +---------------------------------+
```

- **Backend:** Python 3.11+ / Flask WSGI + Waitress yüksek eşzamanlılık sunucusu (`threads=64`, `connection_limit=1000`).
- **Masaüstü (Desktop):** C# Native WinForms + Microsoft WebView2 (`build_exe.ps1` ile derlenen `QR_Compare.exe` / `Calistir.exe`). Windows Job Object ile tüm alt işlemler tek süreç altında yönetilir.
- **Mobil & PWA:** Service Worker (`sw.js v3.9.0`) destekli, WebRTC kamera flaş (torch) kontrollü, çevrimdışı önbellekleme yeteneğine sahip Progressive Web App.
- **Veritabanı:** SQLite 3 WAL (Write-Ahead Logging) modunda, `temp_store=MEMORY` ve `cache_size=-8000` (8 MB hafif bellek tavanı) ile kilitlenmesiz eşzamanlı okuma/yazma.

---

## 2. Güvenlik ve Şifreleme Modeli

1. **Uçtan Uca Şifreleme (AES-256-CBC):**
   - Bakanlık kullanıcı adları ve şifreleri veritabanında ve ağ iletiminde `ENC:...` formatında şifrelenir.
   - Her şifreleme işlemi için `os.urandom(16)` ile benzersiz rastgele IV (Initialization Vector) üretilir.
   - Master anahtar kodun dışına çıkarılmıştır (`QR_MASTER_KEY` çevre değişkeni veya `data/.master_key`).
   - Şifreleme arızasında düz metin sızıntısı kesin olarak engellenmiştir.
2. **Kriptografik İmzalı Oturum Anahtarları:**
   - Personel mobil giriş anahtarları HMAC-SHA256 ile imzalanır (`qrm.{bayi_kodu}.{exp_ts}.{nonce}.{sig}`).
   - Dışarıdan sahte veya süresi geçmiş token ile sisteme sızılması imkansızdır.
3. **Yetkisiz API Uç Noktalarının Korunması:**
   - `/api/system/apply_update`, `/api/sync/pull`, `/api/sync/push`, `/api/sync/mobile_token` rotaları tam oturum ve kimlik doğrulamasına bağlanmıştır.
4. **Bakanlık SSL Doğrulaması:**
   - `bkst.tarbil.gov.tr` bağlantılarında `SSL_VERIFY = True` varsayılan olarak devrededir; MITM (ortadaki adam) saldırılarına karşı tam koruma sağlar.

---

## 3. Kurulum ve Çalıştırma

### Gereksinimler
- Windows 10/11 x64 veya Linux Server
- Python 3.10+ (Önerilen: Python 3.11)
- Microsoft Edge WebView2 Çalışma Zamanı (Windows için)

### Adım Adım Kurulum
```bash
# 1. Depoyu klonlayın veya dizine geçin
cd "<proje-klasoru>"

# 2. Gerekli kütüphaneleri yükleyin
pip install -r requirements.txt

# 3. Çevre değişkenlerini yapılandırın
copy .env.example .env

# 4. Sunucuyu başlatın
python app.py
```

### Masaüstü Exe Derleme
PowerShell üzerinden tek komutla C# WebView2 motorunu derleyin:
```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```
Çıktı olarak `QR_Compare.exe` ve `Calistir.exe` üretilir.

---

## 4. Mobil PWA ve Personel Girişi
- Bayi masaüstü uygulamasında **"Hızlı QR Giriş"** modalını açar.
- Oturum süresi seçilebilir: **1 Saat, 3 Saat, 12 Saat (Varsayılan), 24 Saat, 1 Hafta**.
- Üretilen bağlantı doğrudan canlı tünel adresi içerir (`https://...trycloudflare.com/mobile_login?token=...`).
- Personel kameradan okuttuğunda veya bağlantıya tıkladığında şifre girmeksizin depo sayım ekranına bağlanır.
- Bayi dilediği an **"🛑 Personel Oturumunu Kapat"** butonuna basarak personelin telefonundaki açık oturumu 1 saniyede sonlandırabilir.
- Sunucu Admin panelinde personel girişleri sarı **`[ 🏷️ Personel Girişi ]`** rozetiyle ayrıştırılır.

---

## 5. Senkronizasyon ve Çok Bayili Mimari
- Her bayi `bayi_kodu` altında tam veri izolasyonuna sahiptir.
- İstemci çevrimdışı iken yapılan okutmalar yerel veritabanında tutulur, internet geldiğinde otomatik olarak merkez sunucuya aktarılır (Two-Way Handshake).
- Onaysız veya lisansı askıya alınmış bayilerin senkronizasyon istekleri `403 Forbidden` ile reddedilir.

---

## 6. Mimari İyileştirme ve Refaktör Yol Haritası

Mevcut monolit yapının kurumsal mikro-servis / modüler standartlara taşınması için planlanan aşamalar:

| Faz | Kapsam | Durum |
| :--- | :--- | :--- |
| **Faz 1: Güvenlik & Kritik Yamalar** | Dinamik master key, rastgele IV, SSL_VERIFY, token imza doğrulaması, PWA Service Worker güncellemesi | ✅ Tamamlandı |
| **Faz 2: OOP & Modüler Blueprint** | `app.py` (235 satır) `blueprints/` (auth, admin, bkst, sync, stock, stats, mobile…) ve `services/` katmanlarına bölündü | ✅ Tamamlandı |
| **Faz 3: Veritabanı ve Ölçekleme** | SQLite yerine PostgreSQL desteği (SQLAlchemy / connection pool), `PRAGMA user_version` şema migrasyon motoru | ⏳ Planlandı |
| **Faz 4: Kalıcı Tünel & HA** | Geçici trycloudflare tünelleri yerine sabit kurumsal Cloudflare Named Tunnel veya doğrudan alan adı (SSL) | ⏳ Planlandı |

---

## 7. Dokümantasyon Haritası

| Dosya | Amaç | Tür |
| :--- | :--- | :--- |
| `GEMINI.md` | Proje anayasası: bağlayıcı kurallar | El yazımı |
| `README.md` | Genel bakış, kurulum, yol haritası | El yazımı |
| `docs/KURULUM.md` | Başka bilgisayara taşıma rehberi | El yazımı |
| `docs/DESIGN_SYSTEM.md` | Arayüz stil rehberi (Fluent / koyu tema) | El yazımı |
| `sunucu dosyaları/README_SUNUCU.md` | Merkez sunucu paketi kurulumu | El yazımı |
| `docs/architecture_map.md`, `docs/DOKUMAN_*.md`, `docs/PROJE_KODLARI_*.md` | Kod dökümleri ve harita | **Otomatik üretilir, elle düzenlenmez** |
