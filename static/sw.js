// QR Compare - Offline First & Auto-Relay Service Worker (Cloudflare 1033 Auto-Healer)
const CACHE_NAME = 'qr-compare-v4.7.0-tenant-security';
const OFFLINE_URLS = [
    '/cikis',
    '/stok-esitleme',
    '/cikis-listesi',
    '/depo_stoklari',
    '/kullaniciya-satis',
    '/mobil_sayim',
    '/static/style.css',
    '/static/app.js',
    '/static/device_tracker.js',
    '/static/html5-qrcode.min.js',
    '/static/manifest.json',
    '/static/favicon.svg',
    '/static/favicon.png'
];

// Install: Temel arayüz dosyalarını önbelleğe al
self.addEventListener('install', event => {
    event.waitUntil(
        caches.open(CACHE_NAME).then(cache => {
            return cache.addAll(OFFLINE_URLS).catch(err => {
                console.warn('SW pre-cache notice:', err);
            });
        }).then(() => self.skipWaiting())
    );
});

// Activate: Eski önbellekleri temizle
self.addEventListener('activate', event => {
    event.waitUntil(
        caches.keys().then(keys => {
            return Promise.all(
                keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k))
            );
        }).then(() => self.clients.claim())
    );
});

function getOfflineHtml() {
    return `<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>Yeni Tünel Adresine Bağlanılıyor - QR Compare</title>
<style>
  body { margin: 0; padding: 0; background: #090d16; color: #f8fafc; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; display: flex; align-items: center; justify-content: center; min-height: 100vh; text-align: center; }
  .card { background: rgba(22, 28, 45, 0.95); border: 1px solid rgba(255, 255, 255, 0.12); border-radius: 20px; padding: 36px 28px; max-width: 440px; margin: 20px; box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.7); }
  .icon-wrap { width: 70px; height: 70px; margin: 0 auto 18px; background: rgba(56, 189, 248, 0.15); border: 2px solid rgba(56, 189, 248, 0.4); border-radius: 50%; display: flex; align-items: center; justify-content: center; color: #38bdf8; font-size: 30px; }
  .spinner { width: 36px; height: 36px; border: 3px solid rgba(255,255,255,0.1); border-top-color: #38bdf8; border-radius: 50%; animation: spin 1s infinite linear; margin: 0 auto 16px; }
  @keyframes spin { to { transform: rotate(360deg); } }
  h1 { font-size: 1.35rem; font-weight: 700; margin: 0 0 10px; color: #ffffff; }
  p { font-size: 0.9rem; line-height: 1.6; color: #94a3b8; margin: 0 0 20px; }
  .btn-live { display: inline-flex; align-items: center; justify-content: center; gap: 8px; background: linear-gradient(135deg, #4f46e5, #6366f1); color: #fff; border: none; padding: 12px 24px; font-size: 0.95rem; font-weight: 700; border-radius: 12px; cursor: pointer; text-decoration: none; width: 100%; box-sizing: border-box; box-shadow: 0 4px 15px rgba(79, 70, 229, 0.4); }
  .btn-retry { margin-top: 10px; background: rgba(255,255,255,0.08); border: 1px solid rgba(255,255,255,0.15); color: #cbd5e1; padding: 10px 20px; border-radius: 10px; font-size: 0.85rem; width: 100%; box-sizing: border-box; cursor: pointer; }
  .status-badge { background: rgba(56, 189, 248, 0.1); border: 1px solid rgba(56, 189, 248, 0.3); color: #38bdf8; padding: 6px 12px; border-radius: 8px; font-size: 0.8rem; margin-bottom: 16px; font-family: monospace; word-break: break-all; }
</style>
</head>
<body>
  <div class="card">
    <div class="icon-wrap">⚡</div>
    <div class="spinner" id="spin"></div>
    <h1 id="title">Canlı Sunucu Aranıyor...</h1>
    <p id="desc">Eski tünel adresi yenilendi. Güncel sunucu adresi sorgulanıyor ve otomatik yönlendiriliyorsunuz...</p>
    <div class="status-badge" id="live-url" style="display:none;"></div>
    <a href="#" class="btn-live" id="btn-go" style="display:none;">🚀 Güncel Adrese Bağlan</a>
    <button class="btn-retry" onclick="checkLiveServer()">🔄 Şimdi Yeniden Sorgula</button>
  </div>
  <script>
    const FB_RELAY = "https://qr-stok-64d79-default-rtdb.europe-west1.firebasedatabase.app/server_info.json";
    let retryTimer = null;

    function buildRedirectTarget(liveUrl) {
      try {
        const staffToken = localStorage.getItem('bkst_staff_token');
        const urlParams = new URLSearchParams(window.location.search);
        const tokParam = urlParams.get('token') || staffToken;
        const tokExp = tokParam ? parseInt(String(tokParam).split('.')[2], 10) : 0;
        const tokFresh = !!tokExp && (tokExp * 1000) > Date.now();
        if (tokParam && tokFresh && (window.location.pathname.includes('mobile') || window.location.pathname.includes('mobil') || staffToken)) {
          return liveUrl + "/mobile_login?token=" + encodeURIComponent(tokParam);
        }
      } catch (err) { console.debug("[sw] İşlem atlandı veya bildirim:", err); }
      const path = window.location.pathname.startsWith('/static') ? '/cikis' : window.location.pathname;
      return liveUrl + path + window.location.search;
    }

    function checkLiveServer() {
      if (retryTimer) { clearTimeout(retryTimer); retryTimer = null; }
      document.getElementById('spin').style.display = 'block';
      document.getElementById('title').textContent = "Canlı Sunucu Aranıyor...";
      fetch(FB_RELAY + "?ts=" + Date.now(), { cache: "no-store" })
        .then(r => r.json())
        .then(data => {
          if (data && data.status !== 'OFFLINE' && data.tunnel_url && data.tunnel_url.startsWith('http')) {
            let liveUrl = String(data.tunnel_url).trim();
            while (liveUrl.endsWith('/')) {
              liveUrl = liveUrl.slice(0, -1);
            }
            const target = buildRedirectTarget(liveUrl);

            if (window.location.origin === liveUrl) {
              document.getElementById('spin').style.display = 'none';
              document.getElementById('title').textContent = "Tünel Yenileniyor...";
              document.getElementById('desc').textContent = "Sunucu yeni tünel adresini hazırlıyor, birkaç saniye içinde otomatik bağlanacaksınız...";
              document.getElementById('live-url').textContent = liveUrl;
              document.getElementById('live-url').style.display = 'block';
              retryTimer = setTimeout(checkLiveServer, 3000);
              return;
            }

            document.getElementById('spin').style.display = 'none';
            document.getElementById('title').textContent = "Yeni Tünel Adresi Bulundu!";
            document.getElementById('desc').textContent = "Yeni canlı tünel adresine otomatik yönlendiriliyorsunuz...";
            document.getElementById('live-url').textContent = liveUrl;
            document.getElementById('live-url').style.display = 'block';
            document.getElementById('btn-go').href = target;
            document.getElementById('btn-go').style.display = 'inline-flex';
            setTimeout(() => {
              window.location.replace(target);
            }, 300);
          } else {
            document.getElementById('spin').style.display = 'none';
            document.getElementById('title').textContent = "Sunucu Tüneli Bekleniyor";
            document.getElementById('desc').textContent = "Sunucu şu an yeni tünel açıyor olabilir. Otomatik olarak tekrar kontrol ediliyor...";
            retryTimer = setTimeout(checkLiveServer, 3500);
          }
        })
        .catch(() => {
          document.getElementById('spin').style.display = 'none';
          document.getElementById('title').textContent = "Bağlantı Bekleniyor";
          document.getElementById('desc').textContent = "İnternet bağlantısı kontrol ediliyor, otomatik tekrar denenecek...";
          retryTimer = setTimeout(checkLiveServer, 4000);
        });
    }
    checkLiveServer();
  </script>
</body>
</html>`;
}

