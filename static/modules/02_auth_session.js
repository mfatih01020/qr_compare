/**
 * BÖLÜM 2: BAYİ OTURUM YÖNETİMİ, LOGOUT VE SÜRÜM KONTROL MODÜLÜ
 * (02_auth_session.js)
 * Bu modül bayi oturum kapatma, kullanıcı adı yükleme ve sürüm modalını bağımsız yönetir.
 */
(function initAuthSessionModule() {
    'use strict';

    function performLogout() {
        try {
            const btns = document.querySelectorAll('.btn-logout-icon');
            btns.forEach(b => {
                b.disabled = true;
                b.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
            });
        } catch (e) {}
        try {
            sessionStorage.clear();
            localStorage.removeItem('local_session_token');
            localStorage.removeItem('cached_user_name');
            localStorage.removeItem('dealer_stock_sync_needed');
            localStorage.removeItem('dealer_stock_toast_required');
            localStorage.removeItem('bkst_staff_token');
            document.cookie = 'bkst_staff_token=; path=/; max-age=0';
        } catch (e) {}
        try {
            if (navigator.sendBeacon) {
                navigator.sendBeacon('/api/system/logout', '');
            } else {
                fetch('/api/system/logout', { method: 'POST', keepalive: true }).catch(() => {});
            }
        } catch (e) {}
        window.location.replace('/logout');
    }

    window.logoutUser = performLogout;
    window.logoutUserFromApp = performLogout;

    function cleanUserName(name) {
        if (!name) return "";
        let cleaned = String(name).trim().replace(/^\d+[\s\-]+/, "");
        if (cleaned.includes(" (")) {
            cleaned = cleaned.split(" (")[0].trim();
        }
        return cleaned || String(name).trim();
    }

    window.loadUserInfo = async function loadUserInfo() {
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
    };

    window.loadSystemVersion = function loadSystemVersion() {
        fetch('/api/system/version')
            .then(r => r.json())
            .then(data => {
                if (data.success) {
                    const verStr = data.version || 'v3.9.0';
                    document.querySelectorAll('#versionText, .version-text').forEach(el => {
                        el.textContent = verStr;
                    });
                    const h = document.getElementById('modalCommitHash');
                    const d = document.getElementById('modalCommitDate');
                    const m = document.getElementById('modalCommitMsg');
                    if (h && data.commit_hash) h.textContent = data.commit_hash;
                    if (d && data.commit_date) d.textContent = data.commit_date;
                    if (m && data.commit_msg) m.textContent = data.commit_msg;
                }
            })
            .catch(e => console.warn('Version check error:', e));
    };

    window.showVersionModal = function showVersionModal() {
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
                <p style="margin:6px 0;"><strong>📦 Sürüm Kodu:</strong> <span id="modalCommitHash" style="color:#38bdf8; font-family:monospace; font-weight:bold;">v3.9.0</span></p>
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
        window.loadSystemVersion();
    };

    window.closeVersionModal = function closeVersionModal() {
        const modal = document.getElementById('versionModal');
        if (modal) modal.style.display = 'none';
    };
})();
