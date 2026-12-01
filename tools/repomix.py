# -*- coding: utf-8 -*-
"""
QR Compare & BKST Codebase Mapper (Repomix Alternative)
Bu araç, projenin tüm backend, frontend, veritabanı şeması ve rota haritasını
token-tasarruflu ve hiyerarşik bir markdown raporu halinde özetler.
"""

import os
import ast
import re
import sqlite3

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUTPUT_FILE = os.path.join(BASE_DIR, "docs", "architecture_map.md")

IGNORE_DIRS = {
    ".git", "__pycache__", ".vscode", ".gemini", "venv", "env",
    "node_modules", "dist", "build", "logs", ".system_generated",
    "browser_profile", "EBWebView", "gelistirici_tasarimlari",
    "gelistirici_dosyalari", "sunucu dosyaları", "runtimes", "jre", "data",
    ".ruff_cache", "backups", "scratch"
}

IGNORE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".ico", ".svg", ".db", ".exe", ".zip", ".tar", ".gz"
}

def analyze_python_file(filepath):
    """Python dosyasındaki fonksiyonları, sınıfları ve Flask rotalarını çıkarır."""
    routes = []
    classes = []
    functions = []
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            tree = ast.parse(f.read(), filename=filepath)
            
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                # Rota decorator'ı var mı kontrol et (@app.route, @bp.route vb.)
                for dec in node.decorator_list:
                    dec_name = ""
                    if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                        dec_name = dec.func.attr
                    elif isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name):
                        dec_name = dec.func.id
                    
                    if dec_name == "route":
                        route_path = "bilinmiyor"
                        methods = ["GET"]
                        if dec.args and isinstance(dec.args[0], ast.Constant):
                            route_path = dec.args[0].value
                        for kw in dec.keywords:
                            if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                                methods = [elt.value for elt in kw.value.elts if isinstance(elt, ast.Constant)]
                        routes.append((route_path, ", ".join(methods), node.name))
                functions.append(node.name)
            elif isinstance(node, ast.ClassDef):
                classes.append(node.name)
    except Exception as e:
        print(f"[repomix warning] analyze_python_file {filepath}: {e}")
    return routes, classes, functions

def analyze_database(db_path):
    """SQLite veritabanının tablo ve şema özetini çıkarır."""
    tables = {}
    if not os.path.exists(db_path):
        return tables
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
        rows = cursor.fetchall()
        for (tbl_name,) in rows:
            cursor.execute(f"PRAGMA table_info('{tbl_name}');")
            cols = [f"{col[1]} ({col[2]})" for col in cursor.fetchall()]
            cursor.execute(f"SELECT COUNT(*) FROM '{tbl_name}';")
            count = cursor.fetchone()[0]
            tables[tbl_name] = {"columns": cols, "count": count}
        conn.close()
    except Exception as e:
        tables["_error"] = str(e)
    return tables

def generate_map():
    os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)
    report = []
    report.append("# QR COMPARE & BKST PROJE MİMARİSİ VE KOD HARİTASI\n")
    report.append("> Bu dosya `tools/repomix.py` tarafından otomatik üretilmiştir.\n")
    
    # 1. Dizin Ağacı
    report.append("## 1. Proje Dizin Yapısı\n```text")
    for root, dirs, files in os.walk(BASE_DIR):
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]
        rel_root = os.path.relpath(root, BASE_DIR)
        indent = "  " * (rel_root.count(os.sep))
        if rel_root != ".":
            report.append(f"{indent}📁 {os.path.basename(root)}/")
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext not in IGNORE_EXTENSIONS:
                report.append(f"{indent}  📄 {f}")
    report.append("```\n")
    
    # 2. Flask API ve Sayfa Rotaları
    report.append("## 2. API ve Uç Nokta (Endpoints) Rotaları\n")
    report.append("| URL Rota | Metot | Fonksiyon | Dosya |")
    report.append("| :--- | :---: | :--- | :--- |")
    
    files_to_scan = ["app.py"]
    bp_dir = os.path.join(BASE_DIR, "blueprints")
    if os.path.exists(bp_dir):
        for bp_file in sorted(os.listdir(bp_dir)):
            if bp_file.endswith(".py") and bp_file != "__init__.py":
                files_to_scan.append(os.path.join("blueprints", bp_file))
                
    for py_file in files_to_scan:
        full_p = os.path.join(BASE_DIR, py_file)
        if os.path.exists(full_p):
            routes, _, _ = analyze_python_file(full_p)
            for r_path, r_methods, r_func in sorted(routes, key=lambda x: str(x[0])):
                report.append(f"| `{r_path}` | `{r_methods}` | `{r_func}` | `{py_file}` |")
    
    # 3. Veritabanı Şemaları
    report.append("\n## 3. SQLite Veritabanı Şemaları (`cikis_kayitlari.db`)\n")
    db_path = os.path.join(BASE_DIR, "cikis_kayitlari.db")
    db_info = analyze_database(db_path)
    for tbl, meta in db_info.items():
        if tbl.startswith("_"):
            continue
        report.append(f"### Tablo: `{tbl}` (Kayıt Sayısı: {meta['count']})\n")
        report.append(f"- **Sütunlar:** {', '.join(meta['columns'])}\n")
    
    # 4. Kritik JavaScript Modülleri
    report.append("## 4. Frontend Ana Bileşenleri (`static/app.js`)\n")
    js_path = os.path.join(BASE_DIR, "static", "app.js")
    if os.path.exists(js_path):
        with open(js_path, "r", encoding="utf-8", errors="ignore") as f:
            js_content = f.read()
        functions = re.findall(r"function\s+([a-zA-Z0-9_]+)\s*\(", js_content)
        async_functions = re.findall(r"async\s+function\s+([a-zA-Z0-9_]+)\s*\(", js_content)
        all_funcs = sorted(set(functions + async_functions))
        report.append(f"Toplam tespit edilen JS fonksiyonu: **{len(all_funcs)}**\n")
        report.append("Öne çıkan kritik fonksiyonlar:")
        for fn in all_funcs[:35]:
            report.append(f"- `{fn}()`")
        if len(all_funcs) > 35:
            report.append(f"- *... ve {len(all_funcs) - 35} fonksiyon daha.*")
            
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(report))
        
    print(f"Mimari haritası başarıyla oluşturuldu: {OUTPUT_FILE}")

if __name__ == "__main__":
    generate_map()
