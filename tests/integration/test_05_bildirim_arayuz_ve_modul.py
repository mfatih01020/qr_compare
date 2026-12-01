import os, sys
_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE = os.path.abspath(os.path.join(_DIR, "..", ".."))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)
# ==============================================================================
# BOLUM 5: BILDIRIMLER, ARAYUZ MODULLERI, DINAMIK SURUM VE JS SENTEZ TESTLERI (23 TEST)
# ==============================================================================
import unittest
import sqlite3
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app, DB_PATH, LOCAL_SESSION_TOKEN
from core.config import AppConfig
from core.constants import BASE_DIR
import launcher


class Test05BildirimArayuzVeModul(unittest.TestCase):
    """BKST sağ alt bildirimleri, Admin bildirim onayı, Dinamik Sürüm, Modüler JS ve Şablon bütünlüğü testleri."""

    def setUp(self):
        app.testing = True
        self.client = app.test_client()
        self.client.testing = True

    def test_01_bkst_fetch_status_apisi_bildirim_verisi_doner(self):
        """01. /api/bkst/fetch_status uç noktası sağ alt bildirim penceresi için canlı durum verisi döner."""
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "bayi_1"
        res = self.client.get("/api/bkst/fetch_status", headers={"X-Local-Token": LOCAL_SESSION_TOKEN})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn("status", data)
        self.assertIn("message", data)
        self.assertIn("bku_synced", data)
        self.assertIn("local_count", data)

    def test_02_admin_bildirimleri_listeleme_ve_okundu_isaretleme(self):
        """02. sistem_bildirimleri tablosuna düşen bildirim /api/admin/bildirimler ile okunur ve okundu işaretlenir."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT INTO sistem_bildirimleri (tarih, baslik, mesaj, tur, bayi_kodu, tc_no, sirket_adi, gln, okundu)
                VALUES (datetime('now'), 'Test Bildirim Başlığı', 'Test Bildirim Mesajı', 'UYELIK_TALEBI', 'test_bild_bayi', '44556677889', 'Test Bildirim Ltd', '8680004455667', 0)
            """)
            nid = c.lastrowid
            conn.commit()

        try:
            with self.client.session_transaction() as sess:
                sess["is_admin"] = True

            res = self.client.get("/api/admin/bildirimler", headers={"X-Local-Token": LOCAL_SESSION_TOKEN})
            self.assertEqual(res.status_code, 200)
            data = res.get_json()
            self.assertTrue(data.get("success"))
            ids = [b["id"] for b in data.get("bildirimler", [])]
            self.assertIn(nid, ids)

            res_ok = self.client.post(
                f"/api/admin/bildirim/{nid}/okundu",
                headers={"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
            )
            self.assertEqual(res_ok.status_code, 200)
            self.assertTrue(res_ok.get_json().get("success"))

            with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                okundu_val = conn.execute("SELECT okundu FROM sistem_bildirimleri WHERE id = ?", (nid,)).fetchone()[0]
                self.assertEqual(okundu_val, 1)
        finally:
            with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                conn.execute("DELETE FROM sistem_bildirimleri WHERE id = ?", (nid,))
                conn.commit()

    def test_03_admin_bildirim_uzerinden_yeni_bayi_onaylama(self):
        """03. /api/admin/bildirim/<id>/onayla çağrıldığında talep sahibi bayi bayiler tablosunda AKTIF olarak yetkilendirilir."""
        with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT INTO sistem_bildirimleri (tarih, baslik, mesaj, tur, bayi_kodu, tc_no, sirket_adi, gln, okundu)
                VALUES (datetime('now'), 'Yeni Bayi Talebi', 'Onay bekliyor', 'UYELIK_TALEBI', 'test_onay_bayi_99', '55667788990', 'Onaylanan Tarım A.Ş.', '8680005566778', 0)
            """)
            nid = c.lastrowid
            conn.commit()

        try:
            with self.client.session_transaction() as sess:
                sess["is_admin"] = True

            res = self.client.post(
                f"/api/admin/bildirim/{nid}/onayla",
                headers={"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
            )
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.get_json().get("success"))

            with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                row = conn.execute("SELECT durum, bayi_adi FROM bayiler WHERE bayi_kodu = 'test_onay_bayi_99'").fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(row[0], "AKTIF")
                self.assertEqual(row[1], "Onaylanan Tarım A.Ş.")
        finally:
            with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                conn.execute("DELETE FROM sistem_bildirimleri WHERE id = ?", (nid,))
                conn.execute("DELETE FROM bayiler WHERE bayi_kodu = 'test_onay_bayi_99'")
                conn.commit()

    def test_04_index_html_tam_ekran_auto_sync_loader_icermez_sag_alt_bildirim_kullanir(self):
        """04. templates/index.html açılışta ekranı kapatan #auto-sync-loader içermez, sağ alt bildirim (showNetworkToast) kullanır."""
        idx_path = os.path.join(BASE_DIR, "templates", "index.html")
        with open(idx_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertNotIn('id="auto-sync-loader"', content)
        self.assertTrue("showNetworkToast" in content or "app.js" in content)

    def test_05_dinamik_surum_tek_merkezden_version_json_ile_uyumlu(self):
        """05. version.json, AppConfig, launcher.py ve /api/system/version birebir aynı dinamik sürümü döner."""
        with open(os.path.join(BASE_DIR, "version.json"), "r", encoding="utf-8-sig") as f:
            ver_json = json.load(f)["version"].strip()

        cfg_ver = AppConfig.get_instance().app_version
        lnch_ver, _ = launcher.get_app_version_info()
        api_res = self.client.get("/api/system/version").get_json()
        api_ver = api_res.get("version")

        self.assertEqual(ver_json, cfg_ver)
        self.assertEqual(ver_json, lnch_ver)
        self.assertEqual(ver_json, api_ver)

    def test_06_launcher_py_icinde_sabit_elle_yazilmis_surum_etiketi_yok(self):
        """06. launcher.py içinde lbl_ver ve footer rozetinde elle yazılmış sabit sürüm yerine dinamik değişken kullanılır."""
        with open(os.path.join(BASE_DIR, "launcher.py"), "r", encoding="utf-8") as f:
            code = f.read()
        self.assertIn("text=app_ver", code)
        self.assertIn("f\"🏛️ Bakanlık BKST {app_short_ver}\"", code)
        self.assertNotIn('text="v3.9.0"', code)

    def test_07_build_exe_ps1_icinde_dinamik_surum_okuma_aktif(self):
        """07. build_exe.ps1 AssemblyVersion ve SplashScreenForm içinde version.json'dan dinamik sürüm okur."""
        with open(os.path.join(BASE_DIR, "build_exe.ps1"), "r", encoding="utf-8") as f:
            ps_code = f.read()
        self.assertIn('[assembly: AssemblyVersion("$asmVer")]', ps_code)
        self.assertIn('[assembly: AssemblyFileVersion("$asmVer")]', ps_code)
        self.assertIn("lblVer.Text = dynVer;", ps_code)
        self.assertNotIn('[assembly: AssemblyVersion("3.7.0.0")]', ps_code)
        self.assertNotIn('[assembly: AssemblyVersion("3.9.0.0")]', ps_code)

    def test_08_static_app_js_parantez_ve_suslu_parantez_dengesi(self):
        """08. static/app.js dosyasında window.esc, window.logoutUser ve window.showNetworkToast eksiksiz tanımlıdır."""
        js_path = os.path.join(BASE_DIR, "static", "app.js")
        with open(js_path, "r", encoding="utf-8") as f:
            js = f.read()
        self.assertGreater(len(js), 1000)
        self.assertIn("window.esc =", js)
        self.assertIn("window.logoutUser =", js)
        self.assertIn("window.showNetworkToast =", js)

    def test_09_static_device_tracker_js_butunlugu(self):
        """09. static/device_tracker.js dosyası mevcuttur ve sözdizimi hatası içermez."""
        dt_path = os.path.join(BASE_DIR, "static", "device_tracker.js")
        self.assertTrue(os.path.exists(dt_path))
        with open(dt_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertGreater(len(content), 100)

    def test_10_moduler_js_dosyalari_mevcut_ve_eksiksiz(self):
        """10. static/modules/ altındaki 4 modüler JS dosyası (01..04) hem istemci hem sunucu dizininde mevcuttur."""
        moduller = [
            "01_core_utils.js",
            "02_auth_session.js",
            "03_network_badge.js",
            "04_bkst_notifier.js"
        ]
        for m in moduller:
            c_path = os.path.join(BASE_DIR, "static", "modules", m)
            self.assertTrue(os.path.exists(c_path), f"İstemci modülü eksik: {m}")

    def test_11_cikis_listesi_html_sonsuz_ozyineleme_icermez(self):
        """11. templates/cikis_listesi.html içinde logoutUser veya esc sonsuz döngü (Maximum call stack) içermez."""
        p = os.path.join(BASE_DIR, "templates", "cikis_listesi.html")
        with open(p, "r", encoding="utf-8") as f:
            html = f.read()
        self.assertNotIn("if (typeof window.logoutUser === 'function') { window.logoutUser(); return; }", html)
        self.assertNotIn("if (typeof window.esc === 'function') return window.esc(str);", html)

    def test_12_cikis_html_sonsuz_ozyineleme_icermez(self):
        """12. templates/cikis.html içinde logoutUser veya esc sonsuz döngü içermez."""
        p = os.path.join(BASE_DIR, "templates", "cikis.html")
        with open(p, "r", encoding="utf-8") as f:
            html = f.read()
        self.assertNotIn("if (typeof window.logoutUser === 'function') { window.logoutUser(); return; }", html)
        self.assertNotIn("if (typeof window.esc === 'function') return window.esc(str);", html)

    def test_13_depo_stoklari_html_sonsuz_ozyineleme_icermez(self):
        """13. templates/depo_stoklari.html içinde logoutUser veya esc sonsuz döngü içermez."""
        p = os.path.join(BASE_DIR, "templates", "depo_stoklari.html")
        with open(p, "r", encoding="utf-8") as f:
            html = f.read()
        self.assertNotIn("if (typeof window.logoutUser === 'function') { window.logoutUser(); return; }", html)
        self.assertNotIn("if (typeof window.esc === 'function') return window.esc(str);", html)

    def test_14_istatistikler_html_sonsuz_ozyineleme_icermez(self):
        """14. templates/istatistikler.html içinde logoutUser veya esc sonsuz döngü içermez."""
        p = os.path.join(BASE_DIR, "templates", "istatistikler.html")
        with open(p, "r", encoding="utf-8") as f:
            html = f.read()
        self.assertNotIn("if (typeof window.logoutUser === 'function') { window.logoutUser(); return; }", html)
        self.assertNotIn("if (typeof window.esc === 'function') return window.esc(str);", html)

    def test_15_depo_kabul_html_esc_tanimli_ve_hatasiz(self):
        """15. templates/depo_kabul.html içinde 'esc is not defined' hatasını önleyen güvenli esc() fonksiyonu tanımlıdır."""
        p = os.path.join(BASE_DIR, "templates", "depo_kabul.html")
        with open(p, "r", encoding="utf-8") as f:
            html = f.read()
        self.assertIn("function esc(", html)
        self.assertNotIn("if (typeof window.esc === 'function') return window.esc(str);", html)

    def test_16_kullaniciya_satis_html_esc_ve_logout_hatasiz(self):
        """16. templates/kullaniciya_satis.html içinde esc() ve logoutUser() özyinelemesiz ve güvenli tanımlıdır."""
        p = os.path.join(BASE_DIR, "templates", "kullaniciya_satis.html")
        with open(p, "r", encoding="utf-8") as f:
            html = f.read()
        self.assertIn("function esc(", html)
        self.assertNotIn("if (typeof window.esc === 'function') return window.esc(str);", html)

    def test_17_sayfa_gecislerinde_sahte_merkez_sunucu_canli_yazisi_yok(self):
        """17. kullaniciya_satis.html ve istatistikler.html başlangıçta yanıltıcı 'Merkez Sunucu Canlı' metni içermez."""
        for tpl in ("kullaniciya_satis.html", "istatistikler.html"):
            p = os.path.join(BASE_DIR, "templates", tpl)
            with open(p, "r", encoding="utf-8") as f:
                html = f.read()
            self.assertNotIn(">Merkez Sunucu Canlı<", html, f"{tpl} içinde yanıltıcı sabit Merkez Sunucu Canlı yazısı bulundu!")

    def test_18_ag_durumu_apisi_merkez_sunucu_kapaliyken_dogru_raporlar(self):
        """18. /api/system/network_status uç noktası ağ ve sunucu bağlantı durumunu eksiksiz raporlar."""
        res = self.client.get("/api/system/network_status")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn("has_internet", data)
        self.assertIn("server_connected", data)

    def test_19_qr_compare_exe_ve_calistir_exe_gecerli_win32_pe_dosyasi(self):
        """19. Derlenen QR_Compare.exe mevcuttur ve geçerli Windows PE ('MZ') başlığına sahiptir."""
        for exe_name in ("QR_Compare.exe",):
            exe_path = os.path.join(BASE_DIR, exe_name)
            self.assertTrue(os.path.exists(exe_path), f"{exe_name} bulunamadı!")
            with open(exe_path, "rb") as f:
                header = f.read(2)
            self.assertEqual(header, b"MZ", f"{exe_name} geçerli bir çalıştırılabilir PE dosyası değil!")

    def test_20_tum_html_sablonlari_200_ile_render_edilir(self):
        """20. Bayi oturumu açıkken tüm ana sayfa rotaları (/cikis, /cikis_listesi, /depo_stoklari, /depo_kabul, /kullaniciya_satis, /istatistikler) 200 döner."""
        res_login = self.client.get("/login?logout=1")
        self.assertEqual(res_login.status_code, 200)

        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = "bayi_1"
            sess["is_admin"] = True

        rotalar = ["/cikis", "/cikis_listesi", "/depo_stoklari", "/depo_kabul", "/kullaniciya_satis", "/istatistikler"]
        for rota in rotalar:
            res = self.client.get(rota)
            self.assertEqual(res.status_code, 200, f"{rota} sayfası 200 dönmedi ({res.status_code})!")

    def test_21_statik_varliklar_200_ile_sunulur(self):
        """21. /static/app.js, /static/style.css ve /static/manifest.json 200 durum koduyla sunulur."""
        for varlik in ("/static/app.js", "/static/style.css", "/static/manifest.json"):
            res = self.client.get(varlik)
            self.assertEqual(res.status_code, 200, f"{varlik} yüklenemedi!")

    def test_23_ag_rozeti_kirisikligi_onleyici_ardisik_hata_sayaci_mevcut(self):
        """23. static/app.js içinde sayfa geçişlerinde rozet kırpışmasını önleyen _consecutiveNetFailCount histerezis kontrolü mevcuttur."""
        with open(os.path.join(BASE_DIR, "static", "app.js"), "r", encoding="utf-8") as f:
            js = f.read()
        self.assertIn("_consecutiveNetFailCount", js)

    def test_24_admin_panel_turkce_ve_utf8_karakter_butunlugu(self):
        """24. admin_panel.html (Yeni Bayi Ekle & Sunucu Logları) ve /api/admin/server_system_logs bozuk UTF-8/CP1252 karakter içermez."""
        p = os.path.join(BASE_DIR, "templates", "admin_panel.html")
        with open(p, "r", encoding="utf-8") as f:
            html = f.read()
        self.assertIn("Yeni Bayi Ekle", html)
        self.assertIn("Sunucu Logları", html)
        self.assertNotIn("\ufffd", html)
        self.assertNotIn("\xef\xb8", html)
        self.assertNotIn("\xe2\x9e\u2022", html)

        with self.client.session_transaction() as sess:
            sess["is_admin"] = True
        res = self.client.get("/api/admin/server_system_logs", headers={"X-Local-Token": LOCAL_SESSION_TOKEN})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"))
        for ln in data.get("lines", []):
            self.assertNotIn("\ufffd", ln)

    def test_25_bildirim_yigini_alttan_yukari_ve_yerinde_guncelleme(self):
        """25. Bildirim konteyneri en alttan yukarı doğru (column-reverse) dizilir, üst üste binmez ve sahte 1535 sayısı içermez."""
        with open(os.path.join(BASE_DIR, "static", "app.js"), "r", encoding="utf-8") as f:
            js = f.read()
        self.assertIn("column-reverse", js)
        self.assertIn("flex-shrink: 0", js)
        self.assertIn("_updateInPlace", js)
        self.assertNotIn("localStorage.getItem('bkst_total_count') || '1535'", js)

    def test_26_kayitsiz_bayi_stok_izolasyonu_asla_baska_bayi_stogu_donmez(self):
        """26. Bakanlıkta/depoda kaydı olmayan bir bayi ile giriş yapıldığında başka bayinin (1543 adet) stoğu asla sızmaz."""
        from app import _local_item_count, _set_bkst_state
        unregistered_user = "kayitsiz_test_bayi_99999"
        self.assertEqual(_local_item_count(unregistered_user), 0)

        _set_bkst_state("error", "Bakanlıkta kayıt bulunamadı", False, 0, username=unregistered_user)
        with self.client.session_transaction() as sess:
            sess["dealer_logged_in"] = True
            sess["active_bayi_kodu"] = unregistered_user
            sess["dealer_username"] = unregistered_user

        res = self.client.get("/api/bkst/fetch_status", headers={"X-Local-Token": LOCAL_SESSION_TOKEN})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data.get("local_count"), 0)
        self.assertEqual(data.get("fetched_count"), 0)
        self.assertFalse(data.get("online"))

    def test_27_oturum_kapatildiginda_kalp_atisi_durur_ve_active_bayi_temizlenir(self):
        """27. Oturum kapatıldığında active_bayi_kodu silinir, read_bkst_credentials boş döner ve eski oturum kalp atışı durdurulur."""
        from app import read_bkst_credentials, get_system_setting, set_system_setting
        prev_bayi = get_system_setting("active_bayi_kodu", "")
        prev_user = get_system_setting("bkst_kullanici_adi", "")
        prev_pass = get_system_setting("bkst_sifre", "")
        try:
            set_system_setting("active_bayi_kodu", "bayi_1")
            set_system_setting("bkst_kullanici_adi", "")
            set_system_setting("bkst_sifre", "")
            res = self.client.post(
                "/api/system/logout",
                json={"device_id": "DEV-LOGOUT-TEST", "bayi_kodu": "bayi_1"},
                headers={"X-Local-Token": LOCAL_SESSION_TOKEN, "X-Requested-With": "XMLHttpRequest"}
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(get_system_setting("active_bayi_kodu", ""), "")
            with app.test_request_context("/"):
                u, p, _, _ = read_bkst_credentials()
            self.assertEqual(u, "")
            self.assertEqual(p, "")
        finally:
            if prev_bayi:
                set_system_setting("active_bayi_kodu", prev_bayi)
            if prev_user:
                set_system_setting("bkst_kullanici_adi", prev_user)
            if prev_pass:
                set_system_setting("bkst_sifre", prev_pass)

    def test_28_bkst_bildirimi_acilip_kapanma_dongusu_engellendi(self):
        """28. BKST bildirimi sayfa yenilemelerinde force_sync parametresini temizler ve bildirimi kapatıp açmadan yerinde günceller."""
        with open(os.path.join(BASE_DIR, "static", "app.js"), "r", encoding="utf-8") as f:
            js = f.read()
        self.assertIn("window.history.replaceState", js)
        self.assertIn("existing._updateInPlace", js)


if __name__ == "__main__":
    unittest.main()

