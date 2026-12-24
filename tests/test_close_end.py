"""End-of-queue by tab close: the real site closes the tab after the last
task. The loop must stop cleanly -- no reopen/error loop."""
import json
import os
import shutil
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
LOGD = ROOT / "logs" / "close_test"
shutil.rmtree(LOGD, ignore_errors=True)
os.environ["STARSHOT_FAKE_DECISION"] = json.dumps({
    "ack": "Yes", "helpfulness": "Yes - Very Helpful", "egregious": "No",
    "answers": {}, "confidence": 0.9, "rationale": "close test"})

from playwright.sync_api import sync_playwright  # noqa: E402
from starshot import automate as A  # noqa: E402

cfg = json.load(open(HERE / "config.mock.json"))
cfg.update({"site_url": (HERE / "mock_page_close.html").as_uri(), "use_cdp": False,
            "headless": True, "log_dir": "./logs/close_test",
            "screenshots_dir": "./logs/close_test/shots", "min_task_seconds": 0,
            "max_task_seconds": 0, "reading_cps": [200, 400], "click_pause": [0.01, 0.03],
            "pre_submit_pause": [0.01, 0.03], "login_wait_seconds": 10,
            "turbo_fill": True})

t0 = time.time()
with sync_playwright() as pw:
    A.run_once(pw, cfg, live=True, assist=False, dump_only=False, max_tasks=5)
dt = time.time() - t0
rows = [json.loads(l) for l in (LOGD / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
st = [r["status"] for r in rows]
print("statuses:", st, f"| run took {dt:.0f}s")
assert st[0] == "next", st
assert st[-1] in ("closed_after_submit", "queue_empty"), st
assert len(rows) == 2, f"expected exactly 2 tasks, got {len(rows)} (reopen loop?)"
assert dt < 120, f"run should end promptly after the close, took {dt:.0f}s"
print("CLOSE-AT-END E2E PASSED")
