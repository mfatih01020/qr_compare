# -*- coding: utf-8 -*-
"""
QR COMPARE & BKST - AG VE SUNUCU ILETISIM STRES HIZ TESTI (NETWORK STRESS TEST)
Sunucu ve Istemci arasindaki MB/s veri aktarim kapasitesini, gecikmeyi (ping)
ve eszamanli baglanti basarimini olcer.

Kullanim:
  python tools/network_stress_test.py
  python tools/network_stress_test.py --url http://192.168.1.X:5000 --mb 10
  python tools/network_stress_test.py --url https://tunel-adresi.trycloudflare.com --mb 5 --threads 4
"""
import sys
import time
import argparse
import concurrent.futures
import requests

def run_ping_test(base_url, count=5):
    pings = []
    sess = requests.Session()
    for i in range(count):
        t0 = time.perf_counter()
        try:
            r = sess.get(f"{base_url}/api/speedtest/ping", timeout=4.0)
            if r.status_code == 200:
                pings.append((time.perf_counter() - t0) * 1000.0)
        except Exception as e:
            print(f"  [!] Ping #{i+1} basarisiz: {e}")
        time.sleep(0.04)
    sess.close()
    return pings

def run_download_test(base_url, size_mb=10):
    sess = requests.Session()
    t0 = time.perf_counter()
    r = sess.get(f"{base_url}/api/speedtest/download?size_mb={size_mb}", stream=True, timeout=60.0)
    if r.status_code != 200:
        raise RuntimeError(f"Download HTTP {r.status_code}: {r.text[:200]}")
    total_bytes = 0
    for chunk in r.iter_content(chunk_size=64 * 1024):
        if chunk:
            total_bytes += len(chunk)
    dur = max(time.perf_counter() - t0, 0.001)
    sess.close()
    mb = total_bytes / (1024 * 1024)
    return mb, dur, (mb / dur)

def run_upload_test(base_url, size_mb=10):
    sess = requests.Session()
    payload = b'Z' * (size_mb * 1024 * 1024)
    t0 = time.perf_counter()
    r = sess.post(
        f"{base_url}/api/speedtest/upload",
        data=payload,
        headers={'Content-Type': 'application/octet-stream'},
        timeout=60.0
    )
    if r.status_code != 200:
        raise RuntimeError(f"Upload HTTP {r.status_code}: {r.text[:200]}")
    dur = max(time.perf_counter() - t0, 0.001)
    sess.close()
    mb = len(payload) / (1024 * 1024)
    return mb, dur, (mb / dur)

def run_concurrent_stress(base_url, threads=4, size_per_thread_mb=5):
    def _worker(wid):
        sess = requests.Session()
        t0 = time.perf_counter()
        r = sess.get(f"{base_url}/api/speedtest/download?size_mb={size_per_thread_mb}", stream=True, timeout=60.0)
        b = 0
        for chunk in r.iter_content(chunk_size=64 * 1024):
            if chunk:
                b += len(chunk)
        dur = max(time.perf_counter() - t0, 0.001)
        sess.close()
        return b / (1024 * 1024), dur

    t_start = time.perf_counter()
    total_mb = 0.0
    with concurrent.futures.ThreadPoolExecutor(max_workers=threads) as executor:
        futures = [executor.submit(_worker, i) for i in range(threads)]
        for f in concurrent.futures.as_completed(futures):
            mb, _ = f.result()
            total_mb += mb
    t_total = max(time.perf_counter() - t_start, 0.001)
    return total_mb, t_total, (total_mb / t_total)

