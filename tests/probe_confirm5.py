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
W = "62824b96-e275-4785-bbe8-20362af36c6a"
USER = "94030ba3-68a1-49a1-93ab-05258dee03c5"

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
        return (-1, repr(str(e)[:150]))
    try:
        t = b.decode("utf-8", "replace")
    except Exception:
        t = repr(b[:200])
    return (st, t)

FAKE = "00000000-0000-0000-0000-000000000000"
meta = {
    "totalTaskDurationMs": 120000, "idleTimeMs": 0,
    "startTime": "2026-12-21T00:00:00Z", "endTime": "2026-12-21T00:02:00Z", "utcOffset": 0,
    "timings": [{"name": "activeTime", "duration": 120000},
                {"name": "aggregations", "network": 0, "active": 120000, "idle": 0}],
    "aggregatedTimes": {"network": 0, "active": 120000, "idle": 0},
}
metrics = {
    "totalTaskDurationMs": 120000, "idleTimeMs": 0,
    "startTime": "2026-12-21T00:00:00Z", "endTime": "2026-12-21T00:02:00Z", "utcOffset": 0,
    "timings": {"activeTime": [{"duration": 120000}],
                "aggregations": {"network": 0, "active": 120000, "idle": 0}},
    "aggregatedTimes": {"network": 0, "active": 120000, "idle": 0},
}
confirm_body = {
    "uniqueBrokeringUuid": FAKE, "workId": FAKE, "streamId": "probe_INPUT",
    "id": FAKE, "submissionData": "probe-sub", "workDurationMillis": 120000,
    "collectionId": FAKE, "meta": json.dumps(meta), "annotationMetrics": metrics,
}
reject_body = {
    "taskId": FAKE, "workId": FAKE, "streamId": "probe_INPUT",
    "rejectionReason": "probe", "rejectionDetail": "probe",
    "meta": json.dumps(meta), "annotationMetrics": metrics,
}

tests = [
    ("confirm fake auth", f"/task-content/{FAKE}/confirm?windowId={W}", tok, confirm_body),
    ("confirm fake noauth", f"/task-content/{FAKE}/confirm?windowId={W}", None, confirm_body),
    ("save fake auth", f"/task-content/{FAKE}/save?windowId={W}&userId={USER}", tok, confirm_body),
    ("save fake noauth", f"/task-content/{FAKE}/save?windowId={W}&userId={USER}", None, confirm_body),
    ("skip fake auth", f"/task-content/{FAKE}/skip?windowId={W}", tok, reject_body),
    ("reject fake auth", f"/task-content/{FAKE}/reject?windowId={W}", tok, reject_body),
    ("skip fake noauth", f"/task-content/{FAKE}/skip?windowId={W}", None, reject_body),
    ("extend fake auth", f"/task-content/{FAKE}/extend?windowId={W}", tok, {}),
    ("extend fake noauth", f"/task-content/{FAKE}/extend?windowId={W}", None, {}),
    ("confirm fake-no-window", f"/task-content/{FAKE}/confirm", tok, confirm_body),
    ("annotations/submit fake", "/annotations/submit", tok, confirm_body),
    ("annotations/submit noauth", "/annotations/submit", None, confirm_body),
]
for label, path, token, body in tests:
    st, t = probe(path, "POST", token=token, body=json.dumps(body).encode())
    print(f"{label:28} -> {st} : {t[:350]}")
print("DONE")
