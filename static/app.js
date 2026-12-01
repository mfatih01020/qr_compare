function formatBkstDate(raw) {
    if (!raw || raw === '-') return '-';
    if (typeof raw === 'string') {
        const m = raw.match(/\/Date\((\d+)\)\//);
        if (m) {
            const d = new Date(parseInt(m[1], 10));
            const day = String(d.getDate()).padStart(2, '0');
            const month = String(d.getMonth() + 1).padStart(2, '0');
            const year = d.getFullYear();
            const hours = String(d.getHours()).padStart(2, '0');
            const mins = String(d.getMinutes()).padStart(2, '0');
            return `${day}.${month}.${year} ${hours}:${mins}`;
        }
        if (raw.includes('T')) {
            const d = new Date(raw);
            if (!isNaN(d.getTime())) {
                const day = String(d.getDate()).padStart(2, '0');
                const month = String(d.getMonth() + 1).padStart(2, '0');
                const year = d.getFullYear();
                const hours = String(d.getHours()).padStart(2, '0');
                const mins = String(d.getMinutes()).padStart(2, '0');
                return `${day}.${month}.${year} ${hours}:${mins}`;
            }
        }
    }
    return String(raw);
}
window.formatBkstDate = formatBkstDate;

// 🎨 DİNAMİK ARAYÜZ TEMASI MOTORU (SAF SİYAH, KONTRAST, NEON)
window.APP_THEME_OPTIONS = ['dark_neon', 'deep_black', 'emerald_nature', 'contrast', 'light'];
window.applyAppTheme = function(theme) {
    if (!theme) return;
    // Eski/bilinmeyen tema adları (ör. 'resmi', 'dark') varsayılan temaya çevrilir
    const t = window.APP_THEME_OPTIONS.indexOf(theme) >= 0 ? theme : 'dark_neon';
    document.documentElement.setAttribute('data-theme', t);
    try {
        localStorage.setItem('app_theme', t);
    } catch (_) {}
};
try {
    const _st = localStorage.getItem('app_theme');
    if (_st) window.applyAppTheme(_st);
} catch (_) {}
// Sunucudaki kayıtlı tema tek doğru kaynaktır: yeni cihaz/tarayıcı ve tüm sayfalar aynı temayı kullanır
(function syncThemeFromServer() {
    try {
        fetch('/api/system/theme', { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
            .then(r => (r.ok ? r.json() : null))
            .then(d => {
                if (d && d.success && d.authenticated && d.tema_rengi && d.tema_rengi !== document.documentElement.getAttribute('data-theme')) {
                    window.applyAppTheme(d.tema_rengi);
                }
            })
            .catch(() => {});
    } catch (_) {}
})();

// ===
// 🌟 EVRENSEL MODERN MODAL & DİYALOG SİSTEMİ (QR COMPARE)
// Tarayıcının "127.0.0.1:5000 şunu diyor:" pop-up'ını engeller ve şık QR Compare modalını açar
// ==============================================================================
function _qrEscapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

window.showQRModal = function(options) {
    return new Promise((resolve) => {
        let {
            title = 'QR Compare',
            message = '',
            icon = null,
            iconColor = null,
            confirmText = 'Tamam',
            cancelText = null,
            isDanger = false
        } = options || {};

        const msgStr = String(message || '');

        if (!icon) {
            const lower = msgStr.toLowerCase();
            if (lower.includes('hata') || lower.includes('başarısız') || lower.includes('error') || msgStr.includes('❌') || msgStr.includes('⛔')) {
                icon = 'fa-solid fa-circle-xmark';
                iconColor = '#ef4444';
                if (title === 'QR Compare') title = 'QR Compare — Hata';
            } else if (lower.includes('uyarı') || lower.includes('dikkat') || lower.includes('zaten') || msgStr.includes('⚠️')) {
                icon = 'fa-solid fa-triangle-exclamation';
                iconColor = '#f59e0b';
                if (title === 'QR Compare') title = 'QR Compare — Bilgi / Uyarı';
            } else if (lower.includes('başar') || msgStr.includes('✅') || msgStr.includes('🎉') || msgStr.includes('✓')) {
                icon = 'fa-solid fa-circle-check';
                iconColor = '#10b981';
                if (title === 'QR Compare') title = 'QR Compare — Başarılı';
            } else {
                icon = 'fa-solid fa-circle-info';
                iconColor = '#38bdf8';
            }
        }

        let modalEl = document.getElementById('qr-compare-app-dialog');
        if (!modalEl) {
            modalEl = document.createElement('div');
            modalEl.id = 'qr-compare-app-dialog';
            modalEl.style.cssText = `
                position: fixed; top: 0; left: 0; width: 100vw; height: 100vh;
                background: rgba(4, 7, 15, 0.78); backdrop-filter: blur(8px);
                z-index: 9999999; display: flex; align-items: center; justify-content: center;
                font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
            `;
            (document.body || document.documentElement).appendChild(modalEl);
        }

        const cancelBtnHtml = cancelText ? `
            <button id="qr-dialog-cancel" type="button" style="
                flex: 1; padding: 11px 18px; border-radius: 10px; background: rgba(255,255,255,0.08);
                color: #94a3b8; border: 1px solid rgba(255,255,255,0.14); font-weight: 600;
                font-size: 0.92rem; cursor: pointer; transition: background 0.15s;
            ">${_qrEscapeHtml(cancelText)}</button>
        ` : '';

        const confirmBtnBg = isDanger ? 'linear-gradient(135deg, #ef4444, #dc2626)' : 'linear-gradient(135deg, #10b981, #059669)';

        modalEl.innerHTML = `
            <div style="
                background: #0f172a; border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 18px; width: 92%; max-width: 440px; padding: 24px;
                box-shadow: 0 25px 60px -12px rgba(0, 0, 0, 0.9), 0 0 0 1px rgba(255, 255, 255, 0.1);
                color: #f8fafc;
            ">
                <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 16px; border-bottom: 1px solid rgba(255,255,255,0.08); padding-bottom: 12px;">
                    <div style="width: 38px; height: 38px; border-radius: 10px; background: rgba(255,255,255,0.05); display: flex; align-items: center; justify-content: center; color: ${iconColor}; font-size: 1.25rem;">
                        <i class="${icon}"></i>
                    </div>
                    <div>
                        <h3 style="margin: 0; font-size: 1.12rem; font-weight: 700; color: #fff; letter-spacing: -0.3px;">${_qrEscapeHtml(title)}</h3>
                        <span style="font-size: 0.76rem; color: #64748b; font-weight: 500;">Akıllı İlaç & Stok Yönetim Sistemi</span>
                    </div>
                </div>
                <div style="font-size: 0.93rem; line-height: 1.6; color: #cbd5e1; margin-bottom: 22px; white-space: pre-wrap; word-break: break-word; max-height: 55vh; overflow-y: auto;">${_qrEscapeHtml(msgStr)}</div>
                <div style="display: flex; gap: 10px; justify-content: flex-end;">
                    ${cancelBtnHtml}
                    <button id="qr-dialog-confirm" type="button" style="
                        flex: 1; padding: 11px 20px; border-radius: 10px; background: ${confirmBtnBg};
                        color: #fff; border: none; font-weight: 700; font-size: 0.92rem;
                        cursor: pointer; box-shadow: 0 4px 14px rgba(16,185,129,0.35); transition: opacity 0.15s;
                    ">${_qrEscapeHtml(confirmText)}</button>
                </div>
            </div>
        `;

        modalEl.style.display = 'flex';

        const btnConfirm = document.getElementById('qr-dialog-confirm');
        const btnCancel = document.getElementById('qr-dialog-cancel');

        function cleanupAndClose(result) {
            modalEl.style.display = 'none';
            document.removeEventListener('keydown', handleKeyDown);
            resolve(result);
        }

        function handleKeyDown(e) {
            if (e.key === 'Escape') {
                cleanupAndClose(false);
            } else if (e.key === 'Enter') {
                cleanupAndClose(true);
            }
        }

        document.addEventListener('keydown', handleKeyDown);

        if (btnConfirm) {
            setTimeout(() => { try { btnConfirm.focus(); } catch (_) {} }, 50);
            btnConfirm.onclick = () => cleanupAndClose(true);
        }
        if (btnCancel) {
            btnCancel.onclick = () => cleanupAndClose(false);
        }

        modalEl.onclick = (e) => {
            if (e.target === modalEl) cleanupAndClose(false);
        };
    });
};

window.qrAlert = function(message, title = 'QR Compare') {
    return window.showQRModal({
        title: title,
        message: message,
        confirmText: 'Tamam'
    });
};

window.qrConfirm = function(message, title = 'QR Compare', isDanger = false) {
    return window.showQRModal({
        title: title,
        message: message,
        icon: isDanger ? 'fa-solid fa-triangle-exclamation' : 'fa-solid fa-circle-question',
        iconColor: isDanger ? '#ef4444' : '#38bdf8',
        confirmText: 'Evet, Onaylıyorum',
        cancelText: 'Vazgeç',
        isDanger: isDanger
    });
};

// 🛡️ EVRENSEL MONKEY-PATCH: Tarayıcının "127.0.0.1:5000 şunu diyor:" pop-up'ını engeller, şık QR Compare modalını açar
window.alert = function(message) {
    window.qrAlert(message, 'QR Compare');
};


// ── QR COMPARE APP.JS ──────────────────────────────────────────────────────
console.log("QR Compare app.js loading...");

var _bkstPollInterval = null;

// 🛡️ ÇEVRİMDIŞI ÇALIŞMA GARANTİSİ (DİNOZOR OYUNUNU ENGELLEYEN SERVICE WORKER)
if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
        const isLocalHost = ['localhost', '127.0.0.1'].includes(window.location.hostname);
        if (isLocalHost) {
            navigator.serviceWorker.getRegistrations().then(regs => {
                for (let r of regs) r.unregister();
            }).catch(() => {});
            return;
        }
        navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function(err) { console.debug("[app] Asenkron istek bildirimi:", err); });
    });
}

// Global HTML & Attribute Escaping Helpers
window.esc = function(str) {
    return String(str || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
};

window.escAttr = function(str) {
    return String(str || '')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
};

function showServerConnectionErrorModal(force) {
    const isLocalhost = window.location.hostname === '127.0.0.1' || window.location.hostname === 'localhost';
    if (isLocalhost && !force) {
        console.warn("[app] Yerel sunucu (localhost) üzerinde ağ kesintisi uyarısı bastırıldı.");
        return;
    }
    if (document.getElementById('server-conn-error-modal')) return;
    const modal = document.createElement('div');
    modal.id = 'server-conn-error-modal';
    modal.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(15,23,42,0.85);backdrop-filter:blur(8px);z-index:999999;display:flex;align-items:center;justify-content:center;padding:20px;';
    modal.innerHTML = `
        <div style="background:#1e293b;border:1px solid rgba(255,255,255,0.15);border-radius:20px;padding:36px;max-width:440px;width:100%;text-align:center;box-shadow:0 25px 50px -12px rgba(0,0,0,0.7);color:#f8fafc;font-family:system-ui, -apple-system, sans-serif;">
            <div style="width:68px;height:68px;margin:0 auto 16px;background:rgba(239,68,68,0.15);border:2px solid rgba(239,68,68,0.4);border-radius:50%;display:flex;align-items:center;justify-content:center;color:#f87171;font-size:32px;">⚠️</div>
            <h2 style="font-size:1.35rem;font-weight:700;margin:0 0 12px;color:#ffffff;">Sunucu Bağlantısı Kesildi</h2>
            <p style="font-size:0.92rem;color:#94a3b8;line-height:1.6;margin:0 0 24px;">Merkez sunucuya ulaşılamıyor veya internet bağlantınız kesildi.<br>Lütfen sunucunun açık olduğunu ve internetinizi kontrol edip uygulamayı yeniden başlatınız veya tekrar deneyiniz.</p>
            <div style="display:flex;gap:12px;justify-content:center;">
                <button onclick="location.reload()" style="background:linear-gradient(135deg,#0284c7,#0369a1);color:#fff;border:none;padding:12px 24px;border-radius:12px;font-weight:600;font-size:0.95rem;cursor:pointer;display:inline-flex;align-items:center;gap:6px;">🔄 Tekrar Dene / Yenile</button>
                <button onclick="document.getElementById('server-conn-error-modal').remove()" style="background:transparent;color:#94a3b8;border:1px solid #475569;padding:12px 18px;border-radius:12px;font-weight:500;font-size:0.95rem;cursor:pointer;">Kapat</button>
            </div>
            <div style="margin-top:16px;font-size:0.8rem;color:#64748b;">Hata: Ağ Bağlantı Kesintisi &bull; QR Compare</div>
        </div>
    `;
    document.body.appendChild(modal);
}
window.showServerConnectionErrorModal = showServerConnectionErrorModal;

// 🔔 Global Sesli Bildirim Sentezleyicisi (Web Audio API - harici dosya gerektirmez)
function playStockChime() {
    try {
        const AudioContext = window.AudioContext || window.webkitAudioContext;
        if (!AudioContext) return;
        const ctx = new AudioContext();
        if (ctx.state === 'suspended') {
            ctx.resume();
        }
        const now = ctx.currentTime;
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(587.33, now); // D5
        osc.frequency.exponentialRampToValueAtTime(880.00, now + 0.14); // A5
        gain.gain.setValueAtTime(0.09, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.65);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now);
        osc.stop(now + 0.65);
    } catch (e) {
        // Sessiz ortam / ses engeli
    }
}
window.playStockChime = playStockChime;

