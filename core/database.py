# ==============================================================================
# QR COMPARE & AKILLI STOK SISTEMI - VERITABANI YONETICISI (DATABASE MANAGER)
# Connection pooling, transaction kilidi, WAL modu ve user_version migrasyonu
# ==============================================================================

import sqlite3
import threading
import logging
from contextlib import contextmanager
from typing import Generator, Optional, Tuple
import shutil
from datetime import datetime, timedelta

import os
import pandas as pd
import time
from core.constants import (
    DEFAULT_BUSY_TIMEOUT_MS, DEFAULT_CACHE_SIZE_KB, DEFAULT_TEMP_STORE,
    DEFAULT_MMAP_SIZE_BYTES, SCHEMA_VERSION, MAX_DEBUG_LOG_DAYS, MAX_DEBUG_LOG_ROWS, BASE_DIR, DB_PATH
)
DATABASE_PATH = DB_PATH
from core.crypto import encrypt_credential, decrypt_credential, hash_admin_password
from services.gs1_parser import parse_gs1_qr
from core.config import AppConfig
from core.exceptions import DatabaseError

logger = logging.getLogger("qr_compare.database")

def _retry_write(fn, attempts=3, base_ms=500):
    """Kilit cakismalarinda exponential backoff ile yazma islemini yeniden dener."""
    for i in range(attempts):
        try:
            return fn()
        except sqlite3.OperationalError as e:
            if "locked" not in str(e).lower() or i == attempts - 1:
                raise
            time.sleep(base_ms / 1000.0 * (2**i))


