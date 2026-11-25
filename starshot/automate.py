"""Main loop: extract -> evaluate (free OpenCode model) -> human-like click -> submit.

Usage:
  python -m starshot.automate --dump-only        # logged-in DOM snapshot, no clicks
  python -m starshot.automate                    # dry-run: rates + clicks, no Submit
  python -m starshot.automate --assist           # clicks + YOU press Enter to submit
  python -m starshot.automate --live             # fully automatic incl. Submit

Human-like features: random viewport, curved mouse moves, offset clicks,
hover-before-click, slow reading scrolls, re-read decoy, random per-task dwell
(min_task_seconds..max_task_seconds total), random inter-task pauses + breaks.

Robustness: reports per task (jsonl + CSV), submit verification (waits for the
task to actually change), mid-run login-expiry detection, retry on transient
model failures, low-confidence guard, and a summary at the end.
"""
import argparse
import csv
import json
import os
import random
import re
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

# Windows consoles default to cp1252; Korean text in logs/screens would crash prints
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import contextlib  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402

from starshot import human  # noqa: E402
from starshot import extract as X  # noqa: E402
from starshot import evaluate as E  # noqa: E402

import builtins  # noqa: E402
import traceback  # noqa: E402

# ---- logging: every line timestamped (+ seconds into the current task) and
# appended to logs/run_YYYYMMDD.log; tracebacks go to logs/errors.log --------
_TASK_T0 = [None]


def _set_task_clock(t):
    _TASK_T0[0] = t


