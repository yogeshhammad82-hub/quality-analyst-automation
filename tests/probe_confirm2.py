import json, time, urllib.request, urllib.error, sys
sys.stdout.reconfigure(encoding='utf-8')
import websocket

BASE = "http://127.0.0.1:9222"

def get(url, timeout=15):
    return urllib.request.urlopen(url, timeout=timeout).read()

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
assert tok, "no bearer"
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
        t = b[:400].decode("utf-8", "replace")
    except Exception:
        t = repr(b[:150])
    return (st, t)

# task-content poll with token
st, t = probe("/task-content?windowId=62824b96-e275-4785-bbe8-20362af36c6a", "GET", token=tok)
print("poll with token:", st, t[:300])
st, t = probe("/task-content?windowId=62824b96-e275-4785-bbe8-20362af36c6a", "GET")
print("poll no token:", st, t[:200])

fake_id = "00000000-0000-0000-0000-000000000000"
W = "62824b96-e275-4785-bbe8-20362af36c6a"
tests = [
    ("no body", b""),
    ("empty obj", b"{}"),
    ("workDurationMillis=1000", b'{"workDurationMillis":1000}'),
    ("workDurationMillis=0", b'{"workDurationMillis":0}'),
    ("workDurationMillis=-5", b'{"workDurationMillis":-5}'),
    ("workDurationMillis big", b'{"workDurationMillis":999999999}'),
]
for label, b in tests:
    st, t = probe(f"/task-content/{fake_id}/confirm?windowId={W}", "POST", token=tok, body=b)
    print(f"confirm {label} -> {st} : {t[:250]}")
# with meta variants
meta_ok = json.dumps({"totalTaskDurationMs": 1000, "idleTimeMs": 0, "startTime": "2026-12-21T00:00:00Z", "endTime": "2026-12-21T00:00:01Z", "timings": [], "aggregatedTimes": {"active": 1000, "idle": 0, "network": 0}})
meta_big = json.dumps({"totalTaskDurationMs": 999999999, "idleTimeMs": 0, "startTime": "2026-12-21T00:00:00Z", "endTime": "2026-12-21T00:16:39Z", "timings": [], "aggregatedTimes": {"active": 999999999, "idle": 0, "network": 0}})
meta_wrong = json.dumps({"totalTaskDurationMs": 500, "idleTimeMs": 0})
for label, b in [
    ("wd=1000 meta ok", ('{"workDurationMillis":1000,"meta":"%s"}' % meta_ok).encode()),
    ("wd=999999999 meta big", ('{"workDurationMillis":999999999,"meta":"%s"}' % meta_big).encode()),
    ("wd=1000 meta wrong", ('{"workDurationMillis":1000,"meta":"%s"}' % meta_wrong).encode()),
]:
    st, t = probe(f"/task-content/{fake_id}/confirm?windowId={W}", "POST", token=tok, body=b)
    print(f"confirm {label} -> {st} : {t[:250]}")
print("DONE")
