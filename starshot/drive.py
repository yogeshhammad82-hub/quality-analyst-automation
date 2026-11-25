"""Manual driver: the assistant reads each task and decides; this script acts.

  python -m starshot.drive read
      -> prints the current task (product, symptom, chat, questions, site
         counter) and saves it to logs/drive_task.json
  python -m starshot.drive apply '{"ack":"Yes","helpfulness":"...","egregious":"No",
                                   "justification":"...","rationale":"..."}'
      -> clicks the answers, types the justification (Neutral or worse),
         paces to ~110s on the SITE counter (never past 125s), submits,
         verifies the next task loaded, logs to decisions.jsonl/csv
"""
import json
import random
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from playwright.sync_api import sync_playwright  # noqa: E402
from starshot import automate as A  # noqa: E402
from starshot import extract as X  # noqa: E402

CFG = json.load(open(HERE / "config.json", encoding="utf-8"))
TASK_FILE = HERE / "logs" / "drive_task.json"


def _attach(pw):
    b = pw.chromium.connect_over_cdp(CFG.get("cdp_url", "http://127.0.0.1:9222"))
    ctx = b.contexts[0]
    page = A.find_task_page(ctx)
    return b, ctx, page


def cmd_read():
    with sync_playwright() as pw:
        b, ctx, page = _attach(pw)
        if page is None:
            print("NO TASK VISIBLE (login needed or queue empty)")
            for p in ctx.pages:
                print(" tab:", (p.url or "")[:100])
            return
        t = X.extract_task(page)
        site = A.site_timer_seconds(page)
        print(f"SITE COUNTER: {site}s")
        print(f"PRODUCT: {t['product']} | SYMPTOM: {t['symptom']} | CATEGORY: {t['symptom_category']}")
        print("CHAT:")
        for m in t["messages"]:
            print(f"  [{m['role']}] {m['text']}")
        print("QUESTIONS:")
        for i, g in enumerate(t["questions"]["groups"], 1):
            opts = " | ".join(o.get("short") or o.get("text") for o in g["options"])
            print(f"  {i}. {g['question'][:110]}  ->  {opts}")
        print("TEXT FIELDS:", len(t["questions"]["texts"]))
        TASK_FILE.parent.mkdir(exist_ok=True)
        t["_read_at"] = time.time()
        t["_site_at_read"] = site
        TASK_FILE.write_text(json.dumps(t, ensure_ascii=False), encoding="utf-8")


def cmd_apply(raw):
    p = Path(raw)
    if p.exists():
        raw = p.read_text(encoding="utf-8")
    d = json.loads(raw)
    decision = {
        "ack": d["ack"], "helpfulness": d["helpfulness"], "egregious": d.get("egregious", "No"),
        "answers": d.get("answers", {}), "text_answers": {}, "justification": d.get("justification", ""),
        "confidence": float(d.get("confidence", 0.9)), "rationale": d.get("rationale", ""),
        "translation": d.get("translation", ""),
    }
    saved = json.loads(TASK_FILE.read_text(encoding="utf-8"))
    with sync_playwright() as pw:
        b, ctx, page = _attach(pw)
        if page is None:
            print("NO TASK VISIBLE -- aborting apply")
            return
        task = X.extract_task(page)
        if X.task_signature(task) != X.task_signature(saved):
            print("TASK CHANGED since read -- aborting (re-run read)")
            return
        site0 = A.site_timer_seconds(page) or 0
        t0 = time.time() - site0  # anchor our clock to the site counter
        groups, texts = task["questions"]["groups"], task["questions"]["texts"]
        ok, actions = A.apply_decision(page, CFG, groups, decision, texts=texts)
        for a in actions:
            print("  ", a)
        if not ok:
            print("APPLY FAILED -- not submitting")
            return
        if not A.verify_selection(page, groups, decision):
            print("  WARNING: a selection did not verify")
        site_cap = float(CFG.get("site_timer_cap_seconds", 125))
        target = random.uniform(100, 115)
        site = A.site_timer_seconds(page)
        now_el = site if site is not None else time.time() - t0
        wait = target - now_el
        print(f"site counter {site}s -> waiting {max(0, wait):.0f}s to reach ~{target:.0f}s")
        end = time.time() + max(0, wait)
        while time.time() < end:
            time.sleep(min(3, end - time.time()))
            s = A.site_timer_seconds(page)
            if s is not None and s >= site_cap:
                print(f"site counter {s}s hit cap -- submitting now")
                break
        A.ensure_visible(page)
        site_submit = A.site_timer_seconds(page)
        status, _ = A.submit_and_verify(page, CFG, task, wait_s=12)
        print(f"SUBMIT: {status} (site counter at submit: {site_submit}s)")
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        sub = status in ("next", "queue_empty")
        A.log_jsonl(HERE / CFG["log_dir"], "decisions.jsonl",
                    {"ts": ts, "decision": decision, "task": task, "status": "driver:" + status,
                     "submitted": sub, "seconds": site_submit, "actions": actions})
        A.log_csv(HERE / CFG["log_dir"], {
            "ts": ts, "mode": "driver", "product": task["product"][:100],
            "symptom": task["symptom"][:100], "symptom_category": task["symptom_category"][:100],
            "ack": decision["ack"], "helpfulness": decision["helpfulness"],
            "egregious": decision["egregious"], "confidence": f"{decision['confidence']:.2f}",
            "submitted": sub, "seconds": site_submit, "status": "driver:" + status,
            "notes": decision["rationale"][:160]})


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "read":
        cmd_read()
    elif len(sys.argv) >= 3 and sys.argv[1] == "apply":
        cmd_apply(sys.argv[2])
    else:
        print(__doc__)