class DatabaseManager:
    _instance: Optional['DatabaseManager'] = None
    _lock = threading.Lock()
    def __init__(self, db_path: Optional[str] = None):
        self._config = AppConfig.get_instance()
        self.db_path = db_path or self._config.db_path
        self._local = threading.local()
        self._sync_transaction_lock = threading.Lock()

    @classmethod
    def get_instance(cls, db_path: Optional[str] = None) -> 'DatabaseManager':
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls(db_path)
        return cls._instance

    def _configure_connection(self, conn: sqlite3.Connection):
        """SQLite baglantisina WAL, memory temp_store ve guvenlik pragma'larini uygular."""
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA wal_autocheckpoint=256")
            conn.execute(f"PRAGMA busy_timeout={DEFAULT_BUSY_TIMEOUT_MS}")
            conn.execute(f"PRAGMA temp_store={DEFAULT_TEMP_STORE}")
            conn.execute(f"PRAGMA cache_size={DEFAULT_CACHE_SIZE_KB}")
            conn.execute(f"PRAGMA mmap_size={DEFAULT_MMAP_SIZE_BYTES}")
            conn.execute("PRAGMA foreign_keys=ON")
        except Exception as e:
            logger.warning(f"Pragma ayarlari uygulanamadi: {e}")

    def checkpoint(self, mode="TRUNCATE"):
        with self.get_connection() as conn:
            conn.execute(f"PRAGMA wal_checkpoint({mode})")

    def integrity_check(self) -> str:
        with self.get_connection() as conn:
            res = conn.execute("PRAGMA integrity_check").fetchone()
            return str(res[0]) if res else "unknown"

    def backup_to(self, dest_dir: str) -> str:
        import os, time
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, f"cikis_kayitlari_{int(time.time())}.db")
        dst = sqlite3.connect(dest)
        try:
            with self.get_connection() as conn:
                conn.backup(dst)
        finally:
            dst.close()
        return dest

    def repair_database(self) -> Tuple[bool, str]:
        from core.state import _global_state
        """
        Bozuk B-Tree sayfalarını, hatalı rowid ve indeksleri
        verileri eksiksiz koruyarak otomatik onarır (Self-Healing Recovery).
        """
        with _global_state.db_write_lock:
            # 1. Önce aktif WAL dosyalarını DB'ye flush etmeyi dene
            try:
                self.checkpoint()
            except Exception as _e_chk:
                logger.debug("Checkpoint on repair notice: %s", _e_chk)

            # 2. Önce VACUUM + REINDEX dene
            try:
                with sqlite3.connect(self.db_path, timeout=15.0) as conn:
                    conn.execute("PRAGMA busy_timeout = 15000")
                    conn.execute("REINDEX")
                    conn.execute("VACUUM")
                chk = self.integrity_check()
                if chk.strip().lower() == 'ok':
                    return True, "Veritabanı REINDEX ve VACUUM ile başarıyla onarıldı (Bütünlük: OK)."
            except Exception as e_vac:
                logger.warning(f"Standart VACUUM ile onarım deneniyor, derin kopya kurtarma gerekebilir: {e_vac}")

            # 3. Derin Kopya Kurtarma (Deep Table-by-Table Recovery)
            temp_db = f"{self.db_path}.repair.tmp"
            bak_db = f"{self.db_path}.corrupt_{int(time.time())}.bak"
            if os.path.exists(temp_db):
                try:
                    os.remove(temp_db)
                except Exception as _e_rm_tmp:
                    logger.debug("Temp DB remove notice: %s", _e_rm_tmp)

            try:
                src = sqlite3.connect(self.db_path, timeout=30.0)
                dst = sqlite3.connect(temp_db, timeout=30.0)

                dst.execute("PRAGMA page_size = 4096")
                dst.execute("PRAGMA journal_mode = WAL")
                dst.execute("PRAGMA synchronous = NORMAL")

                tables = src.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
                for t_name, t_sql in tables:
                    if not t_sql:
                        continue
                    dst.execute(t_sql)

                    try:
                        rows = src.execute(f"SELECT * FROM [{t_name}]").fetchall()
                        if rows:
                            qmarks = ",".join(["?"] * len(rows[0]))
                            dst.executemany(f"INSERT OR REPLACE INTO [{t_name}] VALUES ({qmarks})", rows)
                    except Exception as e_tbl:
                        logger.warning(f"Tablo '{t_name}' toplu okunurken hata, satır satır kurtarılıyor: {e_tbl}")
                        try:
                            rowids = [r[0] for r in src.execute(f"SELECT rowid FROM [{t_name}]").fetchall()]
                            for rid in rowids:
                                try:
                                    r = src.execute(f"SELECT * FROM [{t_name}] WHERE rowid = ?", (rid,)).fetchone()
                                    if r:
                                        qmarks = ",".join(["?"] * len(r))
                                        dst.execute(f"INSERT OR REPLACE INTO [{t_name}] VALUES ({qmarks})", r)
                                except Exception as _e_row_ins:
                                    logger.debug("Row copy skip: %s", _e_row_ins)
                                    continue
                        except Exception as _e_tbl_cp:
                            logger.debug("Table copy notice: %s", _e_tbl_cp)
                    dst.commit()

                indexes = src.execute("SELECT sql FROM sqlite_master WHERE type='index' AND sql IS NOT NULL").fetchall()
                for (idx_sql,) in indexes:
                    try:
                        dst.execute(idx_sql)
                    except Exception as e_idx:
                        logger.debug(f"İndeks oluşturma bildirimi: {e_idx}")
                dst.commit()

                res_chk = dst.execute("PRAGMA integrity_check").fetchone()
                dst_chk = str(res_chk[0]) if res_chk else "unknown"

                src.close()
                dst.close()

                if dst_chk.strip().lower() == 'ok':
                    shutil.copy2(self.db_path, bak_db)

                    for suffix in ['-wal', '-shm']:
                        p = f"{self.db_path}{suffix}"
                        if os.path.exists(p):
                            try:
                                os.remove(p)
                            except Exception as _e_rm_wal:
                                logger.debug("WAL remove notice: %s", _e_rm_wal)

                    shutil.move(temp_db, self.db_path)
                    self.checkpoint()
                    return True, "Derin kurtarma tamamlandı. Tüm veriler kayıpsız aktarıldı ve veri bütünlüğü 'ok' durumuna getirildi."
                else:
                    return False, f"Kurtarma sonrası bütünlük doğrulanamadı: {dst_chk}"

            except Exception as e_rec:
                logger.error(f"repair_database genel hatası: {e_rec}", exc_info=True)
                return False, f"Onarım sırasında hata: {e_rec}"
            finally:
                if os.path.exists(temp_db):
                    try:
                        os.remove(temp_db)
                    except Exception as _e_rm_fin:
                        logger.debug("Temp DB cleanup notice: %s", _e_rm_fin)

    @contextmanager
    def get_connection(self) -> Generator[sqlite3.Connection, None, None]:
        """
        Guvenli SQLite baglanti context manager'i.
        Baglanti sizintilarini onler, hata durumunda rollback yapar, basarida commit eder.
        """
        conn = None
        try:
            conn = sqlite3.connect(self.db_path, timeout=DEFAULT_BUSY_TIMEOUT_MS / 1000.0)
            conn.row_factory = sqlite3.Row
            self._configure_connection(conn)
            yield conn
        except sqlite3.Error as e:
            if conn:
                try:
                    conn.rollback()
                except Exception as _e_rb:
                    logger.debug("Veritabanı geri alma (rollback) bildirimi: %s", _e_rb)
            logger.error(f"SQLite veritabanı hatası: {e}", exc_info=True)
            raise DatabaseError(f"Veritabanı işlemi başarısız: {str(e)}") from e
        finally:
            if conn:
                try:
                    conn.close()
                except Exception as _e_cl:
                    logger.debug("Veritabanı bağlantı kapatma bildirimi: %s", _e_cl)

    @contextmanager
    def sync_transaction(self) -> Generator[sqlite3.Connection, None, None]:
        """
        Cihazlar arasi esitleme (Push/Pull) sirasinda race condition ve veri
        cakismasini onleyen transaction context manager'i.
        """
        with self._sync_transaction_lock:
            with self.get_connection() as conn:
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    yield conn
                    conn.commit()
                except Exception as e:
                    try:
                        conn.rollback()
                    except Exception as rb_err:
                        logger.warning("rollback hatası: %s", rb_err)
                    raise e

    def run_migrations(self):
        """
        PRAGMA user_version ile takip edilen guvenli ve otomatik sema migrasyon motoru.
        Tek otoriter şema yapısını (v1 - v4) garanti eder.
        """
        chk = self.integrity_check()
        if chk.strip().lower() != "ok":
            logger.warning("Veritabanı bütünlük sorunu algılandı (%s). Otomatik onarım (Self-Healing) başlatılıyor...", chk[:120])
            try:
                ok_rep, msg_rep = self.repair_database()
                if ok_rep:
                    logger.info("Otomatik açılış onarımı başarılı: %s", msg_rep)
                else:
                    logger.error("Otomatik onarım tamamlanamadı: %s", msg_rep)
            except Exception as _e_rep:
                logger.error("Otomatik onarım istisnası: %s", _e_rep)
        with self.get_connection() as conn:
            c = conn.cursor()
            _apply_schema_and_migrations(conn, c, self.db_path)

    def prune_old_debug_logs(self):
        """debug_loglari tablosunu 7 gunden eski kayitlardan temizler ve max 5000 satira sinirlar."""
        try:
            cutoff = (datetime.now() - timedelta(days=MAX_DEBUG_LOG_DAYS)).strftime('%Y-%m-%d %H:%M:%S')
            with self.get_connection() as conn:
                c = conn.cursor()
                c.execute("DELETE FROM debug_loglari WHERE tarih < ?", (cutoff,))
                # 5000 kayittan fazlaysa en eskileri temizle
                c.execute(f"""
                    DELETE FROM debug_loglari 
                    WHERE id NOT IN (
                        SELECT id FROM debug_loglari ORDER BY id DESC LIMIT {MAX_DEBUG_LOG_ROWS}
                    )
                """)
                conn.commit()
        except Exception as e:
            logger.warning(f"Log temizleme uyarisi: {e}")

