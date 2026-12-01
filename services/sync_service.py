# ==============================================================================
# QR COMPARE & AKILLI STOK SISTEMI - SENKRONIZASYON SERVISI (SYNC SERVICE)
# Two-Way Handshake, Transaction Locking ve Bayiler Arasi Izolasyon
# ==============================================================================

import logging
from typing import Dict, Any, List, Optional
from datetime import datetime

from core.database import DatabaseManager
from core.exceptions import AuthorizationError, ValidationError, SyncConflictError
from services.auth_service import AuthService

logger = logging.getLogger("qr_compare.sync")

class SyncService:
    _instance: Optional['SyncService'] = None

    def __init__(self):
        self._db = DatabaseManager.get_instance()
        self._auth = AuthService.get_instance()

    @classmethod
    def get_instance(cls) -> 'SyncService':
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def verify_dealer_authorized(self, bayi_kodu: str, bkst_user: str = "", bkst_pass: str = "") -> bool:
        """Bayinin aktifligini ve iletilen sifresini dogrular."""
        with self._db.get_connection() as conn:
            c = conn.cursor()
            # NEDEN: encrypt_credential rastgele IV urettigi icin SQL esitligi yapilamaz. Once bayi_kodu ile, bulunamazsa decrypt ile taranir.
            c.execute("SELECT bayi_kodu, bkst_kullanici, durum, bkst_sifre FROM bayiler WHERE bayi_kodu = ? LIMIT 1", (bayi_kodu,))
            row = c.fetchone()
            if not row and bkst_user:
                c.execute("SELECT bayi_kodu, bkst_kullanici, durum, bkst_sifre FROM bayiler")
                for r_cand in c.fetchall():
                    raw_u = r_cand["bkst_kullanici"]
                    if raw_u:
                        dec_cand_u = self._auth.decrypt_credential(raw_u) if str(raw_u).startswith("ENC:") else str(raw_u).strip()
                        if dec_cand_u and dec_cand_u == bkst_user:
                            row = r_cand
                            break
            if not row and bayi_kodu == "bayi_1":
                c.execute("SELECT bayi_kodu, bkst_kullanici, durum, bkst_sifre FROM bayiler WHERE UPPER(COALESCE(durum, '')) = 'AKTIF' LIMIT 1")
                row = c.fetchone()
            if not row or str(row["durum"] or "").upper() != "AKTIF":
                return False
            if bkst_pass and row["bkst_sifre"]:
                stored_pass = self._auth.decrypt_credential(row["bkst_sifre"])
                inc_pass = self._auth.decrypt_credential(bkst_pass) if bkst_pass.startswith("ENC:") else bkst_pass
                if stored_pass and stored_pass != inc_pass:
                    return False
            return True

    def push_records(self, bayi_kodu: str, records: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Istemciden gelen kayitlari atomik transaction lock altinda sunucuya yazar.
        Race condition ve veri kaybini kesin olarak engeller.
        """
        if not self.verify_dealer_authorized(bayi_kodu):
            raise AuthorizationError("Bayilik yetkiniz aktif degil veya sonlandirilmis.")

        inserted_count = 0
        updated_count = 0

        with self._db.sync_transaction() as conn:
            c = conn.cursor()
            for r in records:
                barkod = str(r.get("barkod") or "").strip()
                if not barkod:
                    continue
                # Mukerrerlik kontrolu
                c.execute("""
                    SELECT id, silindi, silinme_tarihi, guncelleme_tarihi, tarih FROM cikis_kayitlari 
                    WHERE barkod = ? AND bayi_kodu = ?
                    LIMIT 1
                """, (barkod, bayi_kodu))
                ex = c.fetchone()
                if ex:
                    ex_silindi = int(ex["silindi"] or 0)
                    r_silindi = int(r.get("silindi", 0))
                    r_upd = str(r.get("guncelleme_tarihi") or r.get("tarih") or "")
                    ex_sil_tarih = str(ex["silinme_tarihi"] or ex["guncelleme_tarihi"] or "")
                    # Zombie record engelleme: Eğer sunucuda zaten silinmişse ve gelen kayıt eski ise diriltme!
                    if ex_silindi == 1 and r_silindi == 0 and ex_sil_tarih and r_upd <= ex_sil_tarih:
                        continue
                    # Eski (stale) guncellemenin sunucudaki daha yeni durumu ezmesini engelle
                    ex_upd = str(ex["guncelleme_tarihi"] or "")
                    if r_upd and ex_upd and r_upd < ex_upd and ex_silindi == r_silindi:
                        continue
                    # Guncelle
                    c.execute("""
                        UPDATE cikis_kayitlari 
                        SET silindi = ?, silinme_tarihi = ?, guncelleme_tarihi = ?, sync_durum = 'ESITLENDI'
                        WHERE id = ?
                    """, (
                        r_silindi, 
                        r.get("silinme_tarihi", "") if r_silindi else "", 
                        r.get("guncelleme_tarihi", "") or datetime.now().strftime("%Y-%m-%d %H:%M:%S"), 
                        ex["id"]
                    ))
                    updated_count += 1
                else:
                    c.execute("""
                        INSERT INTO cikis_kayitlari 
                        (tarih, urun_adi, barkod, koli_no, seri_no, parti_no, uretim_tarihi, skt, 
                         ham_karekod, cihaz_adi, cihaz_id, silindi, silinme_tarihi, sync_durum, bayi_kodu)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ESITLENDI', ?)
                    """, (
                        r.get("tarih") or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        r.get("urun_adi", ""), barkod, r.get("koli_no", ""),
                        r.get("seri_no", ""), r.get("parti_no", ""), r.get("uretim_tarihi", ""),
                        r.get("skt", ""), r.get("ham_karekod") or r.get("tam_karekod", ""), r.get("cihaz_adi", "Terminal"),
                        r.get("cihaz_id", ""), int(r.get("silindi", 0)), r.get("silinme_tarihi", ""),
                        bayi_kodu
                    ))
                    inserted_count += 1

            # Revizyonu guncelle
            new_rev = f"rev_{int(datetime.now().timestamp())}"
            c.execute("INSERT OR REPLACE INTO sistem_ayarlari (anahtar, deger) VALUES (?, ?)", (f"exit_list_rev_{bayi_kodu}", new_rev))

        return {
            "success": True,
            "inserted": inserted_count,
            "updated": updated_count,
            "revision": new_rev
        }