def main():
    parser = argparse.ArgumentParser(description="QR Compare Sunucu-Istemci Ag ve Stres Hiz Testi")
    parser.add_argument("--url", default="http://127.0.0.1:5000", help="Hedef sunucu URL (Varsayilan: http://127.0.0.1:5000)")
    parser.add_argument("--mb", type=int, default=10, help="Test veri boyutu (MB) (Varsayilan: 10)")
    parser.add_argument("--threads", type=int, default=4, help="Paralel stres akis sayisi (Varsayilan: 4)")
    args = parser.parse_args()

    base_url = args.url.rstrip("/")
    size_mb = max(1, min(args.mb, 50))
    threads = max(1, min(args.threads, 16))

    print("==========================================================================")
    print("      Q R   C O M P A R E   -   A G   H I Z   &   S T R E S   T E S T I   ")
    print("==========================================================================")
    print(f"  [+] Hedef Sunucu : {base_url}")
    print(f"  [+] Test Paketi  : {size_mb} MB Tekil / {threads}x{size_mb//2 or 1} MB Stres")
    print(f"  [+] Tarih/Saat   : {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print("==========================================================================")

    # 1. Gecikme (Ping / RTT)
    print("\n[*] 1. ADIM: Ag Gecikmesi ve RTT Olcumu (Ping)...")
    pings = run_ping_test(base_url, count=5)
    if not pings:
        print("  [!] HATA: Hedef sunucuya erisilemedi veya /api/speedtest/ping yanit vermedi.")
        sys.exit(1)
    avg_ping = sum(pings) / len(pings)
    min_ping = min(pings)
    max_ping = max(pings)
    print(f"  [+] Gecikme (Ping)   : Min: {min_ping:.1f} ms | Ort: {avg_ping:.1f} ms | Max: {max_ping:.1f} ms")

    # 2. Indirme Hizi (Download)
    print(f"\n[*] 2. ADIM: Indirme Kapasitesi Testi ({size_mb} MB Download)...")
    try:
        dl_mb, dl_dur, dl_speed = run_download_test(base_url, size_mb)
        print(f"  [+] Indirilen Veri   : {dl_mb:.2f} MB ({dl_dur:.3f} saniyede)")
        print(f"  [+] INDIRME HIZI     : {dl_speed:.2f} MB/s  ({dl_speed * 8:.2f} Mbit/s)")
    except Exception as e_dl:
        print(f"  [!] Indirme hatasi: {e_dl}")
        dl_speed = 0.0

    # 3. Yukleme Hizi (Upload)
    print(f"\n[*] 3. ADIM: Yukleme Kapasitesi Testi ({size_mb} MB Upload)...")
    try:
        ul_mb, ul_dur, ul_speed = run_upload_test(base_url, size_mb)
        print(f"  [+] Yuklenen Veri    : {ul_mb:.2f} MB ({ul_dur:.3f} saniyede)")
        print(f"  [+] YUKLEME HIZI     : {ul_speed:.2f} MB/s  ({ul_speed * 8:.2f} Mbit/s)")
    except Exception as e_ul:
        print(f"  [!] Yukleme hatasi: {e_ul}")
        ul_speed = 0.0

    # 4. Paralel Eszamanli Stres Testi
    stres_chunk = max(2, size_mb // 2)
    print(f"\n[*] 4. ADIM: Coklu Akis Eszamanli Stres Testi ({threads} Paralel Baglanti x {stres_chunk} MB)...")
    try:
        c_mb, c_dur, c_speed = run_concurrent_stress(base_url, threads=threads, size_per_thread_mb=stres_chunk)
        print(f"  [+] Toplam Transfer  : {c_mb:.2f} MB ({c_dur:.3f} saniyede {threads} thread ile)")
        print(f"  [+] STRES BANT GENISLIGI : {c_speed:.2f} MB/s  ({c_speed * 8:.2f} Mbit/s)")
    except Exception as e_c:
        print(f"  [!] Stres testi hatasi: {e_c}")
        c_speed = 0.0

    print("\n==========================================================================")
    print("                     O Z E T   S O N U C   R A P O R U                    ")
    print("==========================================================================")
    print(f"  - Baglanti Gecikmesi (RTT) : {avg_ping:.1f} ms")
    print(f"  - Tekil Indirme Hizi       : {dl_speed:.2f} MB/s ({dl_speed * 8:.2f} Mbit/s)")
    print(f"  - Tekil Yukleme Hizi       : {ul_speed:.2f} MB/s ({ul_speed * 8:.2f} Mbit/s)")
    print(f"  - Eszamanli Stres Hizi     : {c_speed:.2f} MB/s ({c_speed * 8:.2f} Mbit/s)")

    if dl_speed > 30.0:
        durum = "MUKEMMEL (Yuksek Hizli Yerel Ag / Gig-E / NVMe Bandwidth)"
    elif dl_speed > 10.0:
        durum = "COK IYI (Hizli WAN / Cloudflare HTTP/2 Tunel)"
    elif dl_speed > 3.0:
        durum = "YETERLI (Standart Internet Baglantisi)"
    else:
        durum = "DUSUK (Zayif Ag Sinyali veya Yuksek Gecikme)"

    print(f"  - Degerlendirme            : {durum}")
    print("==========================================================================\n")

if __name__ == "__main__":
    main()
