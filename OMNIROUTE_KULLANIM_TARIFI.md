# OmniRoute Ücretsiz Ajanlar — Kullanım Tarifi (yeni sohbet için)

OmniRoute, kullanıcının bilgisayarında çalışan yerel bir yönlendiricidir. Ücretsiz LLM kotalarını (Gemini, Groq, DuckDuckGo geçidi vb.) tek bir OpenAI uyumlu adresin arkasında toplar. Burada "ajan" demek: bu adrese küçük bir istek atıp cevabı almaktır.

## 1. Neyi nerede bulursun
| Ne | Yer |
|---|---|
| Sunucu adresi | `http://127.0.0.1:20128/v1/chat/completions` (yalnızca bu bilgisayar) |
| Sunucu programı | `%APPDATA%\npm\node_modules\omniroute` (`omniroute serve --no-open`) |
| Araç klasörü | `~/.omniroute-local/` (`C:\Users\fatih\.omniroute-local`) |
| API anahtarı | `~/.omniroute-local/api_anahtari.txt` — **ASLA yazdırma, sohbete yapıştırma.** Betikler kendisi okur |
| Panel şifresi | `dashboard_sifre.txt` — aynı şekilde gizli |
| Çıktılar | `~/.omniroute-local/ciktilar/` (`rust/`, `winsvc/`, `*.log`) |

## 2. Çalışıyor mu, kontrol et
```powershell
Test-NetConnection 127.0.0.1 -Port 20128 -WarningAction SilentlyContinue | Select-Object TcpTestSucceeded
```
`True` ise sunucu ayakta. Anahtarsız istek `401` döner, bu normaldir (anahtar zorunlu).

Çalışmıyorsa başlat (arka planda, pencere açmadan):
```powershell
Start-Process node -ArgumentList "$env:APPDATA\npm\node_modules\omniroute\bin\omniroute.mjs","serve","--no-open" -WindowStyle Hidden
```
Güvenlik: sunucu yalnızca `127.0.0.1` dinlemeli ve anahtar istemeli. Bunu değiştirme.

## 3. Bir ajana soru sor (Python)
```python
import sys, os
sys.path.insert(0, os.path.expanduser('~/.omniroute-local'))
from ajan import ask
cevap, saniye = ask("kod", "Rust: bir Vec<u32>'nin medyanını döndüren fonksiyon ve testleri")
print(cevap)
```
Komut satırından: `python -c "..."` yerine betik dosyası yaz; Windows'ta tırnak ve satır sonu sorun çıkarır.

## 4. Roller (`ajan.py` içindeki `ROLLER`)
| Rol | Model | Ne için |
|---|---|---|
| `kod` | gemini-3.1-flash-lite | kod ve test yazma (en çok kullanılan, iyi çalışıyor) |
| `groq120` | groq gpt-oss-120b | hızlı, güçlü; ikinci görüş |
| `kod2` | ddgw gemma | yedek kod ajanı |
| `gflash`, `gpro`, `glite` | Gemini ailesi | genel; `gpro` sık kota hatası verdi |
| `inceleme` | ddgw gpt-5.4-mini | küçük hata taraması (bulguları mutlaka doğrula) |
| `veri` | ddgw mistral-small | veri çıkarma, biçimlendirme |
| `groqqwen` | groq qwen | yedek |

Kota hatası (429/502/503) olursa `ask` kendisi 4, 10, 20 saniye bekleyip yeniden dener. Sürekli hata veriyorsa başka rol seç, ısrar etme.

## 5. Hazır işlem hatları
**Rust görevi (üret → test → hata geri besle, en fazla 4 tur):**
```powershell
python "$env:USERPROFILE\.omniroute-local\ajan_rust.py" ornek_ad "Rust: ... görev tanımı ..."
```
Tek satır döner: `GECTI ad tur=N <yol>` veya `KALDI ad ...`. Kod `ciktilar/rust/<ad>/src/lib.rs` içine yazılır. `GECTI` yalnızca "derlendi, kendi testleri ve clippy geçti" demektir; **doğru olduğunu veya projeye uygun olduğunu kanıtlamaz.**

Rol seçmek için: `$env:AJAN_ROL="groq120"` (varsayılan `kod`).

**Kuyruklar:** `ajan_kuyruk.py`, `ajan_kuyruk2.py`, `ajan_kuyruk3.py` — hazır görev listeleri, log `ciktilar/kuyruk*.log`. Arka planda çalıştır, bitmesini bekleme (`run_in_background`).
**Windows servis kataloğu taslağı:** `ajan_winsvc.py` (çıktı `ciktilar/winsvc/`, doğrulanmamış).

## 6. KESİN kurallar
1. **Yalnızca genel, hassas olmayan görevler.** SAMARITAN kaynak kodu, gerçek yollar, kullanıcı verisi, anahtar, kişisel bilgi ajana GİTMEZ (istekler üçüncü taraf servislere ulaşır).
2. Ajan çıktısı **doğrulanmamış taslaktır.** Projeye almadan önce derle, test et, clippy çalıştır, oku. Şu ana kadar hiçbir çıktı SAMARITAN'a alınmadı.
3. Testi gevşetme, hata yutma, `unwrap/expect/panic/unsafe` (üretim kodu) kabul edilmez.
4. Kota sınırlı: bir seferde çok sayıda paralel istek atma; kuyrukta görevler art arda çalışır.
5. Token tasarrufu: ajan çıktısının tamamını sohbete yapıştırma; yalnızca `GECTI/KALDI` satırına ve gerekirse hata özetine bak.
6. Anahtar dosyasını `cat`, `type`, `echo` ile yazdırma; betiğe okut.

## 7. Sorun giderme
| Belirti | Çözüm |
|---|---|
| Bağlantı reddedildi | Sunucu kapalı → bölüm 2'deki başlatma komutu |
| `401` | Anahtar yanlış/eksik; `api_anahtari.txt` dosyasını betik okuyor mu kontrol et |
| `429` sürekli | O sağlayıcının günlük kotası bitti → başka rol seç veya sonra dene |
| Çıktı boş / kod bloğu yok | Prompt'a "yalnızca tek bir ```rust bloğu döndür" ekle |
| Türkçe karakter bozuk | `PYTHONIOENCODING=utf-8` ve dosyaları `encoding='utf-8'` ile aç |

## 8. Bu tarifi okuyan sohbet için kısa özet
"Sunucu `127.0.0.1:20128`'de çalışıyor. `ajan.py` içindeki `ask(rol, istek)` ile sor. Rust görevi için `ajan_rust.py`. Yalnızca genel görev ver, çıktıyı doğrulamadan kullanma, anahtarı asla yazdırma."
