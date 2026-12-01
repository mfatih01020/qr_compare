# Sunucu Güncelleme Talimatı — v4.7.0

Sunucuya atılacak tek dosya: **`releases/qrcompare-server-v4.7.0.zip`** (22 MB, 235 dosya).
Paket veritabanı, anahtar (`.master_key`, `.flask_secret` vb.), `.env`, tünel adresi ve log içermez; sunucudaki `data/` klasörüne dokunmaz.

SHA-256: `127752e4215dcbede4045ba3cd789783b27e80692b2c5535061e2fa7839683c5`
(doğrulama: `Get-FileHash qrcompare-server-v4.7.0.zip -Algorithm SHA256`)

## Adımlar (sunucu cihazında)
1. `Sunucu_Kapat.bat` ile sunucuyu durdurun.
2. Yedek alın: `data\` klasörünü ve `*.db` dosyalarını bir yere kopyalayın.
3. Zip'in SHA-256 özetini yukarıdakiyle karşılaştırın.
4. Zip'i sunucunun kurulu olduğu klasöre çıkarın (var olan dosyaların üzerine yazın).
5. `Sunucu_Baslat.bat` ile başlatın. Açılışta veritabanı şeması otomatik güncellenir
   (çiftçi tablosu, silme kuyruğu benzersiz indeksi, mobil token `server_synced` kolonu).
6. Mevcut admin parolası korunur. Yalnızca hiç admin parolası olmayan YENİ kurulumda rastgele parola üretilir ve
   `data\ILK_ADMIN_SIFRESI.txt` dosyasına yazılır; girişten sonra parolayı değiştirip dosyayı silin.

## Bayi istemcileri (önemli)
Sunucu v4.7.0, bayi şifresini kanıtlamayan heartbeat ve mobil token isteklerini kabul etmez.
Eski istemciler (v4.6.x) güncellenene kadar: cihazları admin panelinde "aktif cihaz" olarak görünmeyebilir
ve yeni mobil QR girişleri sunucuya iletilemeyebilir. İstemcileri aynı sürüme güncelleyin
(`Guncelle.bat` veya `tools/build_release.py v4.7.0 client`).

## Alternatif: OTA (geliştirici bilgisayarından)
```powershell
$env:OTA_ADMIN_PASS = "<sunucu admin parolası>"   # kaynakta varsayılan parola kalmadı
python tools/ota_deploy.py
```
OTA yalnızca sabit bir dosya listesini gönderir; yeni dosya eklenen sürümlerde zip yöntemi önerilir.

## Mobil
`static/sw.js` önbellek adı `qr-compare-v4.7.0-tenant-security` oldu; telefonlar yeni sürümü ilk açılışta indirir.

## Çift ortam (PROD + DEV aynı sunucuda)
- PROD: `F:\BkstSunucu` (port 5000, canlı bayi) — DEV: `F:\BkstSunucu_DEV` (port 5001, test). Ayrı klasör = ayrı veritabanı, anahtar, `.env`, log, tünel.
- Yönetim (her klasörde kendi `Ortam.ps1` dosyası): `Ortam.ps1 Durum | Baslat | Durdur | Yeniden | Kur -Ortam DEV|PROD`. Yalnızca o klasörün süreçlerini yönetir.
- Geliştirici bilgisayarından aktarım: `powershell -ExecutionPolicy Bypass -File .	ools\sunucuya_aktar.ps1 -SunucuIP <IP>` (varsayılan hedef yalnızca DEV; PROD için `-Hedef PROD -ProdOnay`, PROD durdurulmuş olmalı).
- DEV, Firebase'de `server_info_staging.json` kullanır; canlı bayi yönlendirmesine (`server_info.json`) yazmaz.
- DEV'de gerçek bayi/Bakanlık (BKST) kimlik bilgisi girmeyin.
