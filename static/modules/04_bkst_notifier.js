/**
 * BÖLÜM 4: BAKANLIK (BKST) CANLI STOK TAKİP KARTI VE SAĞ ALT KÖŞE BİLDİRİM MOTORU
 * (04_bkst_notifier.js)
 * Uygulama ilk açıldığında tam ekran yükleme yerine sağ alt köşede bildirim çıkarır.
 */
(function initBkstNotifierModule() {
    'use strict';

    let _bkstPollInterval = null;
    let _lastStockToastTime = 0;

    function formatNumber(num) {
        if (!num && num !== 0) return '0';
        return Number(num).toLocaleString('tr-TR');
    }

    window.updateBkstFloatingWidget = function updateBkstFloatingWidget(opts) {
        const legacy = document.getElementById('bkst-floating-widget');
        if (legacy) legacy.remove();

        const { status, message, count, localCount, bkuCount, isUpdating, showToast, online } = opts || {};
        const rawCount = (typeof count === 'number') ? count : ((typeof localCount === 'number') ? localCount : parseInt(sessionStorage.getItem('bkst_last_count') || '0', 10));
        const displayCount = Math.max(0, isNaN(rawCount) ? 0 : rawCount);
        const effectiveBkuCount = (typeof bkuCount === 'number' && bkuCount > 0) ? bkuCount : parseInt(sessionStorage.getItem('bkst_bku_count') || '0', 10);
        sessionStorage.setItem('bkst_last_count', String(displayCount));
        if (effectiveBkuCount > 0) sessionStorage.setItem('bkst_bku_count', String(effectiveBkuCount));

        if (!showToast && !isUpdating) return;

        const formattedCount = formatNumber(displayCount);
        const formattedBku = formatNumber(effectiveBkuCount);

        if (isUpdating) {
            if (typeof window.showNetworkToast === 'function') {
                const metaInfo = displayCount > 0
                    ? `<i class="fa-solid fa-boxes-stacked"></i> <span>${formattedCount} ürün • ${formattedBku} rota kontrol ediliyor</span>`
                    : `<i class="fa-solid fa-satellite-dish"></i> <span>Bakanlık depo kayıtları sorgulanıyor • ${formattedBku} rota hazır</span>`;
                window.showNetworkToast(
                    message || 'Bakanlık stok ve karekod verileriniz arka planda eşitleniyor...',
                    'syncing',
                    8000,
                    {
                        id: 'bkst-status-toast',
                        title: 'Bakanlık Stok & Yol Haritası',
                        badgeText: 'EŞİTLENİYOR',
                        metaText: metaInfo,
                        forceStandardLayout: true
                    }
                );
            }
        } else if (showToast) {
            const isOnlineSynced = (online === true && displayCount > 0);
            window.showStockNotificationToast(displayCount, effectiveBkuCount, isOnlineSynced, true, status, message);
        }
    };

    window.toggleBkstWidget = function() {
        const t = document.getElementById('bkst-status-toast');
        if (t && typeof t._dismissToast === 'function') t._dismissToast();
        else if (t) t.remove();
    };

    window.showStockNotificationToast = function showStockNotificationToast(totalCount, bkuCount, isOnlineSuccess = false, force = false, statusStr = '', serverMsg = '', extraMeta = null) {
        const fetchingToast = document.getElementById('bkst-fetching-toast');
        if (fetchingToast) fetchingToast.remove();

        const now = Date.now();
        if (!force && (now - _lastStockToastTime < 4000)) return;
        _lastStockToastTime = now;

        const effectiveTotal = Math.max(0, Number(totalCount || 0));
        const effectiveBku = Number(bkuCount || sessionStorage.getItem('bkst_bku_count') || 908);
        const drugCount = Number(extraMeta?.drugCount || sessionStorage.getItem('bkst_drug_count') || 28);
        const isServerOnline = extraMeta?.serverOnline !== undefined ? Boolean(extraMeta.serverOnline) : (sessionStorage.getItem('bkst_server_online') === 'true');
        const bkuSource = extraMeta?.bkuSource || sessionStorage.getItem('bkst_bku_source') || (isServerOnline ? 'Merkez Sunucu' : 'Yerel Katalog');

        const formattedCount = effectiveTotal.toLocaleString('tr-TR');
        const formattedBku = effectiveBku.toLocaleString('tr-TR');

        if (typeof window.showNetworkToast !== 'function') return;

        const drugText = drugCount > 0 ? ` (<b>${drugCount} çeşit ilaç</b>)` : '';
        let metaHtml = '';
        if (isServerOnline) {
            metaHtml = `<i class="fa-solid fa-cloud-arrow-down" style="color:#34d399;"></i> <span>Merkez Sunucu: Depodaki <b>${drugCount} çeşit ilaca</b> ait <b>${formattedBku}</b> ruhsat/reçete rotası eşitlendi</span>`;
        } else {
            metaHtml = `<i class="fa-solid fa-database" style="color:#38bdf8;"></i> <span>Yerel Katalog: Depodaki <b>${drugCount} çeşit ilaca</b> ait <b>${formattedBku}</b> reçete/ruhsat rotası devrede </span>`;
        }

        if (isOnlineSuccess && effectiveTotal > 0) {
            if (typeof window.playStockChime === 'function') {
                window.playStockChime();
            }
            window.showNetworkToast(
                `Bakanlık'tan güncel stok verisi başarıyla çekildi: <b>${formattedCount} adet</b> depo ürünü${drugText} eşitlendi.`,
                'success',
                7000,
                {
                    id: 'bkst-status-toast',
                    title: 'Bakanlık Stok & Yol Haritası',
                    badgeText: 'BAKANLIK GÜNCEL',
                    metaText: metaHtml,
                    forceStandardLayout: true
                }
            );
            return;
        }

        if (effectiveTotal > 0) {
            window.showNetworkToast(
                `Bakanlık bağlantısı kurulamadı. Yerel depodaki <b>${formattedCount} adet</b> kayıtlı stok verisi${drugText} kullanılıyor.`,
                'warn',
                6000,
                {
                    id: 'bkst-status-toast',
                    title: 'Bakanlık Stok & Yol Haritası',
                    badgeText: 'YEREL STOK',
                    metaText: metaHtml,
                    forceStandardLayout: true
                }
            );
            return;
        }

        const zeroBody = (statusStr === 'error' && serverMsg)
            ? serverMsg
            : 'Bu bayiye ait Bakanlık depo stok kaydı bulunamadı (<b>0 ürün</b>).';
        window.showNetworkToast(
            zeroBody,
            'warn',
            6000,
            {
                id: 'bkst-status-toast',
                title: 'Bakanlık Stok & Yol Haritası',
                badgeText: 'STOK KAYDI YOK',
                metaText: `<i class="fa-solid fa-circle-info" style="color:#fbbf24;"></i> <span>Depoda kayıtlı ürün yok • Yerel Katalog hazır</span>`,
                forceStandardLayout: true
            }
        );
    };

    function showInitialFetchingToast() {
        const cachedCount = parseInt(sessionStorage.getItem('bkst_last_count') || '0', 10);
        const cachedBku = parseInt(sessionStorage.getItem('bkst_bku_count') || '0', 10);
        window.updateBkstFloatingWidget({
            status: 'syncing',
            message: 'Bakanlık stok ve karekod verileriniz arka planda eşitleniyor...',
            count: cachedCount,
            bkuCount: cachedBku,
            isUpdating: true,
            showToast: true
        });
    }

    function startBkstStatusPolling(notifyWhenDone = true) {
        if (_bkstPollInterval) clearInterval(_bkstPollInterval);
        let attempts = 0;

        _bkstPollInterval = setInterval(async () => {
            attempts++;
            try {
                const res = await (window.apiFetch || fetch)('/api/bkst/fetch_status', {
                    headers: { 'X-Requested-With': 'XMLHttpRequest' }
                });
                if (res.ok) {
                    const data = await res.json();
                    const fetchedCnt = Number(data.fetched_count || 0);
                    const localCnt = Number(data.local_count || 0);
                    const totalCount = fetchedCnt > 0 ? fetchedCnt : localCnt;
                    sessionStorage.setItem('bkst_last_count', String(totalCount));
                    const bkuCount = data.bku_routes_count || parseInt(sessionStorage.getItem('bkst_bku_count') || '908', 10);
                    const drugCount = data.bku_drug_count || parseInt(sessionStorage.getItem('bkst_drug_count') || '28', 10);
                    const bkuSource = data.bku_source || sessionStorage.getItem('bkst_bku_source') || 'Yerel Katalog';
                    const serverOnline = data.bku_server_online !== undefined ? Boolean(data.bku_server_online) : (sessionStorage.getItem('bkst_server_online') === 'true');

                    if (bkuCount > 0) sessionStorage.setItem('bkst_bku_count', String(bkuCount));
                    if (drugCount > 0) sessionStorage.setItem('bkst_drug_count', String(drugCount));
                    sessionStorage.setItem('bkst_bku_source', bkuSource);
                    sessionStorage.setItem('bkst_server_online', String(serverOnline));

                    if (data.running) {
                        if (notifyWhenDone) {
                            window.updateBkstFloatingWidget({
                                status: 'syncing',
                                message: data.message || 'Bakanlık verileri aktarılıyor...',
                                count: totalCount,
                                localCount: localCnt,
                                bkuCount: bkuCount,
                                isUpdating: true,
                                showToast: true
                            });
                        }
                    } else {
                        clearInterval(_bkstPollInterval);
                        _bkstPollInterval = null;

                        const isOnlineSuccess = (data.online === true && fetchedCnt > 0);
                        if (notifyWhenDone) {
                            window.showStockNotificationToast(totalCount, bkuCount, isOnlineSuccess, true, data.status, data.message, { drugCount, bkuSource, serverOnline });
                        }

                        if (typeof window.loadWarehouseStock === 'function') {
                            window.loadWarehouseStock();
                        }
                    }
                }
            } catch (err) {
                if (attempts > 35) {
                    clearInterval(_bkstPollInterval);
                    _bkstPollInterval = null;
                }
            }
        }, 1500);
    }

    window.triggerBkstLiveSync = async function(userTriggered = false) {
        if (userTriggered) {
            showInitialFetchingToast();
        }
        try {
            await (window.apiFetch || fetch)('/api/bkst/fetch_api', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-Requested-With': 'XMLHttpRequest'
                }
            });
            startBkstStatusPolling(true);
        } catch (e) {
            startBkstStatusPolling(true);
        }
    };

    window.initBkstLiveStockMonitor = async function initBkstLiveStockMonitor() {
        const curPath = window.location.pathname.toLowerCase();
        if (curPath === '/login' || curPath.startsWith('/admin')) return;

        const legacyLoader = document.getElementById('auto-sync-loader');
        if (legacyLoader) legacyLoader.style.display = 'none';
        const legacyWidget = document.getElementById('bkst-floating-widget');
        if (legacyWidget) legacyWidget.remove();

        const isExplicitSync = window.location.search.includes('force_sync=1') || window.location.search.includes('app_launch=1');
        if (isExplicitSync && window.history && typeof window.history.replaceState === 'function') {
            try {
                const urlObj = new URL(window.location.href);
                urlObj.searchParams.delete('force_sync');
                urlObj.searchParams.delete('app_launch');
                window.history.replaceState({}, document.title, urlObj.pathname + (urlObj.search || '') + (urlObj.hash || ''));
            } catch (e) {}
        }

        const isJustLoggedIn = sessionStorage.getItem('just_logged_in') === 'true' || localStorage.getItem('dealer_stock_sync_needed') === 'true';
        const toastRequired = sessionStorage.getItem('dealer_stock_toast_required') === 'true';
        // Bildirim sayfa açıldığında gösterilir

        sessionStorage.setItem('bkst_app_launch_notified', 'true');
        sessionStorage.removeItem('just_logged_in');
        sessionStorage.removeItem('dealer_stock_toast_required');
        localStorage.removeItem('dealer_stock_sync_needed');

        if (isExplicitSync || isJustLoggedIn) {
            sessionStorage.removeItem('bkst_last_count');
            showInitialFetchingToast();
            window.triggerBkstLiveSync(false);
            return;
        }

        const cachedBku = parseInt(sessionStorage.getItem('bkst_bku_count') || '0', 10);

        try {
            const res = await (window.apiFetch || fetch)('/api/bkst/fetch_status', {
                headers: { 'X-Requested-With': 'XMLHttpRequest' }
            });
            if (res.ok) {
                const data = await res.json();
                const fetchedCnt = Number(data.fetched_count || 0);
                const localCnt = Number(data.local_count || 0);
                const totalCount = fetchedCnt > 0 ? fetchedCnt : localCnt;
                sessionStorage.setItem('bkst_last_count', String(totalCount));
                const bkuCount = data.bku_routes_count || cachedBku;
                const drugCount = data.bku_drug_count || parseInt(sessionStorage.getItem('bkst_drug_count') || '28', 10);
                const bkuSource = data.bku_source || sessionStorage.getItem('bkst_bku_source') || 'Yerel Katalog';
                const serverOnline = data.bku_server_online !== undefined ? Boolean(data.bku_server_online) : (sessionStorage.getItem('bkst_server_online') === 'true');

                if (bkuCount > 0) sessionStorage.setItem('bkst_bku_count', String(bkuCount));
                if (drugCount > 0) sessionStorage.setItem('bkst_drug_count', String(drugCount));
                sessionStorage.setItem('bkst_bku_source', bkuSource);
                sessionStorage.setItem('bkst_server_online', String(serverOnline));

                if (data.running) {
                    showInitialFetchingToast();
                    startBkstStatusPolling(true);
                    return;
                }
                if (totalCount > 0) {
                    window.showStockNotificationToast(totalCount, bkuCount, true, true, data.status || 'done', data.message, { drugCount, bkuSource, serverOnline });
                } else if (data.status === 'idle') {
                    showInitialFetchingToast();
                    window.triggerBkstLiveSync(false);
                    return;
                } else {
                    window.showStockNotificationToast(totalCount, bkuCount, false, true, data.status, data.message, { drugCount, bkuSource, serverOnline });
                }
            }
        } catch (e) {}
    };
})();