// Fetch: Ağ yoksa önbellekten sun & Cloudflare 1033/530 Hatasını Firebase ile otomatik onar
self.addEventListener('fetch', event => {
    const req = event.request;
    const url = new URL(req.url);

    // Farklı origin (Örn: Firebase Relay) isteklerine ASLA müdahale etme!
    if (url.origin !== self.location.origin) {
        return;
    }

    // Yerel makine veya yerel ağ üzerinden bağlanırken ASLA uzak tünele yönlendirme yapma!
    const isLocal = ['localhost', '127.0.0.1'].includes(url.hostname) || 
                    url.hostname.startsWith('192.168.') || 
                    url.hostname.startsWith('10.') || 
                    url.hostname.endsWith('.local');

    if (isLocal) {
        // Yerel makinede (localhost / 127.0.0.1) sayfa geçişlerini (navigate) ve AJAX isteklerini ASLA engelleme / ezme!
        // Doğrudan yerel web sunucusu yönetsin, böylece sahte 503 ve yükleme ekranı çıkmaz, donma olmaz.
        return;
    }

    // Dosya yüklemeleri (Excel, form-data, multipart): Service Worker araya girmemeli, doğrudan tarayıcı tarafından iletilmelidir.
    const ctHeader = (req.headers.get('content-type') || '').toLowerCase();
    if (ctHeader.includes('multipart') || url.pathname.includes('excel_yukle') || url.pathname.includes('upload') || url.pathname.includes('yukle')) {
        return;
    }

    // API istekleri: Cloudflare 530 / 1033 HTML hata sayfası dönerse JSON'a çevir ki Unexpected token '<' hatası çıkmasın!
    if (url.pathname.startsWith('/api/') || req.method !== 'GET') {
        event.respondWith(
            fetch(req)
                .then(response => {
                    const ct = (response.headers.get('content-type') || '').toLowerCase();
                    const isCfTunnelError = [530, 502, 503, 504, 521, 522, 524, 1033].includes(response.status);
                    if (isCfTunnelError || (url.pathname.startsWith('/api/') && ct.includes('text/html'))) {
                        return new Response(
                            JSON.stringify({
                                success: false,
                                offline: true,
                                tunnel_changed: isCfTunnelError,
                                error: isCfTunnelError
                                    ? 'Sunucu tünel adresi yenilendi, yeni adrese yönlendiriliyorsunuz...'
                                    : 'Oturum süresi doldu veya sunucu yanıtı yenileniyor.'
                            }),
                            {
                                status: isCfTunnelError ? 503 : response.status,
                                headers: { 'Content-Type': 'application/json; charset=utf-8' }
                            }
                        );
                    }
                    return response;
                })
                .catch(() => {
                    return new Response(
                        JSON.stringify({
                            success: false,
                            offline: true,
                            tunnel_changed: true,
                            error: 'Sunucu tünel bağlantısı yenileniyor...'
                        }),
                        {
                            status: 503,
                            headers: { 'Content-Type': 'application/json; charset=utf-8' }
                        }
                    );
                })
        );
        return;
    }

    // HTML ve Statik Dosyalar: Network First, Fallback to Cache / Firebase Relay
    event.respondWith(
        fetch(req)
            .then(async response => {
                // Cloudflare 1033 / 530 / 502 / 504 / 521 / 522 Tünel Hatası Yakalama
                if (response && [1033, 530, 502, 503, 504, 521, 522, 524].includes(response.status)) {
                    if (req.mode === 'navigate' || (req.headers.get('accept') || '').includes('text/html')) {
                        return new Response(getOfflineHtml(), {
                            status: 200,
                            headers: { 'Content-Type': 'text/html; charset=utf-8' }
                        });
                    }
                }
                // Token içeren giriş yönlendirmeleri ve APK indirmeleri ASLA önbelleğe alınmaz
                const noCache = url.pathname.startsWith('/mobile_login') || url.pathname.startsWith('/download/') || url.pathname.endsWith('.apk');
                if (response && response.status === 200 && !noCache) {
                    const clone = response.clone();
                    caches.open(CACHE_NAME)
                        .then(cache => cache.put(req, clone))
                        .catch(err => console.debug('SW cache put notice:', err));
                }
                return response;
            })
            .catch(async () => {
                // Tünel kapalı veya ağ hatası durumunda: önce önbellekteki sayfa (çevrimdışı sayım kuyruğu için), yoksa Firebase yönlendiricisi
                if (req.mode === 'navigate' || (req.headers.get('accept') || '').includes('text/html')) {
                    if (!url.pathname.startsWith('/mobile_login')) {
                        const cachedPage = await caches.match(req, { ignoreSearch: true });
                        if (cachedPage) return cachedPage;
                    }
                    return new Response(getOfflineHtml(), {
                        status: 200,
                        headers: { 'Content-Type': 'text/html; charset=utf-8' }
                    });
                }

                const cached = await caches.match(req);
                if (cached) return cached;

                return new Response('Çevrimdışı Mod Devrede', { status: 200, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
            })
    );
});

// Android Sistem Bildirimi Tıklama Yöneticisi
self.addEventListener('notificationclick', function(event) {
    event.notification.close();
    event.waitUntil(
        clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function(clientList) {
            for (let i = 0; i < clientList.length; i++) {
                let client = clientList[i];
                if (client.url && 'focus' in client) {
                    client.postMessage({ action: 'open_screen', screen: 'bildirimler', subtab: 'kabul' });
                    return client.focus();
                }
            }
            if (clients.openWindow) {
                return clients.openWindow('/#bildirimler');
            }
        })
    );
});
