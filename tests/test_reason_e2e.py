"""Reason enforcement E2E.

The live site reveals "Please explain why you provided the assigned
helpfulness label" ONLY after a Neutral/negative label is clicked, so the
pre-click extraction sees no text box at all. This test recreates that.

1. Conditional box + negative label -> justification paragraph typed + verified.
2. Conditional box + positive label -> box stays hidden, nothing typed, ok.
3. Negative label but the box never appears -> blocked (False), no submit.
4. Negative label, model gave no justification -> rationale used.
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
from starshot.automate import apply_decision  # noqa: E402

cfg = json.load(open(ROOT / "tests" / "config.mock.json"))
PARA = ("The model repeated the same generic battery explanation and never addressed the "
        "customer's request to reach an agent. It ignored that the device was bought "
        "secondhand, which matters for service eligibility. A better reply would confirm "
        "coverage and offer the handoff right away.")
BASE = {"ack": "Yes", "egregious": "No", "answers": {}, "text_answers": {},
        "confidence": 0.9, "translation": "t",
        "rationale": "Model repeated itself and deflected the agent request instead of helping."}


def load(page, name):
    page.goto((HERE / name).as_uri(), wait_until="domcontentloaded")
    page.wait_for_timeout(300)
    t = X.extract_task(page)
    return t["questions"]["groups"], t["questions"]["texts"]


with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    page = b.new_context().new_page()

    # 1) conditional box appears after the negative click
    groups, texts = load(page, "mock_reason_conditional.html")
    assert texts == [], f"box must be hidden before clicking, got {texts}"
    d1 = dict(BASE, helpfulness="No - Somewhat Unhelpful", justification=PARA)
    ok, actions = apply_decision(page, cfg, groups, d1, texts=texts)
    for a in actions:
        print("  1:", a)
    assert ok, actions
    val = page.locator("#reason").input_value()
    assert val and val == val.lower() and "." not in val.replace("...", "") \
        and "\u2014" not in val and len(val) > 200, val
    assert "justif" in "".join(actions), actions
    assert any("justification verified" in a for a in actions), actions
    print("case1 conditional box filled with humanized paragraph: OK ->", val[:70])

    # 2) positive label -> box hidden, untouched
    groups, texts = load(page, "mock_reason_conditional.html")
    d2 = dict(BASE, helpfulness="Yes - Very Helpful", justification="")
    ok2, a2 = apply_decision(page, cfg, groups, d2, texts=texts)
    assert ok2, a2
    assert page.locator("#reason").input_value() == "", "positive must not type"
    print("case2 positive untouched: OK")

    # 3) negative but no box ever appears -> blocked
    groups, texts = load(page, "mock_page.html")
    page.evaluate("() => document.querySelectorAll('textarea').forEach(t => t.remove())")
    groups = X.extract_task(page)["questions"]["groups"]
    d3 = dict(BASE, helpfulness="Neutral", justification=PARA)
    ok3, a3 = apply_decision(page, cfg, groups, d3, texts=[])
    print("  3:", a3[-1])
    assert ok3 is False and any("no explanation box" in a for a in a3), a3
    print("case3 no box -> blocked: OK")

    # 4) model omitted justification -> rationale used
    groups, texts = load(page, "mock_reason_conditional.html")
    d4 = dict(BASE, helpfulness="No - Very Unhelpful", justification="")
    ok4, a4 = apply_decision(page, cfg, groups, d4, texts=texts)
    assert ok4, a4
    v4 = page.locator("#reason").input_value()
    assert v4 and v4 == v4.lower() and len(v4) > 40, v4
    print("case4 rationale fallback: OK")

    b.close()

print("REASON E2E PASSED")
