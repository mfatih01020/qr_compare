# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - VERİTABANI ŞEMASI VE MİGRASYON MOTORU
Tüm tabloların şema tanımlarını, compound indekslerini ve versiyon geçişlerini yönetir.
GEMINI.md Anayasası Kural 1.1 (Tek Sorumluluk) ve Kural 3.1 (İsim Sabitliği) ile tam uyumlu.
"""

import logging
from datetime import datetime
from core.constants import DB_PATH
from core.crypto import encrypt_credential, decrypt_credential, hash_admin_password

logger = logging.getLogger('qr_compare.schema')
_initialized_db_paths = set()

def _apply_schema_and_migrations(conn, c, target_db=DB_PATH):
    """
    QR COMPARE & BKST - TEK OTORİTER VERİTABANI ŞEMASI VE MİGRASYON MOTORU (v1 - v4)
    Tüm 16 tablonun eksiksiz şemasını, tenant izolasyonunu ve compound indekslerini garanti eder.
    """
    # 1. cikis_kayitlari tablosu
    c.execute('''CREATE TABLE IF NOT EXISTS cikis_kayitlari (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        tarih        TEXT NOT NULL,
        urun_adi     TEXT,
        barkod       TEXT,
        koli_no      TEXT,
        seri_no      TEXT,
        parti_no     TEXT,
        palet_no     TEXT,
        uretim_tarihi TEXT,
        skt          TEXT,
        ham_karekod  TEXT,
        tekrar_uyari INTEGER DEFAULT 0,
        kullanici_adi TEXT,
        bayi_kodu    TEXT DEFAULT 'bayi_1' NOT NULL,
        sync_durum   TEXT DEFAULT 'ESITLENDI',
        cihaz_adi    TEXT DEFAULT '',
        cihaz_id     TEXT DEFAULT '',
        admin_gizli  INTEGER DEFAULT 0,
        silindi      INTEGER DEFAULT 0,
        silinme_tarihi TEXT DEFAULT '',
        guncelleme_tarihi TEXT DEFAULT ''
    )''')

    c.execute("PRAGMA table_info(cikis_kayitlari)")
    ck_cols = {row[1].lower() for row in c.fetchall()}
    for col, ctype in [
        ("bayi_kodu", "TEXT DEFAULT 'bayi_1' NOT NULL"),
        ("sync_durum", "TEXT DEFAULT 'ESITLENDI'"),
        ("cihaz_adi", "TEXT DEFAULT ''"),
        ("cihaz_id", "TEXT DEFAULT ''"),
        ("admin_gizli", "INTEGER DEFAULT 0"),
        ("silindi", "INTEGER DEFAULT 0"),
        ("silinme_tarihi", "TEXT DEFAULT ''"),
        ("guncelleme_tarihi", "TEXT DEFAULT ''")
    ]:
        if col.lower() not in ck_cols:
            try:
                c.execute(f"ALTER TABLE cikis_kayitlari ADD COLUMN {col} {ctype}")
            except Exception as e_col:
                logger.debug(f"cikis_kayitlari {col} kolonu ekleme bildirimi: {e_col}")

    # 2. bkst_depo_verileri tablosu (Bakanlık Stok Verileri)
    c.execute('''CREATE TABLE IF NOT EXISTS bkst_depo_verileri (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        gtin          TEXT,
        urun_adi      TEXT,
        seri_no       TEXT,
        parti_no      TEXT,
        koli_no       TEXT,
        palet_no      TEXT,
        uretim_tarihi TEXT,
        skt           TEXT,
        tam_karekod   TEXT,
        gln           TEXT,
        adres_id      TEXT,
        kullanici_adi TEXT,
        guncelleme_tarihi TEXT DEFAULT ''
    )''')
    c.execute("PRAGMA table_info(bkst_depo_verileri)")
    depo_cols = {row[1].lower() for row in c.fetchall()}
    for col in [
        "gtin", "urun_adi", "seri_no", "parti_no", "koli_no",
        "palet_no", "uretim_tarihi", "skt", "tam_karekod",
        "gln", "adres_id", "kullanici_adi", "guncelleme_tarihi"
    ]:
        if col.lower() not in depo_cols:
            try:
                c.execute(f"ALTER TABLE bkst_depo_verileri ADD COLUMN {col} TEXT")
            except Exception as e:
                logger.debug(f"bkst_depo_verileri {col} ekleme bildirimi: {e}")

    # 3. bkst_depo_verileri_staging tablosu (Arka Plan Çekme Havuzu)
    c.execute('''CREATE TABLE IF NOT EXISTS bkst_depo_verileri_staging (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        gtin          TEXT,
        urun_adi      TEXT,
        seri_no       TEXT,
        parti_no      TEXT,
        koli_no       TEXT,
        palet_no      TEXT,
        uretim_tarihi TEXT,
        skt           TEXT,
        tam_karekod   TEXT,
        gln           TEXT,
        adres_id      TEXT,
        kullanici_adi TEXT,
        guncelleme_tarihi TEXT DEFAULT ''
    )''')
    c.execute("PRAGMA table_info(bkst_depo_verileri_staging)")
    staging_cols = {row[1].lower() for row in c.fetchall()}
    for col in [
        "gtin", "urun_adi", "seri_no", "parti_no", "koli_no",
        "palet_no", "uretim_tarihi", "skt", "tam_karekod",
        "gln", "adres_id", "kullanici_adi", "guncelleme_tarihi"
    ]:
        if col.lower() not in staging_cols:
            try:
                c.execute(f"ALTER TABLE bkst_depo_verileri_staging ADD COLUMN {col} TEXT")
            except Exception as e:
                logger.debug(f"bkst_depo_verileri_staging {col} ekleme bildirimi: {e}")

    # 4. satis_arsivi tablosu (Kalıcı Satış & İstatistik Arşivi)
    c.execute('''CREATE TABLE IF NOT EXISTS satis_arsivi (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        tarih         TEXT NOT NULL DEFAULT '',
        urun_adi      TEXT,
        barkod        TEXT,
        koli_no       TEXT,
        seri_no       TEXT,
        parti_no      TEXT,
        palet_no      TEXT,
        uretim_tarihi TEXT,
        skt           TEXT,
        ham_karekod   TEXT,
        tekrar_uyari  INTEGER DEFAULT 0,
        kullanici_adi TEXT,
        durum         TEXT DEFAULT 'CIKIS_YAPILDI',
        bayi_kodu     TEXT DEFAULT 'bayi_1' NOT NULL,
        sync_durum    TEXT DEFAULT 'ESITLENDI',
        cihaz_adi     TEXT DEFAULT '',
        cihaz_id      TEXT DEFAULT ''
    )''')
    c.execute("PRAGMA table_info(satis_arsivi)")
    sa_cols = {row[1].lower() for row in c.fetchall()}
    for col, ctype in [
        ("bayi_kodu", "TEXT DEFAULT 'bayi_1' NOT NULL"),
        ("sync_durum", "TEXT DEFAULT 'ESITLENDI'"),
        ("cihaz_adi", "TEXT DEFAULT ''"),
        ("cihaz_id", "TEXT DEFAULT ''")
    ]:
        if col.lower() not in sa_cols:
            try:
                c.execute(f"ALTER TABLE satis_arsivi ADD COLUMN {col} {ctype}")
            except Exception as e_col:
                logger.debug(f"satis_arsivi {col} ekleme bildirimi: {e_col}")

    # 5. ciftciler tablosu (Müşteri & Çiftçi Rehberi - Tenant İzolasyonlu UNIQUE(tc_no, kullanici_adi))
    c.execute('''CREATE TABLE IF NOT EXISTS ciftciler (
        id                INTEGER PRIMARY KEY AUTOINCREMENT,
        tc_no             TEXT NOT NULL,
        ad_soyad          TEXT NOT NULL,
        telefon           TEXT DEFAULT '',
        il                TEXT DEFAULT '',
        ilce              TEXT DEFAULT '',
        koy               TEXT DEFAULT '',
        eklenme_tarihi    TEXT DEFAULT '',
        son_islem_tarihi  TEXT DEFAULT '',
        notlar            TEXT DEFAULT '',
        kullanici_adi     TEXT DEFAULT '',
        UNIQUE(tc_no, kullanici_adi)
    )''')
    # Eski global UNIQUE(tc_no) kısıtını kontrol et ve gerekirse UNIQUE(tc_no, kullanici_adi) yapısına dönüştür
    try:
        c.execute("PRAGMA index_list(ciftciler)")
        indexes = c.fetchall()
        has_global_tc_unique = False
        for idx in indexes:
            if idx[2] == 1:
                c.execute(f"PRAGMA index_info({idx[1]})")
                cols = [col[2] for col in c.fetchall()]
                if cols == ['tc_no']:
                    has_global_tc_unique = True
                    break
        if has_global_tc_unique:
            logger.info("ciftciler tablosundaki global UNIQUE(tc_no) kısıtı UNIQUE(tc_no, kullanici_adi) yapısına dönüştürülüyor...")
            c.execute('''CREATE TABLE IF NOT EXISTS ciftciler_new (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                tc_no             TEXT NOT NULL,
                ad_soyad          TEXT NOT NULL,
                telefon           TEXT DEFAULT '',
                il                TEXT DEFAULT '',
                ilce              TEXT DEFAULT '',
                koy               TEXT DEFAULT '',
                eklenme_tarihi    TEXT DEFAULT '',
                son_islem_tarihi  TEXT DEFAULT '',
                notlar            TEXT DEFAULT '',
                kullanici_adi     TEXT DEFAULT '',
                UNIQUE(tc_no, kullanici_adi)
            )''')
            c.execute('''INSERT OR IGNORE INTO ciftciler_new (id, tc_no, ad_soyad, telefon, il, ilce, koy, eklenme_tarihi, son_islem_tarihi, notlar, kullanici_adi)
                         SELECT id, tc_no, ad_soyad, telefon, il, ilce, koy, eklenme_tarihi, son_islem_tarihi, notlar, COALESCE(kullanici_adi, '')
                         FROM ciftciler''')
            c.execute("DROP TABLE ciftciler")
            c.execute("ALTER TABLE ciftciler_new RENAME TO ciftciler")
    except Exception as e_cif_mig:
        logger.warning(f"ciftciler migrasyon bildirimi: {e_cif_mig}")

    c.execute("PRAGMA table_info(ciftciler)")
    ciftci_cols = {row[1].lower() for row in c.fetchall()}
    for col in ["tc_no", "ad_soyad", "telefon", "il", "ilce", "koy", "eklenme_tarihi", "son_islem_tarihi", "notlar", "kullanici_adi"]:
        if col.lower() not in ciftci_cols:
            try:
                c.execute(f"ALTER TABLE ciftciler ADD COLUMN {col} TEXT DEFAULT ''")
            except Exception as e:
                logger.debug(f"ciftciler {col} ekleme bildirimi: {e}")

    # 6. sistem_ayarlari tablosu (Güvenli Giriş & Sistem Yapılandırması)
    c.execute('''CREATE TABLE IF NOT EXISTS sistem_ayarlari (
        anahtar           TEXT PRIMARY KEY,
        deger             TEXT DEFAULT '',
        guncelleme_tarihi TEXT DEFAULT ''
    )''')

    # 7. bayiler tablosu (Çoklu Bayi Yönetimi)
    c.execute('''CREATE TABLE IF NOT EXISTS bayiler (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        bayi_kodu          TEXT UNIQUE NOT NULL,
        bayi_adi           TEXT NOT NULL,
        il                 TEXT DEFAULT '',
        ilce               TEXT DEFAULT '',
        gln_no             TEXT DEFAULT '',
        bkst_kullanici     TEXT DEFAULT '',
        bkst_sifre         TEXT DEFAULT '',
        durum              TEXT DEFAULT 'AKTIF',
        olusturma_tarihi   TEXT DEFAULT '',
        son_senkron        TEXT DEFAULT '',
        telefon            TEXT DEFAULT '',
        yetkili_kisi       TEXT DEFAULT '',
        adres              TEXT DEFAULT '',
        vergi_no           TEXT DEFAULT '',
        vergi_dairesi      TEXT DEFAULT '',
        notlar             TEXT DEFAULT ''
    )''')

    try:
        bayiler_cols = [row[1] for row in c.execute("PRAGMA table_info(bayiler)").fetchall()]
        for col, ctype in [("telefon", "TEXT DEFAULT ''"), ("yetkili_kisi", "TEXT DEFAULT ''"), ("adres", "TEXT DEFAULT ''"), ("vergi_no", "TEXT DEFAULT ''"), ("vergi_dairesi", "TEXT DEFAULT ''"), ("eklenme_tarihi", "TEXT DEFAULT ''"), ("son_senkronizasyon", "TEXT DEFAULT ''"), ("lisans_bitis_tarihi", "TEXT DEFAULT ''"), ("basvuru_firma_adi", "TEXT DEFAULT ''"), ("remote_url", "TEXT DEFAULT ''"), ("test_modu", "INTEGER DEFAULT 0"), ("test_hedef_bayi", "TEXT DEFAULT ''")]:
            if col not in bayiler_cols:
                try:
                    c.execute(f"ALTER TABLE bayiler ADD COLUMN {col} {ctype}")
                except Exception as _e_alt:
                    logger.debug(f"bayiler column add notice ({col}): {_e_alt}")
    except Exception as _e_bcols:
        logger.debug(f"bayiler cols check notice: {_e_bcols}")

    # 8. debug_loglari tablosu
    c.execute('''CREATE TABLE IF NOT EXISTS debug_loglari (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        tarih              TEXT NOT NULL,
        bayi_kodu          TEXT DEFAULT 'bayi_00000',
        seviye             TEXT NOT NULL,
        kategori           TEXT NOT NULL,
        baslik             TEXT NOT NULL,
        detay              TEXT,
        request_payload    TEXT,
        response_payload   TEXT,
        cihaz_id           TEXT DEFAULT '',
        ip_adresi          TEXT DEFAULT '',
        kullanici_adi      TEXT DEFAULT ''
    )''')
    try:
        dbg_cols = [row[1] for row in c.execute("PRAGMA table_info(debug_loglari)").fetchall()]
        for col, ctype in [("cihaz_id", "TEXT DEFAULT ''"), ("ip_adresi", "TEXT DEFAULT ''"), ("kullanici_adi", "TEXT DEFAULT ''")]:
            if col not in dbg_cols:
                try:
                    c.execute(f"ALTER TABLE debug_loglari ADD COLUMN {col} {ctype}")
                except Exception as _e_alt_dbg:
                    logger.debug(f"debug_loglari column add notice ({col}): {_e_alt_dbg}")
        c.execute("CREATE INDEX IF NOT EXISTS idx_debug_log_cid ON debug_loglari(cihaz_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_debug_log_ip ON debug_loglari(ip_adresi)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_debug_log_tarih ON debug_loglari(tarih)")
    except Exception as _e_dbg_cols:
        logger.debug(f"debug_loglari cols check notice: {_e_dbg_cols}")

    # 8.1. cihaz_denetim_kayitlari tablosu (Cihaz & Gerçek IP Bazlı Oturum ve İşlem Denetim Kayıtları)
    c.execute('''CREATE TABLE IF NOT EXISTS cihaz_denetim_kayitlari (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        tarih            TEXT NOT NULL,
        cihaz_id         TEXT NOT NULL,
        cihaz_adi        TEXT DEFAULT '',
        cihaz_turu       TEXT DEFAULT 'Masaüstü PC',
        ip_adresi        TEXT NOT NULL DEFAULT '',
        bayi_kodu        TEXT NOT NULL DEFAULT 'bayi_00000',
        kullanici_adi    TEXT NOT NULL DEFAULT '',
        rol              TEXT NOT NULL DEFAULT 'bayi',
        islem_tipi       TEXT NOT NULL,
        aciklama         TEXT DEFAULT '',
        user_agent       TEXT DEFAULT ''
    )''')
    c.execute("CREATE INDEX IF NOT EXISTS idx_cihaz_denetim_cid ON cihaz_denetim_kayitlari(cihaz_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_cihaz_denetim_ip ON cihaz_denetim_kayitlari(ip_adresi)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_cihaz_denetim_tarih ON cihaz_denetim_kayitlari(tarih)")

    # 8.2. Yonetici (admin paneli) erisim oturumlari ve islem gunlugu: hangi cihazdan, ne zaman, ne kadar sure, ne yapildi
    c.execute('''CREATE TABLE IF NOT EXISTS admin_erisim_oturumlari (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        giris_zamani  TEXT NOT NULL,
        son_islem     TEXT NOT NULL,
        cikis_zamani  TEXT,
        cihaz_id      TEXT NOT NULL DEFAULT '',
        cihaz_adi     TEXT DEFAULT '',
        ip_adresi     TEXT DEFAULT '',
        kullanici     TEXT DEFAULT '',
        user_agent    TEXT DEFAULT '',
        istek_sayisi  INTEGER NOT NULL DEFAULT 0,
        islem_sayisi  INTEGER NOT NULL DEFAULT 0
    )''')
    c.execute("CREATE INDEX IF NOT EXISTS idx_admin_oturum_giris ON admin_erisim_oturumlari(giris_zamani)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_admin_oturum_cihaz ON admin_erisim_oturumlari(cihaz_id)")
    c.execute('''CREATE TABLE IF NOT EXISTS admin_islem_gunlugu (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        oturum_id  INTEGER NOT NULL,
        zaman      TEXT NOT NULL,
        metot      TEXT NOT NULL,
        yol        TEXT NOT NULL,
        durum      INTEGER NOT NULL DEFAULT 0
    )''')
    c.execute("CREATE INDEX IF NOT EXISTS idx_admin_islem_oturum ON admin_islem_gunlugu(oturum_id)")

    # 9. aktif_cihazlar tablosu (Canlı Cihaz ve Bayi Oturumu Takibi)
    c.execute('''CREATE TABLE IF NOT EXISTS aktif_cihazlar (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        bayi_kodu    TEXT NOT NULL DEFAULT 'bayi_1',
        cihaz_id     TEXT NOT NULL,
        cihaz_adi    TEXT DEFAULT '',
        cihaz_turu   TEXT DEFAULT 'Masaüstü PC',
        ip_adresi    TEXT DEFAULT '',
        user_agent   TEXT DEFAULT '',
        aktif_sayfa  TEXT DEFAULT '',
        son_gorulme  TEXT NOT NULL,
        durum        TEXT DEFAULT 'ONLINE'
    )''')

    # 10. mobile_quick_tokens tablosu (1 Günlük Hızlı QR Giriş Oturumları)
    c.execute('''CREATE TABLE IF NOT EXISTS mobile_quick_tokens (
        token        TEXT PRIMARY KEY,
        bayi_kodu    TEXT NOT NULL,
        dealer_name  TEXT NOT NULL,
        dealer_gln   TEXT DEFAULT '',
        created_at   TEXT NOT NULL,
        expires_at   TEXT NOT NULL,
        is_active    INTEGER DEFAULT 1,
        login_count  INTEGER DEFAULT 0,
        last_used_at TEXT DEFAULT ''
    )''')
    c.execute("PRAGMA table_info(mobile_quick_tokens)")
    if 'server_synced' not in [r[1] for r in c.fetchall()]:
        # 0 = merkez sunucuya henüz iletilmedi (yeniden denenecek), 1 = iletildi
        c.execute("ALTER TABLE mobile_quick_tokens ADD COLUMN server_synced INTEGER DEFAULT 1")

    # 11. bku_yol_haritasi tablosu
    c.execute('''CREATE TABLE IF NOT EXISTS bku_yol_haritasi (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bayi_kodu TEXT DEFAULT 'bayi_1',
        bkst_kullanici TEXT,
        gtin TEXT NOT NULL,
        urun_adi TEXT,
        hedef_zararli TEXT,
        uygulama_zamani TEXT,
        dozaj TEXT,
        son_ilaclama_hasat_gun INTEGER,
        kategori TEXT,
        aktif_madde TEXT,
        guncelleme_tarihi TEXT
    )''')

    # 12. bku_ilac_rehberi tablosu
    c.execute('''CREATE TABLE IF NOT EXISTS bku_ilac_rehberi (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bku_id TEXT UNIQUE,
        urun_adi TEXT NOT NULL,
        firma TEXT,
        ruhsat_no TEXT,
        aktif_madde TEXT,
        formulasyon TEXT,
        kategori TEXT,
        guncelleme_tarihi TEXT
    )''')

    # 13. senkron_ayar tablosu
    c.execute("CREATE TABLE IF NOT EXISTS senkron_ayar (k TEXT PRIMARY KEY, v TEXT)")

    # 14. senkron_silme_kuyrugu tablosu
    c.execute('''CREATE TABLE IF NOT EXISTS senkron_silme_kuyrugu (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tablo_adi TEXT DEFAULT 'cikis_kayitlari',
        kayit_id INTEGER,
        karekod TEXT,
        bayi_kodu TEXT DEFAULT 'bayi_1',
        ham_karekod TEXT,
        ts TEXT,
        eklenme_tarihi TEXT,
        silinme_tarihi TEXT DEFAULT '',
        senkron_edildi INTEGER DEFAULT 0
    )''')
    c.execute("PRAGMA table_info(senkron_silme_kuyrugu)")
    _ssk_cols = {row[1].lower() for row in c.fetchall()}
    for _col_def in (
        ("ham_karekod", "TEXT"),
        ("ts", "TEXT"),
        ("eklenme_tarihi", "TEXT"),
        ("tablo_adi", "TEXT DEFAULT 'cikis_kayitlari'"),
        ("silinme_tarihi", "TEXT DEFAULT ''"),
        ("senkron_edildi", "INTEGER DEFAULT 0"),
    ):
        if _col_def[0] not in _ssk_cols:
            try:
                c.execute(f"ALTER TABLE senkron_silme_kuyrugu ADD COLUMN {_col_def[0]} {_col_def[1]}")
            except Exception as _ignored_err:
                logger.debug(f"senkron_silme_kuyrugu col add notice: {_ignored_err}")

    # 15. schema_migrations tablosu
    c.execute("CREATE TABLE IF NOT EXISTS schema_migrations (key TEXT PRIMARY KEY, migrated_at TEXT)")

    # 16. silinen_bayiler tablosu
    c.execute("CREATE TABLE IF NOT EXISTS silinen_bayiler (id INTEGER PRIMARY KEY AUTOINCREMENT, bayi_kodu TEXT, tc_no TEXT, silinme_tarihi TEXT)")

    # 17. sistem_bildirimleri tablosu
    c.execute('''CREATE TABLE IF NOT EXISTS sistem_bildirimleri (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        tarih        TEXT NOT NULL DEFAULT '',
        baslik       TEXT DEFAULT '',
        mesaj        TEXT DEFAULT '',
        tur          TEXT DEFAULT '',
        bayi_kodu    TEXT DEFAULT '',
        tc_no        TEXT DEFAULT '',
        sirket_adi   TEXT DEFAULT '',
        gln          TEXT DEFAULT '',
        okundu       INTEGER DEFAULT 0
    )''')
    try:
        sb_cols = {row[1].lower() for row in c.execute("PRAGMA table_info(sistem_bildirimleri)").fetchall()}
        for col, ctype in [
            ("tarih", "TEXT NOT NULL DEFAULT ''"),
            ("baslik", "TEXT DEFAULT ''"),
            ("mesaj", "TEXT DEFAULT ''"),
            ("tur", "TEXT DEFAULT ''"),
            ("bayi_kodu", "TEXT DEFAULT ''"),
            ("tc_no", "TEXT DEFAULT ''"),
            ("sirket_adi", "TEXT DEFAULT ''"),
            ("gln", "TEXT DEFAULT ''"),
            ("okundu", "INTEGER DEFAULT 0")
        ]:
            if col.lower() not in sb_cols:
                try:
                    c.execute(f"ALTER TABLE sistem_bildirimleri ADD COLUMN {col} {ctype}")
                except Exception as _e_sb:
                    logger.debug(f"sistem_bildirimleri col add notice ({col}): {_e_sb}")
    except Exception as _e_sb_cols:
        logger.debug(f"sistem_bildirimleri cols check notice: {_e_sb_cols}")

    # 18. bkst_ilac_rehberi tablosu
    c.execute('''CREATE TABLE IF NOT EXISTS bkst_ilac_rehberi (
        id                INTEGER PRIMARY KEY AUTOINCREMENT,
        clean_brand       TEXT NOT NULL,
        sample_urun       TEXT DEFAULT '',
        mahsul_grubu      TEXT DEFAULT '',
        bitki_no          TEXT DEFAULT '',
        bitki_adi         TEXT DEFAULT '',
        zararli_no        TEXT DEFAULT '',
        zararli_adi       TEXT DEFAULT '',
        doz_miktar        TEXT DEFAULT '',
        birim             TEXT DEFAULT '',
        olcu              TEXT DEFAULT '',
        active_no         TEXT DEFAULT '',
        active_name       TEXT DEFAULT '',
        form_no           TEXT DEFAULT '',
        form_name         TEXT DEFAULT '',
        ruhsat_no         TEXT DEFAULT '',
        bku_adi           TEXT DEFAULT '',
        oncelik_sirasi    INTEGER DEFAULT 0,
        durum             TEXT DEFAULT 'AKTIF',
        kaynak            TEXT DEFAULT 'TOHUM',
        dogrulama_sayisi  INTEGER DEFAULT 1,
        guncelleme_tarihi TEXT DEFAULT '',
        UNIQUE(clean_brand, mahsul_grubu, bitki_no, zararli_no)
    )''')
    try:
        rehber_cols = {row[1].lower() for row in c.execute("PRAGMA table_info(bkst_ilac_rehberi)").fetchall()}
        for col, ctype in [
            ("sample_urun", "TEXT DEFAULT ''"),
            ("mahsul_grubu", "TEXT DEFAULT ''"),
            ("bitki_no", "TEXT DEFAULT ''"),
            ("bitki_adi", "TEXT DEFAULT ''"),
            ("zararli_no", "TEXT DEFAULT ''"),
            ("zararli_adi", "TEXT DEFAULT ''"),
            ("doz_miktar", "TEXT DEFAULT ''"),
            ("birim", "TEXT DEFAULT ''"),
            ("olcu", "TEXT DEFAULT ''"),
            ("active_no", "TEXT DEFAULT ''"),
            ("active_name", "TEXT DEFAULT ''"),
            ("form_no", "TEXT DEFAULT ''"),
            ("form_name", "TEXT DEFAULT ''"),
            ("ruhsat_no", "TEXT DEFAULT ''"),
            ("bku_adi", "TEXT DEFAULT ''"),
            ("oncelik_sirasi", "INTEGER DEFAULT 0"),
            ("durum", "TEXT DEFAULT 'AKTIF'"),
            ("kaynak", "TEXT DEFAULT 'TOHUM'"),
            ("dogrulama_sayisi", "INTEGER DEFAULT 1"),
            ("guncelleme_tarihi", "TEXT DEFAULT ''")
        ]:
            if col.lower() not in rehber_cols:
                try:
                    c.execute(f"ALTER TABLE bkst_ilac_rehberi ADD COLUMN {col} {ctype}")
                except Exception as _e_rehber:
                    logger.debug(f"bkst_ilac_rehberi col add notice ({col}): {_e_rehber}")
    except Exception as _e_rehber_cols:
        logger.debug(f"bkst_ilac_rehberi cols check notice: {_e_rehber_cols}")

    # 19. sync_dead_letter_queue tablosu
    c.execute('''CREATE TABLE IF NOT EXISTS sync_dead_letter_queue (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        bayi_kodu        TEXT NOT NULL,
        is_turu          TEXT NOT NULL,
        payload          TEXT NOT NULL,
        hata_mesaji      TEXT,
        deneme_sayisi    INTEGER DEFAULT 0,
        olusturma_tarihi TEXT NOT NULL,
        son_hata_tarihi  TEXT NOT NULL,
        durum            TEXT DEFAULT 'BEKLIYOR'
    )''')

    # 20. sync_bayi_istatistikleri tablosu
    c.execute('''CREATE TABLE IF NOT EXISTS sync_bayi_istatistikleri (
        bayi_kodu             TEXT PRIMARY KEY,
        son_basari_tarihi     TEXT,
        son_hata_tarihi       TEXT,
        son_hata_mesaji       TEXT,
        toplam_senkron_sayisi INTEGER DEFAULT 0,
        toplam_hata_sayisi    INTEGER DEFAULT 0,
        gecikme_ms            REAL DEFAULT 0,
        bekleyen_kayit_sayisi INTEGER DEFAULT 0,
        guncellenme_tarihi    TEXT NOT NULL
    )''')

    # 21. dealer_download_tokens tablosu
    c.execute('''CREATE TABLE IF NOT EXISTS dealer_download_tokens (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        token      TEXT UNIQUE NOT NULL,
        bayi_kodu  TEXT NOT NULL,
        bayi_adi   TEXT DEFAULT '',
        expires_at TEXT NOT NULL,
        used_at    TEXT DEFAULT '',
        is_active  INTEGER DEFAULT 1,
        created_at TEXT NOT NULL
    )''')

    # 22. revoked_tokens tablosu
    c.execute('''CREATE TABLE IF NOT EXISTS revoked_tokens (
        token_or_dealer TEXT PRIMARY KEY,
        revoked_at      TEXT,
        type            TEXT
    )''')

    # İndeksler ve Bileşik (Compound) İndeksler
    try:
        c.execute("CREATE INDEX IF NOT EXISTS idx_mqt_token ON mobile_quick_tokens(token)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_mqt_bayi ON mobile_quick_tokens(bayi_kodu)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_ham_karekod ON cikis_kayitlari(ham_karekod)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_kullanici_adi ON cikis_kayitlari(kullanici_adi)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_bkst_karekod ON bkst_depo_verileri(tam_karekod)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_bkst_gtin ON bkst_depo_verileri(gtin)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_bkst_kullanici ON bkst_depo_verileri(kullanici_adi)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_satis_arsivi_tarih ON satis_arsivi(tarih)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_satis_arsivi_qr ON satis_arsivi(ham_karekod)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_satis_arsivi_seri ON satis_arsivi(seri_no)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_satis_arsivi_urun ON satis_arsivi(urun_adi)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_ciftci_tc ON ciftciler(tc_no)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_ciftci_ad ON ciftciler(ad_soyad)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_ciftci_user_tc ON ciftciler(kullanici_adi, tc_no)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_bayiler_kodu ON bayiler(bayi_kodu)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_debug_bayi ON debug_loglari(bayi_kodu)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_debug_seviye ON debug_loglari(seviye)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_debug_tarih ON debug_loglari(tarih)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_cikis_bayi ON cikis_kayitlari(bayi_kodu)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_satis_bayi ON satis_arsivi(bayi_kodu)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_aktif_cihaz_bayi ON aktif_cihazlar(bayi_kodu)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_aktif_cihaz_unique ON aktif_cihazlar(bayi_kodu, cihaz_id)")
        # 🚀 Yüksek Performanslı Bileşik (Compound) İndeksler
        c.execute("CREATE INDEX IF NOT EXISTS idx_cikis_bayi_sil_id ON cikis_kayitlari(bayi_kodu, silindi, id DESC)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_cikis_bayi_karekod ON cikis_kayitlari(bayi_kodu, ham_karekod)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_cikis_bayi_seri_gtin ON cikis_kayitlari(bayi_kodu, seri_no, barkod)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_satis_bayi_qr ON satis_arsivi(bayi_kodu, ham_karekod)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_satis_bayi_seri ON satis_arsivi(bayi_kodu, seri_no, barkod)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_bkst_user_gtin ON bkst_depo_verileri(kullanici_adi, gtin)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_bkst_user_seri ON bkst_depo_verileri(kullanici_adi, seri_no)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_bkst_user_qr ON bkst_depo_verileri(kullanici_adi, tam_karekod)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_debug_bayi_id ON debug_loglari(bayi_kodu, id DESC)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_silme_kuyrugu_bayi_hk ON senkron_silme_kuyrugu(bayi_kodu, ham_karekod)")
        # Çift silme kuyruğu satırlarını temizle, sonra benzersizliği zorunlu kıl
        c.execute("DELETE FROM senkron_silme_kuyrugu WHERE rowid NOT IN (SELECT MIN(rowid) FROM senkron_silme_kuyrugu GROUP BY bayi_kodu, ham_karekod)")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_silme_kuyrugu_bayi_hk ON senkron_silme_kuyrugu(bayi_kodu, ham_karekod)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_sistem_bildirimleri_okundu ON sistem_bildirimleri(okundu)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_sistem_bildirimleri_bayi ON sistem_bildirimleri(bayi_kodu)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_bkst_rehber_brand ON bkst_ilac_rehberi(clean_brand)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_bkst_rehber_mahsul ON bkst_ilac_rehberi(mahsul_grubu)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_bkst_rehber_durum ON bkst_ilac_rehberi(durum)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_dlq_bayi ON sync_dead_letter_queue(bayi_kodu)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_ddt_token ON dealer_download_tokens(token)")
    except Exception as _ignored_err:
        logger.debug(f"Index creation notice: {_ignored_err}")

    # Otomatik ilk aktarım: cikis_kayitlari'ndan satis_arsivi'ne tek seferlik ilk geçiş aktarımı
    try:
        c.execute("SELECT 1 FROM schema_migrations WHERE key = 'v315_initial_archive_backfill'")
        if not c.fetchone():
            c.execute('''
                INSERT INTO satis_arsivi (tarih, urun_adi, barkod, koli_no, seri_no, parti_no, palet_no, uretim_tarihi, skt, ham_karekod, tekrar_uyari, kullanici_adi, durum, bayi_kodu)
                SELECT tarih, urun_adi, barkod, koli_no, seri_no, parti_no, palet_no, uretim_tarihi, skt, ham_karekod, tekrar_uyari, kullanici_adi, 'CIKIS_YAPILDI', COALESCE(bayi_kodu, 'bayi_1')
                FROM cikis_kayitlari
            ''')
            c.execute("INSERT OR REPLACE INTO schema_migrations (key, migrated_at) VALUES ('v315_initial_archive_backfill', ?)", 
                      (datetime.now().strftime('%Y-%m-%d %H:%M:%S'),))
    except Exception as _ignored_err:
        logger.debug(f"Initial archive backfill notice: {_ignored_err}")

    # 🔒 Güvenlik: Bayi kullanıcı adı ve şifrelerini AES-256 ile otomatik şifrele
    try:
        c.execute("SELECT id, bkst_kullanici, bkst_sifre FROM bayiler")
        b_rows = c.fetchall()
        for b_id, b_u, b_p in b_rows:
            needs_up = False
            new_u = b_u
            new_p = b_p
            if b_u and not b_u.startswith("ENC:"):
                new_u = encrypt_credential(b_u)
                needs_up = True
            if b_p and not b_p.startswith("ENC:"):
                new_p = encrypt_credential(b_p)
                needs_up = True
            if needs_up:
                c.execute("UPDATE bayiler SET bkst_kullanici = ?, bkst_sifre = ? WHERE id = ?", (new_u, new_p, b_id))

        for key in ['bkst_kullanici_adi', 'bkst_sifre']:
            c.execute("SELECT deger FROM sistem_ayarlari WHERE anahtar = ?", (key,))
            row_s = c.fetchone()
            if row_s and row_s[0] and not row_s[0].startswith("ENC:"):
                c.execute("UPDATE sistem_ayarlari SET deger = ? WHERE anahtar = ?", (encrypt_credential(row_s[0]), key))

        c.execute("SELECT deger FROM sistem_ayarlari WHERE anahtar = 'admin_sifre_hash'")
        row_ah = c.fetchone()
        if not row_ah or not row_ah[0]:
            c.execute("SELECT deger FROM sistem_ayarlari WHERE anahtar = 'admin_sifre'")
            row_ap = c.fetchone()
            if row_ap and row_ap[0]:
                current_plain = row_ap[0]
            else:
                from core.crypto import create_initial_admin_password
                current_plain = create_initial_admin_password()
            hashed = hash_admin_password(current_plain)
            c.execute("INSERT OR REPLACE INTO sistem_ayarlari (anahtar, deger) VALUES ('admin_sifre_hash', ?)", (hashed,))
            c.execute("DELETE FROM sistem_ayarlari WHERE anahtar = 'admin_sifre'")
    except Exception as e_sec_mig:
        logger.debug(f"Credential encryption migration notice: {e_sec_mig}")

    # 🔁 Senkron tetikleyicisi
    try:
        c.execute("DROP TRIGGER IF EXISTS trg_cikis_silindi")
        c.execute('''CREATE TRIGGER IF NOT EXISTS trg_cikis_silindi AFTER DELETE ON cikis_kayitlari
            WHEN OLD.ham_karekod IS NOT NULL AND OLD.ham_karekod != ''
             AND COALESCE((SELECT v FROM senkron_ayar WHERE k = 'istemci'), '0') = '1'
             AND COALESCE((SELECT v FROM senkron_ayar WHERE k = 'ayna_modu'), '0') = '0'
            BEGIN
                INSERT OR REPLACE INTO senkron_silme_kuyrugu (bayi_kodu, ham_karekod, ts)
                VALUES (COALESCE(OLD.bayi_kodu, 'bayi_1'), OLD.ham_karekod, datetime('now', 'localtime'));
            END''')
    except Exception as _trg_err:
        logger.debug(f"Trigger creation notice: {_trg_err}")

    # 🧹 Mükerrer Kayıtları Temizleme
    try:
        c.execute('''
            DELETE FROM cikis_kayitlari
            WHERE id NOT IN (
                SELECT MAX(id)
                FROM cikis_kayitlari
                WHERE ham_karekod IS NOT NULL AND ham_karekod != ''
                GROUP BY COALESCE(bayi_kodu, 'bayi_1'), ham_karekod
            )
            AND ham_karekod IS NOT NULL AND ham_karekod != ''
        ''')
    except Exception as _ignored_err:
        logger.debug(f"Deduplication notice: {_ignored_err}")

    # 🛡️ Aktif Bayileri Silinen Bayiler Tablosundan Otomatik Temizle
    try:
        c.execute("""
            DELETE FROM silinen_bayiler 
            WHERE bayi_kodu IN (SELECT bayi_kodu FROM bayiler WHERE UPPER(COALESCE(durum, '')) = 'AKTIF')
               OR tc_no IN (SELECT bkst_kullanici FROM bayiler WHERE UPPER(COALESCE(durum, '')) = 'AKTIF')
        """)
        c.execute("SELECT bkst_kullanici, bayi_kodu FROM bayiler WHERE UPPER(COALESCE(durum, '')) = 'AKTIF'")
        for (raw_u_act, b_k_act) in c.fetchall():
            if raw_u_act:
                dec_u_act = decrypt_credential(raw_u_act)
                if dec_u_act:
                    c.execute("DELETE FROM silinen_bayiler WHERE tc_no = ? OR bayi_kodu = ?", (dec_u_act, dec_u_act))
            if b_k_act:
                c.execute("DELETE FROM silinen_bayiler WHERE bayi_kodu = ?", (b_k_act,))
    except Exception as _ignored_err:
        logger.debug(f"Silinen bayiler purge notice: {_ignored_err}")

    # Null bayi kodlarını temizle (v3 & v4 garantisi)
    try:
        c.execute("UPDATE cikis_kayitlari SET bayi_kodu = 'bayi_00000' WHERE bayi_kodu IS NULL OR bayi_kodu = '' OR bayi_kodu = 'bayi_1'")
        c.execute("UPDATE satis_arsivi SET bayi_kodu = 'bayi_00000' WHERE bayi_kodu IS NULL OR bayi_kodu = '' OR bayi_kodu = 'bayi_1'")
        c.execute("UPDATE debug_loglari SET bayi_kodu = 'bayi_00000' WHERE bayi_kodu IS NULL OR bayi_kodu = '' OR bayi_kodu = 'bayi_1'")
    except Exception as _ignored_err:
        logger.debug(f"Null bayi update notice: {_ignored_err}")

    c.execute("PRAGMA user_version = 4")
    conn.commit()
    _initialized_db_paths.add(target_db)

apply_schema_and_migrations = _apply_schema_and_migrations
