import json, time, urllib.request, urllib.error, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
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
assert mine, "no starshot tab"
ws = websocket.create_connection(mine[0]["webSocketDebuggerUrl"], timeout=10)
ws.settimeout(1)

def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        try:
            raw = ws.recv()
        except websocket.WebSocketTimeoutException:
            continue
        except Exception:
            break
        try:
            msg = json.loads(raw)
        except Exception:
            continue
        yield msg

def send(method, params, ident):
    ws.send(json.dumps({"id": ident, "method": method, "params": params}))

auth = {}
send("Runtime.enable", {}, 10)
expr = "location.href='https://starshot.scilliance.com/'"
send("Runtime.evaluate", {"expression": expr, "returnByValue": True}, 101)
end = time.time() + 3
while time.time() < end:
    for m in pump(1):
        if m.get("id") == 101:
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
cands = ["user-daily-summary", "user-stats", "tasks", "total", "billing", "user-total",
         "totals", "summary", "all", "dashboard", "report", "user-report", "tasks-summary",
         "user-tasks", "daily", "metrics", "user-daily", "stats-summary", "get-tasks",
         "user-daily-summary-v2", "user-billing", "work", "activity", "network", "queries"]

def probe(path, method="POST", token=None, body=None, headers=None):
    url = BASEU + path
    req = urllib.request.Request(url, data=body, method=method)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if method in ("POST", "PUT") and body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            st, b = r.status, r.read()
    except urllib.error.HTTPError as e:
        st, b = e.code, e.read()
    except Exception as e:
        return (-1, str(e)[:120])
    try:
        t = b[:250].decode("utf-8", "replace")
    except Exception:
        t = repr(b[:120])
    return (st, t)

for qid in cands:
    st, t = probe("/payments/query/" + qid, token=tok, body=b'{}')
    print(f"QUERY {qid:28} -> {st} : {t[:180]}")

print("--- graphql / graphql/schema etc with token ---")
for p in ["/graphql", "/v0/graphql", "/api/graphql", "/_graphql", "/graphql/schema"]:
    for m in ["GET", "POST"]:
        st, t = probe(p, m, token=tok, body=b'{"query":"{__schema{types{name}}}"}' if m == "POST" else None)
        print(f"{m:8} {p} -> {st} : {t[:200]}")

print("--- task-content confirm no token / with token, fake ids ---")
st, t = probe("/task-content/077107e8-b55a-4f22-be2e-fd513954dcc1/confirm", method="POST", body=b'{}')
print("confirm no token ->", st, t[:200])
st, t = probe("/task-content/077107e8-b55a-4f22-be2e-fd513954dcc1/confirm", method="POST", token=tok, body=b'{}')
print("confirm token ->", st, t[:200])
ws.close()
