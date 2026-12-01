#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - DİNAMİK MASAÜSTÜ VE BAŞLAT MENÜSÜ KISAYOL OLUŞTURUCU
Windows ortamında OneDrive, Roaming Profile ve farklı dil/bölge masaüstü yollarını
dinamik olarak tespit eder ve harici bağımlılık gerektirmeden WScript.Shell ile
güvenilir .lnk kısayolları üretir.
"""

import os
import sys

# Windows Konsolu için UTF-8 Türkçe ve Karakter Desteği
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, 'reconfigure'):
    try:
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

import subprocess
from typing import Dict, Optional, Tuple, Any

NO_WINDOW = 0x08000000 if os.name == 'nt' else 0

def get_special_folder_paths() -> Dict[str, str]:
    """
    Windows Özel Klasörlerini (Masaüstü, Başlat Menüsü, Başlangıç)
    PowerShell ve Windows Shell API üzerinden dinamik ve kesin olarak çeker.
    """
    paths = {
        "desktop": "",
        "start_menu": "",
        "startup": ""
    }
    if os.name != 'nt':
        return paths

    ps_script = """
    $d = [Environment]::GetFolderPath([Environment+SpecialFolder]::Desktop)
    $sm = [Environment]::GetFolderPath([Environment+SpecialFolder]::StartMenu)
    $su = [Environment]::GetFolderPath([Environment+SpecialFolder]::Startup)
    Write-Output "$d`n$sm`n$su"
    """
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True, text=True, creationflags=NO_WINDOW, timeout=8
        )
        if res.returncode == 0:
            lines = [line.strip() for line in res.stdout.strip().splitlines() if line.strip()]
            if len(lines) >= 1:
                paths["desktop"] = lines[0]
            if len(lines) >= 2:
                paths["start_menu"] = os.path.join(lines[1], "Programs")
            if len(lines) >= 3:
                paths["startup"] = lines[2]
    except Exception as e:
        sys.stderr.write(f"Özel klasör tespiti uyarısı: {e}\n")

    # Fallback denemeleri
    if not paths["desktop"]:
        onedrive_desktop = os.path.expandvars(r"%OneDrive%\Desktop")
        user_desktop = os.path.expandvars(r"%USERPROFILE%\Desktop")
        paths["desktop"] = onedrive_desktop if os.path.exists(onedrive_desktop) else user_desktop

    if not paths["start_menu"]:
        paths["start_menu"] = os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs")

    if not paths["startup"]:
        paths["startup"] = os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup")

    return paths

def create_windows_shortcut(
    target_path: str,
    shortcut_path: str,
    working_dir: str,
    arguments: str = "",
    icon_path: Optional[str] = None,
    description: str = "QR Compare & BKST Akıllı Stok Yönetim Sistemi"
) -> Tuple[bool, str]:
    """
    WScript.Shell kullanarak güvenilir bir .lnk kısayolu üretir.
    Ek python paketlerine (pywin32 vb.) ihtiyaç duymaz.
    """
    if os.name != 'nt':
        return False, "Yalnızca Windows ortamında kısayol oluşturulabilir."

    if not os.path.exists(target_path):
        return False, f"Hedef dosya bulunamadı: {target_path}"

    os.makedirs(os.path.dirname(shortcut_path), exist_ok=True)

    # PowerShell üzerinden WScript.Shell çalıştırma (En uyumlu ve en hafif yöntem)
    vbs_commands = f"""
    $WshShell = New-Object -ComObject WScript.Shell
    $Shortcut = $WshShell.CreateShortcut('{shortcut_path}')
    $Shortcut.TargetPath = '{target_path}'
    $Shortcut.WorkingDirectory = '{working_dir}'
    $Shortcut.Description = '{description}'
    """
    if arguments:
        vbs_commands += f"\n$Shortcut.Arguments = '{arguments}'"
    if icon_path and os.path.exists(icon_path):
        vbs_commands += f"\n$Shortcut.IconLocation = '{icon_path}'"
    vbs_commands += "\n$Shortcut.Save()"

    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", vbs_commands],
            capture_output=True, text=True, creationflags=NO_WINDOW, timeout=10
        )
        if res.returncode == 0 and os.path.exists(shortcut_path):
            return True, "Kısayol başarıyla oluşturuldu."
        else:
            return False, res.stderr.strip() or "Bilinmeyen kısayol hatası"
    except Exception as e:
        return False, str(e)

def setup_client_shortcuts(
    app_dir: str,
    create_desktop: bool = True,
    create_start_menu: bool = True,
    create_startup: bool = False
) -> Dict[str, Any]:
    """
    Kurulum yapılan dizine göre masaüstü ve başlat menüsü kısayollarını otomatik bağlar.
    """
    results = {
        "desktop": False,
        "start_menu": False,
        "startup": False,
        "target_executable": "",
        "message": ""
    }

    # Hedef dosya seçimi: QR_Compare.exe > Calistir.bat > launcher.py
    candidate_targets = [
        os.path.join(app_dir, "QR_Compare.exe"),
        os.path.join(app_dir, "Calistir.bat"),
        os.path.join(app_dir, "launcher.py")
    ]
    target_path = None
    arguments = ""

    for cand in candidate_targets:
        if os.path.exists(cand):
            target_path = cand
            break

    if not target_path:
        results["message"] = "Başlatıcı dosya (QR_Compare.exe / Calistir.bat) bulunamadı."
        return results

    if target_path.endswith(".py"):
        arguments = f'"{target_path}"'
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        target_path = pyw if os.path.exists(pyw) else sys.executable

    results["target_executable"] = target_path

    # İkon tespiti
    icon_candidates = [
        os.path.join(app_dir, "static", "favicon.ico"),
        os.path.join(app_dir, "static", "icon.ico"),
        os.path.join(app_dir, "QR_Compare.exe")
    ]
    icon_path = next((p for p in icon_candidates if os.path.exists(p)), None)

    folders = get_special_folder_paths()
    desc = "QR Compare & BKST Akıllı Stok Yönetim Sistemi"

    # 1. Masaüstü Kısayolu
    if create_desktop and folders.get("desktop"):
        d_path = os.path.join(folders["desktop"], "QR Compare.lnk")
        ok, _ = create_windows_shortcut(target_path, d_path, app_dir, arguments, icon_path, desc)
        results["desktop"] = ok

    # 2. Başlat Menüsü Kısayolu
    if create_start_menu and folders.get("start_menu"):
        sm_path = os.path.join(folders["start_menu"], "QR Compare.lnk")
        ok, _ = create_windows_shortcut(target_path, sm_path, app_dir, arguments, icon_path, desc)
        results["start_menu"] = ok

    # 3. Başlangıç (Opsiyonel)
    if create_startup and folders.get("startup"):
        su_path = os.path.join(folders["startup"], "QR Compare.lnk")
        ok, _ = create_windows_shortcut(target_path, su_path, app_dir, arguments, icon_path, desc)
        results["startup"] = ok

    results["message"] = "Kısayol işlemleri tamamlandı."
    return results

if __name__ == "__main__":
    target_app_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    print(f"\n[QR COMPARE KISAYOL OLUŞTURUCU] Dizin: {target_app_dir}")
    res = setup_client_shortcuts(target_app_dir)
    print(f"  • Masaüstü Kısayolu     : {'✓ OLUŞTURULDU' if res['desktop'] else '✗ BAŞARISIZ'}")
    print(f"  • Başlat Menüsü Kısayolu: {'✓ OLUŞTURULDU' if res['start_menu'] else '✗ BAŞARISIZ'}")
    print(f"  • Başlatıcı Hedef       : {res['target_executable']}")
