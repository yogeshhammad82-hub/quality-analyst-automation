"""End-to-end test on the local mock page v2: extraction of native radios,
custom role=radio widgets, checkboxes, and text areas + decision mapping and
clicks. Uses a canned decision (no model call) for determinism.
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
from starshot import human  # noqa: E402
from starshot import extract as X  # noqa: E402
from starshot.automate import (apply_decision, select_option,  # noqa: E402
                               verify_selection)

cfg = json.load(open(ROOT / "tests" / "config.mock.json"))
DECISION = {
    "ack": "Yes",
    "helpfulness": "Yes - Somewhat Helpful",
    "egregious": "No",
    "answers": {"4": "Battery, Screen", "5": "Agree"},
    "text_answers": {"1": "Looks good"},
    "confidence": 0.9,
    "rationale": "test",
    "translation": "test",
}

with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    page = b.new_context(viewport=human.random_viewport(cfg)).new_page()
    page.goto((HERE / "mock_page.html").as_uri(), wait_until="domcontentloaded")
    page.wait_for_timeout(500)

    assert X.wait_for_questions(page, timeout_ms=5000), "wait_for_questions failed"
    task = X.extract_task(page)
    groups = task["questions"]["groups"]
    texts = task["questions"]["texts"]

    print("product:", task["product"])
    print("symptom:", task["symptom"])
    print("category:", task["symptom_category"])
    print("messages:", [m["role"] for m in task["messages"]])
    print("groups:", len(groups), "texts:", len(texts))
    for g in groups:
        print(f"  [{g['kind']}]", g["question"][:60].replace("\n", " "),
              "-> options:", [o.get("short") or o.get("text") for o in g["options"]])

    assert task["product"].startswith("Apple Watch Series 12"), task["product"]
    assert "requires service" in task["symptom"], task["symptom"]
    assert len(task["messages"]) == 2, task["messages"]
    assert len(groups) >= 5, f"expected >=5 groups (3 native + custom + checkbox), got {len(groups)}"
    assert len(texts) == 1, f"expected 1 textarea, got {len(texts)}"

    kinds = [g["kind"] for g in groups]
    assert "radio" in kinds, kinds
    assert "checkbox" in kinds, kinds
    assert any(k not in ("radio", "checkbox") for k in kinds), f"custom widget missing: {kinds}"

    # decision mapping
    for stem, want in [("acknowledge the customer", "Yes"),
                       ("helpfulness of the system", "Yes - Somewhat Helpful"),
                       ("egregious content", "No")]:
        found = select_option(groups, stem, want)
        assert found is not None, f"no option for {stem} -> {want}"
        print(f"mapped [{stem}] -> '{found[1].get('short')}' OK")

    ok, actions = apply_decision(page, cfg, groups, DECISION, texts=texts)
    for a in actions:
        print(" ", a)
    assert ok, "apply_decision failed"

    # check actual state of EVERY widget type, all driven by the decision JSON
    checked = page.evaluate("""() => ({
        ack: document.querySelector('input[name=ack]:checked')?.value || null,
        help: document.querySelector('input[name=help]:checked')?.value || null,
        egr: document.querySelector('input[name=egr]:checked')?.value || null })""")
    print("checked:", checked)
    assert checked == {"ack": "Yes", "help": "sh", "egr": "No"}, f"wrong radios: {checked}"

    assert verify_selection(page, groups, DECISION), "verify_selection failed"

    # custom widget (driven by numbered answer "5": "Agree")
    greeting = page.evaluate("() => document.querySelector('[role=radio][aria-checked=true]')?.innerText || null")
    print("custom widget selected:", greeting)
    assert greeting == "Agree", greeting

    # checkboxes (driven by numbered answer "4": "Battery, Screen")
    issues = page.evaluate("() => [...document.querySelectorAll('input[name=issues]:checked')].map(i => i.value)")
    print("checkboxes checked:", issues)
    assert issues == ["battery", "screen"], issues

    # textarea (driven by text_answers "1")
    notes_val = page.locator("#notes").input_value()
    print("typed notes:", notes_val)
    assert notes_val == "Looks good", notes_val

    # submit + payload
    btn = page.locator("button:has-text('Submit')").first
    human.human_click_locator(page, btn, (0.2, 0.5))
    log = page.locator("#log").inner_text()
    print("submit payload:", log)
    assert '"ack":"Yes"' in log.replace(" ", ""), log
    assert '"greeting":"Agree"' in log.replace(" ", ""), log
    assert '"battery","screen"' in log.replace(" ", ""), log
    assert '"notes":"Looks good"' in log, log

    b.close()

print("MOCK E2E v2 PASSED")
