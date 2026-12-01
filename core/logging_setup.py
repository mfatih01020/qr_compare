# -*- coding: utf-8 -*-
"""
QR COMPARE & AKILLI STOK SISTEMI - GÜVENLİ LOG MOTORU (LOGGING SETUP)
Windows WinError 32 dosya kilidi korumalı rotasyon, hassas veri maskeleme
ve otomatik sunucu hata kuyruğu filtreleri.
GEMINI.md Anayasası Kural 4.3 (Credential Maskeleme) ve Kural 7.1 ile tam uyumlu.
"""

import os
import sys
import time
import re
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime
from typing import Optional, List, Dict, Any

from core.constants import BASE_DIR, LOG_FILE_PATH, MAX_LOG_FILE_BYTES, BACKUP_LOG_COUNT

logger = logging.getLogger(__name__)

class SafeStream:
    """Windows GUI veya konsolsuz modda None olan stdout/stderr için güvenli kukla akış."""
    def write(self, s):
        pass
    def flush(self):
        pass

def configure_sys_streams():
    """Standart çıktı akışlarını UTF-8 olarak güvenle yapılandırır."""
    if getattr(sys, "stdout", None) is None:
        sys.stdout = SafeStream()
    else:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

    if getattr(sys, "stderr", None) is None:
        sys.stderr = SafeStream()
    else:
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

class SecurityLogFilter(logging.Filter):
    """
    1. Hassas verileri (şifreler, HMAC tokenler, özel anahtarlar) otomatik maskeler.
    2. Değişimsiz tekrarlayan senkronizasyon loglarını filtreleyerek log dosyasının şişmesini engeller.
    """
    _SENSITIVE_PATTERNS = [
        (re.compile(r"ENC:[A-Za-z0-9_\-\+=]+", re.IGNORECASE), "ENC:***"),
        (re.compile(r"(password|sifre|secret|pwd|pass|passwd|credential|api_key|secret_key)['\"]?\s*[:=]\s*['\"]?([^\s,'\"\}]+)", re.IGNORECASE), r"\1=***"),
        (re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.]+", re.IGNORECASE), r"\1***"),
        (re.compile(r"(Basic\s+)[A-Za-z0-9+/=]+", re.IGNORECASE), r"\1***"),
        (re.compile(r"(token|local_session_token|session_token|auth_token)=([a-zA-Z0-9_\-\.]+)", re.IGNORECASE), r"\1=***"),
        (re.compile(r"(tc_no|tcno|tckn)['\"]?\s*[:=]\s*['\"]?([1-9][0-9]{10})", re.IGNORECASE), r"\1=***"),
    ]

    def filter(self, record: logging.LogRecord) -> bool:
        msg = str(record.msg)
        # Sıfır transferli periyodik senkron loglarını sustur (şişmeyi önler)
        if "İadeli Taahhütlü Senkronizasyon Başarılı: Sunucu=" in msg and "İletilen=0" in msg:
            return False
        if "DEBUG_LOGIN_B_ROW" in msg:
            return False

        # Hassas bilgileri maskele
        for pat, repl in self._SENSITIVE_PATTERNS:
            msg = pat.sub(repl, msg)
        record.msg = msg
        return True

class SafeRotatingFileHandler(RotatingFileHandler):
    """
    Windows üzerinde çoklu iş parçacığı ve kilitli dosya durumlarında
    PermissionError / WinError 32 nedeniyle çökmeleri engelleyen korumalı rotasyon sınıfı.
    """
    _last_failed_rollover: float = 0.0

    def doRollover(self):
        try:
            if self.stream:
                try:
                    self.stream.close()
                except Exception as _e_ign:
                    logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
                self.stream = None
            super().doRollover()
        except (PermissionError, OSError):
            self._last_failed_rollover = time.time()
            if self.stream is None:
                try:
                    self.stream = self._open()
                except Exception as _e_ign:
                    logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

    def shouldRollover(self, record: logging.LogRecord) -> bool:
        if time.time() - self._last_failed_rollover < 60.0:
            return False
        try:
            return super().shouldRollover(record)
        except Exception:
            return False

class AdminDebugLogHandler(logging.Handler):
    """
    Python logger'a düşen WARNING, ERROR ve CRITICAL seviyesindeki tüm kayıtları
    otomatik olarak yakalayıp sunucuya aktarılmak üzere kuyruğa ekler.
    """
    _is_logging: bool = False

    def __init__(self, pending_queue: List[Dict[str, Any]], queue_lock):
        super().__init__()
        self.pending_queue = pending_queue
        self.queue_lock = queue_lock

    def emit(self, record: logging.LogRecord):
        if record.levelno < logging.WARNING:
            return
        if AdminDebugLogHandler._is_logging:
            return
        try:
            AdminDebugLogHandler._is_logging = True
            msg = self.format(record) if self.formatter else record.getMessage()
            t_str = datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S")
            log_item = {
                "tarih": t_str,
                "seviye": record.levelname,
                "kategori": "APP_LOG",
                "baslik": str(record.getMessage())[:120],
                "detay": msg,
                "bayi_kodu": None
            }
            with self.queue_lock:
                if len(self.pending_queue) < 1000:
                    self.pending_queue.append(log_item)
        except Exception as e_admin_log:
            if sys.stderr and hasattr(sys.stderr, "write"):
                try:
                    sys.stderr.write(f"AdminDebugLogHandler emit error: {e_admin_log}\n")
                except Exception as _e_ign:
                    logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')
        finally:
            AdminDebugLogHandler._is_logging = False

def setup_logging(log_path: Optional[str] = None) -> logging.Logger:
    """Merkezi güvenli logger'ı oluşturur ve döner."""
    configure_sys_streams()
    p = log_path or LOG_FILE_PATH
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
    except Exception as _e_ign:
        logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

    handler = SafeRotatingFileHandler(
        p,
        maxBytes=MAX_LOG_FILE_BYTES,
        backupCount=BACKUP_LOG_COUNT,
        encoding="utf-8",
        delay=True
    )
    handler.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    ))
    handler.addFilter(SecurityLogFilter())

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    if not any(isinstance(h, SafeRotatingFileHandler) for h in root_logger.handlers):
        root_logger.addHandler(handler)

    logger = logging.getLogger("qr_compare")
    logger.setLevel(logging.INFO)
    return logger
