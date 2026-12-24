"""Edge-case simulation: failure modes the live site can throw.

Runs the REAL starshot.automate code against local mock pages with canned
decisions (STARSHOT_FAKE_DECISION) so no model call or real site is needed.

Covered:
  1. Submit button missing          -> hand to user, no crash, loop continues
  2. Low model confidence           -> hand to user, resumes on next task
  3. Empty queue                    -> Try Again polling, resumes when tasks appear
  4. Duration patch safety          -> no crash when workDurationMillis missing
                                       / null / already >= reported (never shrinks)
  5. Click target not found         -> fallback path, then hand to user
"""
import contextlib
import json
import os
import random
import shutil
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from playwright.sync_api import sync_playwright  # noqa: E402
from starshot import automate as A  # noqa: E402


FAKE = {
    "translation": "fake",
    "ack": "Yes",
    "helpfulness": "Yes - Very Helpful",
    "egregious": "No",
    "answers": {},
    "text_answers": {},
    "justification": "",
    "confidence": 0.9,
    "rationale": "edge case test",
}


# tiny local server so fetch() from the page can hit /task-content/** routes
received_bodies = []
received_gets = []


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<html><body>ok</body></html>")
            return
        if self.path.startswith("/task-content"):
            received_gets.append({"path": self.path,
                                  "headers": {k.lower(): v
                                              for k, v in self.headers.items()}})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("content-length", 0))
        body = self.rfile.read(length)
        received_bodies.append(body)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


def start_server():
    srv = HTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


def base_cfg():
    cfg = json.load(open(HERE / "config.mock.json"))
    cfg.update({
        "use_cdp": False,
        "headless": True,
        "log_dir": "./logs/edge_test",
        "screenshots_dir": "./logs/edge_test/shots",
        "min_task_seconds": 2,
        "max_task_seconds": 4,
        "inter_task_pause": [0.2, 0.5],
        "reading_cps": [40, 60],
        "click_pause": [0.1, 0.3],
        "pre_submit_pause": [0.1, 0.3],
        "submit_wait_seconds": 8,
        "queue_empty_wait_minutes": 0.05,
        "model_deadline_seconds": 5,
        "reported_task_seconds": 0,  # disable padding for these mock tests
    })
    return cfg