// 🔔 Global Tek Tip Sağ Alt Bildirim Motoru (Aşağıdan Yukarı Sıralanır, Kapanınca Aşağı Kayar, In-Place Güncellenir)
window._lastToastMsgTimes = window._lastToastMsgTimes || {};
window.showNetworkToast = function showNetworkToast(msg, type = 'info', duration = 3200, options = {}) {
    options = options || {};
    const toastId = options.id || '';

    // Aynı mesajın 1.2 saniye içinde tekrar tekrar tetiklenmesini önle (deduplication)
    const now = Date.now();
    const cleanKey = (toastId ? toastId + '::' : '') + String(msg || '').trim();
    if (!options.forceShow && window._lastToastMsgTimes[cleanKey] && (now - window._lastToastMsgTimes[cleanKey] < 1200)) {
        return null;
    }
    window._lastToastMsgTimes[cleanKey] = now;

    // Kullanıcı bu oturumda bildirimi çarpıdan bilerek kapattıysa ve zorunlu gösterim değilse tekrar açma
    if (toastId && !options.forceShow && sessionStorage.getItem('dismissed_' + toastId) === 'true') {
        return null;
    }

    // Eski kalıcı bkst-floating-widget varsa kaldır (çakışmayı önle)
    const legacyWidget = document.getElementById('bkst-floating-widget');
    if (legacyWidget) legacyWidget.remove();

    let container = document.getElementById('network-toast-container');
    if (!container) {
        container = document.createElement('div');
        container.id = 'network-toast-container';
        document.body.appendChild(container);
    }
    // En aşağıdan başlayıp yukarı doğru çıkması için column-reverse kullanılır
    container.style.cssText = 'position:fixed !important; bottom:20px !important; right:20px !important; z-index:99999999 !important; display:flex !important; flex-direction:column-reverse !important; align-items:flex-end !important; gap:8px !important; pointer-events:none !important; width:auto !important; max-width:calc(100vw - 32px) !important;';

    if (!document.getElementById('toast-anim-keyframes')) {
        const style = document.createElement('style');
        style.id = 'toast-anim-keyframes';
        style.textContent = `
            @keyframes toastSlideInUp {
                from { opacity: 0; transform: translateY(18px) scale(0.96); }
                to { opacity: 1; transform: translateY(0) scale(1); }
            }
            @keyframes toastProgressShrink {
                from { width: 100%; }
                to { width: 0%; }
            }
        `;
        document.head.appendChild(style);
    }

    const themeMap = {
        success: {
            accent: '#10b981',
            iconBg: 'rgba(16, 185, 129, 0.16)',
            iconBorder: 'rgba(52, 211, 153, 0.35)',
            iconColor: '#34d399',
            iconClass: 'fa-solid fa-circle-check',
            defaultTitle: 'İşlem Tamamlandı'
        },
        syncing: {
            accent: '#38bdf8',
            iconBg: 'rgba(14, 165, 233, 0.16)',
            iconBorder: 'rgba(56, 189, 248, 0.35)',
            iconColor: '#38bdf8',
            iconClass: 'fa-solid fa-arrows-rotate fa-spin',
            defaultTitle: 'Bakanlık Stok & Yol Haritası'
        },
        info: {
            accent: '#38bdf8',
            iconBg: 'rgba(14, 165, 233, 0.16)',
            iconBorder: 'rgba(56, 189, 248, 0.35)',
            iconColor: '#38bdf8',
            iconClass: 'fa-solid fa-circle-info',
            defaultTitle: 'Sistem Bildirimi'
        },
        warn: {
            accent: '#f59e0b',
            iconBg: 'rgba(245, 158, 11, 0.16)',
            iconBorder: 'rgba(251, 191, 36, 0.35)',
            iconColor: '#fbbf24',
            iconClass: 'fa-solid fa-triangle-exclamation',
            defaultTitle: 'Bağlantı & Sistem Uyarısı'
        },
        error: {
            accent: '#ef4444',
            iconBg: 'rgba(239, 68, 68, 0.16)',
            iconBorder: 'rgba(248, 113, 113, 0.35)',
            iconColor: '#f87171',
            iconClass: 'fa-solid fa-circle-exclamation',
            defaultTitle: 'Hata Bildirimi'
        }
    };

    const tConf = themeMap[type] || themeMap.info;
    const effectiveDuration = (typeof duration === 'number' && duration > 0) ? duration : 3200;

    // Düz metin başındaki emojiyi temizleyip tek tip ikonlu yapıya dönüştür
    let titleText = options.title || tConf.defaultTitle;
    let bodyContent = String(msg || '').trim();
    const isRawHtml = bodyContent.startsWith('<div') || bodyContent.includes('style=');
    if (!isRawHtml) {
        bodyContent = bodyContent.replace(/^([✅🟢⚠️ℹ️🔄⏳❌🏛️]+\s*)/u, '');
    }

    function buildInnerContentHtml() {
        if (isRawHtml && !options.forceStandardLayout) {
            return bodyContent;
        }
        const badgeHtml = options.badgeText
            ? `<span style="font-size:0.68rem; font-weight:700; background:${tConf.iconBg}; color:${tConf.iconColor}; border:1px solid ${tConf.iconBorder}; padding:1px 7px; border-radius:999px; white-space:nowrap;">${options.badgeText}</span>`
            : '';
        const metaHtml = options.metaText
            ? `<div style="font-size:0.76rem; color:#94a3b8; margin-top:4px; display:flex; align-items:center; gap:5px;">${options.metaText}</div>`
            : '';
        return `
            <div style="display:flex; align-items:center; justify-content:space-between; gap:6px; margin-bottom:3px;">
                <div style="font-size:0.88rem; font-weight:700; color:#f8fafc; letter-spacing:-0.01em;">${titleText}</div>
                ${badgeHtml}
            </div>
            <div style="font-size:0.81rem; font-weight:500; color:#cbd5e1; line-height:1.42; word-break:break-word;">${bodyContent}</div>
            ${metaHtml}
        `;
    }

    // Aynı ID'li bildirim zaten ekranda açıksa: Kapatıp yeniden açmak yerine YERİNDE (in-place) güncelle!
    if (toastId) {
        const existing = document.getElementById(toastId);
        if (existing && !existing._isDismissing && typeof existing._updateInPlace === 'function') {
            existing._updateInPlace(tConf, buildInnerContentHtml(), options.iconClass || tConf.iconClass, effectiveDuration, type);
            return existing;
        } else if (existing) {
            existing.remove();
        }
    }

    // Ekranda aynı anda en fazla 4 bildirim bulunsun (en üstteki en eski bildirimi yumuşakça kaldır)
    const activeToasts = Array.from(container.children).filter(el => !el._isDismissing);
    if (activeToasts.length >= 4) {
        const oldest = activeToasts[0];
        if (oldest && typeof oldest._dismissToast === 'function') {
            oldest._dismissToast();
        } else if (oldest) {
            oldest.remove();
        }
    }

    const toast = document.createElement('div');
    if (toastId) toast.id = toastId;
    toast.className = 'unified-app-toast';
    toast.style.cssText = `
        position: relative !important;
        overflow: hidden !important;
        width: 290px !important;
        flex-shrink: 0 !important;
        box-sizing: border-box !important;
        background: rgba(15, 23, 42, 0.96) !important;
        border: 1px solid rgba(255, 255, 255, 0.1) !important;
        border-left: 3px solid ${tConf.accent} !important;
        color: #f8fafc !important;
        padding: 9px 12px !important;
        border-radius: 9px !important;
        font-family: Inter, Segoe UI, sans-serif !important;
        box-shadow: 0 8px 24px rgba(0, 0, 0, 0.45) !important;
        display: flex !important;
        align-items: center !important;
        justify-content: space-between !important;
        gap: 9px !important;
        pointer-events: auto !important;
        animation: toastSlideInUp 0.22s cubic-bezier(0.16, 1, 0.3, 1) !important;
        backdrop-filter: blur(12px) !important;
        transition: border-color 0.2s ease, background 0.2s ease !important;
    `;

    const iconWrap = document.createElement('div');
    iconWrap.style.cssText = `width:24px !important; height:24px !important; border-radius:6px !important; background:${tConf.iconBg} !important; border:1px solid ${tConf.iconBorder} !important; display:flex !important; align-items:center !important; justify-content:center !important; color:${tConf.iconColor} !important; font-size:0.82rem !important; flex-shrink:0 !important; transition:all 0.2s ease !important;`;
    iconWrap.innerHTML = `<i class="${options.iconClass || tConf.iconClass}"></i>`;
    toast.appendChild(iconWrap);

    const contentWrap = document.createElement('div');
    contentWrap.style.cssText = 'flex:1 !important; min-width:0 !important;';
    contentWrap.innerHTML = buildInnerContentHtml();
    toast.appendChild(contentWrap);

    const closeBtn = document.createElement('button');
    closeBtn.innerHTML = '&times;';
    closeBtn.title = 'Bildirimi Kapat';
    closeBtn.style.cssText = 'background:rgba(255,255,255,0.06) !important; border:1px solid rgba(255,255,255,0.08) !important; color:#94a3b8 !important; width:18px !important; height:18px !important; border-radius:5px !important; font-size:0.95rem !important; line-height:1 !important; cursor:pointer !important; padding:0 !important; display:flex !important; align-items:center !important; justify-content:center !important; flex-shrink:0 !important;';
    closeBtn.onmouseenter = () => { closeBtn.style.color = '#ffffff'; closeBtn.style.background = 'rgba(239,68,68,0.25)'; };
    closeBtn.onmouseleave = () => { closeBtn.style.color = '#94a3b8'; closeBtn.style.background = 'rgba(255,255,255,0.06)'; };
    closeBtn.onclick = (e) => {
        e.stopPropagation();
        if (toastId) {
            sessionStorage.setItem('dismissed_' + toastId, 'true');
        }
        dismissToast();
    };
    toast.appendChild(closeBtn);

    const progressBar = document.createElement('div');
    progressBar.style.cssText = `position:absolute !important; bottom:0 !important; left:0 !important; height:2px !important; background:${tConf.accent} !important; opacity:0.75 !important; animation:toastProgressShrink ${effectiveDuration}ms linear forwards !important;`;
    toast.appendChild(progressBar);

    container.appendChild(toast);

    let dismissTimer = null;
    let remaining = effectiveDuration;
    let start = Date.now();
    toast._lastType = type;
    toast._lastHtml = contentWrap.innerHTML;

    function dismissToast() {
        if (toast._isDismissing) return;
        toast._isDismissing = true;
        if (dismissTimer) {
            clearTimeout(dismissTimer);
            dismissTimer = null;
        }
        if (!toast.parentElement) return;
        const curH = toast.offsetHeight;
        toast.style.maxHeight = curH + 'px';
        toast.style.animation = 'none';
        void toast.offsetHeight;
        toast.style.transition = 'opacity 0.25s ease, transform 0.25s ease, max-height 0.28s cubic-bezier(0.4, 0, 0.2, 1), padding 0.28s ease, margin 0.28s ease, border-width 0.28s ease';
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(24px) scale(0.95)';
        toast.style.maxHeight = '0px';
        toast.style.paddingTop = '0px';
        toast.style.paddingBottom = '0px';
        toast.style.marginTop = '-12px';
        toast.style.borderTopWidth = '0px';
        toast.style.borderBottomWidth = '0px';
        setTimeout(() => {
            if (toast.parentElement) toast.remove();
        }, 290);
    }
    toast._dismissToast = dismissToast;

    toast._updateInPlace = function(newConf, newHtml, newIconCls, newDuration, newType) {
        const stateChanged = (toast._lastType !== newType) || (toast._lastHtml !== newHtml);
        toast._lastType = newType;
        toast._lastHtml = newHtml;
        toast.style.setProperty('border-left', `4px solid ${newConf.accent}`, 'important');
        iconWrap.style.setProperty('background', newConf.iconBg, 'important');
        iconWrap.style.setProperty('border-color', newConf.iconBorder, 'important');
        iconWrap.style.setProperty('color', newConf.iconColor, 'important');
        iconWrap.innerHTML = `<i class="${newIconCls}"></i>`;
        contentWrap.innerHTML = newHtml;
        progressBar.style.setProperty('background', newConf.accent, 'important');

        // Yalnızca durum/içerik değiştiyse süreyi yenile (sürekli polling sırasında sayacı sıfırlama)
        if (stateChanged) {
            if (dismissTimer) clearTimeout(dismissTimer);
            remaining = newDuration;
            start = Date.now();
            progressBar.style.animation = 'none';
            void progressBar.offsetWidth;
            progressBar.style.setProperty('animation', `toastProgressShrink ${newDuration}ms linear forwards`, 'important');
            dismissTimer = setTimeout(dismissToast, newDuration);
        }
    };

    dismissTimer = setTimeout(dismissToast, effectiveDuration);

    toast.addEventListener('mouseenter', () => {
        if (dismissTimer) {
            clearTimeout(dismissTimer);
            dismissTimer = null;
            remaining = Math.max(2000, remaining - (Date.now() - start));
            progressBar.style.animationPlayState = 'paused';
        }
    });

    toast.addEventListener('mouseleave', () => {
        if (!dismissTimer && !toast._isDismissing) {
            start = Date.now();
            progressBar.style.animationPlayState = 'running';
            dismissTimer = setTimeout(dismissToast, remaining);
        }
    });

    toast._toastPayload = {
        msg: msg,
        type: type,
        options: options,
        expiresAt: Date.now() + effectiveDuration
    };

    return toast;
};

// 🔄 Sayfa Geçişlerinde Süresi Dolmamış Bildirimleri Koruma (SPA Hissi Veren Kesintisiz Bildirim)
window.addEventListener('beforeunload', () => {
    try {
        const container = document.getElementById('network-toast-container');
        if (!container) return;
        const activeToasts = [];
        const now = Date.now();
        container.querySelectorAll('.unified-app-toast').forEach(t => {
            if (t._toastPayload && !t._isDismissing && t._toastPayload.expiresAt > now + 600) {
                activeToasts.push(t._toastPayload);
            }
        });
        if (activeToasts.length > 0) {
            sessionStorage.setItem('unexpired_toast_carryover', JSON.stringify(activeToasts));
        } else {
            sessionStorage.removeItem('unexpired_toast_carryover');
        }
    } catch (e) {}
});

function restoreUnexpiredToasts() {
    try {
        const raw = sessionStorage.getItem('unexpired_toast_carryover');
        if (!raw) return;
        sessionStorage.removeItem('unexpired_toast_carryover');
        const list = JSON.parse(raw);
        if (!Array.isArray(list)) return;
        const now = Date.now();
        list.forEach(item => {
            const rem = item.expiresAt - now;
            if (rem > 600) {
                showNetworkToast(item.msg, item.type, rem, Object.assign({}, item.options, { forceShow: true }));
            }
        });
    } catch (e) {}
}
function showNetworkToast(msg, type, duration, options) {
    return window.showNetworkToast(msg, type, duration, options);
}

// 🚪 Global Bayi & Kullanıcı Oturum Kapatma Fonksiyonu (Tam Temizleme)
window.logoutUser = function() {
    window._isLoggingOut = true;
    try {
        if (typeof window._stopAppHeartbeat === 'function') window._stopAppHeartbeat();
        if (typeof window._stopDeviceTracker === 'function') window._stopDeviceTracker();
        if (typeof _bkstPollInterval !== 'undefined' && _bkstPollInterval) { clearInterval(_bkstPollInterval); _bkstPollInterval = null; }
    } catch (e) {}
    try {
        const btns = document.querySelectorAll('.btn-logout-icon');
        btns.forEach(b => {
            b.disabled = true;
            b.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
        });
    } catch (e) {}
    try {
        sessionStorage.clear();
        localStorage.removeItem('cached_user_name');
        localStorage.removeItem('dealer_stock_sync_needed');
        localStorage.removeItem('dealer_stock_toast_required');
        localStorage.removeItem('bkst_last_count');
        localStorage.removeItem('bkst_bku_count');
    } catch (e) {}
    // Çıkış işlemini doğrudan tek ve temiz bir GET /logout navigasyonu ile gerçekleştir
    window.location.replace('/logout');
};
window.logoutUserFromApp = window.logoutUser;

// Global Session Authenticated Fetch Helper & Native Fetch Interceptor
const _nativeGlobalFetch = window.fetch;
window.fetch = async function(resource, init = {}) {
    init = init || {};
    const urlStr = typeof resource === 'string' ? resource : (resource && resource.url ? resource.url : '');
    if (urlStr && (urlStr.startsWith('/api/') || urlStr.includes('/api/'))) {
        // NEDEN: Token yalnizca HttpOnly cerezde tutulur; X-Local-Token basligi kaldirildi, cerez tabanli kimlik dogrulama kullanilir (Madde 7)
        init.credentials = init.credentials || 'same-origin';
        if (init.headers instanceof Headers) {
            if (!init.headers.has('X-Requested-With')) init.headers.append('X-Requested-With', 'XMLHttpRequest');
        } else {
            init.headers = init.headers || {};
            if (!init.headers['X-Requested-With']) init.headers['X-Requested-With'] = 'XMLHttpRequest';
        }
    }
    const isLocalhost = window.location.hostname === '127.0.0.1' || window.location.hostname === 'localhost';
    try {
        const response = await _nativeGlobalFetch.call(window, resource, init);
        
        // Başarılı API cevabı alındığında ağ hata sayacını sıfırla ve hata modalı varsa kapat
        if (response && response.ok) {
            window._consecutiveFetchFails = 0;
            const openModal = document.getElementById('server-conn-error-modal');
            if (openModal) openModal.remove();
        }

        // Cloudflare Error 1033 / 530 / 502 / 504 / 521 / 522 Interceptor
        if (response && (response.status === 530 || response.status === 502 || response.status === 503 || response.status === 504 || response.status === 521 || response.status === 522)) {
            if (!isLocalhost) {
                window._consecutiveFetchFails = (window._consecutiveFetchFails || 0) + 1;
                if (window._consecutiveFetchFails >= 2) {
                    showServerConnectionErrorModal();
                }
            }
        }
        if ((response.status === 401 || response.status === 403) && urlStr && urlStr.startsWith('/api/') && !urlStr.startsWith('/api/system/user_info')) {
            const currentPath = (window.location.pathname || '').toLowerCase();
            if (currentPath.startsWith('/admin')) {
                return response;
            }
            if (navigator.onLine) {
                window.location.href = '/login?error=yetkisiz';
            }
        }
        return response;
    } catch (err) {
        // İptal edilen (AbortError) veya sayfa geçişinde durdurulan istekleri hata sayma
        if (err && (err.name === 'AbortError' || (err.message && err.message.toLowerCase().includes('abort')))) {
            throw err;
        }
        if (urlStr && urlStr.startsWith('/api/')) {
            if (!isLocalhost) {
                window._consecutiveFetchFails = (window._consecutiveFetchFails || 0) + 1;
                // Anlık tekil jitter'da değil, yalnızca peş peşe 3 ağ hatası olursa veya offline ise modal aç
                if (window._consecutiveFetchFails >= 3 || !navigator.onLine) {
                    showServerConnectionErrorModal();
                }
            }
        }
        throw err;
    }
};
window.apiFetch = window.fetch;

(function initAppWindowControl() {
    if (window.outerWidth < screen.availWidth || window.outerHeight < screen.availHeight) {
        try {
            window.moveTo(0, 0);
            window.resizeTo(screen.availWidth, screen.availHeight);
        } catch (e) { console.debug("[app] İşlem atlandı veya bildirim:", e); }
    }
})();

