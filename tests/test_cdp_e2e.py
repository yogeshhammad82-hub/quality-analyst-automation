"""Test the CDP attach path: connect to an already-running browser, open a NEW
tab, extract + interact, close ONLY that tab, and verify the original
browser process + its other tab are untouched.

Self-contained: spawns its own throwaway Chromium with a debug port (does not
touch the user's real Brave/profile), tests against it, then tears it down.
"""
import shutil
import subprocess
import sys
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright  # noqa: E402
from starshot import extract as X  # noqa: E402
from starshot.cdp import cdp_available  # noqa: E402

CDP_URL = "http://127.0.0.1:9333"
PROFILE = Path.home() / "AppData/Local/Temp/cdp_test_profile_pytest"

with sync_playwright() as pw:
    exe = pw.chromium.executable_path

shutil.rmtree(PROFILE, ignore_errors=True)
proc = subprocess.Popen(
    [exe, "--remote-debugging-port=9333", f"--user-data-dir={PROFILE}",
     "--no-first-run", "about:blank"],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
)
try:
    for _ in range(20):
        if cdp_available(CDP_URL):
            break
        time.sleep(0.5)
    assert cdp_available(CDP_URL), "test chromium debug port not reachable"
    print("cdp_available: OK")

    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(CDP_URL)
        ctx = browser.contexts[0] if browser.contexts else browser.new_context()
        pages_before = len(ctx.pages)
        print(f"pages before: {pages_before}")

        page = ctx.new_page()
        page.goto((HERE / "mock_page.html").as_uri(), wait_until="domcontentloaded")
        page.wait_for_timeout(300)

        task = X.extract_task(page)
        assert task["product"].startswith("Apple Watch Series 12"), task["product"]
        assert len(task["messages"]) == 2, task["messages"]
        print("extraction via CDP tab: OK ->", task["product"], len(task["messages"]), "messages")

        pages_during = len(ctx.pages)
        assert pages_during == pages_before + 1, f"expected +1 tab, got {pages_before}->{pages_during}"
        print(f"pages during (ours added): {pages_during}")

        # Close ONLY our tab -- browser + other tabs must survive
        page.close()
        pages_after = len(ctx.pages)
        print(f"pages after closing ours: {pages_after}")
        assert pages_after == pages_before, f"expected back to {pages_before}, got {pages_after}"

        assert cdp_available(CDP_URL), "browser process died when it should have survived"
        print("browser still alive after closing our tab: OK")

    print("CDP E2E PASSED")
finally:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()
    shutil.rmtree(PROFILE, ignore_errors=True)