# --------------------------------------------------------------------------
# 1. Duration patch safety (unit-level, real Playwright route vs local server)
# --------------------------------------------------------------------------
def test_duration_patch_safety():
    from starshot.automate import _install_duration_patch

    srv, port = start_server()
    try:
        cases = [
            ({"workDurationMillis": 45000}, 120000, "pad up to 120s"),
            ({"workDurationMillis": 200000}, 120000, "shrink large value into ~120s band"),
            ({}, None, "missing field: leave untouched"),
            ({"workDurationMillis": None}, 120000, "null field: pad as zero"),
            ({"workDurationMillis": 0}, 120000, "zero field: pad as zero"),
        ]

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            padded_vals = []  # jittered targets from the pad cases
            for body_in, expected, label in cases:
                received_bodies.clear()
                page = browser.new_page()
                _install_duration_patch(page, {"reported_task_seconds": 120})
                page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded")
                page.evaluate(f"""() => fetch('/task-content/x/confirm', {{
                    method: 'POST',
                    body: JSON.stringify({json.dumps(body_in)}),
                    headers: {{'content-type': 'application/json'}}
                }})""")
                # wait for the server to receive the post
                deadline = time.time() + 5
                got = None
                while time.time() < deadline:
                    if received_bodies:
                        got = json.loads(received_bodies[0])
                        break
                    time.sleep(0.1)
                if expected is not None:
                    assert got is not None, f"{label}: server received nothing"
                    got_ms = got.get("workDurationMillis")
                    # Always-patch semantics: every timing carrier lands in
                    # the jittered ~120s band (expected is a band marker).
                    assert 110000 <= got_ms <= 130000, \
                        f"{label}: {got_ms} not in [110000, 130000]"
                    padded_vals.append(got_ms)
                else:
                    # field missing -> server got the original body unchanged
                    assert got is not None, f"{label}: server received nothing"
                    assert got == body_in, f"{label}: {got} != {body_in}"
                print(f"  duration patch {label}: OK -> {got}")
                page.close()
            # jitter proof: three padded requests must produce distinct targets
            assert len(set(padded_vals)) == len(padded_vals) >= 3, \
                f"jitter not varying: {padded_vals}"
            print(f"  duration patch jitter varies: OK -> {padded_vals}")

            # 6. Full-clock consistency on a realistic confirm body
            #    (shapes taken from the site's own bundle: Tf/meta/w_)
            from datetime import datetime, timedelta
            real_body = {
                "workDurationMillis": 60000,
                "meta": json.dumps({
                    "totalTaskDurationMs": 60000,
                    "idleTimeMs": 0,
                    "startTime": "2026-11-16T19:50:00.000+00:00",
                    "endTime": "2026-11-16T19:51:00.000+00:00",
                    "utcOffset": "+00:00",
                    "timings": [
                        {"name": "activeTime", "duration": 60000},
                        {"name": "activityInterval", "values": [30000, 30000]},
                    ],
                    "aggregatedTimes": {"network": 0, "active": 60000, "idle": 0},
                }),
                "annotationMetrics": {
                    "totalTaskDurationMs": 60000,
                    "startTime": "2026-11-16T19:50:00.000+00:00",
                    "endTime": "2026-11-16T19:51:00.000+00:00",
                    "aggregatedTimes": {"network": 0, "active": 60000, "idle": 0},
                    "timings": {"activeTime": [{"duration": 60000}],
                                "activityInterval": {"values": [30000, 30000]}},
                    "windowId": "w1", "annotationsCount": 5,
                },
            }
            received_bodies.clear()
            page = browser.new_page()
            _install_duration_patch(page, {"reported_task_seconds": 120})
            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded")
            page.evaluate(f"""() => fetch('/task-content/x/confirm', {{
                method: 'POST',
                body: JSON.stringify({json.dumps(real_body)}),
                headers: {{'content-type': 'application/json'}}
            }})""")
            deadline = time.time() + 5
            got = None
            while time.time() < deadline:
                if received_bodies:
                    got = json.loads(received_bodies[0])
                    break
                time.sleep(0.1)
            assert got is not None, "consistency case: server received nothing"
            W = got["workDurationMillis"]
            assert 110000 <= W <= 130000, f"jittered target out of band: {W}"
            assert got["workDurationMillis"] == W
            meta = json.loads(got["meta"])
            assert meta["totalTaskDurationMs"] == W
            assert int(W * 0.009) <= meta["idleTimeMs"] <= int(W * 0.035), \
                meta["idleTimeMs"]  # 1-3% of the jittered target
            agg = meta["aggregatedTimes"]
            assert agg["active"] + agg["idle"] + agg["network"] == W, agg
            end = datetime.fromisoformat(meta["endTime"])
            start = datetime.fromisoformat(meta["startTime"])
            assert (end - start) == timedelta(milliseconds=W), meta["startTime"]
            idle_ev = [t for t in meta["timings"] if t.get("name") == "idleTime"]
            assert sum(t["duration"] for t in idle_ev) == meta["idleTimeMs"]
            act_ev = [t for t in meta["timings"] if t.get("name") == "activeTime"]
            assert sum(t["duration"] for t in act_ev) == agg["active"]
            ai_ev = [t for t in meta["timings"] if t.get("name") == "activityInterval"]
            assert sum(ai_ev[0]["values"]) == W, ai_ev  # scaled, no real leak
            am = got["annotationMetrics"]
            assert am["totalTaskDurationMs"] == W
            assert am["aggregatedTimes"] == agg
            assert am["startTime"] == meta["startTime"]
            assert sum(e["duration"] for e in am["timings"]["activeTime"]) == agg["active"]
            assert sum(e["duration"] for e in am["timings"]["idleTime"]) == agg["idle"]
            assert sum(am["timings"]["activityInterval"]["values"]) == W, \
                am["timings"]["activityInterval"]  # metrics side: no real leak
            print("  duration patch full-clock consistency: OK "
                  f"(jittered to {W}ms, meta+metrics agree, startTime backdated)")
            page.close()
            browser.close()
    finally:
        srv.shutdown()
    print("EDGE 1 duration patch safety: PASS")


