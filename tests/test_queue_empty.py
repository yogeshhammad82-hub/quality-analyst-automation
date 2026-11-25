"""Empty queue: the page says 'there are no available tasks at the moment' with
a Try Again button. The app must recognise it, click Try Again, and resume
when a task appears -- instead of treating it as a login problem."""
import json
import sys
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from playwright.sync_api import sync_playwright  # noqa: E402
from starshot import automate as A  # noqa: E402
from starshot import extract as X  # noqa: E402

cfg = json.load(open(HERE / "config.mock.json"))
cfg["queue_empty_wait_minutes"] = 1
A._set_site((HERE / "mock_queue_empty.html").as_uri())
A.U.UI.wait = lambda s, countdown=False: time.sleep(min(s, 0.3))  # fast-forward the 2-min waits

with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    ctx = b.new_context()
    page = ctx.new_page()
    page.goto((HERE / "mock_queue_empty.html").as_uri(), wait_until="domcontentloaded")
    t = X.extract_task(page)
    assert A._body_looks_empty(t), f"empty-queue wording not recognised: {t['body_fallback']!r}"
    assert not A.is_login_page(page), "empty queue must not look like a login page"
    print("empty queue recognised (not login): OK")
    t0 = time.time()
    found = A.wait_for_new_tasks(ctx, page, cfg)
    assert found is not None, "should resume once Try Again loads a task"
    task = X.extract_task(found)
    assert task["product"].startswith("iPhone"), task["product"]
    print(f"clicked Try Again and resumed on '{task['product']}' in {time.time() - t0:.1f}s: OK")
    b.close()

print("QUEUE EMPTY E2E PASSED")
