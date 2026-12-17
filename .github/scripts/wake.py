"""開一次 Streamlit 網站；如果網站睡著了，按「Yes, get this app back up!」把它叫醒。"""
import sys

from playwright.sync_api import sync_playwright

URL = "https://yphs-ie.streamlit.app/"

with sync_playwright() as p:
    page = p.chromium.launch().new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=90_000)
    page.wait_for_timeout(8_000)
    button = page.get_by_role("button", name="get this app back up")
    if button.count():
        print("網站睡著了，正在喚醒…")
        button.first.click()
        page.wait_for_timeout(90_000)
    else:
        print("網站醒著")
    # 確認產生器畫面真的出現（Streamlit 內容在 iframe 裡）
    ok = any("國際教育課程" in (f.content() or "") for f in page.frames)
    print("產生器畫面：", "正常" if ok else "沒看到")
    sys.exit(0 if ok else 1)
