# -*- coding: utf-8 -*-
"""
Code Intelligence & Performance MCP Server
Ruff Linter, Tree-Sitter AST Repo-Map ve Universal Ctags yeteneklerini
Antigravity yapay zekasına bağlar.
"""

import os
import sys
import json
import subprocess
from mcp.server.mcpserver import MCPServer

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TAGS_FILE = os.path.join(BASE_DIR, "docs", "symbols.json")

server = MCPServer("qr-code-tools")

@server.tool()
def get_ast_context(file_path: str, symbol_name: str) -> str:
    """Belirtilen dosya ve sembolün (fonksiyon/sınıf) Tree-Sitter AST bağlamını çeker (Token tasarrufu sağlar)."""
    try:
        from grep_ast import TreeContext
        full_path = os.path.join(BASE_DIR, file_path) if not os.path.isabs(file_path) else file_path
        if not os.path.exists(full_path):
            return f"Dosya bulunamadı: {file_path}"
            
        with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
            code = f.read()

        lines = code.splitlines()
        matching_lines = set()
        for idx, line in enumerate(lines, 1):
            if symbol_name in line and ("def " in line or "class " in line or "function " in line):
                matching_lines.add(idx)

        if not matching_lines:
            for idx, line in enumerate(lines, 1):
                if symbol_name in line:
                    matching_lines.add(idx)

        if not matching_lines:
            return f"Sembol bulunamadı: '{symbol_name}'"

        tc = TreeContext(full_path, code)
        tc.lines_of_interest = matching_lines
        tc.margin = 3
        tc.add_context()
        return tc.format()
    except Exception as e:
        return f"AST bağlam hatası: {str(e)}"

@server.tool()
def lint_file(file_path: str = "app.py") -> str:
    """Ruff ile dosyada anında sözdizimi, tanımsız değişken ve kritik hata taraması yapar."""
    full_path = os.path.join(BASE_DIR, file_path) if not os.path.isabs(file_path) else file_path
    cmd = [
        sys.executable, "-m", "ruff", "check",
        full_path,
        "--select=E9,F821,F822,F823,E722",
        "--output-format=concise"
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", cwd=BASE_DIR)
        out = res.stdout.strip()
        # Ruff'ın kendisi çökerse (çıkış kodu 2) sessizce "hata listesi" gibi dönmesin
        if res.returncode == 2:
            return f"❌ Ruff çalışamadı: {res.stderr.strip()}"
        if res.returncode == 0:
            return f"✅ {file_path}: Sözdizimi ve çalışma zamanı hatası yok (Temiz)."
        return f"⚠️ Hatalar:\n{out}"
    except Exception as e:
        return f"Linter hatası: {str(e)}"

@server.tool()
def search_symbols(query: str, limit: int = 25) -> str:
    """Universal Ctags indeksinde (symbols.json) fonksiyon ve sınıf araması yapar."""
    if not os.path.exists(TAGS_FILE):
        return "İndeks bulunamadı. Lütfen önce python tools/ast_repo_map.py çalıştırın."
        
    try:
        with open(TAGS_FILE, "r", encoding="utf-8") as f:
            symbols = json.load(f)
            
        clean_q = query.lower().strip()
        matches = [s for s in symbols if clean_q in s["name"].lower() or clean_q in s["file"].lower()]
        return json.dumps(matches[:limit], ensure_ascii=False, indent=2)
    except Exception as e:
        return f"Arama hatası: {str(e)}"

if __name__ == "__main__":
    server.run(transport="stdio")
