/**
 * BKST QR-Compare - Otomatik Cihaz, Canlı Oturum Takip & Canlı Tünel Yönlendirme Motoru
 * Herhangi bir ayar gerektirmeden cihazı tanımlar, 15 saniyede bir merkezi sunucuya periyodik canlılık bildirir
 * ve Cloudflare tünel adresi değiştiğinde tarayıcıyı kesintisiz olarak yeni tünel adresine otomatik yönlendirir.
 */
(function() {
    'use strict';

    const FB_RELAY_URL = "https://qr-stok-64d79-default-rtdb.europe-west1.firebasedatabase.app/server_info.json";
    let _isCheckingTunnelRedirect = false;

    function getCookieValue(name) {
        const match = document.cookie.match(new RegExp('(^| )' + name + '=([^;]+)'));
        return match ? decodeURIComponent(match[2]) : '';
    }

    // Token süresi dolmuş mu? (qrm.{bayi}.{exp_ts}.{...}) - Süresi dolmuş token ile yönlendirme/yedekleme yapılmaz
    function isStaffTokenExpired(tok) {
        try {
            const exp = parseInt(String(tok || '').split('.')[2], 10);
            return !exp || (exp * 1000) <= Date.now();
        } catch (_) { return true; }
    }

    // Mobil personel girişi yapıldıysa token'ı localStorage'da yedekle (tünel değişiminde şifresiz otomatik geçiş için)
    try {
        const cookieStaffTok = getCookieValue('bkst_staff_token');
        if (cookieStaffTok && cookieStaffTok.startsWith('qrm.') && !isStaffTokenExpired(cookieStaffTok)) {
            localStorage.setItem('bkst_staff_token', cookieStaffTok);
        }
        const urlTok = new URLSearchParams(window.location.search).get('token');
        if (urlTok && urlTok.startsWith('qrm.') && !isStaffTokenExpired(urlTok)) {
            localStorage.setItem('bkst_staff_token', urlTok);
        }
    } catch (err) { console.debug("[device_tracker] İşlem atlandı veya bildirim:", err); }

    // 0. CANLI TÜNEL DEĞİŞİMİ TESPİTİ VE OTOMATİK YÖNLENDİRME (Tarayıcı Eski Tünelde Kalmasın)
    async function checkAndRedirectToNewTunnel() {
        if (_isCheckingTunnelRedirect) return;
        const host = window.location.hostname.toLowerCase();
        if (!host.endsWith('.trycloudflare.com')) return;

        _isCheckingTunnelRedirect = true;
        try {
            const r = await _origFetch(FB_RELAY_URL + "?ts=" + Date.now(), { cache: "no-store" });
            if (r && r.ok) {
                const data = await r.json();
                if (data && data.status !== 'OFFLINE' && data.tunnel_url && data.tunnel_url.startsWith('http')) {
                    let liveUrl = String(data.tunnel_url).trim();
                    while (liveUrl.endsWith('/')) liveUrl = liveUrl.slice(0, -1);

                    if (liveUrl && liveUrl !== window.location.origin) {
                        const staffTok = localStorage.getItem('bkst_staff_token') || getCookieValue('bkst_staff_token');
                        let targetUrl = liveUrl + window.location.pathname + window.location.search;
                        if (staffTok && staffTok.startsWith('qrm.') && !isStaffTokenExpired(staffTok) && window.location.pathname !== '/login' && !window.location.pathname.startsWith('/admin')) {
                            targetUrl = liveUrl + "/mobile_login?token=" + encodeURIComponent(staffTok);
                        }
                        console.log("🌐 Yeni canlı tünel algılandı, yönlendiriliyor:", targetUrl);
                        window.location.replace(targetUrl);
                        return;
                    }
                }
            }
        } catch (err) { console.debug("[device_tracker] İşlem atlandı veya bildirim:", err); } finally {
            setTimeout(() => { _isCheckingTunnelRedirect = false; }, 3000);
        }
    }

    // Küresel Fetch Koruması:
    // 1. Aynı origin'e giden POST/PUT/DELETE isteklerine X-Requested-With ekler (CSRF koruması).
    // 2. Cloudflare 530/1033 veya HTML hata sayfalarında "Unexpected token '<', <!DOCTYPE..." JSON hatasını önler ve yeni tünele yönlendirir.
    const _origFetch = window.fetch.bind(window);
    window.fetch = async function(input, init) {
        let urlStr = typeof input === 'string' ? input : (input && input.url ? input.url : String(input));
        const isSameOrigin = urlStr.startsWith('/') || urlStr.startsWith(window.location.origin);

        if (isSameOrigin) {
            init = init ? Object.assign({}, init) : {};
            const method = (init.method || (input && input.method) || 'GET').toUpperCase();
            const headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined) || {});
            if (['POST', 'PUT', 'DELETE'].includes(method) && !headers.has('X-Requested-With')) {
                headers.set('X-Requested-With', 'XMLHttpRequest');
            }
            const admTok = localStorage.getItem('bkst_admin_token') || getCookieValue('bkst_admin_token');
            if (admTok && !headers.has('X-Admin-Token')) {
                headers.set('X-Admin-Token', admTok);
            }
            init.headers = headers;
        }

        try {
            const response = await _origFetch(input, init);
            if (isSameOrigin && (urlStr.includes('/api/') || (init && init.headers))) {
                const isCfDead = [530, 502, 503, 504, 521, 522, 524, 1033].includes(response.status);
                const ct = (response.headers.get('content-type') || '').toLowerCase();
                if (isCfDead || (urlStr.includes('/api/') && ct.includes('text/html'))) {
                    if (isCfDead || window.location.hostname.endsWith('.trycloudflare.com')) {
                        checkAndRedirectToNewTunnel();
                    }
                    const safeJsonObj = {
                        success: false,
                        offline: isCfDead,
                        tunnel_changed: isCfDead,
                        unauthorized: response.status === 401 || response.status === 403,
                        error: isCfDead
                            ? 'Sunucu tünel adresi yenilendi, yeni canlı adrese yönlendiriliyorsunuz...'
                            : (response.status === 401 || response.status === 403
                                ? 'Oturum süreniz doldu veya yetkiniz sonlandırıldı. Lütfen yeniden giriş yapın.'
                                : 'Sunucu yanıtı şu an alınamadı, lütfen birkaç saniye sonra tekrar deneyin.')
                    };
                    response.json = async () => safeJsonObj;
                }
            }
            return response;
        } catch (netErr) {
            if (isSameOrigin && window.location.hostname.endsWith('.trycloudflare.com')) {
                checkAndRedirectToNewTunnel();
            }
            throw netErr;
        }
    };

    // 0.5. Tüm sayfalarda Service Worker (/sw.js) kaydını garanti altına al (Tünel düştüğünde çevrimdışı yönlendirici devreye girsin)
    if ('serviceWorker' in navigator) {
        try {
            const isLocalHost = ['localhost', '127.0.0.1'].includes(window.location.hostname);
            if (!isLocalHost) {
                navigator.serviceWorker.register('/sw.js?v=20261021_v432', { updateViaCache: 'none' }).then(reg => {
                    reg.update().catch(function(err) { console.debug("[device_tracker] Asenkron istek bildirimi:", err); });
                }).catch(function(err) { console.debug("[device_tracker] Asenkron istek bildirimi:", err); });
            }
        } catch (err) { console.debug("[device_tracker] İşlem atlandı veya bildirim:", err); }
    }

    // 0.8. TÜM SAYFALAR İÇİN TEK VE TUTARLI MERKEZ SUNUCU DURUM ROZETİ MOTORU
    window._deviceTrackerLoaded = true;
    window.updateSystemStatusPill = function(isOnline, statusText, details, pendingCount) {
        if (typeof pendingCount === 'number') {
            window._currentPendingSyncCount = pendingCount;
        }
        const pCount = window._currentPendingSyncCount || 0;
        const pills = document.querySelectorAll('.system-status-pill, #global-network-badge');

        pills.forEach(pill => {
            const ind = pill.querySelector('.status-indicator') || pill.querySelector('.net-pulse-dot');
            const textSpan = pill.querySelector('#network-status-text') || pill.querySelector('.net-text') || pill.querySelector('span:not(.status-indicator):not(.net-pulse-dot):not(.pending-count-pill)');
            const icon = pill.querySelector('.net-icon');
            const countSpan = pill.querySelector('#pending-sync-badge') || document.getElementById('pending-sync-badge');

            pill.classList.remove('offline', 'fetching', 'online', 'syncing', 'waiting-tunnel');
            if (ind) ind.classList.remove('online', 'offline', 'fetching', 'waiting-tunnel');

            if (isOnline === true) {
                pill.classList.add('online');
                if (ind) ind.classList.add('online');
                if (icon) {
                    icon.className = 'fa-solid fa-wifi net-icon';
                    icon.style.color = '#4ade80';
                }
                const defaultTxt = pCount > 0 ? `Merkez Sunucu Canlı (${pCount})` : 'Merkez Sunucu Canlı';
                if (textSpan) textSpan.textContent = statusText || defaultTxt;
                pill.title = details || 'Merkez sunucu ve internet bağlantısı aktif. Canlı senkronizasyon devrede.';
            } else if (isOnline === 'local') {
                pill.classList.add('waiting-tunnel');
                if (ind) ind.classList.add('waiting-tunnel');
                if (icon) {
                    icon.className = 'fa-solid fa-network-wired net-icon';
                    icon.style.color = '#fbbf24';
                }
                const waitingTxt = pCount > 0 ? `Merkez Sunucu Kapalı (${pCount} Yerelde)` : 'Merkez Sunucu Kapalı (Yerel Mod)';
                if (textSpan) textSpan.textContent = statusText || waitingTxt;
                pill.title = details || 'Merkez sunucuya ulaşılamıyor. İşlemler yerel veritabanında güvenle kaydediliyor.';
            } else if (isOnline === false) {
                pill.classList.add('offline');
                if (ind) ind.classList.add('offline');
                if (icon) {
                    icon.className = 'fa-solid fa-wifi-slash net-icon';
                    icon.style.color = '#f87171';
                }
                const offTxt = pCount > 0 ? `Çevrimdışı (${pCount} Yerelde)` : 'Çevrimdışı (Bağlantı Yok)';
                if (textSpan) textSpan.textContent = statusText || offTxt;
                pill.title = details || 'İnternet bağlantısı kesik! Okutmalar yerel depodan eşleştirilerek güvenle kaydediliyor.';
            } else if (isOnline === 'fetching' || isOnline === 'checking') {
                pill.classList.add('fetching');
                if (ind) ind.classList.add('fetching');
                if (icon) {
                    icon.className = 'fa-solid fa-circle-notch fa-spin net-icon';
                    icon.style.color = '#38bdf8';
                }
                if (textSpan) textSpan.textContent = statusText || 'Sunucu Kontrol Ediliyor...';
                pill.title = details || 'Sunucu bağlantı durumu sorgulanıyor...';
            }

            if (countSpan) {
                if (pCount > 0) {
                    countSpan.style.display = 'inline-block';
                    countSpan.textContent = `${pCount}`;
                } else {
                    countSpan.style.display = 'none';
                }
            }
        });

        if (isOnline !== 'fetching' && isOnline !== 'checking') {
            try {
                sessionStorage.setItem('bkst_net_pill_state', JSON.stringify({
                    isOnline: isOnline,
                    statusText: statusText || '',
                    details: details || '',
                    pendingCount: pCount,
                    ts: Date.now()
                }));
            } catch (err) { console.debug("[device_tracker] İşlem atlandı veya bildirim:", err); }
        }
    };

    function restoreCachedStatusPill() {
        try {
            const raw = sessionStorage.getItem('bkst_net_pill_state') || localStorage.getItem('bkst_net_pill_state');
            if (raw) {
                const st = JSON.parse(raw);
                if (st && (Date.now() - (st.ts || 0) < 600000)) { // 10 dakika boyunca oturum içi durumu koru
                    window.updateSystemStatusPill(st.isOnline, st.statusText, st.details, st.pendingCount);
                    return;
                }
            }
        } catch (err) { console.debug("[device_tracker] İşlem atlandı veya bildirim:", err); }
        window.updateSystemStatusPill('checking', 'Sunucu Kontrol Ediliyor...');
    }

    restoreCachedStatusPill();
    document.addEventListener('DOMContentLoaded', restoreCachedStatusPill);

    if (typeof window.handleNetworkBadgeClick !== 'function') {
        window.handleNetworkBadgeClick = function() {
            window.updateSystemStatusPill('checking', 'Eşitleniyor...');
            fetch('/api/sync/manual', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest' }
            }).then(r => r.json()).then(() => {
                fetchAndApplyNetworkStatus();
            }).catch(() => {
                fetchAndApplyNetworkStatus();
            });
        };
    }

    window._consecutiveNetFailCount = 0;
    async function fetchAndApplyNetworkStatus() {
        try {
            const res = await fetch('/api/system/network_status', {
                method: 'GET',
                headers: { 'X-Requested-With': 'XMLHttpRequest' },
                cache: 'no-store'
            });
            if (!res.ok) {
                window._consecutiveNetFailCount = (window._consecutiveNetFailCount || 0) + 1;
                if (window._consecutiveNetFailCount >= 3) {
                    window.updateSystemStatusPill(false, 'Çevrimdışı (Bağlantı Yok)');
                }
                return;
            }
            window._consecutiveNetFailCount = 0;
            const data = await res.json();
            const pCount = data.is_main_server ? 0 : (data.pending_sync_count || 0);

            const isCentralLive = Boolean(
                (data.server_connected && data.tunnel_active) ||
                (data.is_main_server && (data.tunnel_active || data.server_connected))
            );

            if (isCentralLive) {
                window._consecutiveCentralFails = 0;
                window.updateSystemStatusPill(true, pCount > 0 ? `Merkez Sunucu Canlı (${pCount})` : 'Merkez Sunucu Canlı', undefined, pCount);
            } else if (data.has_internet || navigator.onLine) {
                window._consecutiveCentralFails = (window._consecutiveCentralFails || 0) + 1;
                if (window._consecutiveCentralFails >= 2) {
                    window.updateSystemStatusPill('local', pCount > 0 ? `Merkez Sunucu Kapalı (${pCount} Yerelde)` : 'Merkez Sunucu Kapalı (Yerel Mod)', undefined, pCount);
                }
            } else {
                window._consecutiveNetFailCount = (window._consecutiveNetFailCount || 0) + 1;
                if (window._consecutiveNetFailCount >= 3) {
                    window.updateSystemStatusPill(false, pCount > 0 ? `Çevrimdışı (${pCount} Yerelde)` : 'Çevrimdışı (Bağlantı Yok)', undefined, pCount);
                }
            }
        } catch (e) {
            // Sayfa geçişinde browser tarafından abort edilen istekleri hata sayma!
            if (e && (e.name === 'AbortError' || (e.message && e.message.includes('abort')))) {
                return;
            }
            window._consecutiveNetFailCount = (window._consecutiveNetFailCount || 0) + 1;
            if (!navigator.onLine && window._consecutiveNetFailCount >= 3) {
                window.updateSystemStatusPill(false, 'Çevrimdışı (Bağlantı Yok)');
            } else if (window._consecutiveNetFailCount >= 3) {
                window.updateSystemStatusPill('local', 'Merkez Sunucu Kapalı (Yerel Mod)');
            }
        }
    }

    // 1. Giriş ekranındayken yalnızca tünel kontrolü yap, cihaz canlılığı gönderme
    const curPath = window.location.pathname.toLowerCase();
    if (curPath === '/login') {
        if (window.location.hostname.endsWith('.trycloudflare.com')) {
            setInterval(() => {
                _origFetch('/api/system/version', { cache: 'no-store' })
                    .then(r => { if ([530, 502, 503, 504, 521, 522].includes(r.status)) checkAndRedirectToNewTunnel(); })
                    .catch(() => checkAndRedirectToNewTunnel());
            }, 8000);
        }
        return; // Giriş ekranındayken aktif cihaz olarak kaydedilmez
    }

    // 2. Ortam & Platform Tespiti (Masaüstü Uygulama, Android Uygulama, Web Sitesi)
    function detectDeviceEnvironment() {
        const ua = navigator.userAgent || '';
        
        // Masaüstü Uygulaması (C# / WPF / WinForms WebView2 / Dedicated Launcher)
        const isDesktopApp = Boolean(
            (window.chrome && window.chrome.webview) ||
            ua.includes('WebView2') ||
            ua.includes('QR_COMPARE_DESKTOP') ||
            window._isQrDesktopApp === true
        );

        // Android Uygulaması (APK / Android WebView)
        const isAndroidApp = Boolean(
            window.Android ||
            window._isAndroidApk === true ||
            (ua.includes('Android') && (
                ua.includes('; wv') || 
                ua.includes('Version/') || 
                ua.includes('QR_Compare_APK') || 
                ua.includes('QRCompareApp')
            ))
        );

        // Mobil Web (Telefon veya Tablet Tarayıcısı)
        const isMobileWeb = Boolean(
            !isAndroidApp && !isDesktopApp &&
            (/Android|iPhone|iPad|iPod|Mobile/i.test(ua) || (navigator.maxTouchPoints > 1 && /Macintosh/i.test(ua)))
        );

        let typeText = "Web Sitesi (Masaüstü Tarayıcı)";
        let prefix = "web_";

        if (isDesktopApp) {
            typeText = "Masaüstü Uygulama (Windows PC)";
            prefix = "dsk_";
        } else if (isAndroidApp) {
            typeText = "Android Uygulama (Mobil)";
            prefix = "and_";
        } else if (isMobileWeb) {
            if (/iPhone|iPad|iPod/i.test(ua)) {
                typeText = "Web Sitesi (Mobil Safari)";
            } else if (/Android/i.test(ua)) {
                typeText = "Web Sitesi (Mobil Chrome)";
            } else {
                typeText = "Web Sitesi (Mobil Tarayıcı)";
            }
            prefix = "mob_";
        } else {
            let br = "Chrome";
            if (/Edg\//i.test(ua)) br = "Edge";
            else if (/Firefox\//i.test(ua)) br = "Firefox";
            else if (/Safari\//i.test(ua) && !/Chrome\//i.test(ua)) br = "Safari";
            else if (/OPR\//i.test(ua)) br = "Opera";
            typeText = `Web Sitesi (${br})`;
            prefix = "web_";
        }

        return {
            isDesktopApp,
            isAndroidApp,
            isMobileWeb,
            typeText,
            prefix
        };
    }

    // 2.1. Deterministik Donanım Parmak İzi (Hardware & Graphics Fingerprint)
    function generateDeviceFingerprint() {
        const env = detectDeviceEnvironment();
        const components = [];

        try {
            components.push(`screen:${screen.width}x${screen.height}x${screen.colorDepth}x${window.devicePixelRatio || 1}`);
        } catch (_) {}

        try {
            components.push(`cpu:${navigator.hardwareConcurrency || 4}`);
            components.push(`mem:${navigator.deviceMemory || 8}`);
            components.push(`touch:${navigator.maxTouchPoints || 0}`);
            components.push(`platform:${navigator.platform || ''}`);
            components.push(`tz:${Intl.DateTimeFormat().resolvedOptions().timeZone || ''}`);
        } catch (_) {}

        try {
            const canvas = document.createElement('canvas');
            const gl = canvas.getContext('webgl') || canvas.getContext('experimental-webgl');
            if (gl) {
                const debugInfo = gl.getExtension('WEBGL_debug_renderer_info');
                if (debugInfo) {
                    const vendor = gl.getParameter(debugInfo.UNMASKED_VENDOR_WEBGL) || '';
                    const renderer = gl.getParameter(debugInfo.UNMASKED_RENDERER_WEBGL) || '';
                    components.push(`gpu:${vendor}~${renderer}`);
                }
            }
        } catch (_) {}

        try {
            const c2d = document.createElement('canvas');
            c2d.width = 160;
            c2d.height = 40;
            const ctx = c2d.getContext('2d');
            if (ctx) {
                ctx.textBaseline = 'top';
                ctx.font = "14px 'Arial', sans-serif";
                ctx.fillStyle = "#f60";
                ctx.fillRect(125, 1, 62, 20);
                ctx.fillStyle = "#069";
                ctx.fillText("BKST-QR-2026", 2, 15);
                ctx.fillStyle = "rgba(102, 204, 0, 0.7)";
                ctx.fillText("BKST-QR-2026", 4, 17);
                components.push(`canvas:${c2d.toDataURL().slice(-50)}`);
            }
        } catch (_) {}

        const fullRaw = components.join('|');
        let h1 = 0x811c9dc5, h2 = 0x9e3779b9;
        for (let i = 0; i < fullRaw.length; i++) {
            const ch = fullRaw.charCodeAt(i);
            h1 = Math.imul(h1 ^ ch, 0x01000193);
            h2 = Math.imul(h2 ^ ch, 0x27d4eb2d);
        }
        const hex1 = (h1 >>> 0).toString(16).padStart(8, '0');
        const hex2 = (h2 >>> 0).toString(16).padStart(8, '0');
        
        return `${env.prefix}${hex1}${hex2}`;
    }

    // 2.2. Kalıcı Benzersiz Cihaz Kimliği (Deterministik & Değişmez)
    function getOrCreateDeviceId() {
        let devId = getCookieValue('bkst_device_id') || localStorage.getItem('bkst_device_id');
        if (!devId || devId.startsWith('dev_') || !devId.match(/^(dsk_|and_|mob_|web_)/)) {
            devId = generateDeviceFingerprint();
        }
        try {
            localStorage.setItem('bkst_device_id', devId);
            document.cookie = `bkst_device_id=${encodeURIComponent(devId)}; path=/; max-age=315360000; SameSite=Lax`;
        } catch (_) {}
        return devId;
    }

    // 3. Akıllı Cihaz Adı Tespiti
    function detectDeviceInfo() {
        let customName = localStorage.getItem('bkst_device_name');
        if (customName && customName.trim()) {
            return customName.trim();
        }
        const env = detectDeviceEnvironment();
        return env.typeText;
    }

    // 4. Aktif Sayfa Tespiti
    function getActivePageName() {
        const p = window.location.pathname.toLowerCase();
        if (p.includes('/admin')) return '👑 Yönetim Paneli';
        if (p.includes('/kullaniciya-satis')) return '🛒 Kullanıcıya Satış Ekranı';
        if (p.includes('/cikis_listesi') || p.includes('/cikis-listesi')) return '📋 Çıkış Listesi Ekranı';
        if (p.includes('/cikis')) return '📦 Çıkış İşlemleri (Barkod Okutma)';
        if (p.includes('/depo_stoklari') || p.includes('/depo-stoklari')) return '🏢 Depo Stokları Ekranı';
        if (p.includes('/depo_kabul')) return '📥 Depo Kabul Ekranı';
        if (p.includes('/istatistikler')) return '📊 İstatistikler Ekranı';
        return document.title || 'Uygulama Açık';
    }

    // 5. Periyodik Canlılık Sinyali Gönderimi (Heartbeat)
    let isSending = false;
    async function sendDeviceHeartbeat() {
        if (isSending || window._isLoggingOut) return;
        if (window.location.pathname.toLowerCase() === '/login') return;

        isSending = true;
        try {
            const _env = detectDeviceEnvironment();
            const payload = {
                cihaz_id: getOrCreateDeviceId(),
                cihaz_adi: detectDeviceInfo(),
                cihaz_turu: _env.typeText,
                aktif_sayfa: getActivePageName()
            };

            const res = await fetch('/api/system/heartbeat', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-Requested-With': 'XMLHttpRequest'
                },
                body: JSON.stringify(payload)
            });

            if (res.status === 401 || res.status === 403) {
                stopDeviceTimer();
                localStorage.removeItem('bkst_staff_token');
                document.cookie = 'bkst_staff_token=; path=/; max-age=0';
                document.cookie = 'bkst_dealer_remember=; path=/; max-age=0';
                document.cookie = 'session=; path=/; max-age=0';
                let redirectUrl = '/login?error=cihaz_oturum_kapatildi';
                try {
                    const errData = await res.json();
                    if (errData && errData.redirect) {
                        redirectUrl = errData.redirect;
                    }
                } catch (_) {}
                window.location.replace(redirectUrl);
                return;
            }

            if (res.ok) {
                const data = await res.json();
                if (data && data.tunnel_changed) {
                    checkAndRedirectToNewTunnel();
                    return;
                }
                if (data && (data.status === 'revoked' || data.unauthorized)) {
                    stopDeviceTimer();
                    localStorage.removeItem('bkst_staff_token');
                    document.cookie = 'bkst_staff_token=; path=/; max-age=0';
                    document.cookie = 'bkst_dealer_remember=; path=/; max-age=0';
                    document.cookie = 'session=; path=/; max-age=0';
                    window.location.replace(data.redirect || '/login?error=cihaz_oturum_kapatildi');
                    return;
                }
                if (data && (data.status === 'revoked' || data.unauthorized)) {
                    if (typeof window.updateSystemStatusPill === 'function') {
                        window.updateSystemStatusPill(false, 'Yetkisiz Oturum', data.message);
                    }
                } else if (data && data.running) {
                    if (typeof window.updateSystemStatusPill === 'function') {
                        window.updateSystemStatusPill('fetching', 'Veriler Çekiliyor...');
                    }
                } else {
                    // Doğru ve tutarlı ağ durumu için network_status denetleyicisini tetikle
                    fetchAndApplyNetworkStatus();
                }

                // SUNUCUDAN OTOMATİK GÜNCELLEME ALMA (SORGU SUALSİZ)
                if (data && data.exit_list_rev) {
                    const lastKnownRev = localStorage.getItem('bkst_last_exit_list_rev');
                    if (lastKnownRev !== data.exit_list_rev) {
                        localStorage.setItem('bkst_last_exit_list_rev', data.exit_list_rev);
                        const refreshUi = function() {
                            ['loadRecent', 'loadList', 'loadRecentScans', 'loadExitList'].forEach(function(fn) {
                                if (typeof window[fn] === 'function') { window[fn](); }
                            });
                            if (typeof window.loadWarehouseStock === 'function') { window.loadWarehouseStock(); }
                        };
                        refreshUi();
                    }
                }
            }
        } catch (_) {
            if (window.location.hostname.endsWith('.trycloudflare.com')) {
                checkAndRedirectToNewTunnel();
            }
        } finally {
            isSending = false;
        }
    }

    // İlk yüklemede ve periyodik canlılık bildirimi (mobilde 5 sn, masaüstünde 15 sn)
    let intervalTimer = null;
    const isMobileDevice = /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent);
    const heartbeatIntervalMs = isMobileDevice ? 5000 : 15000;

    function startDeviceTimer() {
        if (intervalTimer || window._isLoggingOut) return;
        intervalTimer = setInterval(sendDeviceHeartbeat, heartbeatIntervalMs);
    }

    function stopDeviceTimer() {
        if (intervalTimer) {
            clearInterval(intervalTimer);
            intervalTimer = null;
        }
    }
    window._stopDeviceTracker = stopDeviceTimer;

    let lastManualSyncTime = 0;
    try {
        lastManualSyncTime = parseInt(sessionStorage.getItem('bkst_last_manual_sync_ts') || '0', 10) || 0;
    } catch (_) {}

    function triggerThrottledSync() {
        if (curPath.startsWith('/admin') || curPath === '/login' || window._isLoggingOut) return;
        const now = Date.now();
        if (now - lastManualSyncTime < 60000) return;
        lastManualSyncTime = now;
        try { sessionStorage.setItem('bkst_last_manual_sync_ts', String(now)); } catch (_) {}
        fetch('/api/sync/manual', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest' }
        }).then(r => r.json()).then(syncRes => {
            if (syncRes && syncRes.success) {
                if (typeof loadRecent === 'function') loadRecent();
                if (typeof loadList === 'function') loadList();
                if (typeof loadRecentScans === 'function') loadRecentScans();
                if (typeof loadExitList === 'function') loadExitList();
                if (typeof window.loadWarehouseStock === 'function') window.loadWarehouseStock();
            }
        }).catch(function(err) { console.debug("[device_tracker] Asenkron istek bildirimi:", err); });
    }

    function onForegroundResume() {
        sendDeviceHeartbeat();
        startDeviceTimer();
    }

    sendDeviceHeartbeat();
    startDeviceTimer();

    // Uygulama yeni açıldığında sunucudaki silme/ekleme durumunu yerel ile uzlaştır
    setTimeout(function() {
        triggerThrottledSync();
    }, 2000);

    // Sekme arka plandayken CPU/RAM koruması için döngüyü durdur, geri dönüldüğünde anında eşitle
    document.addEventListener('visibilitychange', function() {
        if (document.hidden) {
            stopDeviceTimer();
        } else {
            onForegroundResume();
        }
    });

    // İnternet geri geldiğinde (online olduğunda) bekleyen verileri anında sunucuya senkronize et
    window.addEventListener('online', function() {
        sendDeviceHeartbeat();
        triggerThrottledSync();
    });

    // Sayfa içi link geçişlerinde cihazın yanlışlıkla OFFLINE işaretlenmesini ve sunucunun istek yağmuruna tutulmasını engelle
    document.addEventListener('click', function(e) {
        try {
            const a = e.target && e.target.closest ? e.target.closest('a[href]') : null;
            if (!a) return;
            const href = (a.getAttribute('href') || '').trim();
            if (!href || href.startsWith('#') || href.startsWith('javascript:')) return;
            if (href.includes('/logout') || href.includes('logout=1')) {
                window._isLoggingOut = true;
            } else {
                window._isInternalNavigation = true;
            }
        } catch (_) {}
    }, true);

    document.addEventListener('submit', function() {
        window._isInternalNavigation = true;
    }, true);

    // Kullanıcı uygulamayı/pencereyi kapattığı an sunucuya anında kapanış sinyali gönder (yalnızca gerçek kapanışta 1 kez)
    let _closeSignalSent = false;
    function notifyDeviceClosed() {
        if (_closeSignalSent || window._isInternalNavigation || window._isLoggingOut) return;
        _closeSignalSent = true;
        try {
            const devId = getOrCreateDeviceId();
            if (devId) {
                const payload = JSON.stringify({ cihaz_id: devId, clear_admin: true });
                const blob = new Blob([payload], { type: 'application/json' });
                navigator.sendBeacon('/api/system/cihaz_kapat', blob);
            }
        } catch (err) { console.debug("[device_tracker] İşlem atlandı veya bildirim:", err); }
    }
    window.addEventListener('pagehide', notifyDeviceClosed);

    window.bkstSetDeviceName = function(newName) {
        if (newName && newName.trim()) {
            localStorage.setItem('bkst_device_name', newName.trim());
            sendDeviceHeartbeat();
        }
    };
})();
