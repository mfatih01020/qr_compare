from typing import Any, Dict, List, Optional
from repositories.base_repository import BaseRepository

class SettingsRepository(BaseRepository):
    """sistem_ayarlari tablosu için repository."""
    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        row = self.execute_one("SELECT deger FROM sistem_ayarlari WHERE anahtar = ?", (key,))
        if row and row['deger'] is not None:
            return str(row['deger'])
        return default

    def set_setting(self, key: str, value: str) -> None:
        conn = self.get_connection()
        try:
            c = conn.cursor()
            c.execute(
                "INSERT INTO sistem_ayarlari (anahtar, deger) VALUES (?, ?) "
                "ON CONFLICT(anahtar) DO UPDATE SET deger = excluded.deger",
                (key, str(value))
            )
            conn.commit()
        finally:
            conn.close()

    def delete_setting(self, key: str) -> None:
        self.execute_commit("DELETE FROM sistem_ayarlari WHERE anahtar = ?", (key,))