(function startHeartbeat() {
    window._consecutiveNetFailCount = window._consecutiveNetFailCount || 0;
    let hbTimer = null;
    function isLoginOrLoggedOut() {
        const p = (window.location.pathname || '').toLowerCase();
        return window._isLoggingOut || p === '/login' || p.startsWith('/login');
    }
    function stopTimer() {
        if (hbTimer) { clearInterval(hbTimer); hbTimer = null; }
    }
    window._stopAppHeartbeat = stopTimer;
    if (isLoginOrLoggedOut()) return;

    async function sendPing() {
        if (isLoginOrLoggedOut()) {
            stopTimer();
            return;
        }
        try {
            const res = await _nativeGlobalFetch.call(window, '/api/system/heartbeat', {
                method: 'POST',
                headers: { 'X-Requested-With': 'XMLHttpRequest' }
            });
            if (res.status === 401 || res.status === 403) {
                const currentPath = (window.location.pathname || '').toLowerCase();
                if (currentPath.startsWith('/admin')) {
                    return;
                }
                stopTimer();
                if (navigator.onLine) {
                    window.location.href = '/login?error=yetkisiz';
                }
                return;
            }
            if (res && res.ok) {
                const data = await res.json();
                if (data && (data.unauthorized || data.status === 'revoked')) {
                    const currentPath = (window.location.pathname || '').toLowerCase();
                    if (currentPath.startsWith('/admin')) {
                        return;
                    }
                    stopTimer();
                    if (navigator.onLine) {
                        window.location.href = '/login?error=yetkisiz';
                    }
                    return;
                }
                // Ağ rozeti durumunu device_tracker.js yönetir; yetkisiz oturum kontrolü dışında rozet ezilmez
                if (data && (data.status === 'revoked' || data.unauthorized)) {
                    if (typeof window.updateSystemStatusPill === 'function') {
                        window.updateSystemStatusPill(false, 'Yetkisiz Oturum', data.message);
                    }
                }
            }
        } catch (err) { console.debug("[app] İşlem atlandı veya bildirim:", err); }
    }
    function startTimer() {
        if (hbTimer || isLoginOrLoggedOut()) return;
        hbTimer = setInterval(sendPing, 15000);
    }
    sendPing();
    startTimer();
    document.addEventListener('visibilitychange', () => {
        if (document.hidden || isLoginOrLoggedOut()) stopTimer();
        else { sendPing(); startTimer(); }
    });
})();

// ── Unified Startup Auto Update Engine ───────────────────────────────────────
async function performStartupUpdateCheck() {
    // Sadece oturumun İLK açılışında bir kez çalışır. Ekrana kilit atmaz, kullanıcıyı engellemez.
    if (sessionStorage.getItem('startup_update_checked')) {
        return false;
    }
    sessionStorage.setItem('startup_update_checked', 'true');

    try {
        const res = await fetch('/api/system/check_update');
        if (!res.ok) return false;
        const data = await res.json();
        if (data && data.has_update) {
            console.log("Startup Update Notice:", data);
            // Ekrana kilit koymak yerine yalnızca sessizce versiyon modalına veya rozetine bildir
            if (typeof window.showNetworkToast === 'function') {
                window.showNetworkToast(`Yeni sürüm (${data.remote_version || 'v4.x'}) mevcut. Ayarlar sayfasından güncelleyebilirsiniz.`, 'info', 6000);
            }
            return true;
        }
    } catch (e) {
        console.debug("Startup update check note:", e);
    }
    return false;
}

function showUpdateScreenAndApply(updateInfo) {
    return new Promise(resolve => {
        let overlay = document.getElementById('startupUpdateOverlay');
        if (!overlay) {
            overlay = document.createElement('div');
            overlay.id = 'startupUpdateOverlay';
            overlay.style.cssText = `
                position: fixed;
                top: 0; left: 0; width: 100vw; height: 100vh;
                background: #0f172a;
                color: #ffffff;
                z-index: 9999999;
                display: flex;
                flex-direction: column;
                align-items: center;
                justify-content: center;
                font-family: 'Outfit', 'Inter', sans-serif;
                text-align: center;
                padding: 20px;
            `;
            const remVer = (updateInfo && updateInfo.remote_version) ? updateInfo.remote_version : 'yeni sürüm';
            overlay.innerHTML = `
                <div style="background: rgba(30, 41, 59, 0.95); border: 1px solid rgba(56, 189, 248, 0.35); border-radius: 24px; padding: 40px 32px; max-width: 480px; width: 90%; box-shadow: 0 25px 50px -12px rgba(0,0,0,0.8); backdrop-filter: blur(12px);">
                    <div style="width: 80px; height: 80px; margin: 0 auto 20px; background: rgba(56, 189, 248, 0.12); border-radius: 50%; display: flex; align-items: center; justify-content: center;">
                        <i class="fa-solid fa-cloud-arrow-down fa-bounce" style="font-size: 38px; color: #38bdf8;"></i>
                    </div>
                    <h2 style="font-size: 1.55rem; font-weight: 800; margin-bottom: 10px; color: #f8fafc;">Uygulama Güncelleniyor</h2>
                    <p id="updateStatusMsg" style="font-size: 0.95rem; color: #94a3b8; line-height: 1.6; margin-bottom: 24px;">
                        Yeni sürüm (${remVer}) tespit edildi. Güncelleme paketleri indiriliyor ve sisteme entegre ediliyor...
                    </p>
                    <div style="width: 100%; height: 8px; background: #334155; border-radius: 999px; overflow: hidden; position: relative;">
                        <div id="updateProgressBar" style="width: 45%; height: 100%; background: linear-gradient(90deg, #38bdf8, #3b82f6); border-radius: 999px; transition: width 0.4s ease; animation: updateProgressAnim 1.8s infinite linear;"></div>
                    </div>
                    <p id="updateSubStatus" style="font-size: 0.82rem; color: #64748b; margin-top: 18px; font-weight: 500;">
                        <i class="fa-solid fa-circle-info" style="color: #38bdf8; margin-right: 4px;"></i> İşlem tamamlandığında program sıfırdan otomatik başlatılacaktır.
                    </p>
                </div>
                <style>
                    @keyframes updateProgressAnim {
                        0% { transform: translateX(-100%); width: 30%; }
                        50% { width: 60%; }
                        100% { transform: translateX(350%); width: 30%; }
                    }
                </style>
            `;
            document.body.appendChild(overlay);
        }

        fetch('/api/system/apply_update', { method: 'POST' })
            .then(res => res.json())
            .then(async resData => {
                const msgEl = document.getElementById('updateStatusMsg');
                const barEl = document.getElementById('updateProgressBar');
                const subEl = document.getElementById('updateSubStatus');

                if (resData.success && resData.updated) {
                    if (barEl) {
                        barEl.style.animation = 'none';
                        barEl.style.width = '100%';
                    }
                    if (msgEl) {
                        msgEl.style.color = '#4ade80';
                        msgEl.innerHTML = '<strong>✅ Güncelleme Başarıyla Tamamlandı!</strong><br>Program sıfırdan yeniden başlatılıyor...';
                    }
                    if (subEl) subEl.textContent = 'Yeni sistem yükleniyor, lütfen bekleyin...';

                    // Sunucunun yeni process ile ayağa kalkmasını bekle (Heartbeat Polling)
                    await new Promise(r => setTimeout(r, 2200));
                    for (let i = 0; i < 30; i++) {
                        await new Promise(r => setTimeout(r, 800));
                        try {
                            const ping = await fetch('/api/system/heartbeat', { method: 'POST' });
                            if (ping.ok) break;
                        } catch (err) { console.debug("[app] İşlem atlandı veya bildirim:", err); }
                    }
                    window.location.reload(true);
                } else {
                    if (msgEl) msgEl.textContent = resData.message || "Sistem zaten güncel.";
                    setTimeout(() => {
                        if (overlay) overlay.remove();
                        resolve();
                    }, 1200);
                }
            })
            .catch(err => {
                console.error("Apply update error:", err);
                const msgEl = document.getElementById('updateStatusMsg');
                if (msgEl) {
                    msgEl.style.color = '#f87171';
                    msgEl.textContent = "Güncelleme sırasında bir aksaklık oluştu, normal modda başlatılıyor...";
                }
                setTimeout(() => {
                    if (overlay) overlay.remove();
                    resolve();
                }, 2000);
            });
    });
}

// Global state
window.shelfKoliMap = window.shelfKoliMap || new Map();
window.shelfItems = window.shelfItems || [];
window.scannedQRsInShelf = window.scannedQRsInShelf || new Set();
window.scannedQRsCleanSet = window.scannedQRsCleanSet || new Set();
window.scannedSeriCleanSet = window.scannedSeriCleanSet || new Set();
window.isAuditAllMode = window.isAuditAllMode || false;
window.allWarehouseItems = window.allWarehouseItems || [];

const BADGE_MAP = {
    closed:     { text: 'Kapalı',                                      cls: 'badge-closed' },
    opening:    { text: 'Tarayıcı Açılıyor…',                          cls: 'badge-fetching'},
    login_page: { text: 'Giriş Bekleniyor (Stok Takibi Sayfasına Gidin)', cls: 'badge-closed' },
    open:       { text: 'Açık (Stok Takibi Sayfasına Gidin)',          cls: 'badge-open'   },
    ready:      { text: '🟢 Hazır (Stok Takibi Sayfasında)',            cls: 'badge-done'   },
    fetching:   { text: 'Veriler Çekiliyor…',                           cls: 'badge-fetching'},
    done:       { text: 'Tamamlandı',                                  cls: 'badge-done'   },
    error:      { text: 'Hata',                                        cls: 'badge-error'  }
};

function escapeHtml(str) {
    return String(str || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function syncScannedCleanSets() {
    if (!window.scannedQRsCleanSet) window.scannedQRsCleanSet = new Set();
    if (!window.scannedSeriCleanSet) window.scannedSeriCleanSet = new Set();
    window.scannedQRsCleanSet.clear();
    window.scannedSeriCleanSet.clear();

    if (window.scannedQRsInShelf) {
        window.scannedQRsInShelf.forEach(s => {
            if (!s) return;
            const c = String(s).replace(/[^A-Z0-9]/gi, '').toUpperCase();
            if (c) window.scannedQRsCleanSet.add(c);
        });
    }
    if (window.shelfItems) {
        window.shelfItems.forEach(it => {
            const rawQr = it.qr || it.tam_karekod || '';
            const cQr = String(rawQr).replace(/[^A-Z0-9]/gi, '').toUpperCase();
            if ((rawQr && window.scannedQRsInShelf.has(rawQr)) || (cQr && window.scannedQRsCleanSet.has(cQr))) {
                const sNo = String(it.seri_no || '').replace(/[^A-Z0-9]/gi, '').toUpperCase();
                if (sNo) window.scannedSeriCleanSet.add(sNo);
            }
        });
    }
}

function isItemScanned(item) {
    if (!item) return false;
    const rawQr = item.qr || item.tam_karekod || '';
    if (rawQr && window.scannedQRsInShelf && window.scannedQRsInShelf.has(rawQr)) return true;

    if (window.scannedQRsCleanSet) {
        const itemQrClean = String(rawQr).replace(/[^A-Z0-9]/gi, '').toUpperCase();
        if (itemQrClean && window.scannedQRsCleanSet.has(itemQrClean)) return true;
    }

    if (window.scannedSeriCleanSet) {
        const itemSeriClean = String(item.seri_no || '').replace(/[^A-Z0-9]/gi, '').toUpperCase();
        if (itemSeriClean && window.scannedSeriCleanSet.has(itemSeriClean)) return true;
    }

    return false;
}

function setBkstUI(status, message) {
    const bkstBadge  = document.getElementById('bkst-status-badge');
    const bkstMsgBox = document.getElementById('bkst-message-box');
    const btnBkstFetch = document.getElementById('btn-bkst-fetch');

    if (!bkstBadge || !bkstMsgBox) return;
    const info = BADGE_MAP[status] || BADGE_MAP.closed;

    bkstBadge.textContent = info.text;
    bkstBadge.className   = 'badge ' + info.cls;

    bkstMsgBox.classList.remove('hidden', 'status-error', 'status-done', 'status-fetch');
    if (!message) { bkstMsgBox.classList.add('hidden'); return; }

    let icon = 'fa-circle-info';
    let extraClass = '';
    if (status === 'fetching' || status === 'opening') { icon = 'fa-circle-notch fa-spin'; extraClass = 'status-fetch'; }
    if (status === 'done' || status === 'ready')      { icon = 'fa-circle-check';         extraClass = 'status-done';  }
    if (status === 'error' || status === 'login_page') { icon = 'fa-circle-exclamation';   extraClass = 'status-error'; }

    bkstMsgBox.className = 'status-msg' + (extraClass ? ' ' + extraClass : '');
    bkstMsgBox.innerHTML = `<i class="fa-solid ${icon}"></i><span>${escapeHtml(message)}</span>`;

    const existingDl = bkstMsgBox.parentElement ? bkstMsgBox.parentElement.querySelector('.bkst-download-btn') : null;
    if (existingDl) existingDl.remove();
    if (status === 'done' && bkstMsgBox.parentElement) {
        const dl = document.createElement('a');
        dl.href = '/api/bkst/download';
        dl.className = 'bkst-download-btn';
        dl.innerHTML = '<i class="fa-solid fa-file-excel"></i> Excel Dosyasını İndir';
        bkstMsgBox.parentElement.appendChild(dl);
    }

    if (btnBkstFetch) btnBkstFetch.disabled = !(status === 'ready' || status === 'done');
}

window.triggerBkstFetchApi = function() {
    console.log("triggerBkstFetchApi called");
    setBkstUI('fetching', '⚡ Bakanlık verileri API üzerinden çekiliyor...');
    if (window.updateSystemStatusPill) window.updateSystemStatusPill('fetching', 'Bağlantı Kuruluyor...');

    const sidebar = document.querySelector('.sidebar');
    if (sidebar) sidebar.style.pointerEvents = 'none';

    window.apiFetch('/api/bkst/fetch_api', { method: 'POST' })
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                let pollAttempts = 0;
                let statusTimer = setInterval(async () => {
                    pollAttempts++;
                    try {
                        const res = await window.apiFetch('/api/bkst/fetch_status');
                        const statusData = await res.json();
                        setBkstUI(statusData.status, statusData.message);
                        if (!statusData.running || pollAttempts > 45) {
                            clearInterval(statusTimer);
                            if (sidebar) sidebar.style.pointerEvents = 'auto';

                            if (statusData.online === true && statusData.fetched_count > 0) {
                                if (window.updateSystemStatusPill) {
                                    window.updateSystemStatusPill(true, 'Sistem Aktif', `Bakanlıktan ${statusData.fetched_count} adet stok çekildi.`);
                                }
                                const dlBtn = document.getElementById('btn-bkst-download-excel');
                                if (dlBtn) dlBtn.classList.remove('hidden');
                            } else {
                                if (window.updateSystemStatusPill) {
                                    window.updateSystemStatusPill(false, 'Sistem Deaktif', statusData.message || 'Bakanlık bağlantı sorunu (0 adet veri).');
                                }
                                alert(`⚠️ Bakanlık Bağlantı Sorunu: 0 adet veri çekildi!\n\nSistem Deaktif moduna alındı.\n\n${statusData.message || 'Yerel veritabanındaki son kayıtlı stoklar korunuyor.'}`);
                            }
                        }
                    } catch (e) {
                        clearInterval(statusTimer);
                        if (sidebar) sidebar.style.pointerEvents = 'auto';
                        if (window.updateSystemStatusPill) window.updateSystemStatusPill(false, 'Sistem Deaktif', 'Bağlantı hatası');
                    }
                }, 1500);
            } else {
                setBkstUI('error', data.error || 'API veri çekme hatası oluştu.');
                if (window.updateSystemStatusPill) window.updateSystemStatusPill(false, 'Sistem Deaktif', data.error);
                if (sidebar) sidebar.style.pointerEvents = 'auto';
            }
        })
        .catch(err => {
            setBkstUI('error', 'Sunucu hatası: ' + err.message);
            if (window.updateSystemStatusPill) window.updateSystemStatusPill(false, 'Sistem Deaktif', err.message);
            if (sidebar) sidebar.style.pointerEvents = 'auto';
        });
};


