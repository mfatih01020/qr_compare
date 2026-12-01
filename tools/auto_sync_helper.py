# -*- coding: utf-8 -*-
import os
import shutil

def auto_heal_server_scripts():
    """
    İstemci ve sunucu betiklerinin drift (ayrışma) riskini tamamen ortadan kaldırır.
    app.py, core/ ve services/ değişikliklerini 'sunucu dosyaları/' klasörüne ve sunucu betiklerine senkronize eder.
    """
    try:
        cur_dir = os.path.dirname(os.path.abspath(__file__))
        base = os.path.dirname(cur_dir) if os.path.basename(cur_dir) in ("core", "services", "tools") else cur_dir
        app_p = os.path.join(base, "app.py")
        sunucu_dir = os.path.join(base, "sunucu dosyaları")

        if os.path.exists(app_p) and os.path.exists(sunucu_dir):
            with open(app_p, "rb") as f_in:
                app_bytes = f_in.read()

            # 1. sunucu dosyaları/app.py ve sunucu_app.py senkronizasyonu
            s_app_p = os.path.join(sunucu_dir, "app.py")
            s_sunucu_app_p = os.path.join(sunucu_dir, "sunucu_app.py")

            for target in (s_app_p, s_sunucu_app_p):
                need_write = True
                if os.path.exists(target):
                    with open(target, "rb") as f_chk:
                        if f_chk.read() == app_bytes:
                            need_write = False
                if need_write:
                    with open(target, "wb") as f_out:
                        f_out.write(app_bytes)

            # 2. core/ klasörünü sunucuya senkronize et
            src_core = os.path.join(base, "core")
            dst_core = os.path.join(sunucu_dir, "core")
            if os.path.exists(src_core):
                os.makedirs(dst_core, exist_ok=True)
                for item in os.listdir(src_core):
                    if item.endswith(".py"):
                        s_f = os.path.join(src_core, item)
                        d_f = os.path.join(dst_core, item)
                        if not os.path.exists(d_f) or os.path.getmtime(s_f) > os.path.getmtime(d_f):
                            shutil.copy2(s_f, d_f)

            # 3. services/ klasörünü sunucuya senkronize et
            src_services = os.path.join(base, "services")
            dst_services = os.path.join(sunucu_dir, "services")
            if os.path.exists(src_services):
                os.makedirs(dst_services, exist_ok=True)
                for item in os.listdir(src_services):
                    if item.endswith(".py"):
                        s_f = os.path.join(src_services, item)
                        d_f = os.path.join(dst_services, item)
                        if not os.path.exists(d_f) or os.path.getmtime(s_f) > os.path.getmtime(d_f):
                            shutil.copy2(s_f, d_f)

            # 4. supervisor log dosyası kontrolü
            s_sup = os.path.join(sunucu_dir, "sunucu_supervisor.py")
            if os.path.exists(s_sup):
                with open(s_sup, "r", encoding="utf-8", errors="ignore") as f:
                    sup_c = f.read()
                if 'LOG_FILE = os.path.join(BASE_DIR, "app.log")' in sup_c:
                    sup_c = sup_c.replace('LOG_FILE = os.path.join(BASE_DIR, "app.log")', 'LOG_FILE = os.path.join(BASE_DIR, "supervisor.log")')
                    with open(s_sup, "w", encoding="utf-8") as f:
                        f.write(sup_c)
    except Exception:
        pass
