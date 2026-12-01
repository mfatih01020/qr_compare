import sqlite3
from typing import Any, List, Optional, Tuple
from core.database import get_sqlite_connection

class BaseRepository:
    """Tüm repository'lerin türetildiği temel veritabanı erişim sınıfı."""
    def get_connection(self) -> sqlite3.Connection:
        return get_sqlite_connection()

    def execute_query(self, sql: str, params: Tuple = ()) -> List[sqlite3.Row]:
        conn = self.get_connection()
        try:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute(sql, params)
            return c.fetchall()
        finally:
            conn.close()

    def execute_one(self, sql: str, params: Tuple = ()) -> Optional[sqlite3.Row]:
        conn = self.get_connection()
        try:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute(sql, params)
            return c.fetchone()
        finally:
            conn.close()

    def execute_commit(self, sql: str, params: Tuple = ()) -> int:
        conn = self.get_connection()
        try:
            c = conn.cursor()
            c.execute(sql, params)
            conn.commit()
            return c.rowcount
        finally:
            conn.close()