function showAuditMsg(msg, isError = false) {
    if (typeof window.playAuditBeep === 'function') {
        try { window.playAuditBeep(!isError); } catch (e) { /* ignore */ }
    }
    // Rutin her işlemde ekranın sağında toast spamı yapma; sadece hata varsa veya kutu yoksa göster
    const auditMsgBox = document.getElementById('audit-msg-box');
    if (!auditMsgBox && isError && typeof window.showNetworkToast === 'function') {
        try { window.showNetworkToast(msg, 'error', 3200); } catch (e) { /* ignore */ }
    }
    if (!auditMsgBox) return;
    auditMsgBox.classList.remove('hidden');
    auditMsgBox.style.display = 'flex';
    if (isError) {
        auditMsgBox.style.background = 'rgba(239, 68, 68, 0.15)';
        auditMsgBox.style.border = '1px solid rgba(239, 68, 68, 0.4)';
        auditMsgBox.style.color = '#f87171';
        auditMsgBox.innerHTML = `<i class="fa-solid fa-triangle-exclamation"></i> <span>${escapeHtml(msg)}</span>`;
    } else {
        auditMsgBox.style.background = 'rgba(16, 185, 129, 0.15)';
        auditMsgBox.style.border = '1px solid rgba(16, 185, 129, 0.4)';
        auditMsgBox.style.color = '#6ee7b7';
        auditMsgBox.innerHTML = `<i class="fa-solid fa-circle-check"></i> <span>${escapeHtml(msg)}</span>`;
    }
}

function hideAuditMsg() {
    const auditMsgBox = document.getElementById('audit-msg-box');
    if (auditMsgBox) auditMsgBox.classList.add('hidden');
}

function rebuildShelfItems() {
    window.shelfItems = [];
    const seenQrs = new Set();
    window.shelfKoliMap.forEach((items) => {
        items.forEach(item => {
            const q = (item.qr || '').trim();
            if (q) {
                if (!seenQrs.has(q)) {
                    seenQrs.add(q);
                    window.shelfItems.push(item);
                }
            } else {
                window.shelfItems.push(item);
            }
        });
    });
}

function saveAuditState() {
    try {
        const state = {
            koliEntries: Array.from(window.shelfKoliMap.entries()),
            scannedQRs: Array.from(window.scannedQRsInShelf),
            isAuditAllMode: !!window.isAuditAllMode,
            allWarehouseItems: window.allWarehouseItems || []
        };
        sessionStorage.setItem('qr_audit_shelf_state', JSON.stringify(state));
        try { localStorage.removeItem('qr_audit_shelf_state'); } catch (err) { console.debug("[app] İşlem atlandı veya bildirim:", err); }
    } catch (e) {
        console.warn("Audit state save error:", e);
    }
}

function loadAuditState() {
    try {
        try { localStorage.removeItem('qr_audit_shelf_state'); } catch (err) { console.debug("[app] İşlem atlandı veya bildirim:", err); }
        const raw = sessionStorage.getItem('qr_audit_shelf_state');
        if (!raw) return;
        const state = JSON.parse(raw);
        if (!state || !state.koliEntries || state.koliEntries.length === 0) return;

        window.shelfKoliMap = new Map(state.koliEntries);
        window.scannedQRsInShelf = new Set(state.scannedQRs || []);
        window.isAuditAllMode = !!state.isAuditAllMode;
        window.allWarehouseItems = state.allWarehouseItems || [];

        rebuildShelfItems();
        renderAuditTable();

        const wrapper = document.getElementById('audit-results-wrapper');
        if (wrapper && window.shelfItems.length > 0) {
            wrapper.classList.remove('hidden');
        }
    } catch (e) {
        console.warn("Audit state restore error:", e);
    }
}

function clearAuditState() {
    try {
        sessionStorage.removeItem('qr_audit_shelf_state');
        localStorage.removeItem('qr_audit_shelf_state');
    } catch (e) { console.debug("[app] İşlem atlandı veya bildirim:", e); }
}

window.refreshWarehouseAuditList = async function() {
    if (!window.isAuditAllMode || !window.shelfItems || window.shelfItems.length === 0) return;

    const gtinsSet = new Set();
    const pNamesSet = new Set();

    window.shelfItems.forEach(i => {
        let g = (i.gtin || '').trim();
        if (!g || g === '—' || g === '-') {
            const match = (i.qr || '').match(/01(\d{14})/);
            if (match) g = match[1];
        }
        if (g && g !== '—' && g !== '-') gtinsSet.add(g);
        if (i.product_name && i.product_name !== '—' && i.product_name !== '-') pNamesSet.add(i.product_name);
    });

    const gtins = Array.from(gtinsSet);
    const pNames = Array.from(pNamesSet);
    if (gtins.length === 0 && pNames.length === 0) return;

    try {
        const res = await fetch('/api/audit_all', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ gtins: gtins, product_names: pNames })
        });
        const data = await res.json();
        if (data.success && data.items) {
            window.allWarehouseItems = data.items;
            syncScannedCleanSets();
            renderAuditTable();
            saveAuditState();
            const missingCnt = window.allWarehouseItems.filter(i => !isItemScanned(i)).length;
            showAuditMsg(`📊 Depo Karşılaştırması Anında Güncellendi! Toplam ${window.allWarehouseItems.length} kutunun ${missingCnt} adeti tereğinizde EKSİK.`, false);
        }
    } catch (err) {
        console.debug("Auto warehouse audit refresh error:", err);
    }
};

window.toggleAuditMode = async function() {
    if (window._isAuditToggling) {
        console.warn("toggleAuditMode is already in progress, skipping duplicate trigger.");
        return;
    }
    window._isAuditToggling = true;

    const toggleBtn = document.getElementById('btn-audit-toggle-mode');
    console.log("toggleAuditMode called. Current mode was:", window.isAuditAllMode);

    if (!window.shelfItems || window.shelfItems.length === 0) {
        showAuditMsg('⚠️ Lütfen önce karşılaştırmak istediğiniz en az 1 ürün veya koli okutun.', true);
        window._isAuditToggling = false;
        return;
    }

    if (toggleBtn) {
        toggleBtn.disabled = true;
        toggleBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Depo Taranıyor...';
    }

    try {
        // Toggle the boolean mode
        window.isAuditAllMode = !window.isAuditAllMode;

        if (window.isAuditAllMode) {
            const gtinsSet = new Set();
            const pNamesSet = new Set();

            window.shelfItems.forEach(i => {
                let g = (i.gtin || '').trim();
                if (!g || g === '—' || g === '-') {
                    const match = (i.qr || '').match(/01(\d{14})/);
                    if (match) g = match[1];
                }
                if (g && g !== '—' && g !== '-') gtinsSet.add(g);
                if (i.product_name && i.product_name !== '—' && i.product_name !== '-') pNamesSet.add(i.product_name);
            });

            const gtins = Array.from(gtinsSet);
            const pNames = Array.from(pNamesSet);

            showAuditMsg('📊 Okutulan ürün kalemleri Bakanlık depodaki tüm stokla karşılaştırılıyor...', false);

            const res = await fetch('/api/audit_all', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ gtins: gtins, product_names: pNames })
            });
            const data = await res.json();
            if (data.success) {
                window.allWarehouseItems = data.items || [];
                syncScannedCleanSets();
                renderAuditTable();
                saveAuditState();
                const missingCnt = window.allWarehouseItems.filter(i => !isItemScanned(i)).length;
                showAuditMsg(`📊 Okutulan Kalem Karşılaştırma Modu AÇILDI! Bakanlık depodaki ${window.allWarehouseItems.length} kutunun ${missingCnt} adeti tereğinizde EKSİK (Listenin en üstünde kırmızı renkte sıralandı).`, false);
            } else {
                window.isAuditAllMode = false;
                syncScannedCleanSets();
                renderAuditTable();
                saveAuditState();
                showAuditMsg('Hata: ' + (data.error || 'İşlem tamamlanamadı'), true);
            }
        } else {
            syncScannedCleanSets();
            renderAuditTable();
            saveAuditState();
            showAuditMsg('📦 Okutulan Koliler Sayım Moduna Dönüldü.', false);
        }
    } catch (err) {
        window.isAuditAllMode = false;
        syncScannedCleanSets();
        renderAuditTable();
        saveAuditState();
        showAuditMsg('Sunucu hatası: ' + err.message, true);
    } finally {
        if (toggleBtn) {
            toggleBtn.disabled = false;
            if (window.isAuditAllMode) {
                toggleBtn.innerHTML = '<i class="fa-solid fa-boxes-packing"></i> 📦 Okutulan Koliler Moduna Dön (Koli Modu)';
                toggleBtn.style.background = 'linear-gradient(135deg, #a855f7, #7e22ce)';
                toggleBtn.style.borderColor = '#a855f7';
            } else {
                toggleBtn.innerHTML = '<i class="fa-solid fa-layer-group"></i> 📊 Okutulan Kalemleri Tüm Depoyla Karşılaştır';
                toggleBtn.style.background = 'transparent';
                toggleBtn.style.borderColor = 'rgba(255,255,255,0.2)';
            }
        }
        window._isAuditToggling = false;
    }

    const wrapper = document.getElementById('audit-results-wrapper');
    if (wrapper) wrapper.classList.remove('hidden');
};

function renderAuditTable() {
    syncScannedCleanSets();
    const tbody = document.getElementById('audit-table-body');
    const elTotal = document.getElementById('audit-cnt-total');
    const elOk = document.getElementById('audit-cnt-ok');
    const elMissing = document.getElementById('audit-cnt-missing');
    const elKolisList = document.getElementById('audit-kolis-list');
    const alertBox = document.getElementById('audit-sync-alert-box');
    const alertText = document.getElementById('audit-sync-alert-text');
    const toggleBtn = document.getElementById('btn-audit-toggle-mode');

    let activeList = window.isAuditAllMode ? [...window.allWarehouseItems] : [...window.shelfItems];

    if (window.isAuditAllMode) {
        // Eksik olanlar en üstte
        activeList.sort((a, b) => {
            const aOk = isItemScanned(a) ? 1 : 0;
            const bOk = isItemScanned(b) ? 1 : 0;
            return aOk - bOk;
        });
    }

    if (toggleBtn) {
        if (window.isAuditAllMode) {
            toggleBtn.innerHTML = '<i class="fa-solid fa-boxes-packing"></i> 📦 Okutulan Koliler Moduna Dön (Koli Modu)';
            toggleBtn.style.background = 'linear-gradient(135deg, #a855f7, #7e22ce)';
            toggleBtn.style.borderColor = '#a855f7';
        } else {
            toggleBtn.innerHTML = '<i class="fa-solid fa-layer-group"></i> 📊 Okutulan Kalemleri Tüm Depoyla Karşılaştır';
            toggleBtn.style.background = 'transparent';
            toggleBtn.style.borderColor = 'rgba(255,255,255,0.2)';
        }
    }

    if (elKolisList) {
        if (window.isAuditAllMode) {
            elKolisList.innerHTML = `<span class="badge" style="background: rgba(168,85,247,0.2); color: #e9d5ff; border: 1px solid rgba(168,85,247,0.4); padding: 5px 12px; font-size: 0.85rem; font-weight:700;"><i class="fa-solid fa-layer-group"></i> OKUTULAN KALEMLERİN DEPO EŞLEŞTİRMESİ AKTİF (${activeList.length} Toplam Kutu)</span>`;
        } else if (window.shelfKoliMap.size === 0) {
            elKolisList.innerHTML = '<span class="badge" style="background: rgba(88,101,242,0.2); color: #a5b4fc; border: 1px solid rgba(88,101,242,0.4); padding: 5px 12px; font-size: 0.85rem;">Henüz koli yüklenmedi</span>';
        } else {
            let badges = [];
            window.shelfKoliMap.forEach((items, kNo) => {
                const kOkCount = items.filter(i => isItemScanned(i)).length;
                const isFullOk = kOkCount === items.length && items.length > 0;
                const bg = isFullOk ? 'rgba(16,185,129,0.2)' : 'rgba(88,101,242,0.2)';
                const border = isFullOk ? 'rgba(16,185,129,0.4)' : 'rgba(88,101,242,0.4)';
                const color = isFullOk ? '#6ee7b7' : '#a5b4fc';
                badges.push(`<span class="badge" style="background:${bg}; border:1px solid ${border}; color:${color}; padding:5px 10px; font-size:0.82rem; font-weight:600;"><i class="fa-solid fa-box"></i> Koli ${escapeHtml(kNo)} (${kOkCount}/${items.length})</span>`);
            });
            elKolisList.innerHTML = badges.join(' ');
        }
    }

    const totalCount = activeList.length;
    const okCount = activeList.filter(i => isItemScanned(i)).length;
    const missingCount = totalCount - okCount;

    if (elTotal) elTotal.textContent = totalCount;
    if (elOk) elOk.textContent = okCount;
    if (elMissing) elMissing.textContent = missingCount;

    if (alertBox && alertText) {
        if (activeList.length === 0) {
            alertBox.classList.add('hidden');
        } else if (missingCount > 0) {
            alertBox.classList.remove('hidden');
            alertBox.style.background = 'rgba(239, 68, 68, 0.12)';
            alertBox.style.borderColor = 'rgba(239, 68, 68, 0.35)';
            alertText.style.color = '#f87171';
            alertText.innerHTML = `⚠️ DİKKAT! Toplam <strong>${missingCount} adet ürün/ilaç tereğinizde eksik</strong>. Aşağıdaki listeden Kırmızı renkli olan bu ürünler Bakanlık sisteminden çıkılmalıdır!`;
        } else {
            alertBox.classList.remove('hidden');
            alertBox.style.background = 'rgba(16, 185, 129, 0.12)';
            alertBox.style.borderColor = 'rgba(16, 185, 129, 0.35)';
            alertText.style.color = '#6ee7b7';
            alertText.innerHTML = `✅ TEBRİKLER! Listedeki tüm koli ve ürünler (${okCount}/${activeList.length}) tereğinizde doğrulandı! Eksik ürün yok.`;
        }
    }

    if (!tbody) return;

    if (activeList.length === 0) {
        tbody.innerHTML = '<tr><td colspan="9" style="padding:2rem; text-align:center; color:var(--text-muted);">Tereğe eklenmiş koli veya ürün bulunamadı. Lütfen QR okutun.</td></tr>';
        return;
    }

    // DOM koruması: Maksimum 300 satır render et (Tarayıcının donmasını %100 önler)
    const MAX_RENDER = 300;
    const itemsToRender = activeList.slice(0, MAX_RENDER);

    let html = itemsToRender.map((item, idx) => {
        const isOk = isItemScanned(item);
        const statusHtml = isOk
            ? `<span style="background:rgba(16,185,129,0.18); color:#6ee7b7; border:1px solid rgba(16,185,129,0.4); padding:4px 10px; border-radius:6px; font-weight:700; font-size:0.78rem;"><i class="fa-solid fa-check"></i> Tereğimde VAR</span>`
            : `<span style="background:rgba(239,68,68,0.18); color:#f87171; border:1px solid rgba(239,68,68,0.4); padding:4px 10px; border-radius:6px; font-weight:700; font-size:0.78rem;"><i class="fa-solid fa-xmark"></i> Tereğimde YOK</span>`;

        const noteHtml = isOk
            ? `<span style="color:var(--text-muted); font-size:0.8rem;">Fiziksel depoda doğrulandı</span>`
            : `<span style="color:#f87171; font-weight:600; font-size:0.8rem;"><i class="fa-solid fa-triangle-exclamation"></i> Tereğimde yok, bakanlıktan çık!</span>`;

        return `
            <tr style="border-bottom: 1px solid rgba(255,255,255,0.04); background: ${isOk ? 'rgba(16,185,129,0.08)' : 'rgba(239,68,68,0.04)'};">
                <td style="padding: 0.65rem 0.85rem; font-weight:700; color:var(--primary);">${idx + 1}</td>
                <td style="padding: 0.65rem 0.85rem; font-weight:600; color:var(--text-main); white-space:nowrap;">${escapeHtml(item.product_name || '—')}</td>
                <td style="padding: 0.65rem 0.85rem; font-weight:600; color:#a5b4fc; white-space:nowrap;">${escapeHtml(item.koli_no || '—')}</td>
                <td style="padding: 0.65rem 0.85rem; font-family:monospace; font-size:0.78rem; color:var(--text-muted); white-space:nowrap;">${escapeHtml(item.qr || '—')}</td>
                <td style="padding: 0.65rem 0.85rem; white-space:nowrap;">${escapeHtml(item.seri_no || '—')}</td>
                <td style="padding: 0.65rem 0.85rem; white-space:nowrap;">${escapeHtml(item.parti_no || '—')}</td>
                <td style="padding: 0.65rem 0.85rem; white-space:nowrap;">${escapeHtml(item.palet_no || '—')}</td>
                <td style="padding: 0.65rem 0.85rem; text-align:center; white-space:nowrap;">${statusHtml}</td>
                <td style="padding: 0.65rem 0.85rem; white-space:nowrap;">${noteHtml}</td>
            </tr>
        `;
    }).join('');

    if (activeList.length > MAX_RENDER) {
        html += `
            <tr>
                <td colspan="9" style="text-align:center; padding:12px; background:rgba(255,255,255,0.03); color:#94a3b8; font-size:0.85rem;">
                    <i class="fa-solid fa-circle-info color-blue"></i> Performans için toplam <strong>${activeList.length}</strong> kutudan ilk <strong>${MAX_RENDER}</strong> tanesi listelenmiştir. Tereğinizde olmayan tüm eksik ürünleri sağ üstteki yeşil <strong>"Tereğimde Olmayan Ürünleri İndir (Excel)"</strong> butonuna basarak tam liste olarak indirebilirsiniz.
                </td>
            </tr>
        `;
    }

    tbody.innerHTML = html;
}