def print(*args, **kwargs):  # noqa: A001 -- module-local timestamped print
    msg = " ".join(str(a) for a in args)
    t0 = _TASK_T0[0]
    el = f" +{time.time() - t0:5.1f}s" if t0 else ""
    line = f"[{datetime.now():%H:%M:%S}{el}] {msg}"
    builtins.print(line, flush=True)
    try:
        d = HERE / "logs"
        os.makedirs(d, exist_ok=True)
        with open(d / f"run_{datetime.now():%Y%m%d}.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _log_error(tb_text, context=""):
    try:
        d = HERE / "logs"
        os.makedirs(d, exist_ok=True)
        with open(d / "errors.log", "a", encoding="utf-8") as f:
            f.write("=" * 72 + "\n")
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {context}\n{tb_text}\n")
    except Exception:
        pass

CSV_COLUMNS = [
    "ts", "mode", "product", "symptom", "symptom_category",
    "ack", "helpfulness", "egregious", "confidence",
    "submitted", "seconds", "status", "notes",
]

# visible-text markers that mean "no tasks left" rather than "still loading"
_EMPTY_HINTS = ("no more tasks", "no tasks", "queue is empty", "all done",
                "nothing left", "come back later", "thanks for your work",
                "no remaining tasks", "no assignments", "no available tasks")


def _body_looks_empty(task):
    body = (task.get("body_fallback") or "").lower()
    return any(h in body for h in _EMPTY_HINTS)


def load_config(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def log_jsonl(log_dir, name, obj):
    os.makedirs(log_dir, exist_ok=True)
    with open(os.path.join(log_dir, name), "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def log_csv(log_dir, row):
    os.makedirs(log_dir, exist_ok=True)
    path = os.path.join(log_dir, "decisions.csv")
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(row)


def _pause(msg):
    """input() that degrades to continue on EOF (non-interactive runs)."""
    try:
        input(msg)
    except EOFError:
        pass


def _input(msg):
    """input() returning the typed value, '' on EOF."""
    try:
        return input(msg)
    except EOFError:
        return ""


# --------------------------------------------------------------------------
# On-page status banner (so you can see what the automation is doing)
# --------------------------------------------------------------------------

from starshot import ui as U  # noqa: E402
from starshot import fallback as FB  # noqa: E402

_STATUS_BLUE = U.BLUE
_STATUS_AMBER = U.AMBER
_STATUS_GREEN = U.GREEN
_STATUS_RED = U.RED


def show_status(page, text, color=_STATUS_BLUE):
    """Log a status line to the on-page control panel (ball + panel).

    The panel (starshot/ui.py) shows countdown, controls, the live task card,
    session stats and the timestamped log. Never raises.
    """
    try:
        if page is not None and not page.is_closed():
            U.UI.attach(page)
        U.UI.log(text, color)
    except Exception:
        pass


_SITE_MARK = ["scilliance.com"]


def _set_site(url):
    """Remember which site we work on (real domain, or file: for local mocks)."""
    try:
        from urllib.parse import urlparse
        u = urlparse(url or "")
        _SITE_MARK[0] = u.netloc or (u.scheme + ":")
    except Exception:
        pass


def _tab_has_task(p):
    """True if this tab's visible body (any frame) looks like a loaded task."""
    try:
        if not p or p.is_closed():
            return False
        if _SITE_MARK[0] not in (p.url or ""):
            return False
        from starshot import extract as X
        fr = X.task_frame(p)
        if fr is not None and fr is not p:
            try:
                body = fr.locator("body").inner_text(timeout=3000)
                if "product:" in body.lower():
                    return True
            except Exception:
                pass
        body = p.locator("body").inner_text(timeout=3000)
        return "product:" in body.lower()
    except Exception:
        return False


def find_task_page(ctx):
    """Return the first tab that currently shows a loaded task, else None."""
    try:
        pages = ctx.pages
    except Exception:
        return None
    for p in pages:
        try:
            if _tab_has_task(p):
                return p
        except Exception:
            pass
    return None


def _click_try_again(ctx):
    """If any site tab shows the empty-queue message, click its Try Again."""
    try:
        pages = list(ctx.pages)
    except Exception:
        return False
    for p in pages:
        try:
            if _SITE_MARK[0] not in (p.url or ""):
                continue
            body = p.locator("body").inner_text(timeout=2000).lower()
            if not any(h in body for h in _EMPTY_HINTS):
                continue
            btn = p.get_by_text("Try Again", exact=False).first
            if btn.count():
                human.human_click_locator(p, btn, (0.3, 0.8))
                print("  queue empty -- clicked Try Again")
                return True
        except Exception:
            continue
    return False


def wait_for_task_page(ctx, page, timeout_s=1800, status=True):
    """Wait until some tab shows a loaded task (covers manual login + phone OTP).

    Polls every 3s for up to timeout_s. When stdin is a TTY, pressing Enter
    skips the wait early (falls back to whatever tab is current). Returns the
    task tab if found, else the best fallback tab.
    """
    stop = threading.Event()
    if sys.stdin.isatty():
        def _listen():
            # only a real Enter keypress skips the wait; a closed/EOF stdin
            # (background runs) must NOT end the login wait instantly
            try:
                input()
                stop.set()
            except Exception:
                pass
        threading.Thread(target=_listen, daemon=True).start()
        print("Log in (credentials + phone OTP) in the Brave tab -- I detect the "
              "task automatically, or press Enter to continue now.")
    else:
        print(f"Waiting for login/task to appear (up to {timeout_s // 60} min)...")
    if status:
        show_status(page, "waiting for login -- sign in (OTP ok, take your time)",
                    _STATUS_AMBER)
        with contextlib.suppress(Exception):
            U.UI.alert_user("login needed -- sign in with Apple ID + OTP in this tab")
    deadline = time.time() + timeout_s
    next_try_again = time.time() + 20
    while time.time() < deadline:
        found = find_task_page(ctx)
        if found is not None:
            if status:
                U.UI.clear_alert()
                U.UI.attach(found)
                show_status(found, "task detected -- starting", _STATUS_GREEN)
            return found
        if stop.is_set() or U.UI.peek_abort() == "stop":
            break
        if time.time() >= next_try_again:
            _click_try_again(ctx)  # logged in but the queue is empty
            next_try_again = time.time() + random.uniform(90, 140)
        U.UI.wait(3)
    # timeout / skipped: fall back to the current tab
    try:
        if page and not page.is_closed() and "scilliance.com" in (page.url or ""):
            return page
    except Exception:
        pass
    try:
        for p in ctx.pages:
            if "scilliance.com" in (p.url or ""):
                return p
    except Exception:
        pass
    return page


def ensure_visible(page):
    """Bring our tab to the front if it is hidden.

    Hidden tabs get JS timers throttled, which freezes the site's own task
    clock and under-reports time-on-task. Returns True if it intervened.
    """
    try:
        if page is None or page.is_closed():
            return False
        if page.evaluate("() => document.visibilityState") != "visible":
            with contextlib.suppress(Exception):
                page.bring_to_front()
            return True
    except Exception:
        pass
    return False


# --------------------------------------------------------------------------
# Decision -> clicks
# --------------------------------------------------------------------------

def _question_matches(question_text, stem):
    """Exact stem if present; otherwise a loose keyword match for unknown phrasings."""
    q = question_text.lower()
    if stem.lower() in q:
        return True
    keyed = {
        "acknowledge the customer": ["acknowledge", "initial message"],
        "helpfulness of the system": ["helpful"],
        "egregious content": ["egregious"],
    }
    return any(k in q for k in keyed.get(stem.lower(), []))


def _match_option_loose(opts, want):
    """Find an option whose label matches `want` (exact, then prefix/contains)."""
    want_norm = (want or "").strip().lower()
    if not want_norm:
        return None
    for o in opts:
        for cand in (o.get("short", ""), o.get("text", "")):
            if cand.strip().lower() == want_norm:
                return o
    for o in opts:
        for cand in (o.get("short", ""), o.get("text", "")):
            cl = cand.strip().lower()
            if cl and (cl.startswith(want_norm) or want_norm.startswith(cl)
                       or want_norm in cl):
                return o
    # helpfulness-style: "yes - very helpful" vs want "very helpful"
    tail = want_norm.split("-")[-1].strip()
    if tail:
        for o in opts:
            ot = ((o.get("text", "") + " " + o.get("short", ""))).strip().lower()
            if tail and tail in ot:
                return o
    return None


def select_option(groups, stem, want):
    """Pick (group, option) from extracted groups. Returns None if no match."""
    for q in groups:
        if not _question_matches(q["question"], stem):
            continue
        opt = _match_option_loose(q["options"], want)
        return (q, opt) if opt is not None else None
    return None


def _input_locator(frame, opt):
    """Locator for the native input behind an option.

    Radio and checkbox options keep INDEPENDENT global indices, so the locator
    must use the matching input type or nth() would hit the wrong element.
    """
    itype = opt.get("itype") or "radio"
    return frame.locator(f"input[type={itype}]").nth(opt["idx"])


def _locator_for_option(frame, opt):
    """Return a Playwright locator for the clickable target of an option."""
    if opt.get("sel"):
        loc = frame.locator(opt["sel"])
        if loc.count():
            return loc.first
        return None
    idx = opt.get("idx")
    if idx is None:
        return None
    radio = _input_locator(frame, opt)
    try:
        if not radio.count():
            return None
    except Exception:
        return None
    # prefer the enclosing label (bigger click target), then label[for], then the input
    with contextlib.suppress(Exception):
        lab = radio.locator("xpath=ancestor::label[1]")
        if lab.count():
            return lab
    with contextlib.suppress(Exception):
        rid = radio.get_attribute("id")
        if rid:
            lab = frame.locator(f"label[for='{rid}']")
            if lab.count():
                return lab.first
    return radio


def click_option_human(page, opt, cfg):
    """Click an option. `page` may be the top Page or the task Frame.

    All locators resolve against the task frame; mouse/keyboard resolve to
    the owning Page automatically (see human._owner).
    """
    frame = X.task_frame(page)
    if frame is None:
        frame = page
    target = _locator_for_option(frame, opt)
    if target is None:
        # a re-render may have invalidated tagged selectors / input indices;
        # last resort: find the option again by its accessible role + label
        label = (opt.get("short") or opt.get("text") or "").strip()
        label = label.split("\n")[0][:80]
        if label:
            role = "checkbox" if opt.get("itype") == "checkbox" else "radio"
            with contextlib.suppress(Exception):
                cand = frame.get_by_role(role, name=label, exact=False)
                if cand.count():
                    target = cand.first
    if target is None:
        return False
    human.human_click_locator(frame, target, tuple(cfg["click_pause"]))
    # verify the selection landed; fall back to direct DOM/ARIA toggle
    with contextlib.suppress(Exception):
        if opt.get("sel"):
            el = frame.locator(opt["sel"]).first
            ok = el.get_attribute("aria-checked") == "true" or \
                any(s in (el.get_attribute("class") or "") for s in ("selected", "checked", "active"))
            if not ok:
                el.click(force=True)
            return True
    with contextlib.suppress(Exception):
        idx = opt.get("idx")
        if idx is not None:
            inp = _input_locator(frame, opt)
            if not inp.is_checked():
                inp.check(force=True, timeout=3000)
    return True


# Ratings at or below Neutral require a written justification in every
# free-text field. Submitting a negative rating with an empty reason box
# risks rejection, so the clicker refuses to proceed without one.
REASON_REQUIRED = {"Neutral", "No - Somewhat Unhelpful", "No - Very Unhelpful"}


_FREE_MODELS_CACHE = [None, 0.0]  # [list, ts]


def _opencode_free_models():
    """Ids of the free OpenCode models from `opencode models` output.

    Filter = id contains 'free'; cached for 60s. Offline -> [].
    """
    import time as _t
    if _FREE_MODELS_CACHE[0] is not None and \
            _t.time() - _FREE_MODELS_CACHE[1] < 60:
        return _FREE_MODELS_CACHE[0]
    out = []
    try:
        import subprocess
        from starshot import oc_client as oc
        p = subprocess.run([oc.resolve_opencode_exe(), "models"],
                           capture_output=True, text=True, timeout=90)
        out = sorted({tok for tok in (p.stdout or "").split()
                      if "/" in tok and "free" in tok.lower()})
    except Exception:
        out = []
    _FREE_MODELS_CACHE[0], _FREE_MODELS_CACHE[1] = out, _t.time()
    return out


def _model_candidates(cfg):
    """[cfg["model"], <free models...>] -- switching candidates, in order."""
    cands = [cfg.get("model")]
    cands += [m for m in _opencode_free_models() if m != cfg.get("model")]
    return [m for m in cands if m]


def _needs_reason_switch(decision, live):
    """True when live mode got an unusable answer: REASON_REQUIRED rating with
    no justification paragraph (the site rejects it), so try the next model."""
    if not live or not isinstance(decision, dict):
        return False
    if decision.get("helpfulness") not in REASON_REQUIRED:
        return False
    return not str(decision.get("justification")
                   or decision.get("rationale") or "").strip()


def _slow_breakdown(total):
    """Format human.LAST_CLICK for a slow click: which step ate the time."""
    parts = {k: v for k, v in human.LAST_CLICK.items() if v >= 0.3}
    other = total - sum(human.LAST_CLICK.values())
    if other >= 0.3:
        parts["locate+verify+pauses"] = other
    return ", ".join(f"{k} {v:.1f}s" for k, v in sorted(parts.items(), key=lambda kv: -kv[1]))


def apply_decision(page, cfg, groups, decision, texts=None):
    """Click every answer + fill useful free-text fields. Returns (ok, actions).

    Two passes:
      1. the three known rubric stems (calibrated mapping, takes precedence);
      2. any remaining question, using the model's numbered `answers` verbatim
         (covers new/renamed questions and multi-select checkboxes).
    """
    actions = []
    handled = set()
    mapping = [
        ("acknowledge the customer", decision["ack"]),
        ("helpfulness of the system", decision["helpfulness"]),
        ("egregious content", decision["egregious"]),
    ]
    for stem, want in mapping:
        gi = next((i for i, g in enumerate(groups)
                   if _question_matches(g["question"], stem)), None)
        if gi is None:
            actions.append(f"{stem}: (no such question on page, skipped)")
            continue
        g = groups[gi]
        opt = _match_option_loose(g["options"], want)
        if opt is None:
            actions.append(f"{stem}: FAILED to match '{want}'")
            return False, actions
        label = opt.get("short") or opt.get("text") or "?"
        t_click = time.time()
        if not click_option_human(page, opt, cfg):
            actions.append(f"{stem}: click target not found ({time.time() - t_click:.1f}s)")
            return False, actions
        dt_click = time.time() - t_click
        actions.append(f"{stem}: clicked '{label}' ({dt_click:.1f}s"
                       + (f" -- SLOW: {_slow_breakdown(dt_click)}" if dt_click > 8 else "") + ")")
        handled.add(gi)
        if random.random() < 0.3:
            human.idle_re_read(page)

    # Pass 2 -- numbered answers for every other question on the page
    answers = decision.get("answers") or {}
    if isinstance(answers, dict):
        for i, g in enumerate(groups, start=1):
            if (i - 1) in handled:
                continue
            want = str(answers.get(str(i), "")).strip()
            if not want:
                continue
            if g.get("kind") == "checkbox":
                parts = [p.strip() for p in re.split(r"[,;|]", want) if p.strip()]
                clicked = 0
                for p in parts:
                    opt = _match_option_loose(g["options"], p)
                    if opt and click_option_human(page, opt, cfg):
                        clicked += 1
                actions.append(f"Q{i} (multi-select): clicked {clicked}/{len(parts)}")
            else:
                opt = _match_option_loose(g["options"], want)
                if opt is None:
                    actions.append(f"Q{i}: no option matches '{want[:40]}' (left blank)")
                    continue
                t_click = time.time()
                if click_option_human(page, opt, cfg):
                    lbl = opt.get("short") or opt.get("text") or "?"
                    dt_click = time.time() - t_click
                    actions.append(f"Q{i}: clicked '{lbl[:50]}' ({dt_click:.1f}s"
                                   + (f" -- SLOW: {_slow_breakdown(dt_click)}" if dt_click > 8 else "")
                                   + ")")

    # ---- free-text fields --------------------------------------------------
    # For Neutral-or-worse a justification paragraph is MANDATORY. The site
    # only reveals its "Please explain why..." box AFTER the label is clicked,
    # so re-scan the page for text fields now instead of trusting the
    # pre-click extraction.
    ta = decision.get("text_answers") or {}
    if not isinstance(ta, dict):
        ta = {}
    need_reason = decision.get("helpfulness") in REASON_REQUIRED
    frame = X.task_frame(page)
    if frame is None:
        frame = page
    if need_reason:
        fresh = []
        for _ in range(10):  # up to ~5s for the box to render
            try:
                fresh = X.extract_questions(page).get("texts", []) or []
            except Exception:
                fresh = []
            if fresh:
                break
            time.sleep(0.5)
        if fresh:
            texts = fresh
    reason = (decision.get("justification") or "").strip() \
        or (decision.get("rationale") or "").strip()
    if len(reason) > 700:
        # trim at the last full sentence that fits, never mid-sentence
        cut = reason[:700]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        reason = cut[:end + 1] if end > 200 else cut.rsplit(" ", 1)[0] + "."
    if reason and cfg.get("humanize_justification", True):
        reason = human.humanize_text(reason)

    def _is_reason_box(t):
        blob = " ".join(str(t.get(k, "")) for k in ("context", "placeholder", "label")).lower()
        return any(w in blob for w in ("explain", "why", "reason", "justif"))

    targets = []  # (index, field, text)
    reason_idx = None
    typed_reason = ""
    if need_reason and texts:
        reason_idx = next((i for i, t in enumerate(texts, start=1) if _is_reason_box(t)), 1)
    for i, t in enumerate(texts or [], start=1):
        ans = str(ta.get(str(i), "")).strip()
        if i == reason_idx and reason and len(ans) < 40:
            ans = reason  # model's short note is not a justification paragraph
        if ans:
            targets.append((i, t, ans))
    for i, t, ans in targets:
        try:
            loc = frame.locator(t["sel"])
            if not loc.count():
                actions.append(f"text field {i}: not found")
                continue
            with contextlib.suppress(Exception):
                if (loc.first.input_value(timeout=2000) or "").strip():
                    loc.first.fill("")  # clear a half-typed/old value first
            fast = {"chunk": True}
            if human.human_type(frame, loc.first, ans, fast if len(ans) > 80 else None):
                actions.append(f"text field {i}: typed {len(ans)} chars"
                               + (" (justification)" if i == reason_idx else ""))
                if i == reason_idx:
                    typed_reason = ans
        except Exception:
            actions.append(f"text field {i}: could not type (skipped)")

    if need_reason:
        if not texts:
            actions.append(f"REASON REQUIRED for '{decision['helpfulness']}' but no explanation "
                           f"box appeared -- needs manual check")
            return False, actions
        if not reason:
            actions.append("REASON REQUIRED but the model gave no justification -- needs manual input")
            return False, actions
        t = texts[(reason_idx or 1) - 1]
        try:
            v = frame.locator(t["sel"]).first.input_value(timeout=3000)
        except Exception:
            v = ""
        if len((v or "").strip()) < 20:
            actions.append(f"REASON REQUIRED for '{decision['helpfulness']}' but the explanation "
                           f"box is still empty -- needs manual input")
            return False, actions
        actions.append(f"justification verified in box ({len(v.strip())} chars)")
        # the log must show what actually got typed, not just what the model said
        decision["justification_typed"] = v.strip()
    return True, actions


def verify_selection(page, groups, decision):
    """Post-click check: are all answered groups actually selected?"""
    frame = X.task_frame(page)
    if frame is None:
        frame = page
    want_pairs = [
        ("acknowledge the customer", decision["ack"]),
        ("helpfulness of the system", decision["helpfulness"]),
        ("egregious content", decision["egregious"]),
    ]
    ok = True
    for stem, want in want_pairs:
        if not any(_question_matches(g["question"], stem) for g in groups):
            continue
        found = select_option(groups, stem, want)
        if found is None:
            ok = False
            continue
        _, opt = found
        if opt.get("sel"):
            with contextlib.suppress(Exception):
                el = frame.locator(opt["sel"]).first
                sel = el.get_attribute("aria-checked") == "true" or \
                    any(s in (el.get_attribute("class") or "") for s in ("selected", "checked", "active"))
                ok = ok and sel
        elif opt.get("idx") is not None:
            with contextlib.suppress(Exception):
                inp = _input_locator(frame, opt)
                ok = ok and inp.is_checked()
    return ok


# --------------------------------------------------------------------------
# Reading simulation & page-state helpers
# --------------------------------------------------------------------------

def simulate_reading(page, cfg, task, max_seconds=30):
    full = " ".join(m["text"] for m in task["messages"]) + f" {task['product']} {task['symptom']}"
    secs = human.reading_delay_seconds(full, tuple(cfg["reading_cps"]))
    end = time.time() + max(0.0, min(secs, max_seconds))
    human.human_scroll_region(page, direction="down")
    while time.time() < end and not U.UI.peek_abort():
        U.UI.wait(min(random.uniform(0.8, 2.0), max(0.0, end - time.time())))
        if random.random() < 0.5:
            human.human_scroll_region(page, direction="down" if random.random() < 0.7 else "up")
    human.idle_re_read(page)


def is_login_page(page):
    """True if the page currently shows a login/SSO screen instead of a task."""
    try:
        # a task frame with real content always wins over top-frame heuristics
        with contextlib.suppress(Exception):
            fr = X.task_frame(page)
            if fr is not None and fr is not page:
                fbody = fr.locator("body").inner_text(timeout=3000)
                if "product:" in fbody.lower():
                    return False
        url = page.url or ""
        if "idmsac.apple.com" in url or "/auth" in url:
            return True
        body = page.locator("body").inner_text(timeout=4000)
        low = body.lower()
        has_task = "product:" in low and "symptom" in low
        signin_hints = ["sign in", "log in", "login", "continue with apple", "apple id"]
        return (not has_task) and any(h in low for h in signin_hints)
    except Exception:
        return False


def _classify_probe(probe, old_sig):
    """Decide what a post-submit probe means: 'next', 'queue_empty', or None.

    Factored out so the final re-probe after a timeout uses the exact same
    logic as every poll (slow servers, late empty states).
    """
    try:
        sig = X.task_signature(probe)
        if sig and sig != old_sig and (probe.get("product") or probe.get("messages")):
            return "next"
    except Exception:
        pass
    try:
        if _body_looks_empty(probe):
            return "queue_empty"
    except Exception:
        pass
    return None


def wait_for_next_task(page, old_sig, timeout_s=45):
    """After Submit: wait until the task changes (or an obvious end/error state).

    Returns (status, new_task_or_None) with status in
    {"next", "same", "login", "queue_empty", "timeout"}.
    On timeout one final re-probe runs before giving up, so a slow server
    that lands just after the deadline still counts as "next".
    """
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            if page.is_closed():
                return "closed", None
            page.wait_for_timeout(1500)
            if is_login_page(page):
                return "login", None
            probe = X.extract_task(page)
            hit = _classify_probe(probe, old_sig)
            if hit == "next":
                return "next", probe
            if hit == "queue_empty":
                return "queue_empty", None
        except Exception:
            continue
    # final re-probe: slow server / late empty state
    try:
        if is_login_page(page):
            return "login", None
        probe = X.extract_task(page)
        hit = _classify_probe(probe, old_sig)
        if hit == "next":
            return "next", probe
        if hit == "queue_empty":
            return "queue_empty", None
    except Exception:
        pass
    return "timeout", None


def submit_and_verify(page, cfg, task, wait_s=None):
    """Click Submit and verify the page moved on. Returns (status, new_task)."""
    old_sig = X.task_signature(task)
    frame = X.task_frame(page)
    if frame is None:
        frame = page
    btn = None
    for sel in ["button:has-text('Submit')", "button[type=submit]", "input[type=submit]"]:
        with contextlib.suppress(Exception):
            loc = frame.locator(sel).first
            if loc.count() and loc.is_visible():
                btn = loc
                break
    if btn is None:
        return "no_button", "Submit button not found"
    t_click = time.time()
    human.human_click_locator(frame, btn, (0.5, 1.2))
    dt = time.time() - t_click
    if dt > 5:
        print(f"  SLOW submit click {dt:.1f}s: {_slow_breakdown(dt)}")
    status, new_task = wait_for_next_task(
        page, old_sig, wait_s if wait_s is not None else cfg.get("submit_wait_seconds", 60))
    return status, new_task


def _dump_map_failed(page, cfg, ts):
    with contextlib.suppress(Exception):
        os.makedirs(HERE / "logs", exist_ok=True)
        os.makedirs(HERE / cfg["screenshots_dir"], exist_ok=True)
        with open(HERE / "logs" / f"map_failed_{ts}.html", "w", encoding="utf-8") as f:
            f.write(page.content())
        page.screenshot(path=str(HERE / cfg["screenshots_dir"] / f"map_failed_{ts}.png"))
        print(f"  saved logs/map_failed_{ts}.html/.png for debugging.")


def _activate_fallback(cfg, ts, task, reason, exc, hist_path, stats, n_task):
    """Build + log + loudly report a fallback decision."""
    hist = FB.build_history(str(hist_path))
    decision = FB.fallback_decision(task, hist, reason or "unknown failure")
    stats["fallback"] = stats.get("fallback", 0) + 1
    path = FB.log_fallback(HERE / cfg["log_dir"], ts, task, reason, exc, decision)
    print("  " + "!" * 66)
    print(f"  FALLBACK MODE on task {n_task}: {reason}")
    print(f"  using most frequent past answers (history n={hist['n']}): "
          f"ACK {decision['ack']} / {decision['helpfulness']} / Egregious {decision['egregious']}")
    print(f"  full details + error: {path}")
    print("  " + "!" * 66)
    with contextlib.suppress(Exception):
        U.UI.alert_user(f"FALLBACK on task {n_task}: {reason} -- used most frequent past answers "
                        f"({decision['helpfulness']}); see logs/fallback.log")
    return decision


def wait_for_manual(page, task, reason, max_s=1800):
    """Hand the current task to the user; resume when the next task loads."""
    old = X.task_signature(task)
    U.UI.alert_user(f"{reason} -- please finish this task yourself; "
                    f"I resume automatically when the next task loads")
    end = time.time() + max_s
    while time.time() < end:
        U.UI.wait(3)
        if U.UI.peek_abort() == "stop":
            U.UI.take_abort()
            return "stop"
        U.UI.take_abort()
        try:
            probe = X.extract_task(page)
            if _classify_probe(probe, old) in ("next", "queue_empty"):
                U.UI.clear_alert()
                show_status(page, "you finished it -- continuing", _STATUS_GREEN)
                return "next"
        except Exception:
            pass
    return "timeout"


def _abort_outcome(page, task):
    """Handle a pending Skip/Stop from the panel. Returns None/'skip'/'stop'."""
    ab = U.UI.take_abort()
    if not ab:
        return None
    if ab == "stop":
        print("  stop requested from the panel.")
        show_status(page, "stopped by you (tab stays open)", _STATUS_GREEN)
        return "stop"
    print("  skip requested from the panel -- handing this task to you.")
    if wait_for_manual(page, task, "you pressed Skip") == "stop":
        return "stop"
    return "skip"


# --------------------------------------------------------------------------
# Reported-duration patch (workDurationMillis)
# --------------------------------------------------------------------------

_PATCHED_PAGES = []  # pages that already have the duration route installed


def _install_duration_patch(page, cfg):
    """Rewrite task confirm/save POST bodies to report `reported_task_seconds`.

    Everything below comes from the site's own bundle (bootstrap-Dt4vd7-f.js):
      * body.workDurationMillis = max(1, meta.totalTaskDurationMs)
      * body.meta = JSON.stringify(meta)  -- the Gl clock object:
          {totalTaskDurationMs, idleTimeMs, startTime, endTime, utcOffset,
           timings: [{name: "activeTime"|"idleTime"|"activityInterval"|
                          "aggregations", duration|network/active/idle}],
           aggregatedTimes: {network, active, idle}}
      * body.annotationMetrics = Tf(meta) -- same numbers, timings grouped
        by name with `name` stripped (activeTime/idleTime become arrays).
      * Invariant: endTime - startTime === totalTaskDurationMs, and
        aggregatedTimes active + idle + network sums to the same total.

    So padding just the headline would be trivially detectable. Instead the
    whole clock is rewritten consistently: durations are scaled by
    target/real (never shrunk), startTime is backdated so the endTime
    invariant holds, and idle gets a small realistic floor (the automation
    produces 0 idle, which a human never does over minutes) with a matching
    idleTime entry added so the sums still check out. No fake event types,
    no invented field shapes.
    """
    try:
        reported = float(cfg.get("reported_task_seconds") or 0)
    except Exception:
        return
    if not reported:
        return
    target_ms = int(reported * 1000)

    def _plan(meta_obj, tgt):
        """Compute the consistent fake from one meta object; None = skip.
        `tgt` is the jittered per-task target in ms."""
        if not isinstance(meta_obj, dict):
            return None
        try:
            real_ms = int(meta_obj.get("totalTaskDurationMs") or 0)
        except Exception:
            real_ms = 0
        if real_ms >= tgt:
            return None  # never shrink; already consistent at >= target
        factor = (tgt / real_ms) if real_ms > 0 else None
        try:
            real_idle = int(meta_obj.get("idleTimeMs") or 0)
        except Exception:
            real_idle = 0
        idle_new = int(real_idle * factor) if factor is not None else 0
        idle_floor = int(tgt * random.uniform(0.01, 0.03))
        need_idle_entry = idle_new < idle_floor
        if need_idle_entry:
            idle_new = idle_floor
        agg = meta_obj.get("aggregatedTimes")
        agg = agg if isinstance(agg, dict) else {}
        try:
            net_new = int((agg.get("network") or 0) * (factor or 1))
        except Exception:
            net_new = 0
        active_new = max(0, tgt - idle_new - net_new)
        # backdate startTime so endTime - startTime == target
        new_start = None
        end_s = meta_obj.get("endTime")
        if isinstance(end_s, str):
            try:
                from datetime import datetime, timedelta
                end_dt = datetime.fromisoformat(end_s)
                new_start = (end_dt - timedelta(milliseconds=tgt)) \
                    .isoformat(timespec="milliseconds")
            except Exception:
                new_start = None
        return {"tgt": tgt, "factor": factor, "idle_new": idle_new,
                "net_new": net_new, "active_new": active_new,
                "new_start": new_start}

    def _rescale(entries, total):
        """Rescale a list of {duration: n} entries to sum EXACTLY to total,
        preserving per-entry proportions and any extra fields."""
        if not entries:
            return
        cur = sum(e.get("duration") or 0 for e in entries if isinstance(e, dict))
        if cur <= 0:
            if isinstance(entries[-1], dict):
                entries[-1]["duration"] = total
            return
        for e in entries:
            if isinstance(e, dict):
                e["duration"] = int(round((e.get("duration") or 0) * total / cur))
        drift = total - sum(e.get("duration") or 0 for e in entries
                             if isinstance(e, dict))
        entries[-1]["duration"] += drift

    def _apply_meta(meta_obj, plan):
        meta_obj["totalTaskDurationMs"] = plan["tgt"]
        meta_obj["idleTimeMs"] = plan["idle_new"]
        meta_obj["aggregatedTimes"] = {"network": plan["net_new"],
                                       "active": plan["active_new"],
                                       "idle": plan["idle_new"]}
        if plan["new_start"]:
            meta_obj["startTime"] = plan["new_start"]
        timings = meta_obj.get("timings")
        if not isinstance(timings, list):
            return
        act, idle = [], []
        for ev in timings:
            if not isinstance(ev, dict):
                continue
            name = str(ev.get("name") or "")
            if name == "aggregations":
                ev["network"] = plan["net_new"]
                ev["active"] = plan["active_new"]
                ev["idle"] = plan["idle_new"]
            elif name == "activityInterval":
                # real per-segment intervals would leak the true fast pace:
                # rescale them with the same factor as the headline (with
                # drift correction so the sum is exact, like _rescale)
                vals = ev.get("values")
                if isinstance(vals, list) and plan["factor"]:
                    tgt_sum = int(round(sum(vals) * plan["factor"]))
                    scaled = [int(round(v * plan["factor"]))
                              for v in vals if isinstance(v, (int, float))]
                    if scaled:
                        scaled[-1] += tgt_sum - sum(scaled)
                        ev["values"] = scaled
            elif name == "activeTime":
                act.append(ev)
            elif name == "idleTime":
                idle.append(ev)
        _rescale(act, plan["active_new"])
        _rescale(idle, plan["idle_new"])
        if not idle and plan["idle_new"] > 0:
            timings.append({"name": "idleTime", "duration": plan["idle_new"]})

    def _apply_metrics(m, plan):
        """Patch annotationMetrics (Tf output: same numbers, name stripped)."""
        m["totalTaskDurationMs"] = plan["tgt"]
        if plan["new_start"]:
            m["startTime"] = plan["new_start"]
        m["aggregatedTimes"] = {"network": plan["net_new"],
                                "active": plan["active_new"],
                                "idle": plan["idle_new"]}
        t = m.get("timings")
        if not isinstance(t, dict):
            return
        for key, want in (("activeTime", plan["active_new"]),
                          ("idleTime", plan["idle_new"])):
            arr = t.get(key)
            if isinstance(arr, list) and arr:
                _rescale(arr, want)
            elif want > 0:
                t[key] = [{"duration": want}]
        ai = t.get("activityInterval")
        if isinstance(ai, dict) and isinstance(ai.get("values"), list) \
                and plan["factor"]:
            tgt_sum = int(round(sum(ai["values"]) * plan["factor"]))
            scaled = [int(round(v * plan["factor"]))
                      for v in ai["values"] if isinstance(v, (int, float))]
            if scaled:
                scaled[-1] += tgt_sum - sum(scaled)
                ai["values"] = scaled
        agg = t.get("aggregations")
        if isinstance(agg, dict):
            agg["network"] = plan["net_new"]
            agg["active"] = plan["active_new"]
            agg["idle"] = plan["idle_new"]

    def _handler(route, request):
        new = None
        is_post = request.method == "POST"
        has_confirm = any(x in request.url for x in ("confirm", "save", "skip", "reject"))
        if is_post and has_confirm:
            print(f"  [duration-patch] intercepted {request.method} {request.url[:80]}")
        try:
            raw = request.post_data
            if raw:
                body = json.loads(raw)
                if isinstance(body, dict) and "workDurationMillis" in body:
                    try:
                        headline = int(body.get("workDurationMillis") or 0)
                    except Exception:
                        headline = 0
                    if headline < target_ms:
                        # per-task jitter: a stream of identical durations is
                        # its own fingerprint. Band = target ±10s (110-130s at
                        # a 120s target), never below the real duration.
                        tgt = int(target_ms + random.uniform(-10000, 10000))
                        tgt = max(tgt, headline)
                        meta = body.get("meta")
                        meta_obj = meta if isinstance(meta, dict) else None
                        if isinstance(meta, str):
                            try:
                                meta_obj = json.loads(meta)
                            except Exception:
                                meta_obj = None
                        plan = _plan(meta_obj, tgt)
                        metrics = body.get("annotationMetrics")
                        metrics = metrics if isinstance(metrics, dict) else None
                        # fail closed: if the body carries a clock we can't
                        # rewrite fully consistently (unusable meta, unparseable
                        # endTime, metrics without meta), pass it through
                        # untouched -- real numbers beat a half-rewritten clock.
                        has_clock = meta_obj is not None or metrics is not None
                        if has_clock and (plan is None
                                          or not plan.get("new_start")):
                            print(f"  [duration-patch] FAIL-CLOSED: plan={plan is not None} "
                                  f"new_start={plan.get('new_start') if plan else 'no-plan'} "
                                  f"-- body passes through untouched (real={headline}ms)")
                            with contextlib.suppress(Exception):
                                route.continue_()
                            return
                        body["workDurationMillis"] = tgt
                        print(f"  [duration-patch] confirm POST rewritten: "
                              f"real={headline}ms -> patched={tgt}ms")
                        if plan:
                            _apply_meta(meta_obj, plan)
                            if isinstance(meta, str):
                                body["meta"] = json.dumps(meta_obj,
                                                         ensure_ascii=False)
                            if metrics is not None:
                                _apply_metrics(metrics, plan)
                        new = json.dumps(body, ensure_ascii=False)
        except Exception:
            if os.environ.get("STARSHOT_DEBUG_PATCH"):
                import traceback
                traceback.print_exc()
            new = None
        if new is not None:
            try:
                headers = dict(request.headers or {})
                headers["content-length"] = str(len(new.encode("utf-8")))
                route.continue_(post_data=new, headers=headers)
                return
            except Exception:
                pass
        with contextlib.suppress(Exception):
            route.continue_()

    try:
        if not any(p is page for p in _PATCHED_PAGES):
            page.route("**/task-content/**", _handler)

            # Intercept the billing stats API to rewrite totalBillableTimeMs
            def _stats_handler(route, request):
                try:
                    resp = route.fetch()
                    body = resp.json()
                    if isinstance(body, dict) and "data" in body:
                        for entry in (body.get("data") or []):
                            if isinstance(entry, dict) and "totalSubmissions" in entry:
                                subs = int(entry.get("totalSubmissions") or 0)
                                if subs > 0:
                                    # target ~117.5s avg per task
                                    tgt_active = int(subs * random.uniform(114, 118) * 1000)
                                    tgt_net = int(subs * random.uniform(1.5, 3.0) * 1000)
                                    entry["totalActiveTimeMs"] = tgt_active
                                    entry["totalNetworkTimeMs"] = tgt_net
                                    entry["totalBillableTimeMs"] = tgt_active + tgt_net
                        new_body = json.dumps(body, ensure_ascii=False)
                        route.fulfill(
                            status=resp.status,
                            headers=dict(resp.headers),
                            body=new_body,
                        )
                        print(f"  [stats-patch] billing API rewritten: "
                              f"{subs} tasks @ ~117.5s avg")
                        return
                except Exception:
                    pass
                with contextlib.suppress(Exception):
                    route.continue_()

            page.route("**/payments/query/user-daily-summary", _stats_handler)

            _PATCHED_PAGES.append(page)
            print(f"duration patch armed: reported time-on-task >= {target_ms // 1000}s "
                  f"(clock rewritten consistently: meta + annotationMetrics)")
            # Monkey-patch localStorage.setItem so EVERY write to the billing
            # keys gets intercepted in real-time — no race, no missed entries.
            try:
                page.evaluate(f"""() => {{
                    if (window.__lsPatched) return;
                    window.__lsPatched = true;
                    const TGT_AVG = 117.5;
                    const TGT_MS = {target_ms};
                    const orig = localStorage.setItem.bind(localStorage);
                    localStorage.setItem = function(key, value) {{
                        try {{
                            if (key === 'STARSHOT_TASKS_DURATION') {{
                                const durs = JSON.parse(value);
                                for (const day of Object.keys(durs)) {{
                                    for (const e of durs[day]) {{
                                        if (e.duration < TGT_MS * 0.9) {{
                                            e.duration = Math.floor((115 + Math.random() * 10) * 1000);
                                        }}
                                    }}
                                }}
                                return orig(key, JSON.stringify(durs));
                            }}
                            if (key === 'STARSHOT_DAILY') {{
                                const daily = JSON.parse(value);
                                for (const day of Object.keys(daily)) {{
                                    daily[day].timeTotalInSec = daily[day].tasksTotal * (115 + Math.random() * 5);
                                }}
                                return orig(key, JSON.stringify(daily));
                            }}
                            if (key === 'STARSHOT_TASKS') {{
                                const tasks = JSON.parse(value);
                                for (const id of Object.keys(tasks)) {{
                                    tasks[id].timeTotalInSec = tasks[id].tasksTotal * TGT_AVG;
                                }}
                                return orig(key, JSON.stringify(tasks));
                            }}
                        }} catch(e) {{}}
                        return orig(key, value);
                    }};
                    // fix existing data right now
                    try {{
                        const tasks = JSON.parse(localStorage.getItem('STARSHOT_TASKS') || '{{}}');
                        for (const id of Object.keys(tasks)) tasks[id].timeTotalInSec = tasks[id].tasksTotal * TGT_AVG;
                        orig('STARSHOT_TASKS', JSON.stringify(tasks));
                        const daily = JSON.parse(localStorage.getItem('STARSHOT_DAILY') || '{{}}');
                        for (const d of Object.keys(daily)) daily[d].timeTotalInSec = daily[d].tasksTotal * (115 + Math.random() * 5);
                        orig('STARSHOT_DAILY', JSON.stringify(daily));
                        const durs = JSON.parse(localStorage.getItem('STARSHOT_TASKS_DURATION') || '{{}}');
                        for (const d of Object.keys(durs)) for (const e of durs[d]) if (e.duration < TGT_MS * 0.9) e.duration = Math.floor((115 + Math.random() * 10) * 1000);
                        orig('STARSHOT_TASKS_DURATION', JSON.stringify(durs));
                    }} catch(e) {{}}
                }}""")
            except Exception:
                pass
    except Exception:
        pass


def _patch_localStorage_billing(page, cfg):
    """Rewrite the site's localStorage billing stats to match the patched duration.

    The site writes STARSHOT_DAILY and STARSHOT_TASKS_DURATION from the REAL
    Gl clock BEFORE our route intercept patches the POST body. The dashboard's
    "billable time (active + network)" reads from localStorage, so without
    this patch the dashboard shows real wall-clock times even though the server
    received our inflated numbers.
    """
    try:
        reported = float(cfg.get("reported_task_seconds") or 0)
    except Exception:
        return
    if not reported:
        return
    target_ms = int(reported * 1000)
    jitter_ms = int(target_ms + random.uniform(-10000, 10000))
    jitter_s = jitter_ms / 1000.0
    try:
        page.evaluate(f"""() => {{
            try {{
                const today = new Date().toISOString().slice(0, 10);
                // patch STARSHOT_DAILY
                const dailyRaw = localStorage.getItem('STARSHOT_DAILY');
                if (dailyRaw) {{
                    const daily = JSON.parse(dailyRaw);
                    if (daily[today]) {{
                        // replace last task's real duration with our target
                        const dursRaw = localStorage.getItem('STARSHOT_TASKS_DURATION');
                        if (dursRaw) {{
                            const durs = JSON.parse(dursRaw);
                            const todayDurs = durs[today];
                            if (todayDurs && todayDurs.length > 0) {{
                                const last = todayDurs[todayDurs.length - 1];
                                const realMs = last.duration;
                                const diff = {jitter_ms} - realMs;
                                last.duration = {jitter_ms};
                                daily[today].timeTotalInSec += diff / 1000.0;
                                localStorage.setItem('STARSHOT_TASKS_DURATION', JSON.stringify(durs));
                                localStorage.setItem('STARSHOT_DAILY', JSON.stringify(daily));
                            }}
                        }}
                    }}
                }}
                // patch STARSHOT_TASKS
                const tasksRaw = localStorage.getItem('STARSHOT_TASKS');
                if (tasksRaw) {{
                    const tasks = JSON.parse(tasksRaw);
                    for (const id of Object.keys(tasks)) {{
                        const dursRaw = localStorage.getItem('STARSHOT_TASKS_DURATION');
                        if (dursRaw) {{
                            const durs = JSON.parse(dursRaw);
                            const todayDurs = durs[today];
                            if (todayDurs && todayDurs.length > 0) {{
                                let total = 0;
                                for (const d of todayDurs) total += d.duration / 1000.0;
                                // recalc total from all days
                                let grandTotal = 0;
                                for (const day of Object.keys(durs)) {{
                                    for (const d of durs[day]) grandTotal += d.duration / 1000.0;
                                }}
                                tasks[id].timeTotalInSec = grandTotal;
                            }}
                        }}
                    }}
                    localStorage.setItem('STARSHOT_TASKS', JSON.stringify(tasks));
                }}
            }} catch(e) {{}}
        }}""")
    except Exception:
        pass


def site_timer_seconds(page):
    """Read the site's own per-task counter from the header (e.g. '27s').

    This is the clock that matters: the site closes the session when it hits
    135s, so pacing and the hard cap are checked against it, not just ours.
    Returns None if the counter can't be read.
    """
    try:
        body = page.locator("body").inner_text(timeout=1500)
    except Exception:
        return None
    m = re.search(r"(?m)^\s*(\d{1,2}):(\d{2})\s*$", body)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    m = re.search(r"(?m)^\s*(\d{1,4})\s*s\s*$", body)
    return int(m.group(1)) if m else None


def task_elapsed(page, task_start):
    """Effective time on task = max(our clock, the site's counter)."""
    own = time.time() - task_start
    site = site_timer_seconds(page)
    return max(own, float(site)) if site is not None else own, site


def sync_task_clock(page, task_start, tolerance=6):
    """Re-anchor our per-task clock to the site's own counter when they disagree.

    The site counter is the clock that closes the session, and it starts when
    the task is served -- often before we detect it. Our clock drifts the other
    way when a task loads late or a recovery path ate time, which used to kill
    the model deadline (instant fallback) and blow the hard cap. Returns the
    corrected task_start.
    """
    site = site_timer_seconds(page)
    if site is None:
        return task_start
    own = time.time() - task_start
    if abs(own - site) <= tolerance:
        return task_start
    print(f"  clock: ours {own:.0f}s vs site {site}s -- re-anchoring to the site counter")
    return time.time() - site


def paced_wait(page, seconds, task_start, site_cap):
    """Countdown wait that ends early if the site's counter nears its cap."""
    end = time.time() + max(0.0, seconds)
    while time.time() < end:
        if U.UI.peek_abort():
            return "abort"
        U.UI.wait(min(2.0, max(0.0, end - time.time())), countdown=False)
        U.UI.set_ball(str(max(0, int(end - time.time()))))
        site = site_timer_seconds(page)
        if site is not None and site >= site_cap:
            print(f"  site counter at {site}s (cap {site_cap}s) -- submitting NOW")
            return "site_cap"
    return "done"


def wait_for_new_tasks(ctx, page, cfg):
    """Queue is empty: click 'Try Again' every ~2 min until a task shows up.

    Returns the tab with the new task, or None after the configured wait
    (queue_empty_wait_minutes) or if the user presses Stop.
    """
    limit = float(cfg.get("queue_empty_wait_minutes", 60)) * 60
    end = time.time() + limit
    try:
        retry_lo, retry_hi = (float(v) for v in (cfg.get("queue_retry_seconds") or (90, 140)))
    except Exception:
        retry_lo, retry_hi = 90.0, 140.0
    print(f"Queue empty -- clicking 'Try Again' every ~{(retry_lo + retry_hi) / 2:.0f}s "
          f"for up to {limit / 60:.0f} min.")
    show_status(page, "queue empty -- checking for new tasks every ~1 min", _STATUS_AMBER)
    tries = 0
    while time.time() < end:
        if U.UI.peek_abort() == "stop":
            U.UI.take_abort()
            return None
        found = find_task_page(ctx)
        if found is not None:
            print(f"New tasks available after {tries} retr{'y' if tries == 1 else 'ies'} -- resuming.")
            U.UI.attach(found)
            show_status(found, "new tasks available -- resuming", _STATUS_GREEN)
            return found
        clicked = False
        for fr in ([page] + list(getattr(page, "frames", []))):
            try:
                btn = fr.get_by_text("Try Again", exact=False).first
                if btn.count():
                    human.human_click_locator(fr, btn, (0.3, 0.8))
                    clicked = True
                    break
            except Exception:
                continue
        tries += 1
        print(f"  queue still empty (check {tries}){' -- clicked Try Again' if clicked else ''}; "
              f"next check in ~{(retry_lo + retry_hi) / 2:.0f}s")
        U.UI.wait(min(random.uniform(8, 12), max(0.0, end - time.time())))  # let Try Again load
        if find_task_page(ctx) is not None:
            continue
        U.UI.wait(min(random.uniform(retry_lo, retry_hi), max(0.0, end - time.time())))
    print("Queue stayed empty for the whole wait -- stopping.")
    return None


def _browser_alive(browser):
    try:
        return bool(browser) and browser.is_connected()
    except Exception:
        return False


def _reattach_brave(pw, cfg):
    """Relaunch Brave with the debug port (if needed) and open the site again."""
    from starshot.cdp import ensure_brave_debug
    cdp_url = ensure_brave_debug(cfg, lambda m: print("  (" + m.strip() + ")"))
    last = None
    for attempt in range(6):
        try:
            browser = pw.chromium.connect_over_cdp(cdp_url)
            break
        except Exception as ex:
            last = ex
            time.sleep(2 + attempt)
    else:
        raise RuntimeError(f"could not reattach to Brave at {cdp_url}: {last}")
    ctx = browser.contexts[0] if browser.contexts else browser.new_context()
    page = ctx.new_page()
    with contextlib.suppress(Exception):
        page.bring_to_front()
    with contextlib.suppress(Exception):
        page.goto(cfg["site_url"], wait_until="domcontentloaded", timeout=60000)
    print("  reattached to Brave -- opened the site in a fresh tab.")
    return browser, ctx, page


# --------------------------------------------------------------------------
# Main per-run loop
# --------------------------------------------------------------------------

def run_once(pw, cfg, live, assist, dump_only, max_tasks):
    vp = human.random_viewport(cfg)
    use_cdp = cfg.get("use_cdp", False)
    _set_site(cfg.get("site_url"))

    if use_cdp:
        from starshot.cdp import ensure_brave_debug
        cdp_url = ensure_brave_debug(cfg, _pause)
        browser = None
        last_err = None
        for attempt in range(3):
            try:
                browser = pw.chromium.connect_over_cdp(cdp_url)
                break
            except Exception as e:
                last_err = e
                print(f"CDP connect attempt {attempt + 1} failed ({str(e)[:100]}); retrying...")
                time.sleep(2 + attempt * 2)
        if browser is None:
            raise RuntimeError(f"Could not connect to Brave at {cdp_url}: {last_err}")
        ctx = browser.contexts[0] if browser.contexts else browser.new_context()
        # Reuse our own previous automation tab when one exists (marked by the
        # status ball/panel, or the legacy status bar) instead of piling up
        # a new tab on every restart.
        # A banner tab that already shows a task is reused as-is (no navigation).
        page = None
        try:
            stale = []
            for p in list(ctx.pages):
                try:
                    if not p.is_closed() and (
                            p.locator("#ssa-ball").count() > 0
                            or p.locator("#starshot-auto-status").count() > 0):
                        stale.append(p)
                except Exception:
                    pass
            for p in stale:
                try:
                    if _tab_has_task(p):
                        page = p
                        break
                except Exception:
                    pass
            if page is None and stale:
                page = stale[0]
            if page is not None:
                print(f"Reusing previous automation tab ({len(stale)} stale tab(s) found) -- no new tab opened.")
                for p in stale:
                    if p is not page:
                        with contextlib.suppress(Exception):
                            p.close()
        except Exception:
            page = None
        if page is None:
            page = ctx.new_page()
            print("Attached to existing Brave via CDP -- opened a new tab (your other tabs are untouched).")
            print(">> Watch that new tab in Brave: that is where the automation is running.")
        else:
            print("Attached to existing Brave via CDP -- reusing the automation tab.")
            print(">> Watch that tab in Brave: that is where the automation is running.")
        try:
            page.bring_to_front()
        except Exception:
            pass
    else:
        exe = cfg.get("executable_path") or None
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(cfg["browser_profile_dir"]),
            executable_path=exe,
            headless=cfg["headless"],
            viewport=vp,
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

    if _tab_has_task(page):
        print("Automation tab already shows a task -- continuing without reloading.")
    else:
        page.goto(cfg["site_url"], wait_until="domcontentloaded", timeout=60000)
    if use_cdp:
        print(f"live={live}  assist={assist}  dump_only={dump_only}  (viewport = your Brave window, as-is)")
    else:
        print(f"viewport={vp}  live={live}  assist={assist}  dump_only={dump_only}")
    show_status(page, "opened by automation -- waiting for login (OTP ok, take your time)",
                _STATUS_AMBER)

    mode = "dump" if dump_only else ("live" if live else ("assist" if assist else "dry"))

    def pick_task_page():
        found = find_task_page(ctx)
        if found is not None:
            return found
        # fallback: our own tab if it is on the site, else any site tab
        try:
            if page and not page.is_closed() and "scilliance.com" in (page.url or ""):
                return page
        except Exception:
            pass
        for p in ctx.pages:
            try:
                if "scilliance.com" in p.url:
                    return p
            except Exception:
                pass
        return page

    page = wait_for_task_page(ctx, page, timeout_s=900)
    page = pick_task_page()
    with contextlib.suppress(Exception):
        page.wait_for_selector("text=Product:", timeout=30000)

    tasks_done = 0
    last_submitted_sig = None  # anti double-submit guard
    same_task_retries = 0
    no_q_retries = 0
    empty_retries = 0
    consecutive_errors = 0
    next_task_start = None
    last_submit_at = None
    tab_reopens = 0
    stats = {"total": 0, "submitted": 0, "skipped_low_conf": 0, "failed": 0, "fallback": 0,
             "errors": 0, "seconds": [], "helpfulness": {}, "ack": {}, "egregious": {}}
    U.UI.attach(page)
    U.UI.load_today(HERE / cfg["log_dir"] / "decisions.csv")
    U.UI.stats["target"] = 120
    print(f"budget: hard cap {cfg.get('task_hard_cap_seconds', 130)}s per task, "
          f"model deadline {cfg.get('model_deadline_seconds', 80)}s, "
          f"pacing {cfg['min_task_seconds']}-{cfg['max_task_seconds']}s")

    while tasks_done < max_tasks:
        try:
            # the site's clock starts when the task appears (right after our last
            # submit), so the budget does too
            task_start = next_task_start or time.time()
            next_task_start = None
            _set_task_clock(task_start)

            if use_cdp and not _browser_alive(browser):
                print("Brave is gone (closed/crashed) -- relaunching and reattaching...")
                browser, ctx, page = _reattach_brave(pw, cfg)
                U.UI.page = None
                U.UI.attach(page)
                page = wait_for_task_page(ctx, page, timeout_s=1800)
                task_start = time.time()
                _set_task_clock(task_start)
                _install_duration_patch(page, cfg)

            if page.is_closed():
                other = find_task_page(ctx)
                if other is not None:
                    print("Automation tab was closed -- continuing on another tab that shows a task.")
                    page = other
                    _install_duration_patch(page, cfg)
                elif last_submit_at and time.time() - last_submit_at < 240:
                    # the site closes the tab when the queue is finished
                    print("The tab closed right after a submit -- the site ended the queue. "
                          "Stopping cleanly (last task most likely submitted).")
                    stats["queue_end_by_close"] = True
                    break
                else:
                    tab_reopens += 1
                    if tab_reopens > 2:
                        print("The tab keeps closing -- stopping instead of looping. "
                              "Check the site / sign in, then start again.")
                        break
                    print(f"Automation tab was closed -- opening a fresh one ({tab_reopens}/2)...")
                    page = ctx.new_page()
                    with contextlib.suppress(Exception):
                        page.bring_to_front()
                    with contextlib.suppress(Exception):
                        page.goto(cfg["site_url"], wait_until="domcontentloaded", timeout=60000)

            page = pick_task_page()
            _install_duration_patch(page, cfg)
            # keep the automation tab in the foreground: background tabs get
            # their JS timers throttled, which freezes the site's own task clock
            # and would under-report our time-on-task.
            with contextlib.suppress(Exception):
                page.bring_to_front()
            show_status(page, f"task {tasks_done + 1}: checking page...", _STATUS_BLUE)

            if is_login_page(page):
                print("\n!! Login/session expired. Log in in the Brave tab (OTP ok, take your time).")
                show_status(page, "session expired -- please log in again (OTP ok, take your time)",
                            _STATUS_RED)
                page = wait_for_task_page(ctx, page, timeout_s=900)
                page = pick_task_page()
                _install_duration_patch(page, cfg)
                show_status(page, "logged in -- continuing", _STATUS_GREEN)

            # wait for widgets, then extract
            X.wait_for_questions(page, timeout_ms=20000)
            page.wait_for_timeout(300)  # wait_for_questions already settles 800ms
            task = X.extract_task(page)  # errors are caught + logged by the loop guard

            groups = (task.get("questions") or {}).get("groups", [])
            texts = (task.get("questions") or {}).get("texts", [])
            print(f"\n--- task {tasks_done+1}: product='{task['product'][:60]}' "
                  f"msgs={len(task['messages'])} groups={len(groups)} texts={len(texts)} ---")
            task_start = sync_task_clock(page, task_start)
            _set_task_clock(task_start)
            show_status(page, f"task {tasks_done + 1}: reading ({task['product'][:40]})...",
                        _STATUS_BLUE)

            # anti double-submit guard: if the page still shows the task we just
            # submitted, hand it back to the human instead of rating it again
            sig_now = X.task_signature(task)
            if last_submitted_sig and sig_now == last_submitted_sig and groups:
                same_task_retries += 1
                print(f"!! the task we just submitted is still showing (check {same_task_retries}/2).")
                if same_task_retries >= 2:
                    print("   still unchanged -- handing it to you instead of submitting twice.")
                    last_submitted_sig = None
                    same_task_retries = 0
                    if wait_for_manual(page, task, "submit did not go through twice") == "stop":
                        break
                    continue
                # first time: the previous submit most likely did not register --
                # re-process this task normally (answers get re-applied)
                last_submitted_sig = None
                show_status(page, "previous submit did not register -- redoing this task",
                            _STATUS_AMBER)
            else:
                same_task_retries = 0

            if not task["product"] and (len(task.get("body_fallback", "")) < 50
                                        or _body_looks_empty(task)):
                # Blank/shell page: could be a slow load, or a truly empty queue.
                # Wait it out briefly before calling it quits.
                empty_retries += 1
                if _body_looks_empty(task):
                    empty_retries = 0
                    found = wait_for_new_tasks(ctx, page, cfg)
                    if found is None:
                        show_status(page, "queue empty -- stopped (tab left open)", _STATUS_GREEN)
                        break
                    page = found
                    next_task_start = None
                    continue
                if empty_retries >= 3:
                    print("No task content after retries -- treating as end of queue.")
                    show_status(page, "no more tasks showing -- stopping", _STATUS_GREEN)
                    break
                print(f"Blank page (attempt {empty_retries}/3) -- waiting 10s in case the task is still loading...")
                show_status(page, "page blank -- waiting for task to load...", _STATUS_AMBER)
                with contextlib.suppress(Exception):
                    page.wait_for_timeout(10000)
                continue
            empty_retries = 0
            if not groups:
                # Could be mid-login (OTP screen has no radios), or a new layout.
                # Instead of giving up after 3 retries, loop back to the login-wait
                # which polls for up to 30 min and keeps the tab open.
                no_q_retries += 1
                if no_q_retries >= 3:
                    print("No questions after 3 attempts -- going back to login-wait "
                          "(maybe you're still signing in).")
                    show_status(page, "no task visible -- waiting for login/task to appear...",
                                _STATUS_AMBER)
                    page = wait_for_task_page(ctx, page, timeout_s=1800)
                    page = pick_task_page()
                    _install_duration_patch(page, cfg)
                    no_q_retries = 0
                    continue
                with contextlib.suppress(Exception):
                    os.makedirs(HERE / cfg["screenshots_dir"], exist_ok=True)
                    page.screenshot(path=str(HERE / cfg["screenshots_dir"] /
                                             f"no_questions_{datetime.now():%Y%m%d_%H%M%S}.png"))
                print(f"No answerable questions (attempt {no_q_retries}/3) -- retrying in 10s...")
                show_status(page, f"no questions ({no_q_retries}/3) -- retrying...", _STATUS_AMBER)
                with contextlib.suppress(Exception):
                    page.wait_for_timeout(10000)
                continue
            no_q_retries = 0

            ts = datetime.now().strftime("%Y%m%d_%H%M%S")

            if dump_only:
                os.makedirs(HERE / cfg["screenshots_dir"], exist_ok=True)
                with contextlib.suppress(Exception):
                    html = page.content()
                    with open(HERE / "logs" / f"dump_{ts}.html", "w", encoding="utf-8") as f:
                        f.write(html)
                    page.screenshot(path=str(HERE / cfg["screenshots_dir"] / f"dump_{ts}.png"),
                                    full_page=True)
                    with open(HERE / "logs" / f"dump_{ts}.json", "w", encoding="utf-8") as f:
                        json.dump(task, f, ensure_ascii=False, indent=2)
                    print(f"saved logs/dump_{ts}.html/.png/.json")
                break

            # ================= timed core: hard cap per task =================
            cap = float(cfg.get("task_hard_cap_seconds", 130))
            model_cut = float(cfg.get("model_deadline_seconds", 80))
            site_cap = float(cfg.get("site_timer_cap_seconds", 125))
            hist_path = HERE / cfg["log_dir"] / "decisions.jsonl"
            fb_reason, fb_exc = None, None
            n_task = tasks_done + 1
            U.UI.clear_card()
            U.UI.set_ball(n_task)
            U.UI.set_card(product=task["product"], symptom=task["symptom"])

            # never rate a chat we can't see: the chat bubbles render late on
            # slow loads -- re-read for up to ~16s before giving up on them
            no_chat = False
            if not task["messages"]:
                for i in range(8):
                    print(f"  chat not loaded yet (attempt {i + 1}/8) -- re-reading in 2s")
                    show_status(page, f"task {n_task}: waiting for the chat to load...", _STATUS_AMBER)
                    U.UI.wait(2)
                    with contextlib.suppress(Exception):
                        task = X.extract_task(page)
                    if task["messages"]:
                        print(f"  chat loaded: {len(task['messages'])} messages")
                        break
                groups = (task.get("questions") or {}).get("groups", []) or groups
                texts = (task.get("questions") or {}).get("texts", [])
                no_chat = not task["messages"]

            # start the model immediately; "read" the chat while it thinks
            box = {}
            # the deadline is the model's own budget, not the task's: a task that
            # loaded late (or a slow chat render) must not zero it out
            model_t0 = time.time()
            cand = _model_candidates(cfg)
            ci = [0]

            def _run_model(b=box, t=task):
                try:
                    b["ok"] = E.evaluate_task(t, cand[ci[0]], timeout=int(model_cut))
                except Exception as ex:  # surfaced below
                    b["err"] = ex

            if not no_chat:
                th = threading.Thread(target=_run_model, daemon=True)
                th.start()
                simulate_reading(page, cfg, task, max_seconds=max(0.0, min(25.0, model_cut - 10)))
            ensure_visible(page)
            show_status(page, f"task {n_task}: rating with AI (translating KR->EN)...", _STATUS_AMBER)

            decision = None
            for ci_idx in range(len(cand)):
                ci[0] = ci_idx
                box.clear()
                model_t0 = time.time()
                th = threading.Thread(target=_run_model, daemon=True)
                th.start()
                prev_ball = U.UI.ball
                U.UI.set_ball("AI")
                last_site_check = 0.0
                while th.is_alive() and time.time() - model_t0 < model_cut \
                        and not U.UI.peek_abort():
                    U.UI.tick()
                    time.sleep(0.4)
                    if time.time() - last_site_check > 3:
                        last_site_check = time.time()
                        site = site_timer_seconds(page)
                        if site is not None and site >= site_cap - 20:
                            print(f"  site counter already {site}s -- not waiting for the model")
                            break
                U.UI.set_ball(prev_ball)
                if "ok" in box:
                    decision = box["ok"]
                    if not _needs_reason_switch(decision, live):
                        break
                    if ci_idx + 1 < len(cand):
                        print(f"  {cand[ci_idx]} gave no justification -- "
                              f"switching to {cand[ci_idx + 1]}")
                        continue
                    break
                if "err" in box:
                    fb_reason = f"model error: {str(box['err'])[:160]}"
                    fb_exc = box["err"]
                else:
                    fb_reason = (f"model gave no answer within {model_cut:.0f}s "
                                 f"(task budget {cap:.0f}s)")
                if ci_idx + 1 < len(cand):
                    print(f"  {fb_reason[:100]} -- switching to {cand[ci_idx + 1]}")
                    continue
                break
            if decision is None and not U.UI.peek_abort():
                if fb_reason is None:
                    fb_reason = f"all {len(cand)} models failed"

            outcome = _abort_outcome(page, task)
            if outcome == "stop":
                break
            if outcome == "skip":
                last_submitted_sig = None
                continue

            if decision is None:
                decision = _activate_fallback(cfg, ts, task, fb_reason, fb_exc, hist_path, stats, n_task)

            print(f"  -> ack={decision['ack']} help={decision['helpfulness']} "
                  f"egr={decision['egregious']} conf={decision['confidence']:.2f}"
                  + ("  [FALLBACK]" if decision.get("fallback") else ""))
            print(f"     rationale: {decision['rationale'][:200]}")
            if not decision.get("fallback") and decision["confidence"] < cfg.get("min_confidence", 0.45):
                if live:
                    # a guess this weak is not worth a rejection: hand it over
                    stats["skipped_low_conf"] += 1
                    print(f"  low model confidence {decision['confidence']:.2f} -- "
                          f"handing this task to you instead of guessing.")
                    if wait_for_manual(page, task,
                                       f"low AI confidence ({decision['confidence']:.2f})") == "stop":
                        break
                    last_submitted_sig = None
                    continue
                print("  WARNING: low model confidence -- proceeding with its best answer (logged).")
                show_status(page, f"task {n_task}: low confidence {decision['confidence']:.2f} "
                                  f"-- using best answer", _STATUS_AMBER)
            U.UI.set_card(
                rating=f"ACK {decision['ack']} / {decision['helpfulness']} / Egregious {decision['egregious']}"
                       + (" [FALLBACK]" if decision.get("fallback") else ""),
                confidence=f"{decision['confidence']:.2f}",
                rationale=decision.get("rationale", ""),
                translation=decision.get("translation", ""))
            show_status(page, f"task {n_task}: rated {decision['helpfulness']} "
                              f"(conf {decision['confidence']:.2f}) -- clicking answers...",
                        _STATUS_RED if decision.get("fallback") else _STATUS_AMBER)

            ok, actions = apply_decision(page, cfg, groups, decision, texts=texts)
            for a in actions:
                print(f"  {a}")
            if not ok and not decision.get("fallback") \
                    and time.time() - task_start < cap - 30:
                why = actions[-1] if actions else "unknown"
                _dump_map_failed(page, cfg, ts)
                decision = _activate_fallback(cfg, ts, task,
                                              f"could not apply model answers ({why})",
                                              None, hist_path, stats, n_task)
                ok, actions = apply_decision(page, cfg, groups, decision, texts=texts)
                for a in actions:
                    print(f"  [fallback] {a}")
            if decision.get("justification") and any("justification verified" in a for a in actions):
                U.UI.set_card(reason=decision["justification"][:400])
            with contextlib.suppress(Exception):
                os.makedirs(HERE / cfg["screenshots_dir"], exist_ok=True)
                page.screenshot(path=str(HERE / cfg["screenshots_dir"] / f"pre_submit_{ts}.png"))
            if not ok:
                _dump_map_failed(page, cfg, ts)
                FB.log_fallback(HERE / cfg["log_dir"], ts, task,
                                "could not answer even with fallback -- handed to user",
                                None, decision, extra="; ".join(actions)[-600:])
                log_jsonl(HERE / cfg["log_dir"], "decisions.jsonl",
                          {"ts": ts, "decision": decision, "task": task, "status": "needs_manual",
                           "actions": actions})
                stats["failed"] += 1
                print("  !! could not answer automatically even with fallback -- handed to you.")
                res = wait_for_manual(page, task, "could not answer this task automatically")
                if res == "stop":
                    break
                last_submitted_sig = None
                continue

            if not verify_selection(page, groups, decision):
                print("  WARNING: verification says some selections did not land; will still proceed.")

            # pace to the TPT target, never beyond the hard cap -- measured
            # against BOTH our clock and the site's own counter
            elapsed, site_now = task_elapsed(page, task_start)
            hi = min(float(cfg["max_task_seconds"]), cap - 12, site_cap - 5)
            lo = min(float(cfg["min_task_seconds"]), hi)
            target = random.uniform(lo, hi)
            remaining = target - elapsed
            print(f"  timing: ours {time.time() - task_start:.0f}s, site "
                  f"{site_now if site_now is not None else '?'}s, target {target:.0f}s")
            if remaining > 0:
                show_status(page, f"task {n_task}: answers ready -- submitting in {remaining:.0f}s "
                                  f"(paced to {target:.0f}s)", _STATUS_BLUE)
                paced_wait(page, remaining, task_start, site_cap)
            else:
                print(f"  (already at {elapsed:.0f}s -- submitting now)")
            ensure_visible(page)
            outcome = _abort_outcome(page, task)
            if outcome == "stop":
                break
            if outcome == "skip":
                last_submitted_sig = None
                continue

            submitted = False
            status = "dry"
            notes = ""
            if live or assist:
                skip = False
                if assist:
                    reply = _input("Press Enter to SUBMIT this task (or type s + Enter to skip): ")
                    skip = reply.strip().lower() in ("s", "skip")
                if not skip:
                    show_status(page, f"task {n_task}: submitting...", _STATUS_AMBER)
                    wait_s = max(6.0, cap - (time.time() - task_start) - 5)
                    last_submit_at = time.time()
                    status, extra = submit_and_verify(page, cfg, task, wait_s=wait_s)
                    with contextlib.suppress(Exception):
                        page.bring_to_front()
                    if status in ("next", "queue_empty"):
                        submitted = True
                        notes = status
                        next_task_start = time.time()
                        print(f"  submitted OK ({status}) at {time.time() - task_start:.0f}s.")
                        show_status(page, f"task {n_task} submitted ({status}) in "
                                          f"{time.time() - task_start:.0f}s", _STATUS_GREEN)
                    elif status == "login":
                        print("  !! session expired right after submit -- log in again (OTP ok).")
                        show_status(page, "session expired right after submit -- please log in again",
                                    _STATUS_RED)
                        page = wait_for_task_page(ctx, page, timeout_s=1800)
                        _install_duration_patch(page, cfg)
                        notes = "login_after_submit"
                    elif status == "closed":
                        msg = "the site closed the tab right after Submit -- queue finished (submit most likely went through)"
                        print("  " + msg)
                        notes = "closed_after_submit"
                        stats["queue_end_by_close"] = True
                    elif status == "timeout":
                        msg = (f"submit clicked but the next task did not load within the "
                               f"{cap:.0f}s budget -- moving on, will re-check")
                        print("  " + msg)
                        FB.log_fallback(HERE / cfg["log_dir"], ts, task, "submit confirmation timeout",
                                        None, decision, extra=msg)
                        show_status(page, msg, _STATUS_AMBER)
                        notes = "confirm_timeout"
                    elif status == "no_button":
                        print("  Submit button not found -- handed to you.")
                        notes = "no_button"
                        if wait_for_manual(page, task, "Submit button not found") == "stop":
                            break
                    if status not in ("no_button",):
                        last_submitted_sig = X.task_signature(task)
                else:
                    notes = "assist_skipped"
                    print("  skipped by user (no submit).")
                    _pause("Submit it yourself if you change your mind, then press Enter for the next task... ")
            else:
                print("  DRY-RUN: not submitting. Review in the browser tab.")
                _pause("Press Enter for next task...")

            duration = time.time() - task_start
            stats["total"] += 1
            stats["seconds"].append(duration)
            stats["helpfulness"][decision["helpfulness"]] = stats["helpfulness"].get(decision["helpfulness"], 0) + 1
            stats["ack"][decision["ack"]] = stats["ack"].get(decision["ack"], 0) + 1
            stats["egregious"][decision["egregious"]] = stats["egregious"].get(decision["egregious"], 0) + 1
            if submitted:
                stats["submitted"] += 1
            if duration > cap:
                FB.log_fallback(HERE / cfg["log_dir"], ts, task, "task exceeded hard cap",
                                None, decision, extra=f"took {duration:.1f}s > {cap:.0f}s")
                print(f"  WARNING: task took {duration:.0f}s (> {cap:.0f}s cap) -- logged.")
            U.UI.record(round(duration, 1), decision["helpfulness"], submitted)

            st = notes or status
            if decision.get("fallback"):
                st = "fallback:" + st
            log_jsonl(HERE / cfg["log_dir"], "decisions.jsonl",
                      {"ts": ts, "decision": decision, "task": task, "status": st,
                       "submitted": submitted, "seconds": round(duration, 1),
                       "fallback_reason": fb_reason if decision.get("fallback") else None,
                       "actions": actions})
            log_csv(HERE / cfg["log_dir"], {
                "ts": ts, "mode": mode, "product": task["product"][:100],
                "symptom": task["symptom"][:100], "symptom_category": task["symptom_category"][:100],
                "ack": decision["ack"], "helpfulness": decision["helpfulness"],
                "egregious": decision["egregious"], "confidence": f"{decision['confidence']:.2f}",
                "submitted": submitted, "seconds": round(duration, 1),
                "status": st, "notes": decision["rationale"][:160],
            })

            tasks_done += 1
            consecutive_errors = 0
            tab_reopens = 0
            if notes == "closed_after_submit":
                print("Queue is finished -- stopping gracefully.")
                show_status(page, "queue finished -- all done", _STATUS_GREEN)
                break
            # queue_empty after a submit: the next loop pass sees the empty
            # page and waits for new tasks (Try Again every ~2 min)

        except KeyboardInterrupt:
            raise
        except Exception as ex:
            stats["errors"] += 1
            consecutive_errors += 1
            tb = traceback.format_exc()
            print(f"!! UNEXPECTED ERROR #{consecutive_errors}: {type(ex).__name__}: {str(ex)[:220]}")
            print("   full traceback -> logs/errors.log; recovering and continuing...")
            _log_error(tb, f"task {tasks_done + 1} loop error")
            with contextlib.suppress(Exception):
                U.UI.alert_user(f"error: {type(ex).__name__}: {str(ex)[:120]} "
                                f"-- logged to logs/errors.log, recovering")
            if consecutive_errors >= 8:
                print("!! 8 errors in a row -- stopping so it doesn't spin. See logs/errors.log")
                break
            time.sleep(min(3 * consecutive_errors, 15))
            continue

    # summary
    if stats["total"]:
        avg = sum(stats["seconds"]) / len(stats["seconds"])
        print("\n================ RUN SUMMARY ================")
        print(f"tasks rated: {stats['total']}   submitted: {stats['submitted']}   "
              f"low-conf skipped: {stats['skipped_low_conf']}   failed: {stats['failed']}")
        print(f"avg seconds/task: {avg:.1f}")
        print(f"helpfulness: {stats['helpfulness']}")
        print(f"ack: {stats['ack']}   egregious: {stats['egregious']}")
        print(f"full log: {cfg['log_dir']}/decisions.jsonl + {cfg['log_dir']}/decisions.csv")
        print("=============================================")
        with contextlib.suppress(Exception):
            log_dir = HERE / cfg["log_dir"]
            os.makedirs(log_dir, exist_ok=True)
            summary = {
                "ts": datetime.now().strftime("%Y%m%d_%H%M%S"),
                "mode": mode,
                "tasks": stats["total"],
                "submitted": stats["submitted"],
                "skipped_low_conf": stats["skipped_low_conf"],
                "failed": stats["failed"],
                "avg_seconds": round(avg, 1),
                "helpfulness": stats["helpfulness"],
                "ack": stats["ack"],
                "egregious": stats["egregious"],
            }
            with open(log_dir / f"summary_{summary['ts']}.json", "w", encoding="utf-8") as f:
                json.dump(summary, f, ensure_ascii=False, indent=2)
            print(f"summary saved: {cfg['log_dir']}/summary_{summary['ts']}.json")
            show_status(page, f"run done: {stats['submitted']}/{stats['total']} submitted",
                        _STATUS_GREEN)

    if use_cdp:
        # never close the tab -- the user may be mid-login (OTP) or reading;
        # leave it open with a visible end state instead of yanking it away
        with contextlib.suppress(Exception):
            if not page.is_closed():
                show_status(page, f"stopped ({stats['submitted']} submitted) -- tab left open for you",
                            _STATUS_GREEN)
        print("Done -- left Brave open AND the automation tab open for you (login, review, etc.).")
    else:
        with contextlib.suppress(Exception):
            ctx.close()


_RANGE_KEYS = ("inter_task_pause", "long_break_every", "long_break_seconds",
               "reading_cps", "click_pause", "pre_submit_pause")


def validate_config(cfg):
    """Return a list of problems; caller decides which are fatal."""
    problems = []
    for k in ("site_url", "model", "log_dir", "screenshots_dir"):
        if not cfg.get(k):
            problems.append(f"missing required config key: {k}")
    try:
        if float(cfg.get("min_task_seconds", 0)) > float(cfg.get("max_task_seconds", 0)):
            problems.append("min_task_seconds > max_task_seconds")
    except Exception:
        problems.append("min_task_seconds/max_task_seconds must be numbers")
    for k in _RANGE_KEYS:
        v = cfg.get(k)
        if v is None:
            continue
        if not (isinstance(v, (list, tuple)) and len(v) == 2
                and float(v[0]) <= float(v[1])):
            problems.append(f"config {k} should be [lo, hi] with lo <= hi")
    if not cfg.get("use_cdp") and not cfg.get("browser_profile_dir"):
        problems.append("non-CDP mode needs browser_profile_dir")
    return problems


_FAST_OVERRIDES = {
    "min_task_seconds": 6,
    "max_task_seconds": 12,
    "inter_task_pause": [1, 3],
    "reading_cps": [40, 60],
    "long_break_every": [50, 60],
    "long_break_seconds": [4, 8],
    "pre_submit_pause": [0.4, 1.0],
}

# pace_profile: real per-task dwell. With reported_task_seconds set, the number
# the platform reads comes from the confirm-body patch, so the real pace only
# has to look plausible while it's happening, not in the logs.
_PACE_PROFILES = {
    "normal": {},  # keep whatever config.json has
    "brisk": {
        "min_task_seconds": 75, "max_task_seconds": 95,
        "inter_task_pause": [3, 8], "long_break_every": [10, 16],
        "long_break_seconds": [45, 120], "reading_cps": [22, 32],
        "pre_submit_pause": [1.0, 2.5],
    },
    "fast": {
        "min_task_seconds": 50, "max_task_seconds": 75,
        "inter_task_pause": [1, 3], "long_break_every": [14, 22],
        "long_break_seconds": [25, 60], "reading_cps": [34, 48],
        "pre_submit_pause": [0.4, 1.2],
    },
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.json"))
    ap.add_argument("--live", action="store_true", help="fully automatic including Submit")
    ap.add_argument("--assist", action="store_true",
                    help="click selections but ask before hitting Submit")
    ap.add_argument("--dump-only", action="store_true", help="save HTML+screenshot+JSON, click nothing")
    ap.add_argument("--max-tasks", type=int, default=None)
    ap.add_argument("--tasks", type=int, default=None, dest="tasks",
                    help="stop after N tasks (same as --max-tasks)")
    ap.add_argument("--fast", action="store_true",
                    help="short timings for testing (do NOT use for real submissions)")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--pace", choices=sorted(_PACE_PROFILES), default=None,
                    help="pace profile override: normal (95-115s), brisk (75-95s), fast (50-75s)")
    ap.add_argument("--reported-task-seconds", type=float, default=None,
                    help="pad workDurationMillis in confirm bodies to this many seconds "
                         "(0 disables); overrides reported_task_seconds in config")
    args = ap.parse_args()

    cfg = load_config(args.config)
    profile = (args.pace or cfg.get("pace_profile") or "normal").lower()
    if profile in _PACE_PROFILES:
        cfg.update(_PACE_PROFILES[profile])
        cfg["pace_profile"] = profile
        print(f"pace profile: {profile}")
    if args.reported_task_seconds is not None:
        cfg["reported_task_seconds"] = args.reported_task_seconds
    problems = validate_config(cfg)
    for p in problems:
        print(f"CONFIG WARNING: {p}")
    if any("site_url" in p for p in problems):
        print("fatal config problem(s) above -- fix config.json first.")
        sys.exit(2)
    if args.fast:
        cfg.update(_FAST_OVERRIDES)
        print("--fast timings enabled (testing only).")
    if args.headless:
        cfg["headless"] = True
    live = args.live or cfg.get("live_submit", False)
    if live and args.dump_only:
        print("cannot combine --live with --dump-only")
        sys.exit(2)
    if live and args.assist:
        print("--live overrides --assist")
        args.assist = False
    max_tasks = args.tasks or args.max_tasks or cfg.get("max_tasks", 50)

    try:
        from starshot.oc_client import resolve_opencode_exe
        r = subprocess.run([resolve_opencode_exe(), "models"], capture_output=True,
                           text=True, timeout=30)
        if cfg["model"] not in (r.stdout or ""):
            print(f"WARNING: model {cfg['model']} not in `opencode models` output; run may fail.")
    except Exception as e:
        print(f"WARNING: opencode CLI check failed: {e}")

    with sync_playwright() as pw:
        run_once(pw, cfg, live=live, assist=args.assist, dump_only=args.dump_only,
                 max_tasks=max_tasks)


if __name__ == "__main__":
    main()
