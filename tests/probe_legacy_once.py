"""One-command legacy-path experiment (Monday first-task test).

Question: does the legacy submit path (?oldBroker=true -> /annotations/submit)
feed ClickHouse billing from the submitted (patched) meta durations, unlike
the broker confirm path which measures real elapsed time?

Flow:
  1. Baseline: raw billing summary today (python-side fetch, cache-busted).
  2. Launch Khumbhakaran --pace turbo --max-tasks 1 with a temp config whose
     site_url carries &oldBroker=true (deleted afterwards; no committed
     config duplicates).
  3. Wait for its submission in today's run log (timeout guard).
  4. Delta probe: subs/billable/active/network change for exactly that task.
  5. Verdict: ~120s billable -> legacy path wins both-ways; ~real seconds ->
     legacy ignored like broker; 0 subs delta -> legacy doesn't feed summary.

Usage: python tests/probe_legacy_once.py [--timeout-min 25]
Run it while the queue is empty (before the day's first task).
"""
import argparse
import base64
import datetime
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CDP = "http://127.0.0.1:9222"


def capture_bearer(timeout_s=90):
    """Capture the page's own Bearer token via CDP traffic on the CHAMP tab.
    Reloads the tab only if the queue-empty message is showing."""
    import websocket
    targets = json.load(urllib.request.urlopen(CDP + "/json/list", timeout=5))
    mine = [t for t in targets if t.get("type") == "page" and "starshot.scilliance.com" in (t.get("url") or "")]
    if not mine:
        raise RuntimeError("no Starshot tab found — open the logged-in tab in the debug Brave first")
    ws = websocket.create_connection(mine[0]["webSocketDebuggerUrl"], timeout=10)
    ws.settimeout(2)
    auth = {}
    _id = [0]
    results = {}
    reqmap = {}

    def send(method, params=None, tag=""):
        _id[0] += 1
        ws.send(json.dumps({"id": _id[0], "method": method, "params": params or {}}))
        reqmap[_id[0]] = tag

    def pump(seconds):
        end = time.time() + seconds
        while time.time() < end:
            try:
                raw = ws.recv()
            except websocket.WebSocketTimeoutException:
                continue
            except Exception:
                break
            msg = json.loads(raw)
            if "id" in msg and msg["id"] in reqmap:
                results[reqmap[msg["id"]]] = msg.get("result", msg.get("error"))
            if msg.get("method") == "Network.requestWillBeSent":
                r = (msg.get("params") or {}).get("request") or {}
                for k, v in (r.get("headers") or {}).items():
                    if k.lower() == "authorization" and v.lower().startswith("bearer "):
                        auth["token"] = v[7:]

    def ev(expr, tag, wait=12):
        send("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True}, tag=tag)
        pump(wait)
        return ((results.get(tag) or {}).get("result") or {}).get("value")

    send("Network.enable"); send("Runtime.enable"); send("Page.enable"); pump(2)
    body = ev("(document.body?document.body.innerText:'').slice(0,300)", "b0") or ""
    if "no available tasks" in body:
        send("Page.reload", {"ignoreCache": False})
    deadline = time.time() + timeout_s
    while time.time() < deadline and not auth.get("token"):
        pump(10)
    ws.close()
    tok = auth.get("token", "")
    if not tok:
        raise RuntimeError("no Bearer captured (page idle? queue non-empty with no traffic?)")
    payload = json.loads(base64.urlsafe_b64decode(tok.split(".")[1] + "=" * (-len(tok.split(".")[1]) % 4)))
    return tok, payload.get("sub")


def fetch_today(tok, sub, tag):
    today = datetime.datetime.now(datetime.timezone.utc).date()
    ms = datetime.datetime.now().microsecond // 1000
    start = today.isoformat() + f"T00:00:00.{ms:03d}Z"
    end = today.isoformat() + "T23:59:59Z"
    body = json.dumps({"users": [{"providerId": "idmsac", "userId": sub}],
                         "startTime": start, "endTime": end}).encode()
    req = urllib.request.Request(
        "https://starshot.scilliance.com/payments/query/user-daily-summary",
        data=body, headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok},
        method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read().decode())
    for row in (d.get("data") or []):
        if isinstance(row, dict) and "totalSubmissions" in row:
            print(f"[{tag}] subs={row.get('totalSubmissions')} billable={row.get('totalBillableTimeMs')} "
                  f"active={row.get('totalActiveTimeMs')} network={row.get('totalNetworkTimeMs')} "
                  f"(source={(d.get('metadata') or {}).get('source')})")
            return row
    print(f"[{tag}] no today row (data empty)")
    return {"totalSubmissions": 0, "totalBillableTimeMs": 0, "totalActiveTimeMs": 0, "totalNetworkTimeMs": 0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeout-min", type=float, default=25)
    args = ap.parse_args()

    cfg_path = os.path.join(REPO, "config.json")
    cfg = json.load(open(cfg_path, encoding="utf-8"))
    site = cfg.get("site_url", "")
    if "oldBroker=true" not in site:
        cfg["site_url"] = site + ("&oldBroker=true" if "?" in site else "?oldBroker=true")
    log_dir = os.path.join(REPO, "logs")
    os.makedirs(log_dir, exist_ok=True)
    tmp_cfg = os.path.join(log_dir, "config.legacy-test.tmp.json")  # gitignored dir
    log_path = os.path.join(log_dir, f"run_{datetime.datetime.now():%Y%m%d}.log")
    child_log = os.path.join(log_dir, "legacy-child.log")

    tok, sub = capture_bearer()
    base = fetch_today(tok, sub, "baseline")
    base_subs = int(base.get("totalSubmissions") or 0)

    proc = None
    submitted = False
    deadline = time.time() + args.timeout_min * 60
    try:
        with open(tmp_cfg, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        start_lines = 0
        if os.path.exists(log_path):
            start_lines = len(open(log_path, encoding="utf-8", errors="replace").readlines())
        print(f"launching Khumbhakaran: turbo, max-tasks 1, site_url={cfg['site_url']}")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", STARSHOT_DEBUG_PATCH="1")
        _cl = open(child_log, "w", encoding="utf-8")
        try:
            proc = subprocess.Popen(
                [sys.executable, "-m", "starshot.automate", "--live", "--pace", "turbo",
                 "--reported-task-seconds", "120", "--max-tasks", "1", "--config", tmp_cfg],
                cwd=REPO, env=env, stdout=_cl, stderr=subprocess.STDOUT)
        finally:
            _cl.close()  # child keeps its own dup of the fd; parent copy can close
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            if os.path.exists(log_path):
                lines = open(log_path, encoding="utf-8", errors="replace").readlines()[start_lines:]
                if any("submitted OK" in l for l in lines):
                    submitted = True
                    for l in lines:
                        if "duration-patch" in l or "submitted OK" in l or "annotations/submit" in l:
                            print("LOG:", l.rstrip())
                    break
            time.sleep(10)
        if not submitted:
            print(f"VERDICT: INCONCLUSIVE — no submission within {args.timeout_min:.0f} min "
                  f"(queue empty? proc exit={proc.poll()}). Baseline was subs={base_subs}.")
            return 2
        # let the run finish exiting, then poll until the delta lands
        try:
            proc.wait(timeout=60)
        except Exception:
            pass
        # Gate evidence from the child's own log:
        _lines = (open(log_path, encoding="utf-8", errors="replace").readlines()[start_lines:]
                  if os.path.exists(log_path) else [])
        _hit_legacy = any("annotations/submit" in l for l in _lines)
        _real_s = None
        for l in _lines:
            m = re.search(r"submitted OK \([^)]*\) at (\d+)s", l)
            if m:
                _real_s = int(m.group(1))
        print(f"EVIDENCE legacy_endpoint_hit={_hit_legacy} real_elapsed_s={_real_s}")
        after = base
        d_subs = 0
        for _attempt in range(6):
            time.sleep(30)
            try:
                after = fetch_today(tok, sub, f"after#{_attempt+1}")
            except Exception:
                tok, sub = capture_bearer(timeout_s=60)
                after = fetch_today(tok, sub, f"after#{_attempt+1}re")
            d_subs = int(after.get("totalSubmissions") or 0) - base_subs
            if d_subs >= 1:
                break
        d_bill = int(after.get("totalBillableTimeMs") or 0) - int(base.get("totalBillableTimeMs") or 0)
        d_act = int(after.get("totalActiveTimeMs") or 0) - int(base.get("totalActiveTimeMs") or 0)
        d_net = int(after.get("totalNetworkTimeMs") or 0) - int(base.get("totalNetworkTimeMs") or 0)
        print(f"\nDELTA subs={d_subs} billable={d_bill}ms active={d_act}ms network={d_net}ms")
        fast = _real_s is not None and _real_s <= 90
        if d_subs == 1 and _hit_legacy and fast and 100000 <= d_bill <= 140000:
            print("VERDICT: LEGACY WINS — server recorded ~120s for a turbo-speed task "
                  f"(real {_real_s}s, legacy endpoint hit confirmed). "
                  "Ship oldBroker=true in config site_url and --pace turbo thereafter.")
        elif d_subs == 1 and _hit_legacy and (not fast):
            print(f"VERDICT: INCONCLUSIVE (slow task) — real elapsed {_real_s}s is in-band "
                  f"so wall-clock could explain billable {d_bill}ms. Retest when a "
                  f"fast (<90s) task is available; do not ship on this evidence.")
        elif d_subs == 1 and _hit_legacy:
            print(f"VERDICT: legacy ignored like broker — server billable {d_bill}ms for 1 task "
                  f"(real {_real_s}s). Stay on turbo120 pacing.")
        elif d_subs == 1:
            print("VERDICT: INCONCLUSIVE — submission landed but /annotations/submit was NOT "
                  "hit in the child log (broker path used? check legacy-child.log). "
                  "Do not ship legacy on this evidence.")
        elif d_subs == 0:
            print("VERDICT: LEGACY DOES NOT FEED SUMMARY — no delta after polling. "
                  "Revert oldBroker immediately; do not use legacy path for real tasks.")
        else:
            print(f"VERDICT: INCONCLUSIVE — delta subs={d_subs} (expected exactly 1; "
                  f"other submissions interfered).")
        return 0
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()
        try:
            os.remove(tmp_cfg)
        except OSError as _e:
            print(f"WARNING temp config removal failed ({_e}) — delete {tmp_cfg} manually")


if __name__ == "__main__":
    sys.exit(main())
