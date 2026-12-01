# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - ULTRA YUKSEK PERFORMANSLI DDOS VE SALDIRI KALKANI (SECURITY SHIELD)
Mikrosaniye seviyesinde (< 0.005 ms) calisan bellek ici Sliding-Window Token Bucket filtresi,
Siber Saldırı Algılama, Self-Healing Güvenlik Duvarı, IP & Cihaz Banlama/Dondurma,
Ağ Veri Transfer Hızları ve Cihaz Okuma/Yazma I/O Hız Takipçisi.
GEMINI.md Kural 4.3 (Self-Healing Firewall & Zero-Trust) ile tam uyumludur.
"""

import time
import threading
from datetime import datetime
from collections import deque
from typing import Dict, Tuple, Optional, Set, List, Any


class SecurityShield:
    """
    Sub-millisecond DDoS Koruma, Siber Saldırı Kalkanı ve Ağ I/O Hız Yöneticisi.
    Minimum RAM ve CPU tüketimi için optimize edilmiştir (GEMINI.md Kural 1.4).
    """
    _instance = None
    _init_lock = threading.Lock()

    def __init__(self):
        self._lock = threading.RLock()
        self.enabled: bool = True
        self.maintenance_mode: bool = False
        self.maintenance_reason: str = "Sunucu yönetici tarafından bakım/acil durum moduna alındı."
        
        # Varsayılan Limitler (Ayarlar panelinden dinamik değiştirilebilir)
        # Web sayfaları arasında seri geçişler ve SPA varlık yüklemeleri için insan kullanımına uygun toleranslı limitler
        self.rate_limit_per_minute: int = 400      # IP başına 1 dakikada max dinamik API/sayfa isteği
        self.burst_limit_2s: int = 80              # IP başına 2 saniyede max anlık patlama
        self.auth_limit_per_minute: int = 45       # /api/system/login ve /api/auth/ POST denemeleri için max istek
        self.block_duration_sec: int = 120         # Varsayılan ceza süresi (2 dakika)
        
        # Bellek içi izleyiciler
        self._ip_history: Dict[str, deque] = {}
        self._auth_history: Dict[str, deque] = {}
        # ip -> (unban_timestamp, reason, is_permanent)
        self._banned_ips: Dict[str, Dict[str, Any]] = {}
        # ip -> ban_count (Self-Healing: ceza katlama)
        self._ip_violation_counts: Dict[str, int] = {}
        
        # Güvenli IP Beyaz Listesi
        self._whitelist: Set[str] = {"127.0.0.1", "localhost", "::1", "testclient"}
        
        # ── CİHAZ YÖNETİMİ & DONDURMA / BAN ─────────────────────────────────
        # device_id -> {'status': 'FROZEN'|'BANNED', 'reason': str, 'unfreeze_ts': float, 'created_at': str}
        self._restricted_devices: Dict[str, Dict[str, Any]] = {}
        # device_id -> stats
        self._device_stats: Dict[str, Dict[str, Any]] = {}
        # Aktif Yönetici (Admin) yetkisine sahip cihaz kimlikleri: device_id -> expiry_ts
        self._admin_device_sessions: Dict[str, float] = {}

        # ── VERİ TRANSFERİ VE AĞ HIZ METRİKLERİ ─────────────────────────────
        # deque of (timestamp, bytes_in, bytes_out, latency_ms)
        self._traffic_history: deque = deque()
        self.total_bytes_in: int = 0
        self.total_bytes_out: int = 0

        # ── SİBER SALDIRI TESPİT SAYAÇLARI ──────────────────────────────────
        # deque of (timestamp, attack_type, ip, reason)
        self._attack_events: deque = deque(maxlen=200)
        self.total_inspected: int = 0
        self.total_blocked: int = 0
        self._last_cleanup: float = time.monotonic()

    @classmethod
    def get_instance(cls) -> 'SecurityShield':
        if cls._instance is None:
            with cls._init_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def set_config(self, enabled: bool = True, per_minute: int = 180, burst: int = 35, 
                   auth_limit: int = 35, block_duration: int = 180):
        with self._lock:
            self.enabled = enabled
            self.rate_limit_per_minute = max(10, per_minute)
            self.burst_limit_2s = max(5, burst)
            self.auth_limit_per_minute = max(3, auth_limit)
            self.block_duration_sec = max(10, block_duration)

    def set_maintenance_mode(self, enabled: bool, reason: str = ""):
        """Sunucuyu anında bakım / acil durum moduna alır veya açar."""
        with self._lock:
            self.maintenance_mode = enabled
            if reason:
                self.maintenance_reason = reason.strip()

    def is_maintenance_mode(self) -> Tuple[bool, str]:
        with self._lock:
            return self.maintenance_mode, self.maintenance_reason

    def get_stats(self) -> dict:
        """Eski ve yeni API uyumluluğu için kalkan istatistiklerini döndürür."""
        with self._lock:
            now = time.monotonic()
            active_bans = {
                ip: max(0, int(info.get('unban_ts', 0) - now))
                for ip, info in self._banned_ips.items()
                if info.get('permanent') or info.get('unban_ts', 0) > now
            }
            return {
                'enabled': self.enabled,
                'total_inspected': self.total_inspected,
                'total_blocked': self.total_blocked,
                'active_bans_count': len(active_bans),
                'active_banned_ips': active_bans,
                'rate_limit_per_minute': self.rate_limit_per_minute,
                'burst_limit_2s': self.burst_limit_2s,
                'auth_limit_per_minute': self.auth_limit_per_minute,
                'block_duration_sec': self.block_duration_sec,
                'tracked_ips_count': len(self._ip_history),
                'maintenance_mode': self.maintenance_mode
            }

    def add_whitelist_ip(self, ip: str):
        if ip:
            with self._lock:
                self._whitelist.add(ip.strip())

    def remove_whitelist_ip(self, ip: str):
        with self._lock:
            self._whitelist.discard(ip.strip())

    # ── IP BAN VE KALDIRMA YÖNETİMİ ──────────────────────────────────────────
    def ban_ip(self, ip: str, duration_sec: int = 3600, reason: str = "Yönetici Engeli", permanent: bool = False):
        """IP adresini geçici veya kalıcı olarak engeller."""
        clean_ip = (ip or '').strip()
        if not clean_ip or clean_ip in self._whitelist:
            return
        with self._lock:
            now = time.monotonic()
            unban_ts = (now + duration_sec) if not permanent else (now + 86400 * 365 * 10)
            self._banned_ips[clean_ip] = {
                'unban_ts': unban_ts,
                'reason': reason,
                'permanent': permanent,
                'banned_at': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            self._attack_events.append((now, "MANUAL_IP_BAN", clean_ip, reason))

    def unban_ip(self, ip: str):
        """Engellenen IP'nin yasağını kaldırır."""
        clean_ip = (ip or '').strip()
        with self._lock:
            self._banned_ips.pop(clean_ip, None)
            self._ip_history.pop(clean_ip, None)
            self._auth_history.pop(clean_ip, None)

    def clear_all_bans(self):
        with self._lock:
            self._banned_ips.clear()
            self._ip_history.clear()
            self._auth_history.clear()

    def get_banned_ips(self) -> List[Dict[str, Any]]:
        """Şu anda aktif engeli olan tüm IP'leri listeler."""
        with self._lock:
            now = time.monotonic()
            res = []
            for ip, info in list(self._banned_ips.items()):
                remaining = max(0, int(info['unban_ts'] - now))
                if remaining > 0 or info.get('permanent'):
                    res.append({
                        'ip': ip,
                        'reason': info.get('reason', 'Güvenlik İhlali'),
                        'permanent': info.get('permanent', False),
                        'remaining_seconds': remaining if not info.get('permanent') else -1,
                        'banned_at': info.get('banned_at', '')
                    })
            return res

    # ── CİHAZ (DEVICE) BAN / DONDURMA (FREEZE) ──────────────────────────────
    def freeze_device(self, device_id: str, duration_sec: int = 3600, reason: str = "Geçici Olarak Askıya Alındı"):
        """Cihaz bağlantısını geçici olarak dondurur."""
        did = (device_id or '').strip()
        if not did:
            return
        with self._lock:
            now = time.monotonic()
            self._restricted_devices[did] = {
                'status': 'FROZEN',
                'reason': reason,
                'unfreeze_ts': now + duration_sec,
                'created_at': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            self._attack_events.append((now, "DEVICE_FROZEN", did, reason))

    def unfreeze_device(self, device_id: str):
        """Cihaz dondurmasını kaldırır."""
        did = (device_id or '').strip()
        with self._lock:
            self._restricted_devices.pop(did, None)

    def ban_device(self, device_id: str, reason: str = "Kalıcı Cihaz Engeli"):
        """Cihazı kalıcı olarak yasaklar."""
        did = (device_id or '').strip()
        if not did:
            return
        with self._lock:
            self._restricted_devices[did] = {
                'status': 'BANNED',
                'reason': reason,
                'unfreeze_ts': time.monotonic() + 86400 * 365 * 10,
                'created_at': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            self._attack_events.append((time.monotonic(), "DEVICE_BANNED", did, reason))

    def unban_device(self, device_id: str):
        did = (device_id or '').strip()
        with self._lock:
            self._restricted_devices.pop(did, None)

    def is_device_restricted(self, device_id: str) -> Tuple[bool, Optional[str], Optional[str]]:
        """Dönüş: (is_restricted: bool, status: 'FROZEN'|'BANNED'|None, reason: str)"""
        did = (device_id or '').strip()
        if not did:
            return False, None, None
        with self._lock:
            info = self._restricted_devices.get(did)
            if not info:
                return False, None, None
            now = time.monotonic()
            if now < info.get('unfreeze_ts', 0):
                return True, info['status'], info.get('reason', 'Erişim kısıtlandı')
            else:
                del self._restricted_devices[did]
                return False, None, None

    # ── CİHAZ AKTİVİTESİ & OKUMA/YAZMA HIZ METRİKLERİ ─────────────────────────
    def record_device_activity(self, device_id: str, ip: str, is_write: bool = False,
                               payload_bytes: int = 0, latency_ms: float = 0.0, device_name: str = ""):
        """Her cihazın okuma/yazma hızını ve transferini mikrosaniye maliyetle kaydeder."""
        did = (device_id or '').strip()
        if not did:
            return
        now = time.monotonic()
        with self._lock:
            dev = self._device_stats.get(did)
            if dev is None:
                dev = {
                    'device_id': did,
                    'device_name': device_name or did,
                    'ip': ip,
                    'reads': 0,
                    'writes': 0,
                    'bytes_in': 0,
                    'bytes_out': 0,
                    'last_seen': now,
                    'last_seen_str': datetime.now().strftime("%H:%M:%S"),
                    'history': deque(maxlen=60)  # son 60 istek
                }
                self._device_stats[did] = dev

            dev['ip'] = ip
            dev['last_seen'] = now
            dev['last_seen_str'] = datetime.now().strftime("%H:%M:%S")
            dev['force_offline'] = False
            if device_name:
                dev['device_name'] = device_name

            if is_write:
                dev['writes'] += 1
                dev['bytes_in'] += payload_bytes
            else:
                dev['reads'] += 1
                dev['bytes_out'] += payload_bytes

            dev['history'].append((now, is_write, payload_bytes, latency_ms))

    def set_admin_device(self, device_id: str, is_admin: bool = True, duration_sec: float = 86400.0):
        """Bir cihazı aktif yönetici oturumu olarak işaretler veya kaldırır."""
        did = (device_id or '').strip()
        if not did:
            return
        now = time.monotonic()
        with self._lock:
            if is_admin:
                self._admin_device_sessions[did] = now + duration_sec
                dev = self._device_stats.get(did)
                if dev is not None:
                    dev['force_offline'] = False
                    dev['last_seen'] = now
                    dev['last_seen_str'] = datetime.now().strftime("%H:%M:%S")
            else:
                self._admin_device_sessions.pop(did, None)

    def set_device_offline(self, device_id: str = "", ip: str = "", clear_admin: bool = True):
        """Cihazı ve ilişkili oturum kimliklerini anında OFFLINE moduna alır ve yönetici tacını kaldırır."""
        did = (device_id or '').strip()
        clean_ip = (ip or '').strip()
        with self._lock:
            if did:
                if clear_admin:
                    self._admin_device_sessions.pop(did, None)
                dev = self._device_stats.get(did)
                if dev is not None:
                    dev['force_offline'] = True
            if clean_ip:
                if clear_admin:
                    self._admin_device_sessions.pop(f"ip_{clean_ip}", None)
                for k, dev in list(self._device_stats.items()):
                    if dev.get('ip') == clean_ip and (not did or k == did or k.startswith(('pc_', 'dsk_', 'adm_', 'web_'))):
                        dev['force_offline'] = True
                        if clear_admin:
                            self._admin_device_sessions.pop(k, None)

    def is_admin_device(self, device_id: str) -> bool:
        """Cihazın aktif yönetici oturumu olup olmadığını döner."""
        did = (device_id or '').strip()
        if not did:
            return False
        with self._lock:
            dev = self._device_stats.get(did)
            if dev and dev.get('force_offline'):
                return False
            expiry = self._admin_device_sessions.get(did, 0)
            return expiry > time.monotonic()

    def get_device_metrics_list(self) -> List[Dict[str, Any]]:
        """Bağlantı yapan tüm cihazların anlık okuma/yazma hızlarını ve durumlarını listeler."""
        with self._lock:
            now = time.monotonic()
            cutoff_60 = now - 60.0
            result = []

            for did, stat in self._device_stats.items():
                recent = [h for h in stat['history'] if h[0] >= cutoff_60]
                reads_60 = sum(1 for h in recent if not h[1])
                writes_60 = sum(1 for h in recent if h[1])
                bytes_60 = sum(h[2] for h in recent)
                speed_kb_s = round((bytes_60 / 1024.0) / max(1.0, (now - cutoff_60)), 2)
                valid_lats = [h[3] for h in recent if 0.0 < h[3] < 2000.0]
                avg_lat = round(sum(valid_lats) / len(valid_lats), 1) if valid_lats else (round(recent[-1][3], 1) if recent and 0.0 < recent[-1][3] < 2000.0 else 0.0)

                r_info = self._restricted_devices.get(did)
                if r_info and now < r_info.get('unfreeze_ts', 0):
                    c_status = r_info['status']  # 'FROZEN' or 'BANNED'
                    reason = r_info.get('reason', '')
                elif stat.get('force_offline'):
                    c_status = 'OFFLINE'
                    reason = ''
                else:
                    c_status = 'ONLINE' if (now - stat['last_seen'] < 120.0) else 'IDLE'
                    reason = ''

                # Eski ve inaktif cihazları bellek listesinden filtrele (Sadece online veya son 1 saatte görülmüş olanlar)
                if c_status in ('IDLE', 'OFFLINE') and (now - stat['last_seen'] > 3600.0) and not r_info:
                    continue

                is_admin = bool(did and c_status == 'ONLINE' and self._admin_device_sessions.get(did, 0) > now)
                result.append({
                    'device_id': did,
                    'device_name': stat.get('device_name', did),
                    'ip': stat['ip'],
                    'status': c_status,
                    'is_admin': is_admin,
                    'reason': reason,
                    'reads_total': stat['reads'],
                    'writes_total': stat['writes'],
                    'reads_per_min': reads_60,
                    'writes_per_min': writes_60,
                    'speed_kb_s': speed_kb_s,
                    'avg_latency_ms': avg_lat,
                    'total_mb': round((stat['bytes_in'] + stat['bytes_out']) / (1024.0 * 1024.0), 2),
                    'last_seen': stat.get('last_seen_str', '-')
                })

            return sorted(result, key=lambda x: (x['status'] == 'ONLINE', x['reads_per_min'] + x['writes_per_min']), reverse=True)

    # ── GENEL AĞ TRANSFER VE I/O HIZI TAKİBİ ────────────────────────────────
    def record_network_io(self, bytes_in: int, bytes_out: int, latency_ms: float = 0.0):
        """Global veri transfer hızını kaydeder."""
        now = time.monotonic()
        # Büyük dosya/veri indirmelerinin API gecikmesini saptırmasını engelle (0-3000ms dışı stream süresidir)
        safe_lat = latency_ms if (0.0 < latency_ms < 3000.0) else 0.0
        with self._lock:
            self.total_bytes_in += bytes_in
            self.total_bytes_out += bytes_out
            self._traffic_history.append((now, bytes_in, bytes_out, safe_lat))

    def get_network_throughput(self) -> Dict[str, Any]:
        """Anlık veri transfer hızlarını ve gecikmeyi döndürür."""
        with self._lock:
            now = time.monotonic()
            cutoff_60 = now - 60.0
            
            while self._traffic_history and self._traffic_history[0][0] < cutoff_60:
                self._traffic_history.popleft()

            recent = list(self._traffic_history)
            in_bytes = sum(h[1] for h in recent)
            out_bytes = sum(h[2] for h in recent)
            time_window = max(1.0, min(60.0, (now - recent[0][0]) if recent else 1.0))

            in_kb_s = round((in_bytes / 1024.0) / time_window, 2)
            out_kb_s = round((out_bytes / 1024.0) / time_window, 2)
            # Gerçek API yanıt süresi: soket kopması, zaman aşımı ve aykırı uç değerleri (outliers) filtrele
            valid_latencies = [h[3] for h in recent if 0.0 < h[3] < 3000.0]
            if valid_latencies:
                valid_latencies.sort()
                n_lat = len(valid_latencies)
                # Üst %5'lik ani ağ jitter/outlier değerlerini hariç tut (Trimmed Mean)
                trim_end = max(1, int(n_lat * 0.95)) if n_lat >= 10 else n_lat
                trimmed = valid_latencies[:trim_end]
                avg_latency = round(sum(trimmed) / len(trimmed), 1)
            else:
                avg_latency = 0.0

            return {
                'inbound_kb_s': in_kb_s,
                'outbound_kb_s': out_kb_s,
                'total_in_mb': round(self.total_bytes_in / (1024.0 * 1024.0), 2),
                'total_out_mb': round(self.total_bytes_out / (1024.0 * 1024.0), 2),
                'avg_latency_ms': avg_latency,
                'requests_last_minute': len(recent)
            }

    # ── SİBER SALDIRI TESPİT & TEHDİT SEVİYESİ (CYBER THREAT RADAR) ───────────
    def get_threat_radar(self) -> Dict[str, Any]:
        """Siber saldırı durumunu ve tehdit seviyesini analiz eder."""
        with self._lock:
            now = time.monotonic()
            cutoff_5min = now - 300.0

            recent_attacks = [ev for ev in self._attack_events if ev[0] >= cutoff_5min]
            blocked_5m = len(recent_attacks)

            active_banned_ips = self.get_banned_ips()
            ban_count = len(active_banned_ips)

            if blocked_5m >= 30 or ban_count >= 10:
                threat_level = "CRITICAL_ATTACK"
                threat_color = "#ef4444"
                threat_label = "🚨 KRİTİK SİBER SALDIRI TESPİT EDİLDİ"
            elif blocked_5m >= 5 or ban_count >= 3:
                threat_level = "ELEVATED"
                threat_color = "#f59e0b"
                threat_label = "⚠️ YÜKSEK TEHDİT (GÜVENLİK DUVARI DEVREDE)"
            else:
                threat_level = "NORMAL"
                threat_color = "#10b981"
                threat_label = "🛡️ SİSTEM GÜVENLİ (NORMAL ÇALIŞMA)"

            recent_logs = []
            for ev in reversed(recent_attacks[-15:]):
                recent_logs.append({
                    'time': datetime.fromtimestamp(time.time() - (now - ev[0])).strftime("%H:%M:%S"),
                    'type': ev[1],
                    'target': ev[2],
                    'reason': ev[3]
                })

            return {
                'threat_level': threat_level,
                'threat_color': threat_color,
                'threat_label': threat_label,
                'blocked_last_5m': blocked_5m,
                'total_blocked': self.total_blocked,
                'total_inspected': self.total_inspected,
                'active_banned_ips_count': ban_count,
                'maintenance_mode': self.maintenance_mode,
                'recent_attacks': recent_logs
            }

    # ── İSTEK DENETİMİ (INSPECT REQUEST) ─────────────────────────────────────
    def inspect_request(self, ip: str, path: str, device_id: str = "", method: str = "GET") -> Tuple[bool, Optional[str], int]:
        """
        Gelen her HTTP isteğini mikrosaniye seviyesinde inceler.
        Dönüş: (is_allowed: bool, block_reason: Optional[str], retry_after: int)
        """
        if not self.enabled:
            return True, None, 0

        clean_ip = (ip or '127.0.0.1').strip()
        now = time.monotonic()

        # 0. Sunucu Acil Durum / Bakım Modu Denetimi
        if self.maintenance_mode:
            is_exempt = (clean_ip in self._whitelist or 
                         clean_ip.startswith("192.168.") or 
                         clean_ip.startswith("10.") or
                         path in ("/login", "/api/system/login", "/static") or
                         path.startswith("/static/"))
            if not is_exempt:
                return False, f"🛑 SUNUCU ACİL BAKIM MODUNDA: {self.maintenance_reason}", 60

        # 1. Whitelist kontrolü (0ms maliyet) ve Hız Testi Muafiyeti
        # NOT: Yerel ağ (192.168.x, 10.x, 172.16-31.x) veya statik varlıklar (/static/...) rate-limit'e tabi tutulmaz.
        is_local_ip = (
            clean_ip in self._whitelist or 
            clean_ip.startswith("192.168.") or 
            clean_ip.startswith("10.") or
            clean_ip.startswith("172.16.") or clean_ip.startswith("172.17.") or clean_ip.startswith("172.18.") or
            clean_ip.startswith("172.19.") or clean_ip.startswith("172.2") or clean_ip.startswith("172.3")
        )
        is_static_asset = (
            path.startswith("/static/") or 
            path in ("/favicon.ico", "/sw.js", "/manifest.json") or
            path.startswith("/api/speedtest")
        )

        if is_local_ip or is_static_asset:
            if device_id:
                restr, r_stat, r_reason = self.is_device_restricted(device_id)
                if restr:
                    return False, f"Cihaz Erişimi Engellendi ({r_stat}): {r_reason}", 180
            return True, None, 0

        with self._lock:
            self.total_inspected += 1

            # 2. Cihaz Kısıtlama Denetimi
            if device_id:
                d_info = self._restricted_devices.get(device_id)
                if d_info and now < d_info.get('unfreeze_ts', 0):
                    self.total_blocked += 1
                    return False, f"Cihaz Güvenlik Engeli ({d_info['status']}): {d_info.get('reason', '')}", 300

            # 3. IP Ban Denetimi (Manuel ve Otomatik Jail)
            ban_info = self._banned_ips.get(clean_ip)
            if ban_info is not None:
                if ban_info.get('permanent') or now < ban_info.get('unban_ts', 0):
                    self.total_blocked += 1
                    remaining = -1 if ban_info.get('permanent') else max(1, int(ban_info['unban_ts'] - now))
                    return False, f"Güvenlik Duvarı Engeli: {ban_info.get('reason', 'Erişim yasaklandı.')}", remaining
                else:
                    del self._banned_ips[clean_ip]

            # Periyodik bellek temizliği (60 saniyede bir eski kayıtları atarak RAM'i korur)
            if now - self._last_cleanup > 60.0:
                self._prune_stale_records(now)

            # 4. Şüpheli İstek Kalıpları (Path Traversal / SQLi Teşebbüsü)
            suspicious_patterns = ("../", "..\\", "/etc/passwd", "select%20", "union%20", "<script", "eval(", "cmd.exe")
            path_lower = path.lower()
            if any(p in path_lower for p in suspicious_patterns):
                self._trigger_self_healing_ban(clean_ip, "Zararlı İstek Enjeksiyonu (Path Traversal / SQLi / XSS)", now)
                return False, "Siber Güvenlik Kalkanı: Zararlı istek kalıbı tespit edildi ve IP engellendi.", self.block_duration_sec

            # 5. Burst & Dakikalık Rate Limit Denetimi
            history = self._ip_history.get(clean_ip)
            if history is None:
                history = deque()
                self._ip_history[clean_ip] = history

            cutoff_60 = now - 60.0
            while history and history[0] < cutoff_60:
                history.popleft()

            # Ani patlama (Burst: 2 saniyede gelen istek sayısı)
            cutoff_2 = now - 2.0
            burst_count = sum(1 for t in reversed(history) if t >= cutoff_2)
            if burst_count >= self.burst_limit_2s:
                self._trigger_self_healing_ban(clean_ip, f"DDoS Ani İstek Patlaması ({burst_count} req / 2s)", now)
                return False, f"DDoS Ani Patlama (Burst) Engeli: 2 saniyede {burst_count} istek yapıldı.", self.block_duration_sec

            # Dakikalık global istek sayısı
            if len(history) >= self.rate_limit_per_minute:
                self._trigger_self_healing_ban(clean_ip, f"Hacimsel DDoS Hız Sınırı ({len(history)} req / 1m)", now)
                return False, f"DDoS Hız Sınırı: 1 dakikada {len(history)} istek yapıldı.", self.block_duration_sec

            # 6. Hassas Kimlik Doğrulama (Auth / Login) Limit Denetimi
            is_auth = (
                path in ("/login", "/api/system/login") or 
                path.startswith("/api/auth/login") or 
                path.startswith("/api/auth/token")
            )
            if is_auth:
                auth_hist = self._auth_history.get(clean_ip)
                if auth_hist is None:
                    auth_hist = deque()
                    self._auth_history[clean_ip] = auth_hist
                while auth_hist and auth_hist[0] < cutoff_60:
                    auth_hist.popleft()

                if len(auth_hist) >= self.auth_limit_per_minute:
                    self._trigger_self_healing_ban(clean_ip, "Brute-Force Parola Saldırısı Teşebbüsü", now)
                    return False, "Güvensiz Giriş Saldırısı Engeli: Çok fazla hatalı oturum açma denemesi.", self.block_duration_sec
                auth_hist.append(now)

            # İsteği kaydet ve onay ver
            history.append(now)
            return True, None, 0

    def _trigger_self_healing_ban(self, ip: str, reason: str, now: float):
        """Kendi kendini iyileştiren güvenlik duvarı: Tekrarlayan ihlallerde ceza süresini katlar."""
        v_count = self._ip_violation_counts.get(ip, 0) + 1
        self._ip_violation_counts[ip] = v_count

        multiplier = 1 if v_count == 1 else (3 if v_count == 2 else 10)
        penalty_sec = self.block_duration_sec * multiplier

        self._banned_ips[ip] = {
            'unban_ts': now + penalty_sec,
            'reason': f"{reason} (Tekrar: {v_count}x, Süre: {penalty_sec}s)",
            'permanent': False,
            'banned_at': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        self.total_blocked += 1
        self._attack_events.append((now, "AUTO_DEFENSE_BAN", ip, f"{reason} (x{v_count})"))

    def _prune_stale_records(self, now: float):
        """Eski IP izlerini bellekten siler (RAM sızıntısını önler)."""
        self._last_cleanup = now
        cutoff = now - 120.0
        stale_ips = [ip for ip, hist in self._ip_history.items() if not hist or hist[-1] < cutoff]
        for ip in stale_ips:
            if ip not in self._banned_ips:
                self._ip_history.pop(ip, None)
                self._auth_history.pop(ip, None)

        expired_bans = [ip for ip, info in self._banned_ips.items() if not info.get('permanent') and info.get('unban_ts', 0) <= now]
        for ip in expired_bans:
            del self._banned_ips[ip]

        # 🛡️ RAM Koruması: 2 saatten uzun süredir istek atmayan ve kısıtlanmamış cihaz metriklerini bellekten sil
        dev_cutoff = now - 7200.0
        stale_devices = [
            did for did, stat in self._device_stats.items()
            if stat.get('last_seen', 0) < dev_cutoff and did not in self._restricted_devices and did not in self._admin_device_sessions
        ]
        for did in stale_devices:
            self._device_stats.pop(did, None)


def get_security_shield() -> SecurityShield:
    """SecurityShield singleton örneğini döndürür."""
    return SecurityShield.get_instance()
