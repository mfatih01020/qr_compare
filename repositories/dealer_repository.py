# -*- coding: utf-8 -*-
"""
Bayi Veri Erişim Katmanı (Dealer Repository).
Tüm bayi CRUD, lisans ve cihaz SQL sorgularını izole eder.
"""
from typing import List, Dict, Any, Optional
from repositories.base_repository import BaseRepository

class DealerRepository(BaseRepository):
    """Bayiler tablosu ve bayi ilişkili veriler için repository."""

    def get_all_dealers(self) -> List[Dict[str, Any]]:
        """Tüm kayıtlı bayileri döner."""
        sql = """
            SELECT id, bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, gln_no,
                   durum, il, ilce, telefon, lisans_bitis_tarihi, eklenme_tarihi
            FROM bayiler
            ORDER BY id ASC
        """
        rows = self.execute_query(sql)
        return [dict(r) for r in rows]

    def get_by_code(self, bayi_kodu: str) -> Optional[Dict[str, Any]]:
        """Belirli bir bayi koduna göre tekil bayi kaydı çeker."""
        sql = "SELECT * FROM bayiler WHERE bayi_kodu = ? LIMIT 1"
        row = self.execute_one(sql, (bayi_kodu,))
        return dict(row) if row else None

    def update_license(self, bayi_kodu: str, lisans_bitis_tarihi: str) -> int:
        """Bayinin yetki/lisans bitiş tarihini günceller."""
        sql = "UPDATE bayiler SET lisans_bitis_tarihi = ?, durum = 'AKTIF' WHERE bayi_kodu = ?"
        return self.execute_commit(sql, (lisans_bitis_tarihi, bayi_kodu))

    def update_status(self, bayi_kodu: str, durum: str) -> int:
        """Bayinin aktif/pasif durumunu günceller."""
        sql = "UPDATE bayiler SET durum = ? WHERE bayi_kodu = ?"
        return self.execute_commit(sql, (durum, bayi_kodu))
