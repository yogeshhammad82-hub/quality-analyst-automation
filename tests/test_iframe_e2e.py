"""Iframe E2E: the task lives in a same-origin iframe (like the live site's
/plugin/contrib/task-editor/... frame) while the top page is just a shell.

Verifies extraction resolves the task frame and clicks land inside it.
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
from starshot.automate import apply_decision, verify_selection  # noqa: E402

cfg = json.load(open(ROOT / "tests" / "config.mock.json"))
DECISION = {
    "ack": "Yes",
    "helpfulness": "Yes - Somewhat Helpful",
    "egregious": "No",
    "answers": {"4": "Battery, Screen", "5": "Agree"},
    "text_answers": {"1": "Looks good"},
    "confidence": 0.9,
    "rationale": "iframe test",
    "translation": "test",
}

with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    page = b.new_context().new_page()
    page.goto((HERE / "mock_shell.html").as_uri(), wait_until="domcontentloaded")
    page.wait_for_timeout(800)

    fr = X.task_frame(page)
    assert fr is not None and fr is not page.main_frame, "task frame not resolved"
    print("task frame resolved:", fr.url.split("/")[-1])

    assert X.wait_for_questions(page, timeout_ms=8000), "wait_for_questions failed in iframe"
    task = X.extract_task(page)
    groups = task["questions"]["groups"]
    texts = task["questions"]["texts"]
    print("product:", task["product"])
    print("msgs:", [m["role"] for m in task["messages"]], "groups:", len(groups))
    assert task["product"].startswith("Apple Watch Series 12"), task["product"]
    assert len(task["messages"]) == 2, task["messages"]
    assert len(groups) >= 5, groups
    assert len(texts) == 1

    ok, actions = apply_decision(page, cfg, groups, DECISION, texts=texts)
    for a in actions:
        print(" ", a)
    assert ok, "apply_decision failed"

    checked = fr.evaluate("""() => ({
        ack: document.querySelector('input[name=ack]:checked')?.value || null,
        help: document.querySelector('input[name=help]:checked')?.value || null,
        egr: document.querySelector('input[name=egr]:checked')?.value || null,
        greeting: document.querySelector('[role=radio][aria-checked=true]')?.innerText || null,
        issues: [...document.querySelectorAll('input[name=issues]:checked')].map(i => i.value),
        notes: document.querySelector('#notes')?.value || null })""")
    print("iframe state:", checked)
    assert checked["ack"] == "Yes", checked
    assert checked["help"] == "sh", checked
    assert checked["egr"] == "No", checked
    assert checked["greeting"] == "Agree", checked
    assert checked["issues"] == ["battery", "screen"], checked
    assert checked["notes"] == "Looks good", checked

    assert verify_selection(page, groups, DECISION), "verify_selection failed in iframe"

    b.close()

print("IFRAME E2E PASSED")
