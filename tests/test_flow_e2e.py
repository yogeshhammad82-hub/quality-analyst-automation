"""Flow E2E on tests/mock_page_flow.html:

  task 1 --submit--> toast --(700ms)--> task 2 --submit--> queue-empty state

Exercises submit_and_verify / wait_for_next_task / is_login_page without any
model calls, so it is fully deterministic.
"""
import json
import sys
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
from starshot import automate as A  # noqa: E402

cfg = json.load(open(ROOT / "tests" / "config.mock.json"))
cfg["submit_wait_seconds"] = 15

with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    page = b.new_context().new_page()
    page.goto((HERE / "mock_page_flow.html").as_uri(), wait_until="domcontentloaded")
    page.wait_for_timeout(300)

    assert X.wait_for_questions(page, timeout_ms=5000)
    task = X.extract_task(page)
    print("task1 product:", task["product"])
    assert task["product"].startswith("iPhone 16"), task["product"]
    assert A.is_login_page(page) is False, "flow page misdetected as login"

    # answer task 1 fast (direct DOM checks; click realism is covered elsewhere)
    page.locator("input[name=ack][value=Yes]").check()
    page.locator("input[name=help][value=sh]").check()
    page.locator("input[name=egr][value=No]").check()

    status, new_task = A.submit_and_verify(page, cfg, task)
    print("after submit 1:", status, "->", (new_task or {}).get("product"))
    assert status == "next", f"expected next, got {status}"
    assert new_task and new_task["product"].startswith("iPhone 17"), new_task

    task2 = X.extract_task(page)
    assert A.is_login_page(page) is False
    page.locator("input[name=ack][value=No]").check()
    page.locator("input[name=help][value=vu]").check()
    page.locator("input[name=egr][value=No]").check()

    status2, _ = A.submit_and_verify(page, cfg, task2)
    print("after submit 2:", status2)
    assert status2 == "queue_empty", f"expected queue_empty, got {status2}"

    # login-page detection on a stub
    page.set_content("<h1>Sign in with Apple ID</h1><p>Continue with Apple</p>")
    assert A.is_login_page(page) is True, "login stub not detected"
    print("login detection: OK")

    # not-login when a real task is visible
    page.goto((HERE / "mock_page_flow.html").as_uri(), wait_until="domcontentloaded")
    page.wait_for_timeout(200)
    assert A.is_login_page(page) is False
    print("non-login detection: OK")

    b.close()

print("FLOW E2E PASSED")
