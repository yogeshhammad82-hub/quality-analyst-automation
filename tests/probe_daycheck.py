import json, time, urllib.request, urllib.error, sys, base64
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
ws.close()

def b64d(s):
    s += "=" * (-len(s) % 4)
    return json.loads(base64.urlsafe_b64decode(s))
sub = b64d(tok.split(".")[1]).get("sub")
print("sub:", sub)
BASEU = "https://starshot.scilliance.com"

def summary(day):
    body = json.dumps({"users": [{"providerId": "idmsac", "userId": sub}],
                       "startTime": day + "T00:00:00Z", "endTime": day + "T23:59:59Z"}).encode()
    req = urllib.request.Request(BASEU + "/payments/query/user-daily-summary", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        print(day, "HTTP", e.code, e.read()[:200]); return
    for e in (d.get("data") or []):
        if isinstance(e, dict) and "totalSubmissions" in e:
            subs = int(e.get("totalSubmissions") or 0)
            bill = int(e.get("totalBillableTimeMs") or 0)
            act = int(e.get("totalActiveTimeMs") or 0)
            net = int(e.get("totalNetworkTimeMs") or 0)
            print(f"{day} subs={subs} billable={bill}ms avg={bill/max(subs,1)/1000:.1f}s/task active={act} network={net} date={e.get('date')}")

for day in ["2026-11-19", "2026-11-26", "2026-12-21", "2026-12-10", "2026-12-14", "2026-12-17"]:
    summary(day)

# save userId param trust test (fake id, harmless)
def probe(path, body):
    req = urllib.request.Request(BASEU + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read()[:300].decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:300].decode('utf-8', 'replace')

FAKE = "00000000-0000-0000-0000-000000000000"
meta = {"totalTaskDurationMs": 120000, "idleTimeMs": 0, "startTime": "2026-12-21T00:00:00Z",
        "endTime": "2026-12-21T00:02:00Z", "utcOffset": 0,
        "timings": [{"name": "activeTime", "duration": 120000}], "aggregatedTimes": {"network": 0, "active": 120000, "idle": 0}}
body = {"uniqueBrokeringUuid": FAKE, "workId": FAKE, "streamId": "x_INPUT", "id": FAKE,
        "submissionData": "probe", "workDurationMillis": 120000, "collectionId": FAKE,
        "meta": json.dumps(meta), "annotationMetrics": {}}
st, t = probe(f"/task-content/{FAKE}/save?windowId=62824b96-e275-4785-bbe8-20362af36c6a&userId={FAKE}", body)
print("save fake forged-userId ->", st, t[:280])
st, t = probe(f"/task-content/{FAKE}/save?windowId=62824b96-e275-4785-bbe8-20362af36c6a", body)
print("save fake no-userId ->", st, t[:280])
print("DONE")