window.handleScanSubmit = handleScanSubmit;
async function handleScanSubmit(rawCode) {
    if (!rawCode) return;
    console.log("handleScanSubmit triggered with code:", rawCode);

    // Clean GS1 prefixes and parentheses e.g. (01), (21), (17), (10)
    let cleanCode = rawCode.trim();
    for (const pfx of [']d2', ']Q3', ']C1', ']e0', '<GS>', '[FNC1]']) {
        if (cleanCode.startsWith(pfx)) cleanCode = cleanCode.slice(pfx.length);
    }
    cleanCode = cleanCode.replace(/<GS>/g, '').replace(/\[FNC1\]/g, '');
    cleanCode = cleanCode.replace(/\((\d{2,4})\)/g, '$1').replace(/\s+/g, '').toUpperCase();
    const normCode = cleanCode;

    const wrapper = document.getElementById('audit-results-wrapper');
    if (wrapper) wrapper.classList.remove('hidden');

    showAuditMsg(`🔍 Barkod / QR sorgulanıyor: ${cleanCode}...`, false);

    if (window.shelfItems.length > 0) {
        const matchedItem = window.shelfItems.find(i => {
            const iQr = (i.qr || '').replace(/\((\d{2,4})\)/g, '$1').replace(/\s+/g, '').toUpperCase();
            const iSeri = (i.seri_no || '').replace(/\s+/g, '').toUpperCase();
            return iQr === normCode || (normCode.length >= 20 && (normCode.includes(iQr) || iQr.includes(normCode))) || (iSeri && (normCode.includes(iSeri) || iSeri === normCode));
        });

        if (matchedItem) {
            if (window.scannedQRsInShelf.has(matchedItem.qr) || window.scannedQRsInShelf.has(normCode)) {
                showAuditMsg(`⚠️ Bu ilacın karekodu (${matchedItem.qr || normCode}) zaten tereğinizde okutulmuştu!`, true);
            } else {
                window.scannedQRsInShelf.add(matchedItem.qr || normCode);
                syncScannedCleanSets();
                renderAuditTable();
                saveAuditState();
                showAuditMsg(`🟢 Ürün tereğinizde doğrulandı (Tereğimde VAR): ${matchedItem.product_name} (Koli: ${matchedItem.koli_no})`, false);
                if (window.isAuditAllMode) {
                    await window.refreshWarehouseAuditList();
                }
            }
            const mainInput = document.getElementById('audit-input-main');
            if (mainInput) { mainInput.value = ''; mainInput.focus(); }
            return;
        }
    }

    try {
        const res = await fetch('/api/audit_box?code=' + encodeURIComponent(normCode));
        const data = await res.json();

        if (data.success) {
            const newKoliNo = data.koli_no;
            const newItems = data.items || [];
            const isKoliScan = data.is_koli_scan;
            const scannedQr = data.scanned_qr;

            if (!window.shelfKoliMap.has(newKoliNo)) {
                window.shelfKoliMap.set(newKoliNo, newItems);
            } else {
                const existing = window.shelfKoliMap.get(newKoliNo) || [];
                const existingQrs = new Set(existing.map(i => (i.qr || '').trim()));
                newItems.forEach(newItem => {
                    const nq = (newItem.qr || '').trim();
                    if (!nq || !existingQrs.has(nq)) {
                        existing.push(newItem);
                        existingQrs.add(nq);
                    }
                });
                window.shelfKoliMap.set(newKoliNo, existing);
            }
            rebuildShelfItems();

            if (isKoliScan) {
                newItems.forEach(item => {
                    if (item.qr) window.scannedQRsInShelf.add(item.qr);
                });
                renderAuditTable();
                saveAuditState();
                showAuditMsg(`📦 Koli (${newKoliNo}) barkodu okutuldu! Kolideki ${newItems.length} adet ürünün TAMAMI tereğimde VAR olarak işaretlendi.`, false);
            } else {
                if (scannedQr) window.scannedQRsInShelf.add(scannedQr);
                window.scannedQRsInShelf.add(normCode);
                const targetMatch = window.shelfItems.find(i => {
                    const iQr = (i.qr || '').replace(/\((\d{2,4})\)/g, '$1').replace(/\s+/g, '').toUpperCase();
                    const iSeri = (i.seri_no || '').replace(/\s+/g, '').toUpperCase();
                    return iQr === normCode || (normCode.length >= 20 && (normCode.includes(iQr) || iQr.includes(normCode))) || (iSeri && (normCode.includes(iSeri) || iSeri === normCode)) || (scannedQr && (iQr === scannedQr || scannedQr.includes(iQr) || iQr.includes(scannedQr)));
                });

                if (targetMatch && targetMatch.qr) {
                    window.scannedQRsInShelf.add(targetMatch.qr);
                }

                renderAuditTable();
                saveAuditState();
                if (targetMatch) {
                    showAuditMsg(`🟢 Ürün okundu (Tereğimde VAR): ${targetMatch.product_name} (Koli: ${newKoliNo}).`, false);
                } else {
                    showAuditMsg(`Koli (${newKoliNo}) tereğinize eklendi! Toplam ${newItems.length} ürün stokta bulundu.`, false);
                }
            }

            // Eğer Karşılaştırma Modu AÇIK ise, yeni okutulan ürünün depodaki kardeş kutularını anında 'Tereğimde YOK' listesine dahil et
            if (window.isAuditAllMode) {
                await window.refreshWarehouseAuditList();
            }

            const wrapper = document.getElementById('audit-results-wrapper');
            if (wrapper) wrapper.classList.remove('hidden');

        } else {
            const errDetail = data.error || data.message || 'Bilinmeyen hata';
            showAuditMsg('Sorgulama Hatası: ' + errDetail, true);
        }
    } catch (err) {
        showAuditMsg('Sunucu hatası: ' + err.message, true);
    } finally {
        const mainInput = document.getElementById('audit-input-main');
        if (mainInput) {
            mainInput.value = '';
            mainInput.focus();
        }
    }
}

window.handleScanSubmit = handleScanSubmit;
window.handleAuditKeypress = function(e) {
    const code = e.keyCode || e.which;
    if (code === 13 || code === 10 || code === 9 || e.key === 'Enter') {
        if (e.preventDefault) e.preventDefault();
        const el = document.getElementById('audit-input-main');
        if (el) {
            const rawCode = el.value.trim();
            el.value = '';
            if (rawCode) handleScanSubmit(rawCode);
        }
    }
};

window.handleAuditChange = function(el) {
    const mainInput = document.getElementById('audit-input-main');
    if (mainInput && mainInput.value.trim()) {
        const rawCode = mainInput.value.trim();
        mainInput.value = '';
        handleScanSubmit(rawCode);
    }
};

window.handleAuditInput = function(el) {
    // Intentionally no-op to prevent premature truncation of barcode scanner input
};

window.triggerAuditSubmit = function() {
    console.log("triggerAuditSubmit called");
    const el = document.getElementById('audit-input-main');
    if (el) {
        const rawCode = el.value.trim();
        el.value = '';
        if (rawCode) handleScanSubmit(rawCode);
    }
};

window.resetAudit = function() {
    console.log("resetAudit called");
    window.shelfKoliMap.clear();
    window.shelfItems = [];
    window.scannedQRsInShelf.clear();
    window.allWarehouseItems = [];
    window.isAuditAllMode = false;
    clearAuditState();

    renderAuditTable();
    hideAuditMsg();

    const wrapper = document.getElementById('audit-results-wrapper');
    if (wrapper) wrapper.classList.add('hidden');

    const mainInput = document.getElementById('audit-input-main');
    if (mainInput) {
        mainInput.value = '';
        mainInput.disabled = false;
        mainInput.placeholder = "Barkod veya İlaç QR okutun (Enter'a basın)...";
        mainInput.focus();
    }

    showAuditMsg('🧹 Terek sayımı temizlendi. Yeni sayım yapabilirsiniz.', false);
};

