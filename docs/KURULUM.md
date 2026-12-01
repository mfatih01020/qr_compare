# QR Stok Yönetim Sistemi — Kurulum Rehberi

## Başka Bir Bilgisayara Taşıma

### Adım 1 — Klasörü kopyala
`asım iş` klasörünün tamamını diğer bilgisayara kopyalayın. Şunlar bulunmalıdır:

| Öğe | Not |
| :--- | :--- |
| `app.py`, `launcher.py` | Uygulama giriş noktaları |
| `blueprints/`, `core/`, `services/` | Uygulama kodu |
| `templates/`, `static/` | Arayüz |
| `requirements.txt` | Bağımlılıklar |
| `Kurulum.bat`, `Calistir.bat` | Kurulum ve çalıştırma |
| `bkst_depo_verileri.xlsx` | Varsa |

### Adım 2 — Python kur (bir kez)
1. https://www.python.org/downloads/ adresinden güncel Python'u indirin.
2. Kurulumda **"Add Python to PATH"** kutusunu mutlaka işaretleyin.

### Adım 3 — Çalıştır
`Calistir.bat` dosyasına çift tıklayın.
- İlk açılışta gerekli paketler otomatik kurulur (internet gerekir).
- Sonraki açılışlar doğrudan çalışır; tarayıcı otomatik açılır.

---

## Sık Sorulan Sorular

| Sorun | Çözüm |
| :--- | :--- |
| Python bulunamadı hatası | Python'un "Add to PATH" ile kurulduğundan emin olun; bilgisayarı yeniden başlatın. |
| Tarayıcı açılmıyor | Elle `http://localhost:5000` adresine gidin. |
| İnternet yoksa? | Paketler daha önce kurulduysa çalışır; yalnızca ilk kurulum için internet gerekir. |
