"""Save/reject billing-feed test on the current in-flight task.

Baseline server summary -> inflated /save -> summary -> inflated /save again
-> summary -> inflated /reject -> summary. Any billable jump without a
submission-count jump means save/reject ingestion accepts client durations.
Note: save overwrites the server-side draft only; the browser's own state
is untouched and a later browser submit overwrites the draft.
"""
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
BASEU = "https://starshot.scilliance.com"
W = "62824b96-e275-4785-bbe8-20362af36c6a"

def req_do(path, method="POST", body=None, token=True):
    r = urllib.request.Request(BASEU + path, data=json.dumps(body).encode() if body is not None else None,
                               method=method)
    if token:
        r.add_header("Authorization", "Bearer " + tok)
    if body is not None:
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
        d = json.loads(t)
        for e in (d.get("data") or []):
            if isinstance(e, dict) and "totalSubmissions" in e:
                out = {"subs": int(e.get("totalSubmissions") or 0),
                       "bill": int(e.get("totalBillableTimeMs") or 0),
                       "act": int(e.get("totalActiveTimeMs") or 0),
                       "net": int(e.get("totalNetworkTimeMs") or 0)}
    except Exception as ex:
        print(label, "parse err", ex, t[:200])
    print(label, out)
    return out

st, t = req_do("/task-content?windowId=" + W, method="GET")
print("poll:", st, t[:200])
task = json.loads(t)
tid, work_id = task["id"], task["workId"]
print("task:", tid, "work:", work_id, "payloadUuid:", task.get("payloadUuid"),
      "collection:", task.get("collectionId"), "stream:", task.get("streamId"))

BIG = 3600000  # 1 hour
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
save_body = {"uniqueBrokeringUuid": task.get("payloadUuid"), "workId": work_id,
             "streamId": task.get("streamId"), "id": tid,
             "submissionData": "probe-save-feed-test", "workDurationMillis": BIG,
             "collectionId": task.get("collectionId"),
             "meta": json.dumps(meta), "annotationMetrics": metrics}
reject_body = {"taskId": tid, "workId": work_id, "streamId": task.get("streamId"),
               "rejectionReason": "probe", "rejectionDetail": "probe",
               "meta": json.dumps(meta), "annotationMetrics": metrics}

base = summary("BASELINE")
st, t = req_do(f"/task-content/{tid}/save?windowId={W}&userId={sub}", body=save_body)
print("SAVE#1 ->", st, t[:250])
time.sleep(75)
s1 = summary("AFTER SAVE#1")
print("delta#1 bill:", s1.get("bill", 0) - base.get("bill", 0), "subs:", s1.get("subs", 0) - base.get("subs", 0))

st, t = req_do(f"/task-content/{tid}/save?windowId={W}&userId={sub}", body=save_body)
print("SAVE#2 ->", st, t[:250])
time.sleep(75)
s2 = summary("AFTER SAVE#2")
print("delta#2 bill:", s2.get("bill", 0) - s1.get("bill", 0), "subs:", s2.get("subs", 0) - s1.get("subs", 0))

st, t = req_do(f"/task-content/{tid}/reject?windowId={W}", body=reject_body)
print("REJECT ->", st, t[:250])
time.sleep(75)
s3 = summary("AFTER REJECT")
print("delta#3 bill:", s3.get("bill", 0) - s2.get("bill", 0), "subs:", s3.get("subs", 0) - s2.get("subs", 0))
print("DONE")
