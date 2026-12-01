#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
==============================================================================
VERİTABANI OKUMA / YAZMA PERFORMANS VE DONMA / KASMA STRES TESTİ
==============================================================================
Bu araç; veritabanına yoğun veri yazılırken ve okunurken oluşan gecikmeleri,
donmaları (freezes > 200ms) ve kilitlenmeleri hassas mikrosaniye düzeyinde ölçer.
==============================================================================
"""

import os
import sys
import time
import sqlite3
import threading
import statistics

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from app import DB_PATH, _db_write_lock

def print_header(title):
    print("\n" + "=" * 70)
    print(f"  🔍 {title.upper()}")
    print("=" * 70)

def test_single_writes_vs_batch(num_items=100):
    print_header(f"1. Tekil vs Toplu Yazma Hız Testi ({num_items} Adet Kayıt)")
    
    # Tekil yazma testi (her biri ayrı commit)
    t0 = time.perf_counter()
    with _db_write_lock:
        with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
            c = conn.cursor()
            for i in range(num_items):
                c.execute("""
                    INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu, sync_durum, silindi)
                    VALUES (datetime('now'), 'BENCHMARK URUN', '08690001', ?, ?, 'bayi_rw_bench', 'BEKLIYOR', 0)
                """, (f"SN_IND_{i}", f"QR_IND_{i}"))
                conn.commit()
    t_single = time.perf_counter() - t0
    single_rps = num_items / t_single if t_single > 0 else 0
    print(f"  [+] Tekil Commit ile Yazma: {t_single:.3f} sn ({single_rps:.1f} kayıt/sn, Ort: {t_single/num_items*1000:.2f} ms/kayıt)")

    # Toplu yazma testi (tek transaction)
    batch_rows = [(f"SN_BATCH_{i}", f"QR_BATCH_{i}") for i in range(num_items)]
    t0 = time.perf_counter()
    with _db_write_lock:
        with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
            c = conn.cursor()
            c.executemany("""
                INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu, sync_durum, silindi)
                VALUES (datetime('now'), 'BENCHMARK URUN', '08690001', ?, ?, 'bayi_rw_bench', 'BEKLIYOR', 0)
            """, batch_rows)
            conn.commit()
    t_batch = time.perf_counter() - t0
    batch_rps = num_items / t_batch if t_batch > 0 else 0
    print(f"  [+] Toplu (Batch) Yazma   : {t_batch:.3f} sn ({batch_rps:.1f} kayıt/sn, Ort: {t_batch/num_items*1000:.2f} ms/kayıt)")

    # Temizlik
    with _db_write_lock:
        with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
            conn.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu = 'bayi_rw_bench'")
            conn.commit()

    return t_single, t_batch

def test_concurrent_read_while_writing(writers=5, readers=10, duration_seconds=5):
    print_header(f"2. Eşzamanlı Okuma/Yazma Donma Testi ({writers} Yazıcı + {readers} Okuyucu - {duration_seconds} Sn)")
    print("  Okuma ve yazma eşzamanlı çalışırken gecikmeler izleniyor...")

    stop_event = threading.Event()
    read_latencies = []
    write_total_latencies = []
    write_pure_latencies = []
    freeze_events = [] # > 150ms gecikmeler
    lock_errors = []

    def writer_worker(w_id):
        idx = 0
        while not stop_event.is_set():
            idx += 1
            t_lock_start = time.perf_counter()
            try:
                with _db_write_lock:
                    t_write_start = time.perf_counter()
                    with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
                        c = conn.cursor()
                        c.execute("""
                            INSERT INTO cikis_kayitlari (tarih, urun_adi, barkod, seri_no, ham_karekod, bayi_kodu, sync_durum, silindi)
                            VALUES (datetime('now'), 'CONCURRENT WRITER', '08690002', ?, ?, 'bayi_conc_bench', 'BEKLIYOR', 0)
                        """, (f"W_{w_id}_{idx}", f"QR_W_{w_id}_{idx}"))
                        conn.commit()
                    write_pure_latencies.append((time.perf_counter() - t_write_start) * 1000)
                t_elapsed = (time.perf_counter() - t_lock_start) * 1000
                write_total_latencies.append(t_elapsed)
                if t_elapsed > 150:
                    freeze_events.append(('WRITE_QUEUE', t_elapsed))
            except sqlite3.OperationalError as e:
                if 'lock' in str(e).lower() or 'busy' in str(e).lower():
                    lock_errors.append(str(e))
            except Exception as e:
                pass
            time.sleep(0.01)

    def reader_worker(r_id):
        while not stop_event.is_set():
            t_start = time.perf_counter()
            try:
                with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
                    c = conn.cursor()
                    # Gerçekçi okuma sorgusu: çıkış listesi ve depo stok kontrolü
                    c.execute("""
                        SELECT id, tarih, urun_adi, ham_karekod 
                        FROM cikis_kayitlari 
                        WHERE silindi = 0 
                        ORDER BY id DESC LIMIT 50
                    """)
                    c.fetchall()
                t_elapsed = (time.perf_counter() - t_start) * 1000
                read_latencies.append(t_elapsed)
                if t_elapsed > 150:
                    freeze_events.append(('READ', t_elapsed))
            except sqlite3.OperationalError as e:
                if 'lock' in str(e).lower() or 'busy' in str(e).lower():
                    lock_errors.append(str(e))
            except Exception as e:
                pass
            time.sleep(0.005)

    threads = []
    for i in range(writers):
        threads.append(threading.Thread(target=writer_worker, args=(i,)))
    for i in range(readers):
        threads.append(threading.Thread(target=reader_worker, args=(i,)))

    for t in threads:
        t.start()

    time.sleep(duration_seconds)
    stop_event.set()

    for t in threads:
        t.join(timeout=5.0)

    # Temizlik
    try:
        with _db_write_lock:
            with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
                conn.execute("DELETE FROM cikis_kayitlari WHERE bayi_kodu = 'bayi_conc_bench'")
                conn.commit()
    except Exception:
        pass

    total_reads = len(read_latencies)
    total_writes = len(write_total_latencies)
    avg_read = statistics.mean(read_latencies) if read_latencies else 0
    max_read = max(read_latencies) if read_latencies else 0
    p95_read = statistics.quantiles(read_latencies, n=20)[18] if len(read_latencies) >= 20 else max_read

    avg_pure_w = statistics.mean(write_pure_latencies) if write_pure_latencies else 0
    max_pure_w = max(write_pure_latencies) if write_pure_latencies else 0
    avg_total_w = statistics.mean(write_total_latencies) if write_total_latencies else 0
    max_total_w = max(write_total_latencies) if write_total_latencies else 0
    p95_total_w = statistics.quantiles(write_total_latencies, n=20)[18] if len(write_total_latencies) >= 20 else max_total_w

    print(f"  [+] Tamamlanan Okuma        : {total_reads} sorgu (Ort: {avg_read:.2f} ms, p95: {p95_read:.2f} ms, Max: {max_read:.2f} ms)")
    print(f"  [+] Saf DB Yazma Hızı       : {total_writes} kayıt (Ort: {avg_pure_w:.2f} ms, Max: {max_pure_w:.2f} ms)")
    print(f"  [+] Toplam Yazma (Kuyruk Dahil): Ort: {avg_total_w:.2f} ms, p95: {p95_total_w:.2f} ms, Max: {max_total_w:.2f} ms")
    print(f"  [+] Donma/Kasma Olayları    : {len(freeze_events)} adet (> 150ms gecikme) {'✅ (Düşük/Yok)' if len(freeze_events) < 5 else '⚠️ (Kasma Tespit Edildi!)'}")
    print(f"  [+] Kilitlenme Hataları     : {len(lock_errors)} {'✅ (Sıfır Kilit)' if len(lock_errors) == 0 else '❌ (Kilit Hatası!)'}")

    return len(freeze_events), max_read, max_total_w

def test_query_filtering_performance():
    print_header("3. Ağır Sorgu, Arama ve Filtreleme Hızı")
    queries = [
        ("Depo Stoğu GTIN + Seri No Arama", "SELECT id, urun_adi FROM bkst_depo_verileri WHERE gtin = '08699514050999' AND seri_no = 'SN999999'"),
        ("Çıkış Listesi Bayi + Silinmemiş Filtresi", "SELECT id, urun_adi, ham_karekod FROM cikis_kayitlari WHERE bayi_kodu = 'bayi_ornek' AND silindi = 0 ORDER BY id DESC"),
        ("Satış Arşivi Bayi Sorgusu (1300+ Satır)", "SELECT id, urun_adi, tarih FROM satis_arsivi WHERE bayi_kodu = 'bayi_1' ORDER BY id DESC LIMIT 100"),
        ("İlaç Rehberi Marka Arama (6000+ Satır)", "SELECT id, mahsul_grubu FROM bkst_ilac_rehberi WHERE clean_brand LIKE 'HEK%' LIMIT 50"),
        ("Debug Logları Son 100 Kayıt", "SELECT id, tarih, baslik FROM debug_loglari ORDER BY id DESC LIMIT 100")
    ]

    with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
        c = conn.cursor()
        for name, sql in queries:
            times = []
            for _ in range(5):
                t0 = time.perf_counter()
                c.execute(sql)
                rows = c.fetchall()
                times.append((time.perf_counter() - t0) * 1000)
            avg_t = statistics.mean(times)
            min_t = min(times)
            print(f"  [+] {name:42}: Ort: {avg_t:.2f} ms (Min: {min_t:.2f} ms, {len(rows)} satır) {'✅' if avg_t < 15.0 else '⚠️'}")

def main():
    print("\n" + "#" * 70)
    print("#  VERİTABANI OKUMA/YAZMA VE DONMA TESPİT STRES TESTİ")
    print("#" * 70)

    test_single_writes_vs_batch(num_items=100)
    freezes, max_r, max_w = test_concurrent_read_while_writing(writers=5, readers=10, duration_seconds=4)
    test_query_filtering_performance()

    print_header("SONUÇ")
    if freezes < 5 and max_r < 250 and max_w < 350:
        print("  🎉 Veritabanı okuma/yazma performansı mükemmel düzeyde.")
    else:
        print("  ⚠️ Veritabanı yazma ve okuma sırasında donma/gecikme noktaları bulundu. Optimizasyon gerekiyor.")

if __name__ == '__main__':
    main()