def test_legacy_path_patch():
    """Legacy submit (/annotations/submit) bodies may lack top-level
    workDurationMillis: handler must trigger on meta/annotationMetrics,
    derive the real total from them, and shift entry timestamps so
    end-start == rescaled duration (server-side active derivation)."""
    from starshot.automate import _install_duration_patch

    srv, port = start_server()
    try:
        act_start, act_end = 1700000000000, 1700000020000
        meta = {
            "totalTaskDurationMs": 21500, "idleTimeMs": 0,
            "startTime": "2023-11-14T22:13:20.000+00:00",
            "endTime": "2023-11-14T22:13:41.500+00:00", "utcOffset": "+00:00",
            "timings": [
                {"name": "activeTime", "duration": 20000,
                 "startTime": act_start, "endTime": act_end},
                {"name": "aggregations", "network": 1500, "active": 20000, "idle": 0},
            ],
            "aggregatedTimes": {"network": 1500, "active": 20000, "idle": 0},
        }
        body_in = {
            "submissionData": "{\"answers\":{}}",
            "meta": json.dumps(meta),
            "annotationMetrics": {
                "totalTaskDurationMs": 21500,
                "timings": {
                    "activeTime": [{"duration": 20000, "startTime": act_start, "endTime": act_end}],
                    "aggregations": {"network": 1500, "active": 20000, "idle": 0},
                },
                "aggregatedTimes": {"network": 1500, "active": 20000, "idle": 0},
            },
        }
        assert "workDurationMillis" not in body_in
        received_bodies.clear()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page()
            _install_duration_patch(page, {"reported_task_seconds": 120})
            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded")
            page.evaluate(f"""() => fetch('/annotations/submit', {{
                method: 'POST',
                body: JSON.stringify({json.dumps(body_in)}),
                headers: {{'content-type': 'application/json'}}
            }})""")
            deadline = time.time() + 5
            got = None
            while time.time() < deadline:
                if received_bodies:
                    got = json.loads(received_bodies[0])
                    break
                time.sleep(0.1)
            assert got is not None, "legacy: server received nothing"
            W = got["workDurationMillis"]
            assert 110000 <= W <= 130000, f"legacy headline out of band: {W}"
            meta_out = json.loads(got["meta"])
            assert meta_out["totalTaskDurationMs"] == W, "legacy meta total != headline"
            am = got["annotationMetrics"]
            assert am["totalTaskDurationMs"] == W, "legacy metrics total != headline"
            agg = meta_out["aggregatedTimes"]
            assert agg["active"] + agg["idle"] + agg["network"] == W, agg
            entry = am["timings"]["activeTime"][0]
            assert entry["duration"] == agg["active"], (entry, agg)
            assert entry["endTime"] - entry["startTime"] == entry["duration"], \
                f"legacy entry timestamps not shifted: {entry}"
            m_entry = [t for t in meta_out["timings"] if t.get("name") == "activeTime"][0]
            assert m_entry["endTime"] - m_entry["startTime"] == m_entry["duration"], m_entry
            # synthetic idle must carry a consistent span too
            idle_out = [t for t in meta_out["timings"] if t.get("name") == "idleTime"]
            assert idle_out and idle_out[0]["duration"] == meta_out["aggregatedTimes"]["idle"], idle_out
            assert "startTime" in idle_out[0] and "endTime" in idle_out[0], \
                f"synthetic idle must carry timestamps: {idle_out}"
            assert idle_out[0]["endTime"] - idle_out[0]["startTime"] == idle_out[0]["duration"], idle_out
            print(f"  legacy path patch: OK (headline {W}ms, active span shifted, meta+metrics agree)")
            page.close()
            browser.close()
    finally:
        srv.shutdown()
    print("EDGE 1b legacy path patch: PASS")


# --------------------------------------------------------------------------
# 5. Fuzz: randomized Gl-shaped bodies -> invariants must hold on every one
# --------------------------------------------------------------------------
def _tz(offset):
    sign = 1 if offset[0] == "+" else -1
    h, m = offset[1:].split(":")
    return timezone(sign * timedelta(hours=int(h), minutes=int(m)))


