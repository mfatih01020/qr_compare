# -*- coding: utf-8 -*-
"""
SQLite MCP Server for QR Compare & BKST
Bu sunucu, cikis_kayitlari.db veritabanını Model Context Protocol (MCP) üzerinden
güvenli ve salt-okunur (read-only) olarak Antigravity yapay zekasına sunar.
"""

import os
import sqlite3
import json
from mcp.server.mcpserver import MCPServer

DB_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "cikis_kayitlari.db"))
server = MCPServer("qr-sqlite-server")

def get_db_connection():
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn

@server.tool()
def list_tables() -> str:
    """Veritabanındaki tüm tabloları ve kayıt sayılarını listeler."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
        tables = [row[0] for row in cursor.fetchall()]
        summary = {}
        for tbl in tables:
            cursor.execute(f"SELECT COUNT(*) FROM '{tbl}';")
            summary[tbl] = cursor.fetchone()[0]
        conn.close()
        return json.dumps(summary, ensure_ascii=False, indent=2)
    except Exception as e:
        return f"Hata: {str(e)}"

@server.tool()
def describe_table(table_name: str) -> str:
    """Belirtilen tablonun sütun yapısını ve veri tiplerini getirir."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(f"PRAGMA table_info('{table_name}');")
        cols = [{"cid": row[0], "name": row[1], "type": row[2], "notnull": row[3], "pk": row[5]} for row in cursor.fetchall()]
        conn.close()
        return json.dumps(cols, ensure_ascii=False, indent=2)
    except Exception as e:
        return f"Hata: {str(e)}"

@server.tool()
def execute_query(query: str, limit: int = 50) -> str:
    """Veritabanında salt-okunur (SELECT / PRAGMA) sorgusu çalıştırır."""
    clean_q = query.strip().upper()
    if not (clean_q.startswith("SELECT") or clean_q.startswith("PRAGMA") or clean_q.startswith("EXPLAIN")):
        return "Güvenlik Engeli: Yalnızca SELECT ve PRAGMA sorgularına izin verilir."
        
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(query)
        rows = cursor.fetchmany(limit)
        results = [dict(row) for row in rows]
        conn.close()
        return json.dumps(results, ensure_ascii=False, indent=2, default=str)
    except Exception as e:
        return f"Sorgu hatası: {str(e)}"

@server.tool()
def check_active_dealer(bayi_kodu: str = "") -> str:
    """Sistem ayarlarındaki aktif bayi kodunu veya belirtilen bayinin durumunu sorgular."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        if not bayi_kodu:
            cursor.execute("SELECT deger FROM sistem_ayarlari WHERE anahtar='active_bayi_kodu';")
            row = cursor.fetchone()
            active_code = row[0] if row else "Tanımlı değil"
            conn.close()
            return f"Aktif Bayi Kodu: {active_code}"
        else:
            cursor.execute("SELECT id, kullanici_adi, aktif, firma_adi FROM kullanicilar WHERE kullanici_adi = ?;", (bayi_kodu,))
            row = cursor.fetchone()
            conn.close()
            if row:
                return json.dumps(dict(row), ensure_ascii=False, indent=2)
            return f"Bayi '{bayi_kodu}' bulunamadı."
    except Exception as e:
        return f"Hata: {str(e)}"

if __name__ == "__main__":
    server.run(transport="stdio")