window.downloadAuditExcel = async function() {
    console.log("downloadAuditExcel called");
    const activeList = window.isAuditAllMode ? window.allWarehouseItems : window.shelfItems;
    if (activeList.length === 0) return;

    const missingItems = activeList.filter(i => !isItemScanned(i)).map(i => ({
        "Koli Numarası": i.koli_no,
        "Ürün Adı": i.product_name,
        "Karekod": i.qr,
        "Gtin": i.gtin,
        "Seri Numarası": i.seri_no,
        "Parti Numarası": i.parti_no,
        "Palet Numarası": i.palet_no,
        "Açıklama": "Tereğümde yok, Bakanlık sitesinden çıkış yapılacak ürün"
    }));

    if (missingItems.length === 0) {
        showAuditMsg(`Tereğinizdeki tüm ürünler fiziken mevcut! Bakanlıktan çıkılacak eksik ürün yok.`, false);
        return;
    }

    const btnAuditExcel = document.getElementById('btn-dl-audit-excel');
    if (btnAuditExcel) {
        btnAuditExcel.disabled = true;
        btnAuditExcel.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> İndiriliyor...';
    }

    try {
        const response = await fetch('/api/download/audit_excel', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(missingItems)
        });

        if (!response.ok) throw new Error("Excel oluşturulamadı");

        const blob = await response.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `terek_eksik_urunler_bakanlik_cikis.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
    } catch (err) {
        showAuditMsg("Excel indirme hatası: " + err.message, true);
    } finally {
        if (btnAuditExcel) {
            btnAuditExcel.disabled = false;
            btnAuditExcel.innerHTML = '<i class="fa-solid fa-file-excel"></i> 📥 Tereğümde Olmayan Ürünleri İndir (Excel)';
        }
    }
};

// ==============================================================================
// QR COMPARE MODERN DIALOG MODAL (Tarayıcının "127.0.0.1:5000 şunu diyor" Yazısını Engeller)

window.transferMissingToCikis = async function() {
    // If audit-all mode has items or is active, prefer warehouse list; otherwise shelf items
    let candidateList = [];
    if (window.isAuditAllMode && window.allWarehouseItems && window.allWarehouseItems.length > 0) {
        candidateList = window.allWarehouseItems;
    } else if (window.allWarehouseItems && window.allWarehouseItems.length > 0) {
        candidateList = window.allWarehouseItems;
    } else {
        candidateList = window.shelfItems || [];
    }

    if (!candidateList || candidateList.length === 0) {
        await window.qrAlert("Henüz terek sayımı yapılmadı veya karşılaştırılacak ürün bulunamadı. Lütfen önce koli veya ürün QR okutun.", "QR Compare");
        return;
    }

    syncScannedCleanSets();
    const missingItems = candidateList.filter(i => !isItemScanned(i));

    if (missingItems.length === 0) {
        await window.qrAlert("Tebrikler! Tereğinizdeki tüm ürünler fiziksel olarak doğrulandı. Çıkış listesine aktarılacak eksik ürün bulunmamaktadır.", "QR Compare");
        return;
    }

    const count = missingItems.length;
    const confirmMsg = `Bakanlık stoğunda görünen ancak tereğinizde bulunmayan (EKSİK) toplam ${count} adet kutu Çıkış Listesine aktarılacaktır.

Bu ürünleri Çıkış Listesine eklemek istiyor musunuz?`;
    
    const isApproved = await window.qrConfirm(confirmMsg, "QR Compare — Eksik Ürün Aktarımı");
    if (!isApproved) {
        return;
    }

    const qrList = missingItems.map(i => i.qr || i.Karekod || i.ham_karekod || i.tam_karekod).filter(Boolean);

    const btn = document.getElementById('btn-audit-send-cikis');
    const originalHTML = btn ? btn.innerHTML : '';
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Aktarılıyor...';
    }

    try {
        const res = await fetch('/api/cikis/toplu_ekle', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ items: qrList, force_import: true })
        });
        const data = await res.json();
        if (data.success) {
            saveAuditState();
            let alertBody = '';
            let toastBody = '';
            const added = data.added_count || 0;
            const already = data.already_count || 0;

            if (added > 0 && already === 0) {
                toastBody = `✅ BAŞARILI! Toplam ${added} adet eksik ürün Çıkış Listesine aktarıldı.`;
                alertBody = `BAŞARILI!

Toplam ${added} adet eksik ürün başarıyla Çıkış Listesine eklendi.

Çıkış İşlemleri sayfasından bildirim yapabilirsiniz.`;
            } else if (added > 0 && already > 0) {
                toastBody = `✅ BAŞARILI! ${added} adet yeni ürün eklendi (${already} ürün zaten listedeydi).`;
                alertBody = `BAŞARILI!

${added} adet yeni eksik ürün Çıkış Listesine aktarıldı.
(${already} adet ürün zaten listenizde mevcuttu).

Çıkış İşlemleri sayfasından bildirim yapabilirsiniz.`;
            } else {
                toastBody = `ℹ️ LİSTE GÜNCEL! Eksik ${already} ürünün tamamı zaten Çıkış Listenizde hazır.`;
                alertBody = `LİSTE ZATEN GÜNCEL!

Tereğinizde olmayan bu ${already} adet eksik ürünün TAMAMI daha önce Çıkış Listenize aktarılmış ve hazır beklemektedir.

Çıkış İşlemleri sayfasına geçerek doğrudan bildirim yapabilirsiniz.`;
            }

            showAuditMsg(toastBody, false);
            await window.qrAlert(alertBody, "QR Compare");
        } else {
            await window.qrAlert(`Hata: ${data.error || 'Aktarım gerçekleştirilemedi.'}`, "QR Compare — Hata");
        }
    } catch (err) {
        if (err.name === 'AbortError' || (err.message && err.message.includes('abort')) || (err.message && err.message.includes('Failed to fetch')) || document.visibilityState === 'hidden' || window.isPageNavigating) {
            return;
        }
        await window.qrAlert(`Bağlantı hatası: ${err.message}`, "QR Compare — Bağlantı Hatası");
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = originalHTML;
        }
    }
};

function formatBytes(bytes, decimals = 2) {
    if (bytes === 0) return '0 Bytes';
    const k = 1024;
    const dm = decimals < 0 ? 0 : decimals;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(dm)) + ' ' + sizes[i];
}

// Direct DOM Event Binding
document.addEventListener('DOMContentLoaded', () => {
    console.log("DOM loaded, binding event listeners...");
    loadAuditState();

    const btnFetch = document.getElementById('btn-bkst-fetch');
    if (btnFetch) {
        btnFetch.addEventListener('click', (e) => {
            e.preventDefault();
            window.triggerBkstFetch();
        });
    }

    const btnFetchApi = document.getElementById('btn-bkst-fetch-api');
    if (btnFetchApi) {
        btnFetchApi.addEventListener('click', (e) => {
            e.preventDefault();
            window.triggerBkstFetchApi();
        });
    }

    const btnAuditSubmit = document.getElementById('btn-audit-submit-trigger');
    if (btnAuditSubmit) {
        btnAuditSubmit.addEventListener('click', (e) => {
            e.preventDefault();
            window.triggerAuditSubmit();
        });
    }

    const mainAuditInput = document.getElementById('audit-input-main');
    if (mainAuditInput) {
        mainAuditInput.addEventListener('keydown', (e) => {
            const code = e.keyCode || e.which;
            if (code === 13 || code === 10 || code === 9 || e.key === 'Enter') {
                e.preventDefault();
                window.triggerAuditSubmit();
            }
        });
        mainAuditInput.addEventListener('keyup', (e) => {
            if (e.key === 'Enter' || e.keyCode === 13) {
                e.preventDefault();
                window.triggerAuditSubmit();
            }
        });
    }

    const dropZoneSystem = document.getElementById('drop-zone-system');
    const systemFileInput = document.getElementById('system-file');
    const fileInfoSystem = document.getElementById('file-info-system');
    const nameSystem = document.getElementById('name-system');
    const sizeSystem = document.getElementById('size-system');
    const btnClearSystem = document.getElementById('btn-clear-system');
    
    const dropZoneSales = document.getElementById('drop-zone-sales');
    const salesFileInput = document.getElementById('sales-file');
    const fileInfoSales = document.getElementById('file-info-sales');
    const nameSales = document.getElementById('name-sales');
    const sizeSales = document.getElementById('size-sales');
    const btnClearSales = document.getElementById('btn-clear-sales');

    const btnCompare = document.getElementById('btn-compare');
    const statTotalInitial = document.getElementById('val-total-system') || document.getElementById('stat-total-initial');
    const statTotalSold = document.getElementById('val-total-sales') || document.getElementById('stat-total-sold');
    const statTotalMatched = document.getElementById('val-matched') || document.getElementById('stat-total-matched');
    const statTotalRemaining = document.getElementById('val-remaining') || document.getElementById('stat-total-remaining');
    
    let fileSystem = null;
    let fileSales = null;

    function checkReadyToCompare() {
        if (btnCompare) btnCompare.disabled = !(fileSystem && fileSales);
    }

    function setupDragAndDrop(dropZone, fileInput, onSelect) {
        if (!dropZone || !fileInput) return;
        ['dragenter', 'dragover'].forEach(eventName => {
            dropZone.addEventListener(eventName, (e) => {
                e.preventDefault();
                dropZone.classList.add('dragover');
            }, false);
        });

        ['dragleave', 'drop'].forEach(eventName => {
            dropZone.addEventListener(eventName, (e) => {
                e.preventDefault();
                dropZone.classList.remove('dragover');
            }, false);
        });

        dropZone.addEventListener('drop', (e) => {
            const dt = e.dataTransfer;
            const files = dt.files;
            if (files.length > 0) { onSelect(files[0]); }
        });

        fileInput.addEventListener('change', (e) => {
            if (e.target.files.length > 0) { onSelect(e.target.files[0]); }
        });
    }

    if (dropZoneSystem && systemFileInput) {
        setupDragAndDrop(dropZoneSystem, systemFileInput, (file) => {
            fileSystem = file;
            nameSystem.textContent = file.name;
            sizeSystem.textContent = formatBytes(file.size);
            dropZoneSystem.classList.add('hidden');
            fileInfoSystem.classList.remove('hidden');
            checkReadyToCompare();
        });
    }

    if (dropZoneSales && salesFileInput) {
        setupDragAndDrop(dropZoneSales, salesFileInput, (file) => {
            fileSales = file;
            nameSales.textContent = file.name;
            sizeSales.textContent = formatBytes(file.size);
            dropZoneSales.classList.add('hidden');
            fileInfoSales.classList.remove('hidden');
            checkReadyToCompare();
        });
    }

    if (btnClearSystem) {
        btnClearSystem.addEventListener('click', () => {
            fileSystem = null;
            systemFileInput.value = '';
            fileInfoSystem.classList.add('hidden');
            dropZoneSystem.classList.remove('hidden');
            checkReadyToCompare();
        });
    }

    if (btnClearSales) {
        btnClearSales.addEventListener('click', () => {
            fileSales = null;
            salesFileInput.value = '';
            fileInfoSales.classList.add('hidden');
            dropZoneSales.classList.remove('hidden');
            checkReadyToCompare();
        });
    }

    if (btnCompare) {
        btnCompare.addEventListener('click', async () => {
            if (!fileSystem || !fileSales) return;

            const formData = new FormData();
            formData.append('system_file', fileSystem);
            formData.append('sales_file', fileSales);
            
            btnCompare.disabled = true;
            btnCompare.innerHTML = `<i class="fa-solid fa-circle-notch fa-spin"></i> Karşılaştırılıyor...`;
            
            try {
                const response = await fetch('/api/compare', {
                    method: 'POST',
                    body: formData
                });
                
                const data = await response.json();
                
                if (response.ok && data.success) {
                    if (statTotalInitial) statTotalInitial.textContent = data.stats.total_system;
                    if (statTotalSold) statTotalSold.textContent = data.stats.total_sales;
                    if (statTotalMatched) statTotalMatched.textContent = data.stats.matched;
                    if (statTotalRemaining) statTotalRemaining.textContent = data.stats.remaining;

                    const overviewSection = document.getElementById('results-overview');
                    if (overviewSection) overviewSection.classList.remove('hidden');
                } else {
                    alert('Hata: ' + (data.error || 'Bilinmeyen bir hata oluştu.'));
                }
            } catch (err) {
                console.error(err);
                alert('Karşılaştırma hatası: ' + err.message);
            } finally {
                btnCompare.disabled = false;
                btnCompare.innerHTML = `<i class="fa-solid fa-bolt"></i> Karşılaştır ve Analiz Et`;
            }
        });
    }

    const btnAuditResetKoli = document.getElementById('btn-audit-reset-koli');
    const btnAuditExcel = document.getElementById('btn-dl-audit-excel');
    const btnAuditToggleMode = document.getElementById('btn-audit-toggle-mode');

    // btnAuditToggleMode is handled via inline onclick in HTML to prevent double triggers

    if (btnAuditResetKoli) {
        btnAuditResetKoli.addEventListener('click', (e) => {
            e.preventDefault();
            window.resetAudit();
        });
    }

    if (btnAuditExcel) {
        btnAuditExcel.addEventListener('click', (e) => {
            e.preventDefault();
            window.downloadAuditExcel();
        });
    }

    // Sürüm Bilgisi Yükleme
    loadSystemVersion();
});

function loadSystemVersion() {
    fetch('/api/system/version')
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                const verStr = data.version || '';
                if (verStr) {
                    document.querySelectorAll('#versionText, .version-text').forEach(el => {
                        el.textContent = verStr;
                    });
                }
                
                const h = document.getElementById('modalCommitHash');
                const d = document.getElementById('modalCommitDate');
                const m = document.getElementById('modalCommitMsg');
                if (h && data.commit_hash) h.textContent = data.commit_hash;
                if (d && data.commit_date) d.textContent = data.commit_date;
                if (m && data.commit_msg) m.textContent = data.commit_msg;
            }
        })
        .catch(e => console.warn('Version check error:', e));
}

window.showVersionModal = function() {
    let modal = document.getElementById('versionModal');
    if (!modal) {
        modal = document.createElement('div');
        modal.id = 'versionModal';
        modal.className = 'modal';
        modal.style.cssText = 'display:none; position:fixed; z-index:9999; left:0; top:0; width:100%; height:100%; background:rgba(0,0,0,0.6); backdrop-filter:blur(4px);';
        document.body.appendChild(modal);
    }
    
    modal.innerHTML = `
    <div style="background:#1e293b; color:#fff; max-width:450px; margin:10% auto; padding:24px; border-radius:16px; border:1px solid rgba(255,255,255,0.1); box-shadow:0 20px 25px -5px rgba(0,0,0,0.5);">
        <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid rgba(255,255,255,0.1); padding-bottom:12px; margin-bottom:16px;">
            <h3 style="margin:0; font-size:1.15rem; color:#38bdf8; display:flex; align-items:center; gap:8px;">
                <i class="fa-solid fa-circle-info"></i> Uygulama Sürüm Bilgisi
            </h3>
            <span onclick="closeVersionModal()" style="cursor:pointer; font-size:1.4rem; color:#94a3b8;">&times;</span>
        </div>
        <div style="font-size:0.95rem; line-height:1.8;">
            <p style="margin:6px 0;"><strong>📦 Sürüm Kodu:</strong> <span id="modalCommitHash" style="color:#38bdf8; font-family:monospace; font-weight:bold;">Yükleniyor...</span></p>
            <p style="margin:6px 0;"><strong>📅 Son Güncelleme:</strong> <span id="modalCommitDate" style="color:#f1f5f9;">-</span></p>
            <p style="margin:6px 0;"><strong>📝 Son Değişiklik Notu:</strong></p>
            <div id="modalCommitMsg" style="background:#0f172a; padding:10px 14px; border-radius:8px; font-size:0.85rem; color:#cbd5e1; border:1px solid rgba(255,255,255,0.05); margin-top:4px;">Yükleniyor...</div>
            <div style="margin-top:16px; background:rgba(34, 197, 94, 0.15); border:1px solid rgba(34, 197, 94, 0.3); color:#4ade80; padding:8px 12px; border-radius:8px; text-align:center; font-size:0.85rem; font-weight:600;">
                🟢 Sistem Güncel
            </div>
        </div>
        <div style="margin-top:16px; text-align:right;">
            <button onclick="closeVersionModal()" style="background:#3b82f6; color:#fff; border:none; padding:8px 18px; border-radius:8px; font-weight:600; cursor:pointer;">Kapat</button>
        </div>
    </div>`;
    
    modal.style.display = 'block';
    loadSystemVersion();
};

window.closeVersionModal = function() {
    const modal = document.getElementById('versionModal');
    if (modal) modal.style.display = 'none';
};

function cleanUserName(name) {
    if (!name) return "";
    let cleaned = String(name).trim().replace(/^\d+[\s\-]+/, "");
    if (cleaned.includes(" (")) {
        cleaned = cleaned.split(" (")[0].trim();
    }
    return cleaned || String(name).trim();
}

// ── Kullanıcı Bilgisi ve Oturum Kapatma (Logout) ──────────────────────────────────────────
async function loadUserInfo() {
    const userNameEl = document.getElementById('sidebar-user-name');
    const cachedName = localStorage.getItem('cached_user_name');
    if (userNameEl && cachedName && (userNameEl.textContent === 'Giriş Yapılmadı' || !userNameEl.textContent.trim())) {
        userNameEl.textContent = cachedName;
        userNameEl.title = cachedName;
    }
    try {
        const res = await fetch('/api/system/user_info');
        const data = await res.json();
        if (data.unauthenticated) {
            localStorage.removeItem('cached_user_name');
            if (userNameEl) userNameEl.textContent = 'Giriş Yapılmadı';
            if (window.location.pathname !== '/login') {
                window.location.href = '/login';
            }
            return;
        }
        if (userNameEl) {
            const displayName = cleanUserName(data.user_name || data.username || 'Giriş Yapılmadı');
            localStorage.setItem('cached_user_name', displayName);
            if (userNameEl.textContent !== displayName) {
                userNameEl.textContent = displayName;
                userNameEl.title = displayName;
            }
        }
    } catch (e) {
        console.error("User info error:", e);
    }
}

// ══════════════════════════════════════════════════════════════════════════════
// BÖLÜM 3: BİRLEŞİK SİSTEM VE AĞ DURUMU ROZETİ (İzole Modül)
// ══════════════════════════════════════════════════════════════════════════════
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
            } catch (err) { console.debug("[app] İşlem atlandı veya bildirim:", err); }
        }
    };
}

// ══════════════════════════════════════════════════════════════════════════════
// BÖLÜM 4: CANLI BAKANLIK STOK TAKİP & SAĞ ALT KÖŞE BİLDİRİM MOTORU (İzole Modül)
// ══════════════════════════════════════════════════════════════════════════════
_bkstPollInterval = null;

function formatNumber(num) {
    if (!num && num !== 0) return '0';
    return Number(num).toLocaleString('tr-TR');
}

function updateBkstFloatingWidget(opts) {
    // Kalıcı sabit widget kaldırıldı; tüm bildirimler tek tip otomatik kapanan toast üzerinden gösterilir
    const legacy = document.getElementById('bkst-floating-widget');
    if (legacy) legacy.remove();

    const { status, message, count, localCount, bkuCount, isUpdating, showToast, online } = opts || {};
    const rawCount = (typeof count === 'number') ? count : ((typeof localCount === 'number') ? localCount : parseInt(sessionStorage.getItem('bkst_last_count') || '0', 10));
    const displayCount = Math.max(0, isNaN(rawCount) ? 0 : rawCount);
    const effectiveBkuCount = (typeof bkuCount === 'number' && bkuCount > 0) ? bkuCount : parseInt(sessionStorage.getItem('bkst_bku_count') || '0', 10);
    sessionStorage.setItem('bkst_last_count', String(displayCount));
    if (effectiveBkuCount > 0) sessionStorage.setItem('bkst_bku_count', String(effectiveBkuCount));

    if (!showToast && !isUpdating) return;

    if (isUpdating && sessionStorage.getItem('dismissed_bkst-status-toast') === 'true') {
        return;
    }

    const formattedCount = formatNumber(displayCount);
    const formattedBku = formatNumber(effectiveBkuCount);

    if (isUpdating) {
        const metaInfo = displayCount > 0
            ? `<i class="fa-solid fa-boxes-stacked"></i> <span>${formattedCount} ürün • ${formattedBku} rota kontrol ediliyor</span>`
            : `<i class="fa-solid fa-satellite-dish"></i> <span>Bakanlık depo kayıtları sorgulanıyor • ${formattedBku} rota hazır</span>`;
        showNetworkToast(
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
    } else if (showToast) {
        const isOnlineSynced = (online === true && displayCount > 0);
        showStockNotificationToast(displayCount, effectiveBkuCount, isOnlineSynced, true, status, message);
    }
}
window.updateBkstFloatingWidget = updateBkstFloatingWidget;

window.toggleBkstWidget = function() {
    const t = document.getElementById('bkst-status-toast');
    if (t && typeof t._dismissToast === 'function') t._dismissToast();
    else if (t) t.remove();
};

function showInitialFetchingToast() {
    const cachedCount = parseInt(sessionStorage.getItem('bkst_last_count') || '0', 10);
    const cachedBku = parseInt(sessionStorage.getItem('bkst_bku_count') || '0', 10);
    updateBkstFloatingWidget({
        status: 'syncing',
        message: 'Bakanlık stok ve karekod verileriniz arka planda eşitleniyor...',
        count: cachedCount,
        bkuCount: cachedBku,
        isUpdating: true,
        showToast: true
    });
}

window.triggerBkstLiveSync = async function(userTriggered = false) {
    console.log("[BKST] triggerBkstLiveSync started, userTriggered:", userTriggered);
    if (userTriggered) {
        showInitialFetchingToast();
    }
    try {
        const res = await (window.apiFetch || fetch)('/api/bkst/fetch_api', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-Requested-With': 'XMLHttpRequest'
            }
        });
        const data = await res.json();
        console.log("[BKST] fetch_api response:", data);
        startBkstStatusPolling(true);
    } catch (e) {
        console.warn("[BKST] sync trigger notice:", e);
        startBkstStatusPolling(true);
    }
};

let _lastStockToastTime = 0;
function showStockNotificationToast(totalCount, bkuCount, isOnlineSuccess = false, force = false, statusStr = '', serverMsg = '', extraMeta = null) {
    const fetchingToast = document.getElementById('bkst-fetching-toast');
    if (fetchingToast) fetchingToast.remove();

    const now = Date.now();
    if (!force && (now - _lastStockToastTime < 4000)) return;
    _lastStockToastTime = now;

    const effectiveTotal = Math.max(0, Number(totalCount || 0));
    const effectiveBku = Number(bkuCount || sessionStorage.getItem('bkst_bku_count') || 908);
    const drugCount = Number(extraMeta?.drugCount || sessionStorage.getItem('bkst_drug_count') || 28);
    const isServerOnline = extraMeta?.serverOnline !== undefined ? Boolean(extraMeta.serverOnline) : (isOnlineSuccess || sessionStorage.getItem('bkst_server_online') === 'true');
    const bkuSource = extraMeta?.bkuSource || sessionStorage.getItem('bkst_bku_source') || (isServerOnline ? 'Merkez Sunucu' : 'Yerel Katalog');

    const formattedCount = effectiveTotal.toLocaleString('tr-TR');
    const formattedBku = effectiveBku.toLocaleString('tr-TR');

    if (typeof showNetworkToast !== 'function') return;

    const drugText = drugCount > 0 ? ` (<b>${drugCount} çeşit ilaç</b>)` : '';
    let metaHtml = '';
    if (isServerOnline) {
        metaHtml = `<i class="fa-solid fa-cloud-arrow-down" style="color:#34d399;"></i> <span>Merkez Sunucu: Depodaki <b>${drugCount} çeşit ilaca</b> ait <b>${formattedBku}</b> ruhsat/reçete rotası eşitlendi (Merkez Sunucu Canlı)</span>`;
    } else {
        metaHtml = `<i class="fa-solid fa-database" style="color:#38bdf8;"></i> <span>Yerel Katalog: Depodaki <b>${drugCount} çeşit ilaca</b> ait <b>${formattedBku}</b> reçete/ruhsat rotası devrede</span>`;
    }

    // 1. Durum: Bakanlıktan veya Merkez Sunucudan bu bayiye ait gerçek stok veya yerel depo stoğu hazırsa
    if (effectiveTotal > 0) {
        sessionStorage.removeItem('dismissed_bkst-status-toast');
        showNetworkToast(
            `<b>${formattedCount} ürün</b> eşitlendi.`,
            'success',
            3200,
            {
                id: 'bkst-status-toast',
                title: 'Bakanlık Stoğu',
                badgeText: 'GÜNCEL'
            }
        );
        return;
    }

    // 3. Durum: Bayinin Bakanlıkta kaydı yoksa veya deposunda 0 ürün varsa
    const zeroBody = (statusStr === 'error' && serverMsg)
        ? serverMsg
        : 'Bu bayiye ait Bakanlık depo stok kaydı bulunamadı (<b>0 ürün</b>).';
    showNetworkToast(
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
}
window.showStockNotificationToast = showStockNotificationToast;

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
                        updateBkstFloatingWidget({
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
                        sessionStorage.setItem('bkst_initial_toast_shown', 'true');
                        sessionStorage.setItem('bkst_last_seen_stock', String(totalCount));
                        sessionStorage.setItem('bkst_last_seen_routes', String(bkuCount));
                        showStockNotificationToast(totalCount, bkuCount, isOnlineSuccess, true, data.status, data.message, { drugCount, bkuSource, serverOnline });
                    }

                    if (typeof window.loadWarehouseStock === 'function') {
                        window.loadWarehouseStock();
                    }
                }
            }
        } catch (err) {
            console.debug("[BKST] polling err:", err);
            if (attempts > 35) {
                clearInterval(_bkstPollInterval);
                _bkstPollInterval = null;
            }
        }
    }, 1500);
}

async function initBkstLiveStockMonitor() {
    const curPath = window.location.pathname.toLowerCase();
    if (curPath === '/login' || curPath.startsWith('/admin')) return;

    // Tam ekran eski yükleme katmanı ve eski sabit widget varsa kesinlikle kaldır
    const legacyLoader = document.getElementById('auto-sync-loader');
    if (legacyLoader) legacyLoader.style.display = 'none';
    const legacyWidget = document.getElementById('bkst-floating-widget');
    if (legacyWidget) legacyWidget.remove();

    // URL'deki force_sync=1 / app_launch=1 parametrelerini temizle ki sayfa yenilenince tekrar tekrar tetiklenmesin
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
    sessionStorage.removeItem('dismissed_bkst-status-toast');
    sessionStorage.removeItem('just_logged_in');
    sessionStorage.removeItem('dealer_stock_toast_required');
    localStorage.removeItem('dealer_stock_sync_needed');

    // Yeni giriş yapıldıysa veya force_sync istendiyse arka planda tazelemeyi başlat
    if (isExplicitSync || isJustLoggedIn) {
        window.triggerBkstLiveSync(false);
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
            const bkuCount = data.bku_routes_count || cachedBku || 908;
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

            // 🎯 YALNIZCA İLK GİRİŞTE VEYA BAKANLIK / SUNUCUDAN GERÇEK BİR GÜNCELLEME GELDİĞİNDE GÖSTER
            // Sayfa değiştirmelerde (cikis -> depo -> cikis_listesi vb.) gereksiz yere tekrar tekrar çıkmaz
            // 🎯 YALNIZCA İLK GİRİŞTE VEYA VERİ DEĞİŞTİĞİNDE GÖSTER
            // Sayfa değiştirmelerde (cikis -> depo -> cikis_listesi vb.) bildirim spamı yapmaz
            const lastSeenCount = parseInt(sessionStorage.getItem('bkst_last_seen_stock') || '-1', 10);
            const lastSeenRoutes = parseInt(sessionStorage.getItem('bkst_last_seen_routes') || '-1', 10);
            const hasDataChanged = (lastSeenCount !== -1 && (totalCount !== lastSeenCount || bkuCount !== lastSeenRoutes));
            const alreadyShownInitial = sessionStorage.getItem('bkst_initial_toast_shown') === 'true';
            const shouldShowToast = (!alreadyShownInitial) || isExplicitSync || isJustLoggedIn || hasDataChanged;

            if (shouldShowToast && totalCount > 0) {
                sessionStorage.setItem('bkst_initial_toast_shown', 'true');
                sessionStorage.setItem('bkst_last_seen_stock', String(totalCount));
                sessionStorage.setItem('bkst_last_seen_routes', String(bkuCount));
                showStockNotificationToast(totalCount, bkuCount, true, false, data.status || 'done', data.message, { drugCount, bkuSource, serverOnline });
            } else if (shouldShowToast && data.status === 'idle') {
                sessionStorage.setItem('bkst_initial_toast_shown', 'true');
                showInitialFetchingToast();
                window.triggerBkstLiveSync(false);
                return;
            } else if (shouldShowToast) {
                sessionStorage.setItem('bkst_initial_toast_shown', 'true');
                showStockNotificationToast(totalCount, bkuCount, false, false, data.status, data.message, { drugCount, bkuSource, serverOnline });
            } else {
                sessionStorage.setItem('bkst_last_seen_stock', String(totalCount));
                sessionStorage.setItem('bkst_last_seen_routes', String(bkuCount));
            }
        }
    } catch (e) {
        console.debug("[BKST] Initial status fetch notice:", e);
    }
}
window.initBkstLiveStockMonitor = initBkstLiveStockMonitor;

async function checkWebSystemUpdate() {
    return await performStartupUpdateCheck();
}

async function initApp() {
    if (window.location.pathname.toLowerCase() === '/login') {
        return;
    }

    // 0. Önceki sayfadan süresi dolmadan geçilen bildirimleri anında geri yükle
    restoreUnexpiredToasts();

    // 1. Sağ alt köşedeki canlı Bakanlık Stok Takip ve Eşitleme Kartını ANINDA başlat
    initBkstLiveStockMonitor();

    loadUserInfo();
    loadSystemVersion();

    // 2. Güncelleme kontrolünü sayfa açılışı tamamlandıktan sonra (4 sn gecikmeli) arka planda çalıştır (Fare loading kalmasını önler)
    setTimeout(() => {
        performStartupUpdateCheck().catch(err => console.debug("Startup update notice:", err));
    }, 4000);
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initApp);
} else {
    initApp();
}

// ── MANUEL SUNUCU SENKRONİZASYON TETİKLEYİCİSİ (BUTON İLE) ─────────────────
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
            const shortMsg = data.message || data.error || 'Merkez sunucu çevrimdışı. Kayıtlar yerel depoda güvende, sunucu açıldığında otomatik eşitlenecektir.';
            if (typeof showNetworkToast === 'function') {
                showNetworkToast('ℹ️ ' + shortMsg, 'info', 5000, { id: 'sync-status-toast', title: 'Yerel Güvenli Mod', forceShow: true });
            } else {
                alert(shortMsg);
            }
            return;
        }
        if (data.success) {
            const successMsg = data.message || 'Tüm kayıtlar ana sunucu ile başarıyla eşitlendi.';
            if (typeof showNetworkToast === 'function') {
                showNetworkToast('✅ ' + successMsg, 'success', 5000, { id: 'sync-status-toast', title: 'Senkronizasyon Tamamlandı', forceShow: true });
            } else {
                alert('✅ ' + successMsg);
            }
            // Sayfadaki güncel listeyi yeniden yükle
            if (typeof loadRecent === 'function') loadRecent();
            if (typeof loadList === 'function') loadList();
            if (typeof loadRecentScans === 'function') loadRecentScans();
            if (typeof loadExitList === 'function') loadExitList();
        } else {
            const errMsg = data.error || data.message || 'Kayıtlar yerel depoya kaydedildi. Sunucu bağlantısı bekleniyor.';
            if (typeof showNetworkToast === 'function') {
                showNetworkToast('ℹ️ ' + errMsg, 'warn', 5000, { id: 'sync-status-toast', title: 'Senkronizasyon Bildirimi', forceShow: true });
            } else {
                alert(errMsg);
            }
        }
    } catch (e) {
        const fallbackMsg = 'Merkez sunucuya ulaşılamadı. Kayıtlar yerel depoda güvende tutuluyor.';
        if (typeof showNetworkToast === 'function') {
            showNetworkToast('ℹ️ ' + fallbackMsg, 'info', 5000, { id: 'sync-status-toast', title: 'Yerel Mod Devrede', forceShow: true });
        } else {
            alert(fallbackMsg);
        }
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = origHtml;
        }
    }
};

// ==============================================================================
// 🌐 CANLI AĞ, İNTERNET & OTOMATİK SENKRONİZASYON MOTORU
// ==============================================================================
(function initNetworkWatcher() {
    let _wasOnline = true;
    let _lastPendingCount = 0;
    let _isSyncing = false;
    let _pollTimer = null;

    const showNetworkToast = window.showNetworkToast;

    let _lastNetworkData = { tunnel_active: false, is_main_server: false, server_connected: false };

    function updateNetworkBadgeUI(isOnline, pendingCount = 0, isMainServer = false, tunnelActive = false) {
        if (typeof window.triggerGlobalNetworkCheck === 'function') {
            window.triggerGlobalNetworkCheck();
            return;
        }
        if (typeof window.updateSystemStatusPill === 'function') {
            if (tunnelActive || _lastNetworkData.server_connected || isMainServer) {
                const effectiveCount = isMainServer ? 0 : pendingCount;
                const activeText = (effectiveCount > 0) ? `Merkez Sunucu Canlı (${effectiveCount})` : 'Merkez Sunucu Canlı';
                window.updateSystemStatusPill(true, activeText, 'Merkez sunucu ve dış erişim tüneli aktif. Canlı senkronizasyon devrede. (Tıklayarak Şimdi Eşitleyin)', effectiveCount);
            } else if (isOnline) {
                const effectiveCount = isMainServer ? 0 : pendingCount;
                const waitingText = effectiveCount > 0 ? `Merkez Sunucu Kapalı (${effectiveCount} Yerelde)` : 'Merkez Sunucu Kapalı (Yerel Mod)';
                window.updateSystemStatusPill('local', waitingText, 'Merkez sunucuya erişilemiyor. Tüm işlemler yerel depoda güvenle saklanmaktadır.', effectiveCount);
            } else {
                const effectiveCount = isMainServer ? 0 : pendingCount;
                window.updateSystemStatusPill(false, 'Çevrimdışı (Bağlantı Yok)', 'Ağ bağlantısı yok. Okutmalarınız yerel depoya kaydedilmektedir.', effectiveCount);
            }
        }
    }

    async function triggerAutoSyncOnOnline() {
        if (_isSyncing) return;
        _isSyncing = true;
        const badge = document.getElementById('global-network-badge');
        if (badge) badge.classList.add('syncing');

        try {
            const res = await (window.apiFetch || fetch)('/api/sync/manual', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest' }
            });
            const data = await res.json();
            if (data && data.success && data.tunnel_active !== false) {
                showNetworkToast('✅ Tüm bekleyen kayıtlar ana sunucuyla başarıyla eşitlendi!', 'success');
                if (typeof loadRecent === 'function') loadRecent();
                if (typeof loadList === 'function') loadList();
                if (typeof loadRecentScans === 'function') loadRecentScans();
                if (typeof loadExitList === 'function') loadExitList();
            }
        } catch (e) {
            console.warn('Otomatik senkron hatası:', e);
        } finally {
            _isSyncing = false;
            if (badge) badge.classList.remove('syncing');
            checkNetworkStatus();
        }
    }

    async function checkNetworkStatus() {
        try {
            const res = await fetch('/api/system/network_status', {
                method: 'GET',
                headers: { 'X-Requested-With': 'XMLHttpRequest' },
                cache: 'no-store'
            });

            if (!res.ok) {
                // Sayfa geçişlerinde tekil gecikmeleri bağlantı yok sayma
                return;
            }

            const data = await res.json();
            const isOnline = Boolean(data.has_internet || data.server_connected || data.is_main_server);
            const pendingCount = data.pending_sync_count || 0;
            const tunnelActive = Boolean(data.tunnel_active);
            _lastPendingCount = pendingCount;
            _lastNetworkData = {
                tunnel_active: tunnelActive,
                is_main_server: Boolean(data.is_main_server),
                server_connected: Boolean(data.server_connected)
            };

            updateNetworkBadgeUI(isOnline, pendingCount, data.is_main_server, tunnelActive);

            // Tünel veya internet kopukken tekrar geri geldiyse:
            if (!_wasOnline && (isOnline || tunnelActive)) {
                _wasOnline = true;
                if (tunnelActive && pendingCount > 0) {
                    triggerAutoSyncOnOnline();
                }
            } else if (_wasOnline && !isOnline && !navigator.onLine) {
                _wasOnline = false;
                showNetworkToast('⚠️ Ağ Bağlantısı Kesildi! Sistem yerel çevrimdışı moda geçti. Okutmalar yerel depoya güvenle kaydedilmeye devam edecektir.', 'warn');
            }

        } catch (err) {
            if (err && (err.name === 'AbortError' || (err.message && err.message.includes('abort')))) {
                return;
            }
            if (!navigator.onLine) {
                _lastNetworkData = { tunnel_active: false, is_main_server: false, server_connected: false };
                updateNetworkBadgeUI(false, _lastPendingCount, false, false);
                if (_wasOnline) {
                    _wasOnline = false;
                    showNetworkToast('⚠️ Ağ bağlantısı koptu. Çevrimdışı mod devrede.', 'warn');
                }
            }
        }
    }

    let _lastBadgeClickTime = 0;
    window.handleNetworkBadgeClick = function() {
        const now = Date.now();
        if (now - _lastBadgeClickTime < 1000) return; // Çift tıklamayı engelle
        _lastBadgeClickTime = now;

        if (_isSyncing) {
            showNetworkToast('⏳ Eşitleme işlemi zaten devam ediyor...', 'info', 3000, { id: 'sync-status-toast', title: 'Senkronizasyon Sürüyor' });
            return;
        }

        showNetworkToast('🔄 Sunucu ile senkronizasyon kontrol ediliyor ve eşitleniyor...', 'syncing', 8000, { id: 'sync-status-toast', title: 'Senkronizasyon Kontrolü', forceShow: true });
        window.triggerServerSync();
    };

    window.addEventListener('online', () => {
        checkNetworkStatus();
    });

    window.addEventListener('offline', () => {
        _wasOnline = false;
        updateNetworkBadgeUI(false, _lastPendingCount, false);
        showNetworkToast('⚠️ İnternet Bağlantısı Kesildi! Sistem yerel çevrimdışı modda çalışıyor.', 'warn');
    });

    // Sayfa açıldığında ilk kontrol ve 20 saniyede bir yoklama (arka plandayken durur)
    function startNetworkPolling() {
        if (_pollTimer) return;
        _pollTimer = setInterval(checkNetworkStatus, 20000);
    }
    function stopNetworkPolling() {
        if (_pollTimer) {
            clearInterval(_pollTimer);
            _pollTimer = null;
        }
    }

    setTimeout(checkNetworkStatus, 500);
    startNetworkPolling();

    document.addEventListener('visibilitychange', () => {
        if (document.hidden) {
            stopNetworkPolling();
        } else {
            checkNetworkStatus();
            startNetworkPolling();
        }
    });
})();

/* ══════════════════════════════════════════════════════════════
   EXCEL'DEN ÇIKIŞ LİSTESİNE VERİ ÇEKME & ÇOKLU YAPIŞTIRMA MODÜLÜ
   ══════════════════════════════════════════════════════════════ */
if (typeof window.__isPageUnloading === 'undefined') {
    window.__isPageUnloading = false;
    window.addEventListener('beforeunload', function() { window.__isPageUnloading = true; });
    window.addEventListener('pagehide', function() { window.__isPageUnloading = true; });
}

async function handleExitExcelUpload(inputElement) {
    if (!inputElement || !inputElement.files || !inputElement.files[0]) return;
    const file = inputElement.files[0];

    const formData = new FormData();
    formData.append('file', file);
    formData.append('force_import', '1');

    const btn = document.getElementById('btn-excel-upload') || document.getElementById('btn-excel-upload-list');
    const oldHtml = btn ? btn.innerHTML : '';
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Excel Yükleniyor...';
    }

    try {
        const res = await fetch('/api/cikis/excel_yukle', {
            method: 'POST',
            body: formData,
            headers: { 'X-Requested-With': 'XMLHttpRequest' },
            credentials: 'same-origin'
        });
        let data = null;
        try {
            data = await res.json();
        } catch (jsonErr) {
            throw new Error(`Sunucu geçersiz yanıt verdi (HTTP ${res.status})`);
        }
        if (!res.ok) {
            throw new Error(data && (data.error || data.message) ? (data.error || data.message) : `HTTP ${res.status}`);
        }
        if (data.success) {
            alert(`✅ ${data.message || (data.eklenen + ' adet ürün başarıyla eklendi!')}`);
            try { if (typeof loadRecent === 'function') loadRecent(); } catch(e){}
            try { if (typeof loadList === 'function') loadList(); } catch(e){}
            try { if (typeof window.loadRecent === 'function') window.loadRecent(); } catch(e){}
            try { if (typeof window.loadList === 'function') window.loadList(); } catch(e){}
        } else {
            alert(`❌ Hata: ${data.error || 'Excel yüklenirken bir problem oluştu.'}`);
        }
    } catch (err) {
        alert('❌ Excel dosyası yüklenirken hata oluştu: ' + (err.message || err));
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = oldHtml;
        }
        inputElement.value = '';
    }
}
window.handleExitExcelUpload = handleExitExcelUpload;

window.handleBatchQrPaste = async function(lines) {
    if (!lines || !lines.length) return;
    const count = lines.length;
    if (!confirm(`📋 Panodan kopyalanan ${count} adet karekod tespit edildi.\n\nTümünü tek seferde çıkış listesine eklemek istiyor musunuz?`)) {
        return;
    }

    const barkodInput = document.getElementById('barkod-input');
    if (barkodInput) {
        barkodInput.disabled = true;
        barkodInput.placeholder = `${count} adet ürün işleniyor...`;
    }

    try {
        const res = await fetch('/api/cikis/excel_yukle', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest' },
            credentials: 'same-origin',
            body: JSON.stringify({ karekodlar: lines, force_import: true })
        });
        let data = null;
        try {
            data = await res.json();
        } catch (jsonErr) {
            if (window.__isPageUnloading || document.visibilityState === 'hidden') return;
            throw new Error(`Sunucu geçersiz yanıt verdi (HTTP ${res.status})`);
        }
        if (!res.ok) {
            throw new Error(data && (data.error || data.message) ? (data.error || data.message) : `HTTP ${res.status}`);
        }
        if (data.success) {
            alert(`✅ ${data.message || (data.eklenen + ' adet ürün başarıyla eklendi!')}`);
            ['loadRecent', 'loadList', 'loadRecentScans', 'loadExitList'].forEach(fn => {
                if (typeof window[fn] === 'function') window[fn]();
            });
        } else {
            alert(`❌ Hata: ${data.error || 'Aktarım başarısız.'}`);
        }
    } catch (err) {
        if (window.__isPageUnloading || document.visibilityState === 'hidden' || (err && (err.name === 'AbortError' || (err.message && err.message.includes('Failed to fetch'))))) {
            console.warn('Sayfa geçişi sırasında çoklu karekod yükleme arka planda devam ediyor:', err);
            return;
        }
        alert('❌ Çoklu karekod aktarımı sırasında hata: ' + (err.message || err));
    } finally {
        if (barkodInput) {
            barkodInput.disabled = false;
            barkodInput.placeholder = 'Karekod okutun veya yazın...';
            barkodInput.focus();
        }
    }
};





/* ==============================================================================
   📱 NATIVE MOBİL UYGULAMA MOTORU VE KABUĞU (MOBILE APP ENGINE & SHELL)
   ============================================================================== */

(function() {
    function getCleanDealerName() {
        var el = document.getElementById('sidebar-user-name') || document.querySelector('.user-name-title');
        if (el && el.textContent.trim()) {
            return el.textContent.trim();
        }
        return 'Yetkili Bayi';
    }

    function initMobileAppShell() {
        if (document.getElementById('mobileAppHeader')) return;

        var dealerName = getCleanDealerName();
        var glnMatch = document.body.innerHTML.match(/GLN:\s*([0-9a-zA-Z\-]+)/);
        var dealerGln = glnMatch ? glnMatch[1] : '';
        var isStaff = document.body.innerHTML.indexOf('ÇALIŞAN SAYIM MODU') !== -1 || document.body.innerHTML.indexOf('mobile_quick_login') !== -1;
        var isAdmin = document.body.innerHTML.indexOf('SÜPER YÖNETİCİ MODU') !== -1 || document.body.innerHTML.indexOf('admin_panel') !== -1;

        // 1. NATIVE ÜST MOBİL APP BAR
        var header = document.createElement('header');
        header.className = 'mobile-app-header';
        header.id = 'mobileAppHeader';
        header.innerHTML = `
            <div class="mobile-header-left">
                <a href="/cikis" class="mobile-brand-icon">
                    <i class="fa-solid fa-qrcode"></i>
                </a>
                <div class="mobile-brand-info">
                    <span class="mobile-brand-title">QR Compare</span>
                    <span class="mobile-brand-badge" id="mobileDealerBadge">
                        <i class="fa-solid ${isStaff ? 'fa-user-gear' : (isAdmin ? 'fa-crown' : 'fa-store')}"></i>
                        <span id="mobileDealerName">${dealerName}</span>
                    </span>
                </div>
            </div>
            <div class="mobile-header-right">
                <button type="button" class="mobile-btn-icon" id="mobileAudioToggleBtn" onclick="toggleAudioBeep()" title="Ses Bildirimi">
                    <i class="fa-solid ${localStorage.getItem('qr_beep_muted') === 'true' ? 'fa-volume-xmark' : 'fa-volume-high'}" id="mobileAudioIcon" style="color:${localStorage.getItem('qr_beep_muted') === 'true' ? '#f87171' : '#38bdf8'}"></i>
                </button>
                <div class="mobile-net-dot online" id="mobileNetDot" onclick="triggerManualSync()" title="Canlı Senkronizasyon (Eşitlemek için dokunun)"></div>
                <button type="button" class="mobile-btn-icon mobile-menu-trigger" onclick="toggleMobileAppDrawer(true)" title="Menü">
                    <i class="fa-solid fa-bars-staggered"></i>
                </button>
            </div>
        `;
        document.body.prepend(header);

        // 2. NATIVE ALT ÇEKMECE (DRAWER / BOTTOM SHEET)
        var backdrop = document.createElement('div');
        backdrop.className = 'mobile-drawer-backdrop';
        backdrop.id = 'mobileDrawerBackdrop';
        backdrop.onclick = function() { toggleMobileAppDrawer(false); };
        document.body.appendChild(backdrop);

        var drawer = document.createElement('aside');
        drawer.className = 'mobile-app-drawer';
        drawer.id = 'mobileAppDrawer';
        drawer.innerHTML = `
            <div class="drawer-drag-pill" onclick="toggleMobileAppDrawer(false)"></div>
            <div class="drawer-header">
                <div class="drawer-user-card">
                    <div class="drawer-user-avatar">
                        <i class="fa-solid ${isAdmin ? 'fa-crown' : 'fa-user-circle'}"></i>
                    </div>
                    <div class="drawer-user-details">
                        <h4 id="drawerUserName">${dealerName}</h4>
                        <div class="drawer-user-meta">
                            ${dealerGln ? `<span class="meta-chip">GLN: ${dealerGln}</span>` : ''}
                            <span class="meta-chip" style="color:#34d399;"><span style="color:#10b981;">●</span> ${isStaff ? 'Çalışan Modu' : 'Online'}</span>
                        </div>
                    </div>
                </div>
                <button type="button" class="btn-close-drawer" onclick="toggleMobileAppDrawer(false)">
                    <i class="fa-solid fa-xmark"></i>
                </button>
            </div>

            <div class="drawer-body">
                <div class="drawer-section-title">UYGULAMA MODÜLLERİ</div>
                <div class="drawer-menu-grid">
                    <a href="/cikis" class="drawer-menu-item">
                        <div class="drawer-item-icon color-primary"><i class="fa-solid fa-barcode"></i></div>
                        <div class="drawer-item-text">
                            <span class="title">Sistemden Çıkış</span>
                        </div>
                    </a>
                    <a href="/cikis-listesi" class="drawer-menu-item">
                        <div class="drawer-item-icon color-indigo"><i class="fa-solid fa-list-check"></i></div>
                        <div class="drawer-item-text">
                            <span class="title">Çıkış Listesi</span>
                        </div>
                    </a>
                    <a href="/depo_stoklari" class="drawer-menu-item">
                        <div class="drawer-item-icon color-emerald"><i class="fa-solid fa-boxes-stacked"></i></div>
                        <div class="drawer-item-text">
                            <span class="title">Depo Stokları</span>
                        </div>
                    </a>
                    <a href="/stok-esitleme" class="drawer-menu-item">
                        <div class="drawer-item-icon color-amber"><i class="fa-solid fa-scale-balanced"></i></div>
                        <div class="drawer-item-text">
                            <span class="title">Terek Eşitle</span>
                        </div>
                    </a>
                    <a href="/bayiye-cikis" class="drawer-menu-item">
                        <div class="drawer-item-icon color-cyan"><i class="fa-solid fa-truck-ramp-box"></i></div>
                        <div class="drawer-item-text">
                            <span class="title">Bayiye Çıkış</span>
                        </div>
                    </a>
                    <a href="/depo_kabul" class="drawer-menu-item">
                        <div class="drawer-item-icon color-purple"><i class="fa-solid fa-inbox"></i></div>
                        <div class="drawer-item-text">
                            <span class="title">Depo Kabul</span>
                        </div>
                    </a>
                    <a href="/kullaniciya-satis" class="drawer-menu-item">
                        <div class="drawer-item-icon color-blue"><i class="fa-solid fa-tractor"></i></div>
                        <div class="drawer-item-text">
                            <span class="title">Çiftçiye Satış</span>
                        </div>
                    </a>
                    <a href="/istatistikler" class="drawer-menu-item">
                        <div class="drawer-item-icon color-rose"><i class="fa-solid fa-chart-pie"></i></div>
                        <div class="drawer-item-text">
                            <span class="title">İstatistikler</span>
                        </div>
                    </a>
                    <a href="/ayarlar" class="drawer-menu-item">
                        <div class="drawer-item-icon color-slate"><i class="fa-solid fa-gear"></i></div>
                        <div class="drawer-item-text">
                            <span class="title">Ayarlar</span>
                        </div>
                    </a>
                    <a href="/mobil_sayim" class="drawer-menu-item">
                        <div class="drawer-item-icon color-warning"><i class="fa-solid fa-bolt"></i></div>
                        <div class="drawer-item-text">
                            <span class="title">Hızlı Sayım</span>
                        </div>
                    </a>
                </div>

                <div class="drawer-footer-actions">
                    <button type="button" class="drawer-btn-sync" onclick="triggerManualSync()">
                        <i class="fa-solid fa-rotate"></i> Şimdi Senkronize Et
                    </button>
                    <a href="/logout" class="drawer-btn-logout" onclick="logoutUser(); return false;">
                        <i class="fa-solid fa-power-off"></i> Çıkış Yap
                    </a>
                </div>
            </div>
        `;
        document.body.appendChild(drawer);

        // 3. NATIVE SABİT ALT TAB NAVİGASYON
        var bottomNav = document.querySelector('.global-mobile-nav');
        if (!bottomNav) {
            bottomNav = document.createElement('nav');
            bottomNav.className = 'global-mobile-nav';
            document.body.appendChild(bottomNav);
        }
        var curPath = (window.location.pathname || '/').replace(/\/$/, '') || '/';
        bottomNav.innerHTML = `
            <a href="/cikis" class="global-nav-item ${curPath === '/cikis' || curPath === '' ? 'active' : ''}">
                <div class="nav-icon-wrap"><i class="fa-solid fa-barcode"></i></div>
                <span>Çıkış</span>
            </a>
            <a href="/cikis-listesi" class="global-nav-item ${curPath === '/cikis-listesi' || curPath === '/cikis_listesi' ? 'active' : ''}">
                <div class="nav-icon-wrap">
                    <i class="fa-solid fa-list-check"></i>
                    <span class="nav-counter-badge" id="bottomNavCounter" style="display:none;">0</span>
                </div>
                <span>Liste</span>
            </a>
            <a href="/depo_stoklari" class="global-nav-item ${curPath.indexOf('depo_stok') !== -1 ? 'active' : ''}">
                <div class="nav-icon-wrap"><i class="fa-solid fa-boxes-stacked"></i></div>
                <span>Stoklar</span>
            </a>
            <a href="/mobil_sayim" class="global-nav-item ${curPath === '/mobil_sayim' ? 'active' : ''}">
                <div class="nav-icon-wrap hero-scanner-tab"><i class="fa-solid fa-bolt"></i></div>
                <span>Sayım</span>
            </a>
            <button type="button" class="global-nav-item" onclick="toggleMobileAppDrawer(true)">
                <div class="nav-icon-wrap"><i class="fa-solid fa-bars-staggered"></i></div>
                <span>Menü</span>
            </button>
        `;

        // Canlı Bekleyen Sayacını Güncelle
        updateBottomNavBadge();
    }

    function updateBottomNavBadge() {
        var badge = document.getElementById('bottomNavCounter');
        if (!badge) return;
        var pendingEl = document.getElementById('pending-sync-badge');
        var count = 0;
        if (pendingEl && parseInt(pendingEl.textContent, 10) > 0) {
            count = parseInt(pendingEl.textContent, 10);
        } else {
            var counterEl = document.querySelector('.counter-bar .cnt');
            if (counterEl && parseInt(counterEl.textContent, 10) > 0) {
                count = parseInt(counterEl.textContent, 10);
            }
        }
        if (count > 0) {
            badge.textContent = count > 99 ? '99+' : count;
            badge.style.display = 'block';
        } else {
            badge.style.display = 'none';
        }
    }

    window.toggleMobileAppDrawer = function(isOpen) {
        var drawer = document.getElementById('mobileAppDrawer');
        var backdrop = document.getElementById('mobileDrawerBackdrop');
        if (!drawer || !backdrop) return;
        if (isOpen) {
            backdrop.classList.add('active');
            drawer.classList.add('active');
            document.body.style.overflow = 'hidden';
            if (window.navigator && window.navigator.vibrate) {
                window.navigator.vibrate(25);
            }
        } else {
            drawer.classList.remove('active');
            backdrop.classList.remove('active');
            document.body.style.overflow = '';
        }
    };

    window.toggleAudioBeep = function() {
        var isMuted = localStorage.getItem('qr_beep_muted') === 'true';
        var newMuted = !isMuted;
        localStorage.setItem('qr_beep_muted', newMuted ? 'true' : 'false');
        var icon = document.getElementById('mobileAudioIcon');
        if (icon) {
            icon.className = newMuted ? 'fa-solid fa-volume-xmark' : 'fa-solid fa-volume-high';
            icon.style.color = newMuted ? '#f87171' : '#38bdf8';
        }
        if (window.navigator && window.navigator.vibrate) {
            window.navigator.vibrate(newMuted ? [40, 40] : [60]);
        }
    };

    window.triggerManualSync = async function() {
        var dot = document.getElementById('mobileNetDot');
        if (dot) {
            dot.style.animation = 'spin 1s linear infinite';
        }
        try {
            if (typeof window.forceSyncNow === 'function') {
                await window.forceSyncNow();
            } else if (typeof window.handleNetworkBadgeClick === 'function') {
                await window.handleNetworkBadgeClick();
            }
        } catch (e) {
            console.warn('Sync notice:', e);
        } finally {
            if (dot) {
                dot.style.animation = 'pulseNetDot 2s infinite';
            }
            if (window.navigator && window.navigator.vibrate) {
                window.navigator.vibrate([30, 30]);
            }
            updateBottomNavBadge();
        }
    };

    // Sayfa hazır olduğunda mobil kabuğu çalıştır
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initMobileAppShell);
    } else {
        initMobileAppShell();
    }
})();