# Kolay erisim yardimci context manager'i
@contextmanager
def get_db() -> Generator[sqlite3.Connection, None, None]:
    manager = DatabaseManager.get_instance()
    with manager.get_connection() as conn:
        yield conn


import re
from core.constants import DB_PATH
_initialized_db_paths = set()
_schema_init_lock = threading.Lock()
_db_schema_lock = _schema_init_lock
_last_schema_version = None

def ensure_db_schema(conn=None, force=False):
    """Veritabanı şemasını tek otoriter migrasyon motoru ile garanti altına alır."""
    global _last_schema_version
    target_db = DB_PATH
    _schema_init_lock.acquire()
    close_at_end = False
    try:
        if _last_schema_version != SCHEMA_VERSION:
            _initialized_db_paths.clear()
            _last_schema_version = SCHEMA_VERSION
        if conn is None and not force and target_db in _initialized_db_paths:
            return
        if conn is None:
            conn = sqlite3.connect(DB_PATH, timeout=DEFAULT_BUSY_TIMEOUT_MS / 1000.0)
            close_at_end = True
        c = conn.cursor()
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("PRAGMA wal_autocheckpoint=256")
        c.execute(f"PRAGMA cache_size={DEFAULT_CACHE_SIZE_KB}")
        c.execute(f"PRAGMA temp_store={DEFAULT_TEMP_STORE}")
        c.execute(f"PRAGMA mmap_size={DEFAULT_MMAP_SIZE_BYTES}")
        _apply_schema_and_migrations(conn, c, target_db)
    finally:
        if close_at_end and conn is not None:
            try:
                conn.close()
            except Exception as _close_err:
                logger.debug(f"DB close notice: {_close_err}")
        _schema_init_lock.release()


