import time
import logging
from typing import Any, Dict, List, Optional
from repositories.base_repository import BaseRepository

logger = logging.getLogger('qr_compare.sync_repo')

class SyncRepository(BaseRepository):
    """
    Senkronizasyon kuyruğu, istatistikleri ve Dead-Letter Queue (DLQ)
    işlemlerini yürüten veri erişim katmanı.
    """
    def __init__(self):
        super().__init__()
        self._ensure_tables()

    def _ensure_tables(self):
        """DLQ ve Senkronizasyon metrik tablolarını garanti eder."""
        conn = self.get_connection()
        try:
            c = conn.cursor()
            # 1. Dead-Letter Queue Tablosu (5 denemede de çözülemeyen paketler)
            c.execute("""
                CREATE TABLE IF NOT EXISTS sync_dead_letter_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    bayi_kodu TEXT NOT NULL,
                    is_turu TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    hata_mesaji TEXT,
                    deneme_sayisi INTEGER DEFAULT 0,
                    olusturma_tarihi TEXT NOT NULL,
                    son_hata_tarihi TEXT NOT NULL,
                    durum TEXT DEFAULT 'BEKLIYOR' -- 'BEKLIYOR', 'COZULDU', 'IPTAL'
                )
            """)
            # 2. Bayi Senkronizasyon İstatistikleri Tablosu
            c.execute("""
                CREATE TABLE IF NOT EXISTS sync_bayi_istatistikleri (
                    bayi_kodu TEXT PRIMARY KEY,
                    son_basari_tarihi TEXT,
                    son_hata_tarihi TEXT,
                    son_hata_mesaji TEXT,
                    toplam_senkron_sayisi INTEGER DEFAULT 0,
                    toplam_hata_sayisi INTEGER DEFAULT 0,
                    gecikme_ms REAL DEFAULT 0,
                    bekleyen_kayit_sayisi INTEGER DEFAULT 0,
                    guncellenme_tarihi TEXT NOT NULL
                )
            """)
            conn.commit()
        finally:
            conn.close()

    def add_to_dlq(self, bayi_kodu: str, is_turu: str, payload_json: str, hata_mesaji: str, deneme_sayisi: int) -> int:
        """Başarısız olan senkron işini Dead-Letter Queue'ya ekler."""
        now_str = time.strftime('%Y-%m-%d %H:%M:%S')
        conn = self.get_connection()
        try:
            c = conn.cursor()
            c.execute("""
                INSERT INTO sync_dead_letter_queue 
                (bayi_kodu, is_turu, payload, hata_mesaji, deneme_sayisi, olusturma_tarihi, son_hata_tarihi)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (bayi_kodu, is_turu, payload_json, hata_mesaji, deneme_sayisi, now_str, now_str))
            dlq_id = c.lastrowid
            conn.commit()
            logger.warning(f"DLQ'ya yeni iş eklendi: Bayi={bayi_kodu}, İş={is_turu}, Deneme={deneme_sayisi}, ID={dlq_id}")
            return dlq_id
        finally:
            conn.close()

    def get_dlq_items(self, bayi_kodu: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        """DLQ kayıtlarını listeler."""
        sql = "SELECT * FROM sync_dead_letter_queue"
        params = []
        if bayi_kodu:
            sql += " WHERE bayi_kodu = ?"
            params.append(bayi_kodu)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        
        rows = self.execute_query(sql, tuple(params))
        return [dict(r) for r in rows]

    def record_sync_success(self, bayi_kodu: str, gecikme_ms: float = 0.0, bekleyen_kayit: int = 0):
        """Başarılı bir senkronizasyon metriklerini kaydeder."""
        now_str = time.strftime('%Y-%m-%d %H:%M:%S')
        conn = self.get_connection()
        try:
            c = conn.cursor()
            c.execute("""
                INSERT INTO sync_bayi_istatistikleri 
                (bayi_kodu, son_basari_tarihi, toplam_senkron_sayisi, gecikme_ms, bekleyen_kayit_sayisi, guncellenme_tarihi)
                VALUES (?, ?, 1, ?, ?, ?)
                ON CONFLICT(bayi_kodu) DO UPDATE SET
                    son_basari_tarihi = excluded.son_basari_tarihi,
                    toplam_senkron_sayisi = toplam_senkron_sayisi + 1,
                    gecikme_ms = excluded.gecikme_ms,
                    bekleyen_kayit_sayisi = excluded.bekleyen_kayit_sayisi,
                    guncellenme_tarihi = excluded.guncellenme_tarihi
            """, (bayi_kodu, now_str, gecikme_ms, bekleyen_kayit, now_str))
            conn.commit()
        finally:
            conn.close()

    def record_sync_failure(self, bayi_kodu: str, hata_mesaji: str, bekleyen_kayit: int = 0):
        """Hatalı bir senkronizasyon metriklerini kaydeder."""
        now_str = time.strftime('%Y-%m-%d %H:%M:%S')
        conn = self.get_connection()
        try:
            c = conn.cursor()
            c.execute("""
                INSERT INTO sync_bayi_istatistikleri 
                (bayi_kodu, son_hata_tarihi, son_hata_mesaji, toplam_hata_sayisi, bekleyen_kayit_sayisi, guncellenme_tarihi)
                VALUES (?, ?, ?, 1, ?, ?)
                ON CONFLICT(bayi_kodu) DO UPDATE SET
                    son_hata_tarihi = excluded.son_hata_tarihi,
                    son_hata_mesaji = excluded.son_hata_mesaji,
                    toplam_hata_sayisi = toplam_hata_sayisi + 1,
                    bekleyen_kayit_sayisi = excluded.bekleyen_kayit_sayisi,
                    guncellenme_tarihi = excluded.guncellenme_tarihi
            """, (bayi_kodu, now_str, hata_mesaji, bekleyen_kayit, now_str))
            conn.commit()
        finally:
            conn.close()

    def get_all_bayi_sync_stats(self) -> List[Dict[str, Any]]:
        """Tüm bayilerin senkronizasyon paneli özetini döner."""
        rows = self.execute_query("""
            SELECT s.*, b.bayi_adi, b.durum as bayi_durumu
            FROM sync_bayi_istatistikleri s
            LEFT JOIN bayiler b ON s.bayi_kodu = b.bayi_kodu
            ORDER BY s.guncellenme_tarihi DESC
        """)
        return [dict(r) for r in rows]
