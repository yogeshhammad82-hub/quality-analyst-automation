"""Live-layout E2E: the question heading sits in a SEPARATE element above the
options (as on the real site). Verifies:
  - question text includes the heading (so ACK / Egregious stems match)
  - ACK + Egregious are clicked from the rubric fields alone (no numbered answers)
  - the conditional justification box is filled, word-chunk typing is fast
"""
import json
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
from starshot.automate import apply_decision  # noqa: E402

cfg = json.load(open(ROOT / "tests" / "config.mock.json"))
PARA = ("The model acknowledged the iPad Pro battery issue but immediately handed the customer "
        "to an agent without offering any basic battery checks such as reviewing Battery Health "
        "or charging habits. This skipped the least-effort path and added an unnecessary handoff. "
        "A better response would offer one or two quick diagnostic steps first and only then "
        "connect the customer to an expert if those did not help.")

with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    page = b.new_context().new_page()
    page.goto((HERE / "mock_live_layout.html").as_uri(), wait_until="domcontentloaded")
    page.wait_for_timeout(300)
    task = X.extract_task(page)
    groups = task["questions"]["groups"]
    for g in groups:
        print("Q:", g["question"][:80])
    assert "acknowledge" in groups[0]["question"].lower(), groups[0]["question"]
    assert "helpfulness" in groups[1]["question"].lower(), groups[1]["question"]
    assert "egregious" in groups[2]["question"].lower(), groups[2]["question"]
    print("question headings captured: OK")

    d = {"ack": "No", "helpfulness": "No - Somewhat Unhelpful", "egregious": "No",
         "answers": {}, "text_answers": {}, "justification": PARA,
         "confidence": 0.8, "rationale": "r", "translation": "t"}
    t0 = time.time()
    ok, actions = apply_decision(page, cfg, groups, d, texts=task["questions"]["texts"])
    dt = time.time() - t0
    for a in actions:
        print("  ", a)
    assert ok, actions
    state = page.evaluate("""() => ({
        ack: document.querySelector('input[name=r1]:checked')?.value || null,
        help: document.querySelector('input[name=r2]:checked')?.value || null,
        egr: document.querySelector('input[name=r3]:checked')?.value || null,
        reason: document.getElementById('reason').value })""")
    print("state:", {k: (v[:40] + '...') if isinstance(v, str) and len(v) > 40 else v
                     for k, v in state.items()})
    assert state["ack"] == "No", "ACK must be clicked from the rubric field alone"
    assert state["egr"] == "No", "Egregious must be clicked from the rubric field alone"
    assert state["help"] == "su"
    r = state["reason"]
    assert r and r == r.lower() and "." not in r.replace("...", "") and "\u2014" not in r, r
    assert len(r) > 250, "humanized justification should keep the substance"
    print(f"apply incl. {len(PARA)}-char justification took {dt:.1f}s")
    assert dt < 30, f"typing too slow: {dt:.1f}s"
    b.close()

print("LIVE LAYOUT E2E PASSED")