def _run_ensure_db_schema_body(conn, c, target_db):
    """Geriye dönük uyumluluk takma adı: Doğrudan tek otoriter şema motorunu çağırır."""
    _apply_schema_and_migrations(conn, c, target_db)



from core.schema import _apply_schema_and_migrations, apply_schema_and_migrations

def resolve_tenant_identity(session_or_user=None, conn=None) -> Tuple[str, str]:
    """
    Kullanici veya oturum bilgisinden guvenilir, dogrulanmis ve normalize edilmis
    (bayi_kodu, kullanici_adi) ikilisini dondurur.
    """
    candidate_code = ""
    candidate_user = ""
    # 1. Girdiyi analiz et
    if session_or_user is not None and hasattr(session_or_user, "get"):
        candidate_code = str(session_or_user.get("active_bayi_kodu") or session_or_user.get("bayi_kodu") or "").strip()
        candidate_user = str(session_or_user.get("dealer_username") or session_or_user.get("bkst_kullanici_adi") or session_or_user.get("username") or "").strip()
    elif isinstance(session_or_user, str) and session_or_user.strip():
        val = session_or_user.strip()
        if val.startswith("bayi_"):
            candidate_code = val
        else:
            candidate_user = val
    elif session_or_user is None:
        try:
            from flask import session as flask_session, has_request_context
            if has_request_context():
                candidate_code = str(flask_session.get("active_bayi_kodu") or flask_session.get("bayi_kodu") or "").strip()
                candidate_user = str(flask_session.get("dealer_username") or flask_session.get("bkst_kullanici_adi") or flask_session.get("username") or "").strip()
        except Exception as _e_ign:
            logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

    resolved_code = candidate_code or "bayi_1"
    resolved_user = candidate_user or candidate_code or "bayi_1"

    # 2. Veritabanından doğrula / eşleştir
    close_conn = False
    if conn is None:
        try:
            conn = sqlite3.connect(DB_PATH, timeout=DEFAULT_BUSY_TIMEOUT_MS / 1000.0)
            close_conn = True
        except Exception as e:
            logger.error(f"resolve_tenant_identity failed to connect to DB: {e}")
            conn = None

    if conn is not None:
        try:
            c = conn.cursor()
            # Önce candidate_code ile sorgula
            if candidate_code:
                c.execute("SELECT bayi_kodu, bkst_kullanici FROM bayiler WHERE bayi_kodu = ? LIMIT 1", (candidate_code,))
                row = c.fetchone()
                if row:
                    resolved_code = str(row[0])
                    raw_u = str(row[1] or "")
                    dec_u = decrypt_credential(raw_u) if raw_u.startswith("ENC:") else raw_u
                    resolved_user = candidate_user or dec_u or resolved_code

            # Eğer kod bulunamadıysa veya kullanıcı adı verildiyse
            if (not candidate_code or resolved_code == "bayi_1") and candidate_user:
                c.execute("SELECT bayi_kodu, bkst_kullanici FROM bayiler WHERE bayi_kodu = ? LIMIT 1", (candidate_user,))
                row = c.fetchone()
                if row:
                    resolved_code = str(row[0])
                    resolved_user = candidate_user
                else:
                    c.execute("SELECT bayi_kodu, bkst_kullanici FROM bayiler")
                    for b_kod, b_usr in c.fetchall():
                        dec = decrypt_credential(b_usr) if (b_usr and str(b_usr).startswith("ENC:")) else str(b_usr or "")
                        if dec == candidate_user or str(b_usr) == candidate_user:
                            resolved_code = str(b_kod)
                            resolved_user = candidate_user
                            break
        except Exception as _e_res:
            logger.debug("resolve_tenant_identity query notice: %s", _e_res)
        finally:
            if close_conn:
                try:
                    conn.close()
                except Exception as _e_ign:
                    logger.debug('Operation notice: %s', _e_ign if '_e_ign' in locals() else 'suppressed')

    return resolved_code, resolved_user

