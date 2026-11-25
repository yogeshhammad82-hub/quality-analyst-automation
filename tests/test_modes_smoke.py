"""Smoke-test the dump-only and assist modes of the real run_once loop.

Both run against local mock pages with a fake decision; stdin is not a TTY
here, so the interactive pauses degrade to 'continue' automatically.
"""
import json
import os
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

import shutil  # noqa: E402
shutil.rmtree(ROOT / "logs" / "modes_test", ignore_errors=True)

os.environ["STARSHOT_FAKE_DECISION"] = json.dumps({
    "ack": "Yes", "helpfulness": "Yes - Very Helpful", "egregious": "No",
    "answers": {}, "confidence": 0.9, "rationale": "smoke",
})

from playwright.sync_api import sync_playwright  # noqa: E402
from starshot import automate as A  # noqa: E402

base = json.load(open(HERE / "config.mock.json"))
base.update({
    "use_cdp": False,
    "headless": True,
    "log_dir": "./logs/modes_test",
    "screenshots_dir": "./logs/modes_test/shots",
    "min_task_seconds": 5,
    "max_task_seconds": 7,
    "reading_cps": [40, 60],
    "click_pause": [0.2, 0.4],
    "pre_submit_pause": [0.3, 0.5],
    "submit_wait_seconds": 12,
    "inter_task_pause": [0.4, 0.8],
})

with sync_playwright() as pw:
    # 1) dump-only: must save dump files and NOT click/submit anything
    dump_cfg = dict(base, site_url=(HERE / "mock_page.html").as_uri())
    A.run_once(pw, dump_cfg, live=False, assist=False, dump_only=True, max_tasks=1)
    dumps = sorted((ROOT / "logs").glob("dump_*.json"))
    assert dumps, "dump-only did not write logs/dump_*.json"
    print("dump-only saved:", dumps[-1].name)

    # 2) assist mode on the flow mock with EOF stdin (auto-continues):
    #    it should click answers and submit -> next -> queue_empty
    assist_cfg = dict(base, site_url=(HERE / "mock_page_flow.html").as_uri())
    A.run_once(pw, assist_cfg, live=False, assist=True, dump_only=False, max_tasks=3)

csv = ROOT / "logs" / "modes_test" / "decisions.csv"
assert csv.exists(), "assist mode wrote no CSV"
rows = [r for r in csv.read_text(encoding="utf-8-sig").splitlines() if r.strip()]
print("assist rows:", len(rows) - 1)
assert len(rows) - 1 == 2, rows
assert 'assist' in rows[-1], "mode column should say assist"
assert 'True' in rows[-1], "assist submissions should be marked submitted"

for f in dumps:
    Path(f).unlink(missing_ok=True)
    for ext in (".html", ".png"):
        Path(str(f).replace(".json", ext)).unlink(missing_ok=True)

print("MODES SMOKE PASSED")
