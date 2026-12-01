# -*- coding: utf-8 -*-
"""
QR COMPARE & AKILLI STOK SISTEMI - MERKEZİ DURUM VE BELLEK YÖNETİCİSİ (STATE)
Tüm iş parçacığı kilitleri (Locks), bellek içi önbellekler (Caches) ve çalışma anı durumları.
Tek merkezden thread-safe olarak yönetilir.
"""

import threading
import time
from typing import Dict, Any, List, Optional, Tuple

class AppState:
    """Tekil (Singleton) uygulama bellek durumu ve kilit havuzu."""
    _instance: Optional['AppState'] = None
    _init_lock = threading.Lock()

    def __init__(self):
        # 1. Thread Locks
        self.state_lock = threading.RLock()
        self.compare_cache_lock = threading.Lock()
        self.login_attempts_lock = threading.Lock()
        self.server_online_lock = threading.Lock()
        self.settings_mem_lock = threading.Lock()
        self.pending_logs_lock = threading.Lock()
        self.db_write_lock = threading.RLock()

        # 2. Caches & Buffers
        self.user_cache_map: Dict[str, Any] = {}
        self.cache_access_order: List[str] = []
        self.compare_cache_map: Dict[str, Any] = {}
        self.login_attempts: Dict[str, Tuple[int, float]] = {}
        self.settings_mem_cache: Dict[str, Tuple[Any, float]] = {}
        self.pending_client_debug_logs: List[Dict[str, Any]] = []
        self.server_online_cache: Dict[str, Any] = {"online": False, "ts": 0.0}

        # 3. Runtime States
        self.bkst_status: str = "closed"
        self.bkst_message: str = ""
        self.app_bkst_synced: bool = False
        self.last_bku_synced: bool = False
        self.last_bku_routes_count: int = 0
        self.last_bku_msg: str = ""
        self.public_tunnel_url: str = ""
        self.tunnel_process = None

        self.template_vars_cache: Dict[str, Any] = {
            "expires_at": 0.0,
            "data": None
        }

    @classmethod
    def get_instance(cls) -> 'AppState':
        if cls._instance is None:
            with cls._init_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

# Modül düzeyinde dışa açılan singleton referansları (Geriye dönük %100 tam uyumluluk)
_global_state = AppState.get_instance()
state_lock = _global_state.state_lock
compare_cache_lock = _global_state.compare_cache_lock
login_attempts_lock = _global_state.login_attempts_lock
server_online_lock = _global_state.server_online_lock
settings_mem_lock = _global_state.settings_mem_lock
pending_logs_lock = _global_state.pending_logs_lock
db_write_lock = _global_state.db_write_lock

user_cache_map = _global_state.user_cache_map
compare_cache_map = _global_state.compare_cache_map
login_attempts = _global_state.login_attempts
settings_mem_cache = _global_state.settings_mem_cache
pending_client_debug_logs = _global_state.pending_client_debug_logs
server_online_cache = _global_state.server_online_cache
template_vars_cache = _global_state.template_vars_cache