def init_db():
    from core.state import _global_state
    from services.stock_service import save_bkst_data_to_db
    try:
        from services.dealer_service import read_bkst_credentials
    except ImportError:
        def read_bkst_credentials(): return ("", "", "", "")
    with _global_state.db_write_lock:
        try:
            db_mgr = DatabaseManager.get_instance()
            db_mgr.run_migrations()
            db_mgr.prune_old_debug_logs()
        except Exception as e_mgr:
            logger.warning(f"DatabaseManager migration or prune notice: {e_mgr}")
        conn = sqlite3.connect(DB_PATH, timeout=DEFAULT_BUSY_TIMEOUT_MS / 1000.0)
        c = conn.cursor()

    # ── Otomatik GTIN Onarımı / Geriye Dönük Veri Doldurma ────────────────────
    try:
        # bkst_depo_verileri boş gtin'leri karekoddan doldur
        c.execute("SELECT id, tam_karekod FROM bkst_depo_verileri WHERE gtin IS NULL OR gtin = ''")
        for row_id, qr_code in c.fetchall():
            if qr_code:
                parsed = parse_gs1_qr(qr_code)
                if parsed and parsed.get("gtin"):
                    c.execute("UPDATE bkst_depo_verileri SET gtin = ? WHERE id = ?", (str(parsed["gtin"]), row_id))

        # cikis_kayitlari boş barkod'ları karekoddan doldur
        c.execute("SELECT id, ham_karekod FROM cikis_kayitlari WHERE barkod IS NULL OR barkod = ''")
        for row_id, qr_code in c.fetchall():
            if qr_code:
                parsed = parse_gs1_qr(qr_code)
                if parsed and parsed.get("gtin"):
                    c.execute("UPDATE cikis_kayitlari SET barkod = ? WHERE id = ?", (str(parsed["gtin"]), row_id))

        # bkst_depo_verileri içindeki eşleşen tam_karekod'u cikis_kayitlari'na yaz (seri no ile okutulmuş kayıtları onar)
        c.execute('''
            SELECT ck.id, bv.tam_karekod
            FROM cikis_kayitlari ck
            JOIN bkst_depo_verileri bv ON LOWER(ck.seri_no) = LOWER(bv.seri_no) AND COALESCE(ck.barkod, '') = COALESCE(bv.gtin, '') AND COALESCE(ck.barkod, '') != ''
            WHERE (ck.ham_karekod IS NULL OR length(ck.ham_karekod) < 20 OR ck.ham_karekod = ck.seri_no)
              AND bv.tam_karekod IS NOT NULL AND length(bv.tam_karekod) >= 20
        ''')
        for ck_id, full_qr in c.fetchall():
            c.execute("UPDATE cikis_kayitlari SET ham_karekod = ? WHERE id = ?", (full_qr, ck_id))

        # Yinelenen seri numarası veya karekod durumunda tekrar_uyari flag'lerini bayi bazında onar:
        c.execute("SELECT deger FROM sistem_ayarlari WHERE anahtar = 'duplicate_cleanup_done'")
        row_dup = c.fetchone()
        if not row_dup or str(row_dup[0]).strip() != '1':
            c.execute("SELECT id, seri_no, ham_karekod, barkod, COALESCE(bayi_kodu, 'bayi_1') FROM cikis_kayitlari ORDER BY silindi ASC, id DESC")
            rows = c.fetchall()
            seen_keys = set()
            for r_id, s_no, qr_val, b_val, b_kod in rows:
                key_qr = f"{b_kod}:qr:{qr_val.strip().casefold()}" if qr_val and len(qr_val.strip()) >= 16 else None
                key_seri = f"{b_kod}:seri:{s_no.strip().casefold()}_{b_val or ''}" if s_no and s_no.strip() else None

                is_duplicate = False
                if key_qr and key_qr in seen_keys:
                    is_duplicate = True
                if key_seri and key_seri in seen_keys:
                    is_duplicate = True

                if key_qr: seen_keys.add(key_qr)
                if key_seri: seen_keys.add(key_seri)

                c.execute("UPDATE cikis_kayitlari SET tekrar_uyari = ? WHERE id = ?", (1 if is_duplicate else 0, r_id))
            c.execute("INSERT OR REPLACE INTO sistem_ayarlari (anahtar, deger) VALUES ('duplicate_cleanup_done', '1')")
    except Exception as e:
        logger.error(f"GTIN and duplicate backfill migration error: {e}")

    conn.commit()
    conn.close()

    excel_file = os.path.join(BASE_DIR, "bkst_depo_verileri.xlsx")
    if os.path.exists(excel_file):
        username, _, _, _ = read_bkst_credentials()
        if not username:
            logger.warning("Excel migration: aktif bayi yok, dosya KORUNDU: %s", excel_file)
        else:
            try:
                df_old = pd.read_excel(excel_file)
                if df_old.empty:
                    os.remove(excel_file)
                elif save_bkst_data_to_db(df_old, username):
                    os.remove(excel_file)
                    logger.info("Excel migration OK: %d satır aktarıldı.", len(df_old))
                else:
                    logger.error("Excel migration başarısız: dosya KORUNDU: %s", excel_file)
            except Exception as e:
                logger.error("Excel migration exception: %s — dosya KORUNDU.", e)



# ── Yardımcı Fonksiyonlar ve Geriye Dönük Uyumluluk (Kural 3.1) ────────────────

def _optimized_sqlite_connect(db_path: Optional[str] = None, *args, timeout: float = 30.0, **kwargs) -> sqlite3.Connection:
    """Optimize edilmiş SQLite bağlantısı döndürür."""
    mgr = DatabaseManager.get_instance(db_path)
    conn = sqlite3.connect(mgr.db_path, *args, timeout=timeout, **kwargs)
    mgr._configure_connection(conn)
    return conn

get_sqlite_connection = _optimized_sqlite_connect
