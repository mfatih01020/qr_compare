# -*- coding: utf-8 -*-
import time
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={'width': 1400, 'height': 900})
    
    # 1. Login
    page.goto('http://127.0.0.1:5000/login')
    time.sleep(1)
    page.locator('#username').fill('10000000146')
    page.locator('#password').fill('6363')
    page.locator('#btnLoginSubmit').click()
    page.wait_for_url('**/cikis*')
    time.sleep(2)
    
    print("Page 1 (After Login):", page.url)
    toasts_p1 = page.locator('#bkst-status-toast')
    print(" -> Toast count on initial load:", toasts_p1.count())
    if toasts_p1.count() > 0:
        print(" -> Toast text:", toasts_p1.inner_text().replace('\n', ' '))
    assert toasts_p1.count() > 0, "Initial toast should appear on login"
    
    # 2. Navigate to Depo Stoklari
    print("\nNavigating to /depo_stoklari...")
    page.goto('http://127.0.0.1:5000/depo_stoklari')
    time.sleep(2)
    toasts_p2 = page.locator('#bkst-status-toast')
    print("Page 2 URL:", page.url)
    print(" -> Toast count on /depo_stoklari:", toasts_p2.count())
    assert toasts_p2.count() == 0, "Toast should NOT appear when changing to /depo_stoklari"
    
    # 3. Navigate to Cikis Listesi
    print("\nNavigating to /cikis-listesi...")
    page.goto('http://127.0.0.1:5000/cikis-listesi')
    time.sleep(2)
    toasts_p3 = page.locator('#bkst-status-toast')
    print("Page 3 URL:", page.url)
    print(" -> Toast count on /cikis-listesi:", toasts_p3.count())
    assert toasts_p3.count() == 0, "Toast should NOT appear when changing to /cikis-listesi"
    
    # 4. Navigate back to Cikis
    print("\nNavigating back to /cikis...")
    page.goto('http://127.0.0.1:5000/cikis')
    time.sleep(2)
    toasts_p4 = page.locator('#bkst-status-toast')
    print("Page 4 URL:", page.url)
    print(" -> Toast count on returning to /cikis:", toasts_p4.count())
    assert toasts_p4.count() == 0, "Toast should NOT appear when returning to /cikis"
    
    print("\n🎉 ALL TESTS PASSED: Toast ONLY appears on initial login/sync. Page navigation is completely quiet!")
    browser.close()
