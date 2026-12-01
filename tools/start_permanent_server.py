# -*- coding: utf-8 -*-
import subprocess
import sys
import os
import time

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
supervisor_path = os.path.join(BASE_DIR, "sunucu_supervisor.py")
py_exe = sys.executable

# Önce varsa asılı kalmış eski süreçleri temizle
try:
    subprocess.run(["taskkill", "/F", "/IM", "cloudflared.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
except Exception:
    pass

# DETACHED_PROCESS ile tamamen bağımsız başlat
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

cmd = [py_exe, supervisor_path]
proc = subprocess.Popen(
    cmd,
    cwd=BASE_DIR,
    creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
    close_fds=True
)

print(f"[OK] Sunucu Gözetmeni (Supervisor) bağımsız Windows süreci olarak başlatıldı (PID: {proc.pid})")
time.sleep(3)
