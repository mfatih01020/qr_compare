# -*- coding: utf-8 -*-
"""
Aider-Style Tree-Sitter Repo-Map & Symbol Indexer
Bu araç, projeyi Tree-Sitter AST ile tarar, sembol (tags) indeksini çıkarır
ve yapay zekaya token tasarruflu bağlam (context) sunar.
"""

import os
import sys
import json
from grep_ast import TreeContext, filename_to_lang

if sys.platform.startswith('win'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TAGS_FILE = os.path.join(BASE_DIR, "docs", "symbols.json")

IGNORE_DIRS = {
    ".git", "__pycache__", ".vscode", ".gemini", "venv", "env",
    "node_modules", "dist", "build", "logs", ".system_generated", "screenshots"
}

def get_symbol_context(file_path: str, symbol_name: str, margin: int = 3) -> str:
    """Belirtilen sembolün (fonksiyon/sınıf) dosya içindeki tam AST bağlamını ve kodunu çeker."""
    full_path = os.path.abspath(os.path.join(BASE_DIR, file_path)) if not os.path.isabs(file_path) else file_path
    if not os.path.exists(full_path):
        return f"Hata: Dosya bulunamadı -> {file_path}"

    with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
        code = f.read()

    lines = code.splitlines()
    matching_lines = set()
    for idx, line in enumerate(lines, 1):
        if symbol_name in line and ("def " in line or "class " in line or "function " in line):
            matching_lines.add(idx)

    if not matching_lines:
        # Sembol tam fonksiyon tanımında yoksa herhangi bir satırda ara
        for idx, line in enumerate(lines, 1):
            if symbol_name in line:
                matching_lines.add(idx)

    if not matching_lines:
        return f"Sembol bulunamadı: '{symbol_name}' ({file_path})"

    tc = TreeContext(full_path, code)
    tc.lines_of_interest = matching_lines
    tc.margin = margin
    tc.add_context()
    return tc.format()

def index_repository():
    """Tüm projeyi tarayarak fonksiyon, sınıf ve rota indeksini (ctags eşdeğeri) üretir."""
    symbols = []
    print("🌲 Tree-Sitter & Aider Repo-Map ile proje indeksleniyor...")

    for root, dirs, files in os.walk(BASE_DIR):
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]
        for f in files:
            if not f.endswith((".py", ".js")):
                continue
            fpath = os.path.join(root, f)
            rel_path = os.path.relpath(fpath, BASE_DIR).replace("\\", "/")
            try:
                with open(fpath, "r", encoding="utf-8", errors="ignore") as fp:
                    for line_no, line in enumerate(fp, 1):
                        stripped = line.strip()
                        if stripped.startswith("def ") or stripped.startswith("async def "):
                            fn_name = stripped.split("(")[0].replace("async def ", "").replace("def ", "").strip()
                            symbols.append({"name": fn_name, "type": "function", "file": rel_path, "line": line_no})
                        elif stripped.startswith("class "):
                            cl_name = stripped.split("(")[0].split(":")[0].replace("class ", "").strip()
                            symbols.append({"name": cl_name, "type": "class", "file": rel_path, "line": line_no})
                        elif f.endswith(".js") and ("function " in stripped or "const " in stripped and "=>" in stripped):
                            symbols.append({"name": stripped[:50], "type": "js_func", "file": rel_path, "line": line_no})
            except Exception:
                pass

    os.makedirs(os.path.dirname(TAGS_FILE), exist_ok=True)
    with open(TAGS_FILE, "w", encoding="utf-8") as fw:
        json.dump(symbols, fw, ensure_ascii=False, indent=2)

    print(f"✅ İndeksleme tamamlandı: {len(symbols)} sembol bulundu. Kayıt: {TAGS_FILE}")
    return len(symbols)

if __name__ == "__main__":
    if len(sys.argv) > 2:
        print(get_symbol_context(sys.argv[1], sys.argv[2]))
    else:
        index_repository()