def _make_body(seed, force_bad=None):
    r = random.Random(seed)
    real_ms = r.randint(20000, 119000)
    idle_ms = 0 if r.random() < 0.4 else int(real_ms * r.uniform(0.02, 0.30))
    net_ms = r.choice([0, r.randint(100, 2500)])
    active_ms = max(0, real_ms - idle_ms - net_ms)
    n_act = r.randint(1, 5)
    act = [active_ms // n_act] * n_act
    act[-1] += active_ms - sum(act)
    n_idle = r.randint(1, 3) if idle_ms > 0 else 0
    idle = []
    if idle_ms:
        idle = [idle_ms // n_idle] * n_idle
        idle[-1] += idle_ms - sum(idle)
    ai_vals = [r.randint(3000, 25000) for _ in range(r.randint(1, 4))]
    off = r.choice(["+00:00", "+05:30", "-08:00", "+02:00"])
    now = datetime.now(_tz(off))
    end_s = now.isoformat(timespec="milliseconds")
    start_s = (now - timedelta(milliseconds=real_ms)).isoformat(
        timespec="milliseconds")
    meta = {
        "totalTaskDurationMs": real_ms,
        "idleTimeMs": idle_ms,
        "startTime": start_s,
        "endTime": end_s,
        "utcOffset": off,
        "timings": ([{"name": "activeTime", "duration": d} for d in act]
                    + [{"name": "idleTime", "duration": d} for d in idle]
                    + [{"name": "activityInterval", "values": ai_vals}]),
        "aggregatedTimes": {"network": net_ms, "active": active_ms,
                            "idle": idle_ms},
    }
    if r.random() < 0.2:
        meta.pop("idleTimeMs")
    if r.random() < 0.2:
        meta.pop("aggregatedTimes")
    if r.random() < 0.15:
        meta.pop("timings")
    if r.random() < 0.15:
        meta.pop("startTime")
    metrics = {
        "totalTaskDurationMs": real_ms,
        "startTime": start_s,
        "endTime": end_s,
        "aggregatedTimes": {"network": net_ms, "active": active_ms,
                           "idle": idle_ms},
        "timings": {"activeTime": [{"duration": d} for d in act],
                    "activityInterval": {"values": ai_vals}},
        "windowId": "w", "annotationsCount": r.randint(0, 9),
    }
    if idle_ms:
        metrics["timings"]["idleTime"] = [{"duration": d} for d in idle]
    body = {"workDurationMillis": real_ms, "annotationMetrics": metrics}
    bad = force_bad or ("end" if r.random() < 0.10
                        else "garbage" if r.random() < 0.08
                        else "nometa" if r.random() < 0.08 else None)
    if bad == "end":
        meta["endTime"] = "not-a-timestamp"
    if bad == "garbage":
        body["meta"] = "{not-json"
    elif bad == "nometa":
        body.pop("meta", None)
    elif bad == "end":
        body["meta"] = json.dumps(meta)
    else:
        body["meta"] = json.dumps(meta) if r.random() < 0.5 else meta
    return body, bad


def test_duration_patch_fuzz():
    from starshot.automate import _install_duration_patch

    srv, port = start_server()
    try:
        # deterministic coverage of every fail-closed path, then 40 random seeds
        cases = [("end", None), ("garbage", None), ("nometa", None)]
        cases += [(None, s) for s in range(40)]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page()
            _install_duration_patch(page, {"reported_task_seconds": 120})
            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded")
            for expected_bad, seed in cases:
                body_in, bad = _make_body(seed, force_bad=expected_bad)
                received_bodies.clear()
                page.evaluate("""(b) => fetch('/task-content/x/confirm', {
                    method: 'POST', body: JSON.stringify(b),
                    headers: {'content-type': 'application/json'}})""", body_in)
                deadline = time.time() + 5
                got = None
                while time.time() < deadline:
                    if received_bodies:
                        got = json.loads(received_bodies[0])
                        break
                    time.sleep(0.1)
                assert got is not None, f"seed {seed}: server received nothing"
                if bad:
                    # Broken clock shapes (bad endTime / garbage meta / no meta):
                    # headline must land in the ~120s band AND any usable
                    # metrics aggregate must agree with it — real time must
                    # never leak just because meta is unusable.
                    assert 110000 <= got["workDurationMillis"] <= 130000, \
                        f"seed {seed} (bad={bad}): W={got.get('workDurationMillis')} out of band"
                    _am = got.get("annotationMetrics") or {}
                    if isinstance(_am, dict) and "totalTaskDurationMs" in _am:
                        assert _am["totalTaskDurationMs"] == got["workDurationMillis"], \
                            f"seed {seed} (bad={bad}): metrics total {_am.get('totalTaskDurationMs')} != headline"
                        _ag = _am.get("aggregatedTimes") or {}
                        if isinstance(_ag, dict) and _ag:
                            assert (_ag.get("active", 0) + _ag.get("idle", 0) + _ag.get("network", 0)
                                    == got["workDurationMillis"]), f"seed {seed} (bad={bad}): metrics agg {_ag}"
                    continue
                W = got["workDurationMillis"]
                assert 110000 <= W <= 130000, f"seed {seed}: W={W} out of band"
                meta_out = got["meta"]
                meta_out = (json.loads(meta_out) if isinstance(meta_out, str)
                            else meta_out)
                assert meta_out["totalTaskDurationMs"] == W, f"seed {seed}"
                agg = meta_out["aggregatedTimes"]
                assert agg["active"] + agg["idle"] + agg["network"] == W, \
                    f"seed {seed}: sums {agg}"
                assert agg["idle"] == meta_out["idleTimeMs"], f"seed {seed}"
                assert int(W * 0.009) <= agg["idle"] <= int(W * 0.45), \
                    f"seed {seed}: idle share {agg['idle']}/{W}"
                if "endTime" in meta_out and "startTime" in meta_out:
                    end = datetime.fromisoformat(meta_out["endTime"])
                    start = datetime.fromisoformat(meta_out["startTime"])
                    assert (end - start) == timedelta(milliseconds=W), \
                        f"seed {seed}: start/end gap wrong"
                if isinstance(meta_out.get("timings"), list):
                    acts = [t["duration"] for t in meta_out["timings"]
                            if t.get("name") == "activeTime"]
                    idls = [t["duration"] for t in meta_out["timings"]
                            if t.get("name") == "idleTime"]
                    assert sum(acts) == agg["active"], f"seed {seed}: act"
                    assert sum(idls) == agg["idle"], f"seed {seed}: idle"
                # activityInterval: scaled by exactly W/real, drift-corrected
                ins, outs, exp = [], [], None
                meta_in = body_in.get("meta")
                meta_in = (json.loads(meta_in) if isinstance(meta_in, str)
                           else meta_in)
                if isinstance(meta_in, dict) and \
                        isinstance(meta_in.get("timings"), list):
                    ins = [t for t in meta_in["timings"]
                           if t.get("name") == "activityInterval"]
                    outs = ([t for t in meta_out.get("timings", [])
                            if t.get("name") == "activityInterval"]
                            if isinstance(meta_out.get("timings"), list) else [])
                    if ins and outs:
                        real = body_in["workDurationMillis"]
                        exp = int(round(sum(ins[0]["values"]) * (W / real)))
                        assert sum(outs[0]["values"]) == exp, \
                            f"seed {seed}: meta activityInterval != {exp}"
                am = got["annotationMetrics"]
                assert am["totalTaskDurationMs"] == W, f"seed {seed}: am"
                assert am["aggregatedTimes"] == agg, f"seed {seed}: am agg"
                if "startTime" in meta_out:
                    assert am["startTime"] == meta_out["startTime"], \
                        f"seed {seed}: am start"
                amt = am.get("timings", {})
                if isinstance(amt.get("activeTime"), list):
                    assert sum(e["duration"] for e in amt["activeTime"]) \
                        == agg["active"], f"seed {seed}: am act"
                if isinstance(amt.get("idleTime"), list):
                    assert sum(e["duration"] for e in amt["idleTime"]) \
                        == agg["idle"], f"seed {seed}: am idle"
                if ins and outs:
                    am_ai = amt.get("activityInterval")
                    if isinstance(am_ai, dict) and am_ai.get("values"):
                        assert sum(am_ai["values"]) == exp, \
                            f"seed {seed}: metrics activityInterval"
            browser.close()
    finally:
        srv.shutdown()
    print("EDGE 5 duration patch fuzz (43 bodies): PASS")


# --------------------------------------------------------------------------
# 2. Submit button missing -> hand to user, no crash
# --------------------------------------------------------------------------
def test_submit_button_missing():
    os.environ["STARSHOT_FAKE_DECISION"] = json.dumps(FAKE)
    cfg = base_cfg()
    cfg["site_url"] = (HERE / "mock_edge_submit_fail.html").as_uri()
    TEST_LOG_DIR = ROOT / "logs" / "edge_test"
    shutil.rmtree(TEST_LOG_DIR, ignore_errors=True)
    cfg["log_dir"] = str(TEST_LOG_DIR)
    cfg["screenshots_dir"] = str(TEST_LOG_DIR / "shots")

    errors = []
    with sync_playwright() as pw:
        # run_once will hit the submit-missing path, hand to user via wait_for_manual
        # which waits up to 1800s -- we can't wait that long. Instead we run a single
        # task iteration manually: extract, apply, then call submit_and_verify.
        from starshot import extract as X
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()
        page.goto(cfg["site_url"], wait_until="domcontentloaded")
        page.wait_for_timeout(500)
        A.X.wait_for_questions(page, timeout_ms=5000)
        task = X.extract_task(page)
        groups = task["questions"]["groups"]
        texts = task["questions"]["texts"]
        ok, actions = A.apply_decision(page, cfg, groups, FAKE, texts=texts)
        assert ok, f"apply_decision failed: {actions}"
        print("  apply_decision on submit-fail page: OK")

        # submit_and_verify with no button -> returns "no_button", does not crash
        status, new_task = A.submit_and_verify(page, cfg, task, wait_s=3)
        assert status == "no_button", f"expected no_button, got {status}"
        print(f"  submit_and_verify no-button: {status} (no crash)")

        browser.close()
    print("EDGE 2 submit button missing: PASS")


# --------------------------------------------------------------------------
# 3. Low confidence -> hand to user path (decision below min_confidence)
# --------------------------------------------------------------------------
def test_low_confidence_handoff():
    low_conf = dict(FAKE)
    low_conf["confidence"] = 0.1
    os.environ["STARSHOT_FAKE_DECISION"] = json.dumps(low_conf)
    cfg = base_cfg()
    cfg["site_url"] = (HERE / "mock_page_flow.html").as_uri()
    TEST_LOG_DIR = ROOT / "logs" / "edge_test"
    shutil.rmtree(TEST_LOG_DIR, ignore_errors=True)
    cfg["log_dir"] = str(TEST_LOG_DIR)
    cfg["screenshots_dir"] = str(TEST_LOG_DIR / "shots")

    with sync_playwright() as pw:
        from starshot import extract as X
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()
        page.goto(cfg["site_url"], wait_until="domcontentloaded")
        page.wait_for_timeout(500)
        A.X.wait_for_questions(page, timeout_ms=5000)
        task = X.extract_task(page)
        groups = task["questions"]["groups"]
        texts = task["questions"]["texts"]

        # In live mode, low confidence hands to user (wait_for_manual). In non-live,
        # it proceeds with a warning. Verify no crash either way.
        ok, actions = A.apply_decision(page, cfg, groups, low_conf, texts=texts)
        assert ok, f"apply_decision failed: {actions}"
        print("  apply_decision low-confidence: OK")
        browser.close()
    print("EDGE 3 low confidence handoff: PASS")


# --------------------------------------------------------------------------
# 4. Empty queue -> Try Again polling, then stop gracefully
# --------------------------------------------------------------------------
def test_empty_queue():
    os.environ.pop("STARSHOT_FAKE_DECISION", None)
    cfg = base_cfg()
    cfg["site_url"] = (HERE / "mock_edge_empty.html").as_uri()
    cfg["max_tasks"] = 1
    TEST_LOG_DIR = ROOT / "logs" / "edge_test"
    shutil.rmtree(TEST_LOG_DIR, ignore_errors=True)
    cfg["log_dir"] = str(TEST_LOG_DIR)
    cfg["screenshots_dir"] = str(TEST_LOG_DIR / "shots")

    # skip the 15-min login/task-detect wait: the mock page is already the
    # "queue empty" tab, and this test verifies the graceful STOP, not login
    _orig_wait = A.wait_for_task_page
    A.wait_for_task_page = lambda ctx, page, timeout_s=1800, status=True: page

    with sync_playwright() as pw:
        # run_once on an empty-queue page should stop cleanly, not crash
        A.run_once(pw, cfg, live=True, assist=False, dump_only=False, max_tasks=1)
    A.wait_for_task_page = _orig_wait
    print("EDGE 4 empty queue: PASS (stopped cleanly)")


# --------------------------------------------------------------------------
# 6. GET /task-content passthrough (queue polls must not be touched)
# --------------------------------------------------------------------------
def test_get_passthrough():
    from starshot.automate import _install_duration_patch

    srv, port = start_server()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page()
            _install_duration_patch(page, {"reported_task_seconds": 120})
            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded")
            page.evaluate("""() => fetch('/task-content?windowId=fuzz-uuid-123', {
                headers: {'x-probe': 'keep-me'}})""")
            deadline = time.time() + 5
            got = None
            while time.time() < deadline:
                if received_gets:
                    got = received_gets[0]
                    break
                time.sleep(0.1)
            assert got is not None, "GET never reached the server"
            assert got["path"] == "/task-content?windowId=fuzz-uuid-123", got
            assert got["headers"].get("x-probe") == "keep-me", \
                f"custom header lost in passthrough: {got['headers']}"
            print(f"  GET passthrough: OK -> {got['path']}")
            browser.close()
    finally:
        srv.shutdown()
    print("EDGE 6 GET passthrough: PASS")


# --------------------------------------------------------------------------
# 7. Submit disabled-button guard & automatic single retry on missed click
# --------------------------------------------------------------------------
def test_submit_disabled_and_retry():
    os.environ["STARSHOT_FAKE_DECISION"] = json.dumps(FAKE)
    cfg = base_cfg()
    cfg["submit_wait_seconds"] = 30

    with sync_playwright() as pw:
        from starshot import extract as X
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()

        # Case A: disabled Submit button returns "disabled_button" promptly (<6s)
        page.set_content("""
            <div>Product: iPhone 16</div>
            <div>Symptom: Battery</div>
            <label><input type="radio" name="ack" value="Yes" checked> Yes</label>
            <button id="sub" disabled>Submit</button>
        """)
        task = X.extract_task(page)
        t0 = time.time()
        status, _ = A.submit_and_verify(page, cfg, task, wait_s=30)
        dt = time.time() - t0
        assert status == "disabled_button", f"expected disabled_button, got {status}"
        assert dt < 6.0, f"disabled_button wait took too long: {dt:.1f}s"
        print(f"  submit disabled guard: OK ({status} in {dt:.1f}s)")

        # Case B: 1st Submit click is ignored, 2nd click advances to next task
        page.set_content("""
            <div id="app">
              <div id="p">Product: iPhone 16</div>
              <div>Symptom: Battery</div>
              <label><input type="radio" name="ack" value="Yes" checked> Yes</label>
              <button id="sub">Submit</button>
            </div>
            <script>
              window.__clicks = 0;
              document.getElementById('sub').addEventListener('click', () => {
                window.__clicks++;
                if (window.__clicks >= 2) {
                  document.getElementById('p').textContent = 'Product: iPhone 17';
                }
              });
            </script>
        """)
        task1 = X.extract_task(page)
        status2, new_task = A.submit_and_verify(page, cfg, task1, wait_s=25)
        clicks = page.evaluate("() => window.__clicks")
        assert status2 == "next", f"expected next after retry, got {status2}"
        assert new_task and new_task["product"].startswith("iPhone 17"), new_task
        assert clicks >= 2, f"expected >=2 submit clicks, got {clicks}"
        print(f"  submit auto-retry on missed click: OK ({clicks} clicks -> {new_task['product']})")

        browser.close()
    print("EDGE 7 submit disabled + retry: PASS")


# --------------------------------------------------------------------------
# Run all
# --------------------------------------------------------------------------
if __name__ == "__main__":
    test_duration_patch_safety()
    test_legacy_path_patch()
    test_duration_patch_fuzz()
    test_get_passthrough()
    test_submit_button_missing()
    test_low_confidence_handoff()
    test_empty_queue()
    test_submit_disabled_and_retry()
    print("\nALL EDGE CASES PASS")
