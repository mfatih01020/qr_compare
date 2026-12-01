# -*- coding: utf-8 -*-
"""
Playwright Browser MCP Server for QR Compare & BKST
Bu sunucu, headless tarayıcı otomasyonunu Model Context Protocol (MCP) üzerinden
Antigravity yapay zekasına bağlar.
"""

import os
import subprocess
import json
from mcp.server.mcpserver import MCPServer

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCREENSHOT_DIR = os.path.join(os.path.dirname(__file__), "screenshots")
os.makedirs(SCREENSHOT_DIR, exist_ok=True)

server = MCPServer("qr-browser-server")

@server.tool()
def run_e2e_ui_tests() -> str:
    """Sistemin ana akışlarını (Giriş, Bildirim, Depo Stokları, Çıkış Listesi, Logout) tarayıcıda canlı test eder."""
    test_script = os.path.join(os.path.dirname(__file__), "test_ui_flow.py")
    try:
        proc = subprocess.run(
            ["python", test_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=BASE_DIR,
            timeout=90
        )
        return proc.stdout if proc.stdout else proc.stderr
    except Exception as e:
        return f"Test koşma hatası: {str(e)}"

@server.tool()
def take_page_snapshot(url: str = "http://127.0.0.1:5000", filename: str = "page_snapshot.png") -> str:
    """Belirtilen URL'yi headless Chromium ile açar ve ekran görüntüsü alarak dosya yolunu döner."""
    from playwright.sync_api import sync_playwright
    
    save_path = os.path.join(SCREENSHOT_DIR, filename)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.goto(url, timeout=15000)
            page.wait_for_timeout(2000)
            page.screenshot(path=save_path, full_page=True)
            title = page.title()
            browser.close()
            return f"Sayfa Başlığı: {title}\nEkran Görüntüsü Kaydedildi: {save_path}"
    except Exception as e:
        return f"Ekran görüntüsü alma hatası: {str(e)}"

if __name__ == "__main__":
    server.run(transport="stdio")
