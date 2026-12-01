/**
 * BÖLÜM 1: ÇEKİRDEK YARDIMCILAR, HTML ESCAPE, SES MOTORU & SAĞ ALT BİLDİRİM TOAST MOTORU
 * (01_core_utils.js)
 * Bu modül tamamen bağımsızdır ve diğer modüllerden izole çalışır.
 */
(function initCoreUtilsModule() {
    'use strict';

    window.esc = function(str) {
        if (str === null || str === undefined) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    };

    window.escAttr = function(str) {
        if (str === null || str === undefined) return '';
        return String(str)
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    };

    window.escapeHtml = window.esc;

    window.playStockChime = function playStockChime() {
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
            osc.frequency.setValueAtTime(587.33, now);
            osc.frequency.exponentialRampToValueAtTime(880.00, now + 0.14);
            gain.gain.setValueAtTime(0.09, now);
            gain.gain.exponentialRampToValueAtTime(0.001, now + 0.65);
            osc.connect(gain);
            gain.connect(ctx.destination);
            osc.start(now);
            osc.stop(now + 0.65);
        } catch (e) {}
    };

    window.showNetworkToast = function showNetworkToast(msg, type = 'info', duration = 6000, options = {}) {
        options = options || {};
        const toastId = options.id || '';

        const legacyWidget = document.getElementById('bkst-floating-widget');
        if (legacyWidget) legacyWidget.remove();

        let container = document.getElementById('network-toast-container');
        if (!container) {
            container = document.createElement('div');
            container.id = 'network-toast-container';
            document.body.appendChild(container);
        }
        container.style.cssText = 'position:fixed !important; bottom:24px !important; right:24px !important; z-index:99999999 !important; display:flex !important; flex-direction:column-reverse !important; align-items:stretch !important; gap:12px !important; pointer-events:none !important; width:370px !important; max-width:calc(100vw - 32px) !important;';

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
        const effectiveDuration = (typeof duration === 'number' && duration > 0) ? duration : 6000;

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

        if (toastId) {
            const existing = document.getElementById(toastId);
            if (existing && !existing._isDismissing && typeof existing._updateInPlace === 'function') {
                existing._updateInPlace(tConf, buildInnerContentHtml(), options.iconClass || tConf.iconClass, effectiveDuration, type);
                return existing;
            } else if (existing) {
                existing.remove();
            }
        }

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
            width: 100% !important;
            flex-shrink: 0 !important;
            box-sizing: border-box !important;
            background: rgba(15, 23, 42, 0.96) !important;
            border: 1px solid rgba(255, 255, 255, 0.12) !important;
            border-left: 4px solid ${tConf.accent} !important;
            color: #f8fafc !important;
            padding: 13px 15px 15px 15px !important;
            border-radius: 14px !important;
            font-family: Inter, Segoe UI, sans-serif !important;
            box-shadow: 0 14px 34px rgba(0, 0, 0, 0.65) !important;
            display: flex !important;
            align-items: flex-start !important;
            justify-content: space-between !important;
            gap: 11px !important;
            pointer-events: auto !important;
            animation: toastSlideInUp 0.28s cubic-bezier(0.16, 1, 0.3, 1) !important;
            backdrop-filter: blur(16px) !important;
            transition: border-color 0.25s ease, background 0.25s ease !important;
        `;

        const iconWrap = document.createElement('div');
        iconWrap.style.cssText = `width:34px !important; height:34px !important; border-radius:9px !important; background:${tConf.iconBg} !important; border:1px solid ${tConf.iconBorder} !important; display:flex !important; align-items:center !important; justify-content:center !important; color:${tConf.iconColor} !important; font-size:1rem !important; flex-shrink:0 !important; margin-top:1px !important; transition:all 0.25s ease !important;`;
        iconWrap.innerHTML = `<i class="${options.iconClass || tConf.iconClass}"></i>`;
        toast.appendChild(iconWrap);

        const contentWrap = document.createElement('div');
        contentWrap.style.cssText = 'flex:1 !important; min-width:0 !important;';
        contentWrap.innerHTML = buildInnerContentHtml();
        toast.appendChild(contentWrap);

        const closeBtn = document.createElement('button');
        closeBtn.innerHTML = '&times;';
        closeBtn.title = 'Bildirimi Kapat';
        closeBtn.style.cssText = 'background:rgba(255,255,255,0.06) !important; border:1px solid rgba(255,255,255,0.1) !important; color:#94a3b8 !important; width:24px !important; height:24px !important; border-radius:7px !important; font-size:1.1rem !important; line-height:1 !important; cursor:pointer !important; padding:0 !important; display:flex !important; align-items:center !important; justify-content:center !important; flex-shrink:0 !important; transition:all 0.15s ease !important;';
        closeBtn.onmouseenter = () => { closeBtn.style.color = '#ffffff'; closeBtn.style.background = 'rgba(239,68,68,0.25)'; };
        closeBtn.onmouseleave = () => { closeBtn.style.color = '#94a3b8'; closeBtn.style.background = 'rgba(255,255,255,0.06)'; };
        closeBtn.onclick = (e) => {
            e.stopPropagation();
            dismissToast();
        };
        toast.appendChild(closeBtn);

        const progressBar = document.createElement('div');
        progressBar.style.cssText = `position:absolute !important; bottom:0 !important; left:0 !important; height:3px !important; background:${tConf.accent} !important; opacity:0.75 !important; animation:toastProgressShrink ${effectiveDuration}ms linear forwards !important;`;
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

        return toast;
    };
})();
