# -*- coding: utf-8 -*-
"""Çıkış listesi: iki bayi birbirinden tamamen ayrı senkronize olur (push, pull, silme, çapraz kimlik)."""
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app import app, DB_PATH, encrypt_credential

D = {
    "a": {"kod": "test_e2e_a", "user": "e2e_user_a", "pw": "E2ePassA!2026"},
    "b": {"kod": "test_e2e_b", "user": "e2e_user_b", "pw": "E2ePassB!2026"},
}


def hk(who, n):
    return f"0108699514050011{ord(who) % 10}21SNE2E{who.upper()}{n:04d}\x1d1728123110LOT{n:02d}"


class Test24CikisListesiIkiBayiSenkron(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.client.testing = True
        self._cleanup()
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            for d in D.values():
                conn.execute(
                    "INSERT INTO bayiler (bayi_kodu, bayi_adi, bkst_kullanici, bkst_sifre, durum) VALUES (?, ?, ?, ?, 'AKTIF')",
                    (d["kod"], f"E2E {d['kod']}", encrypt_credential(d["user"]), encrypt_credential(d["pw"])),
                )
            conn.commit()

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            for d in D.values():
                conn.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu = ?", (d["kod"],))
                conn.execute("DELETE FROM senkron_silme_kuyrugu WHERE bayi_kodu = ?", (d["kod"],))
                conn.execute("DELETE FROM bayiler WHERE bayi_kodu = ?", (d["kod"],))
            conn.commit()

    def _auth(self, who):
        d = D[who]
        return {"bayi_kodu": d["kod"], "bkst_kullanici": d["user"], "bkst_sifre": d["pw"]}

    def _push(self, who, n, **extra):
        recs = [{
            "ham_karekod": hk(who, i), "barkod": "08699514050011", "seri_no": f"SNE2E{who.upper()}{i:04d}",
            "parti_no": f"LOT{i:02d}", "skt": "2028-12-31", "urun_adi": f"E2E ILAC {who.upper()}{i}",
            "tarih": f"2026-11-19 10:0{i}:00",
        } for i in range(n)]
        body = {**self._auth(who), "records": recs, **extra}
        return self.client.post("/api/sync/push", json=body)

    def _pull(self, who):
        r = self.client.post("/api/sync/pull", json=self._auth(who))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:200])
        return [x for x in (r.get_json().get("cikis_kayitlari") or []) if not x.get("silindi")]

    def test_01_push_ve_pull_bayiler_arasinda_karismaz(self):
        self.assertEqual(self._push("a", 3).status_code, 200)
        self.assertEqual(self._push("b", 2).status_code, 200)
        a, b = self._pull("a"), self._pull("b")
        self.assertEqual(len(a), 3)
        self.assertEqual(len(b), 2)
        self.assertTrue(all("E2E ILAC A" in x["urun_adi"] for x in a))
        self.assertTrue(all("E2E ILAC B" in x["urun_adi"] for x in b))

    def test_02_yanlis_sifre_ve_capraz_kimlik_reddedilir(self):
        bad = {**self._auth("a"), "bkst_sifre": "yanlis", "records": []}
        self.assertEqual(self.client.post("/api/sync/push", json=bad).status_code, 401)
        # A'nın kimliğiyle B'nin kodu gönderilirse kayıtlar B'ye yazılamaz
        cross = {**self._auth("a"), "bayi_kodu": D["b"]["kod"], "records": [{
            "ham_karekod": hk("a", 9), "barkod": "08699514050011", "seri_no": "SNE2EA0009", "parti_no": "LOT09",
            "skt": "2028-12-31", "urun_adi": "CAPRAZ", "tarih": "2026-11-19 11:00:00"}]}
        self.client.post("/api/sync/push", json=cross)
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            n_b = conn.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE bayi_kodu = ? AND urun_adi = 'CAPRAZ'", (D["b"]["kod"],)).fetchone()[0]
        self.assertEqual(n_b, 0, "Bir bayinin kimliğiyle başka bayi adına kayıt yazılamaz")

    def test_03_silme_yalniz_kendi_kaydini_etkiler(self):
        self._push("a", 2)
        self._push("b", 2)
        r = self.client.post("/api/sync/delete", json={**self._auth("a"), "ham_karekodlar": [hk("a", 0), hk("b", 0)]})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:200])
        self.assertEqual(len(self._pull("a")), 1)
        self.assertEqual(len(self._pull("b")), 2, "A bayisinin silme isteği B'nin kayıtlarına dokunamaz")

    def test_04_tekrar_push_cift_kayit_uretmez(self):
        self._push("a", 3)
        self._push("a", 3)
        with sqlite3.connect(DB_PATH, timeout=15.0) as conn:
            n = conn.execute("SELECT COUNT(*) FROM cikis_kayitlari WHERE bayi_kodu = ?", (D["a"]["kod"],)).fetchone()[0]
        self.assertEqual(n, 3)

    def test_05_admin_bayi_cikis_listesi_yalniz_o_bayiyi_gosterir(self):
        self._push("a", 3)
        self._push("b", 2)
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["is_admin"] = True
        r = self.client.get(f"/api/admin/bayi/{D['a']['kod']}/cikis_listesi")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:200])
        txt = r.get_data(as_text=True)
        self.assertIn("E2E ILAC A", txt)
        self.assertNotIn("E2E ILAC B", txt)


if __name__ == "__main__":
    unittest.main()
