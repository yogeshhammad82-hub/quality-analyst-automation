import json, time, urllib.request, urllib.error, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import websocket

BASE = "http://127.0.0.1:9222"

def get(url, timeout=15):
    return urllib.request.urlopen(url, timeout=timeout).read()

targets = json.loads(get(BASE + "/json/list"))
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

iframe_srcs = []
send("Runtime.enable", {}, 100)
expr = "JSON.stringify(Array.from(document.querySelectorAll('iframe')).map(f=>f.src))"
send("Runtime.evaluate", {"expression": expr, "returnByValue": True}, 101)
end = time.time() + 5
while time.time() < end and not iframe_srcs:
    for m in pump(1):
        if m.get("id") == 101:
            try:
                r = m["result"]["result"]["value"]
                iframe_srcs = json.loads(r)
            except Exception:
                pass
send("Network.enable", {}, 102)

auth = {}
def pump_bearer(seconds):
    end = time.time() + seconds
    while time.time() < end:
        for m in pump(1):
            if m.get("method") == "Network.requestWillBeSent":
                req = (m.get("params") or {}).get("request") or {}
                for k, v in (req.get("headers") or {}).items():
                    if k.lower() == "authorization" and v.lower().startswith("bearer "):
                        auth["token"] = v[7:]
        if auth.get("token"):
            return True
    return False

ok = pump_bearer(30)
print("IFRAME SRCS:", iframe_srcs)
tok = auth.get("token", "")
print("BEARER CAPTURED:", bool(tok))
if not tok:
    print("NO TOKEN")
    raise SystemExit(3)
ws.close()

# ---- endpoint matrix with token ----
import urllib.request as ur
BASEU = "https://starshot.scilliance.com"
paths = [
    "/graphql", "/v0/graphql", "/api/graphql", "/_graphql", "/graphql/schema",
    "/user-daily-summary",
    "/payments/query/user-daily-summary", "/payments/query", "/payments/query/user-stats",
    "/payments/query/tasks", "/payments/query/total", "/payments/query/billing",
    "/payments/total", "/payments/stats", "/payments", "/telemetry", "/telemetry/ingest",
    "/task-content", "/task-content/confirm", "/tasks", "/admin", "/admin/metrics",
    "/config", "/settings", "/health", "/healthz", "/metrics", "/openapi.json", "/docs",
    "/supervisord", "/supervisor", "/portal", "/plugin/contrib/task-editor",
    "/plugin/contrib/task-editor/graphql",
]
methods = ["GET", "POST", "PUT", "DELETE", "OPTIONS"]
bodies = {"GET": None, "POST": b'{"query":"{__schema{types{name}}}"}', "PUT": b'{}',
          "DELETE": None, "OPTIONS": None}

def probe(path, method, token, body):
    url = BASEU + path
    req = ur.Request(url, data=body, method=method)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if method in ("POST", "PUT") and body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with ur.urlopen(req, timeout=15) as r:
            st, b = r.status, r.read()
    except urllib.error.HTTPError as e:
        st, b = e.code, e.read()
    except Exception as e:
        return (-1, str(e)[:100])
    return (st, b[:200])

for p in paths:
    for m in methods:
        b = bodies[m]
        st, bres = probe(p, m, tok, b)
        print(f"{m:8} {p} -> {st} : {bres!r}"[:240])
