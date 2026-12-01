/**
 * BÖLÜM 3: MERKEZ SUNUCU & YEREL AĞ ROZETİ SENKRONİZASYON MODÜLÜ
 * (03_network_badge.js)
 * Bu modül tüm sayfalarda durum rozetini kırpışmasız ve tek merkezden yönetir.
 */
(function initNetworkBadgeModule() {
    'use strict';

    if (typeof window.updateSystemStatusPill !== 'function' || !window._deviceTrackerLoaded) {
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
                    pill.title = details || 'Merkez sunucuya erişilemiyor. Tüm işlemler yerel depoda güvenle saklanmaktadır.';
                } else if (isOnline === false) {
                    pill.classList.add('offline');
                    if (ind) ind.classList.add('offline');
                    if (icon) {
                        icon.className = 'fa-solid fa-wifi-slash net-icon';
                        icon.style.color = '#f87171';
                    }
                    if (textSpan) textSpan.textContent = statusText || 'Çevrimdışı (Bağlantı Yok)';
                    pill.title = details || 'İnternet bağlantısı kesik! Okutmalar yerel depodan eşleştirilerek güvenle kaydediliyor.';
                } else if (isOnline === 'fetching' || isOnline === 'checking') {
                    pill.classList.add('fetching');
                    if (ind) ind.classList.add('fetching');
                    if (icon) {
                        icon.className = 'fa-solid fa-spinner fa-spin net-icon';
                        icon.style.color = '#38bdf8';
                    }
                    if (textSpan) textSpan.textContent = statusText || 'Veriler Çekiliyor...';
                    pill.title = details || 'Bakanlık stok verileri güncelleniyor...';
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
                } catch (err) {}
            }
        };
    }

    window.triggerServerSync = async function() {
        const btn = document.getElementById('btn-sync-server') || document.getElementById('btn-sync-server-list');
        const origHtml = btn ? btn.innerHTML : '';
        if (btn) {
            btn.disabled = true;
            btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> İadeli Taahhütlü Doğrulanıyor...';
        }
        try {
            const res = await (window.apiFetch || fetch)('/api/sync/manual', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest' }
            });
            const data = await res.json();
            if (data.tunnel_active === false || data.offline) {
                const shortMsg = data.message || data.error || 'Kayıtlar yerel depoya kaydedildi. Tünel bağlantısı gelince sunucuya eşitlenecektir.';
                if (typeof window.showNetworkToast === 'function') window.showNetworkToast('ℹ️ ' + shortMsg, 'info');
                return;
            }
            if (data.success) {
                if (typeof window.showNetworkToast === 'function') window.showNetworkToast(data.message || '✅ Tüm kayıtlar başarıyla eşitlendi.', 'success');
                if (typeof loadRecent === 'function') loadRecent();
                if (typeof loadList === 'function') loadList();
                if (typeof loadRecentScans === 'function') loadRecentScans();
                if (typeof loadExitList === 'function') loadExitList();
                if (typeof window.loadWarehouseStock === 'function') window.loadWarehouseStock();
            } else {
                const errMsg = data.error || data.message || 'Kayıtlar yerel depoya kaydedildi. Tünel bağlantısı gelince sunucuya eşitlenecektir.';
                if (typeof window.showNetworkToast === 'function') window.showNetworkToast('ℹ️ ' + errMsg, 'info');
            }
        } catch (e) {
            const fallbackMsg = 'Kayıtlar yerel depoya kaydedildi. Tünel bağlantısı gelince sunucuya eşitlenecektir.';
            if (typeof window.showNetworkToast === 'function') window.showNetworkToast('ℹ️ ' + fallbackMsg, 'info');
        } finally {
            if (btn) {
                btn.disabled = false;
                btn.innerHTML = origHtml;
            }
        }
    };
})();
