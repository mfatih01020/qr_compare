# -*- coding: utf-8 -*-
"""
Ruff Fast Linter & Syntax Guardian
Bu araç, projedeki veya belirtilen dosyadaki Python sözdizimi,
tanımsız değişken (undefined variable) ve import hatalarını
milisaniyeler içinde kontrol eder.
"""

import sys
import subprocess
import os

if sys.platform.startswith('win'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

def run_linter(target_file: str = "app.py"):
    full_target = os.path.abspath(os.path.join(BASE_DIR, target_file)) if not os.path.isabs(target_file) else target_file
    print(f"⚡ Ruff Linter Çalıştırılıyor: {target_file}")
    
    cmd = [
        sys.executable, "-m", "ruff", "check",
        full_target,
        "--select=E9,F821,F822,F823,F841,E722",  # Kritik sözdizimi ve çalışma zamanı hataları
        "--output-format=concise"
    ]
    
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", cwd=BASE_DIR)
        output = res.stdout.strip()
        # Ruff'ın kendisi çökerse (çıkış kodu 2) bunu "temiz" veya boş liste gibi göstermemek için ayrıca raporla
        if res.returncode == 2:
            err = f"❌ Ruff çalışamadı: {res.stderr.strip()}"
            print(err)
            return False, err
        if res.returncode == 0:
            print("✅ Hiçbir kritik sözdizimi veya tanımsız değişken hatası bulunamadı!")
            return True, "Temiz (Hatasız)"
        else:
            print("⚠️ Bulunan Uyuşmazlıklar:")
            print(output)
            return False, output
    except Exception as e:
        err = f"Ruff çalıştırma hatası: {e}"
        print(err)
        return False, err

if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "app.py"
    run_linter(target)
