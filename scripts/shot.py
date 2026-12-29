"""Screenshot a local page: shot.py URL out.png [wait_ms]"""
import os
import sys

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
    page = b.new_page(viewport={"width": 1280, "height": 900})
    page.goto(sys.argv[1])
    page.wait_for_timeout(int(sys.argv[3]) if len(sys.argv) > 3 else 3000)
    page.screenshot(path=sys.argv[2], full_page=True)
    b.close()
