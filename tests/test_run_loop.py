"""Full main-loop integration test (no model call, no real site).

Runs the REAL starshot.automate.run_once against tests/mock_page_flow.html in
live mode with a fake decision (STARSHOT_FAKE_DECISION), and asserts:

  - 2 tasks processed, both submitted, then a graceful queue-empty stop
  - decisions.csv + decisions.jsonl + summary_*.json written
  - the whole thing finishes quickly (--fast-style config)
"""
import json
import os
import shutil
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

TEST_LOG_DIR = ROOT / "logs" / "loop_test"
shutil.rmtree(TEST_LOG_DIR, ignore_errors=True)

os.environ["STARSHOT_FAKE_DECISION"] = json.dumps({
    "translation": "fake",
    "ack": "Yes",
    "helpfulness": "Yes - Very Helpful",
    "egregious": "No",
    "answers": {},
    "confidence": 0.9,
    "rationale": "integration test",
})

from playwright.sync_api import sync_playwright  # noqa: E402
from starshot import automate as A  # noqa: E402

cfg = json.load(open(HERE / "config.mock.json"))
cfg.update({
    "site_url": (HERE / "mock_page_flow.html").as_uri(),
    "use_cdp": False,
    "headless": True,
    "log_dir": "./logs/loop_test",
    "screenshots_dir": "./logs/loop_test/shots",
    "min_task_seconds": 6,
    "max_task_seconds": 9,
    "inter_task_pause": [0.5, 1.0],
    "reading_cps": [40, 60],
    "click_pause": [0.2, 0.5],
    "pre_submit_pause": [0.3, 0.6],
    "submit_wait_seconds": 15,
})

with sync_playwright() as pw:
    A.run_once(pw, cfg, live=True, assist=False, dump_only=False, max_tasks=3)

csv_path = TEST_LOG_DIR / "decisions.csv"
jsonl_path = TEST_LOG_DIR / "decisions.jsonl"
assert csv_path.exists(), "decisions.csv missing"
rows = [r for r in csv_path.read_text(encoding="utf-8-sig").splitlines() if r.strip()]
assert len(rows) >= 3, f"expected header + 2 rows, got {len(rows)}"
data_rows = rows[1:]
assert len(data_rows) == 2, f"expected 2 task rows, got {len(data_rows)}"
assert all('"True"' in r or ",True," in r or "True" in r for r in data_rows), data_rows
print("csv rows:", len(data_rows))

assert jsonl_path.exists(), "decisions.jsonl missing"
jrows = [json.loads(l) for l in jsonl_path.read_text(encoding="utf-8").splitlines() if l.strip()]
assert len(jrows) == 2, jrows
assert jrows[0]["submitted"] is True and jrows[1]["submitted"] is True
print("jsonl statuses:", [r["status"] for r in jrows])

summaries = list(TEST_LOG_DIR.glob("summary_*.json"))
assert summaries, "summary_*.json missing"
s = json.loads(summaries[0].read_text(encoding="utf-8"))
assert s["tasks"] == 2 and s["submitted"] == 2, s
print("summary:", {k: s[k] for k in ("tasks", "submitted", "avg_seconds")})

shots = list((TEST_LOG_DIR / "shots").glob("pre_submit_*.png"))
assert shots, "pre-submit screenshots missing"
print("screenshots:", len(shots))

print("RUN LOOP E2E PASSED")
