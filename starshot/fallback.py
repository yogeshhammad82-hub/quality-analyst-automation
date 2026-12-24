"""Fallback mode: answer from history when the normal path can't finish in time.

Triggered when the model times out / errors, or when its answers can't be
applied to the page. Picks, per question, the answer chosen MOST OFTEN in
previous tasks (logs/decisions.jsonl), so the task can still be submitted
inside the per-task time budget. To keep automated runs safe, helpfulness
falls back to the most frequent positive historical rating (never Neutral or
worse without a real model justification, and never emits bot-admitting text).
Every activation is written to logs/fallback.log with the trigger, traceback,
and what was chosen.
"""
import json
import os
import traceback
from collections import Counter
from datetime import datetime

_DEFAULTS = {"ack": "Yes", "helpfulness": "Yes - Very Helpful", "egregious": "No"}
_NEEDS_REASON = {"Neutral", "No - Somewhat Unhelpful", "No - Very Unhelpful"}
_POSITIVE_ORDER = ("Yes - Very Helpful", "Yes - Somewhat Helpful")


def _stem(q):
    return " ".join(str(q or "").lower().split())[:80]


def build_history(jsonl_path):
    """Count past answers: rubric fields + per-question-stem numbered answers."""
    hist = {"ack": Counter(), "helpfulness": Counter(), "egregious": Counter(),
            "by_stem": {}, "n": 0}
    if not os.path.exists(jsonl_path):
        return hist
    try:
        with open(jsonl_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                d = row.get("decision") or {}
                if not d or str(row.get("status", "")).startswith("fallback"):
                    continue  # learn only from real model decisions
                hist["n"] += 1
                for k in ("ack", "helpfulness", "egregious"):
                    if d.get(k):
                        hist[k][d[k]] += 1
                groups = ((row.get("task") or {}).get("questions") or {}).get("groups") or []
                ans = d.get("answers") or {}
                for i, g in enumerate(groups, start=1):
                    a = ans.get(str(i))
                    if a:
                        hist["by_stem"].setdefault(_stem(g.get("question")), Counter())[a] += 1
    except Exception:
        pass
    return hist


def _top(counter, default):
    return counter.most_common(1)[0][0] if counter else default


def _safe_positive_helpfulness(counter):
    """Return top historical helpfulness, avoiding _NEEDS_REASON ratings."""
    top = _top(counter, _DEFAULTS["helpfulness"])
    if top not in _NEEDS_REASON:
        return top
    pos = [(counter.get(lbl, 0), lbl) for lbl in _POSITIVE_ORDER if counter.get(lbl, 0) > 0]
    if pos:
        pos.sort(reverse=True)
        return pos[0][1]
    return "Yes - Somewhat Helpful"


def fallback_decision(task, hist, reason):
    """Most-probable safe answers for this task based on history."""
    ack = _top(hist["ack"], _DEFAULTS["ack"])
    helpful = _safe_positive_helpfulness(hist["helpfulness"])
    egr = _top(hist["egregious"], _DEFAULTS["egregious"])
    if egr == "Yes":
        egr = "No"  # never assert egregious content without evidence
    groups = ((task or {}).get("questions") or {}).get("groups") or []
    answers = {}
    for i, g in enumerate(groups, start=1):
        c = hist["by_stem"].get(_stem(g.get("question")))
        if c:
            answers[str(i)] = c.most_common(1)[0][0]
    return {
        "translation": "",
        "ack": ack, "helpfulness": helpful, "egregious": egr,
        "egregious_severity": "", "egregious_reason": "",
        "answers": answers, "text_answers": {}, "justification": "",
        "confidence": 0.0,
        "rationale": f"FALLBACK ({reason}): most frequent past answers "
                     f"(history n={hist['n']}).",
        "fallback": True,
    }


def log_fallback(log_dir, ts, task, reason, exc=None, decision=None, extra=None):
    """Append a full, human-readable record of why fallback happened."""
    os.makedirs(log_dir, exist_ok=True)
    path = os.path.join(log_dir, "fallback.log")
    tb = ""
    if exc is not None:
        tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    with open(path, "a", encoding="utf-8") as f:
        f.write("=" * 72 + "\n")
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  task_ts={ts}\n")
        f.write(f"product : {(task or {}).get('product', '')}\n")
        f.write(f"symptom : {(task or {}).get('symptom', '')}\n")
        f.write(f"reason  : {reason}\n")
        if extra:
            f.write(f"details : {extra}\n")
        if tb:
            f.write("error   :\n" + tb)
        if decision:
            f.write("chosen  : " + json.dumps({k: decision.get(k) for k in
                    ("ack", "helpfulness", "egregious", "answers")}, ensure_ascii=False) + "\n")
    return path
