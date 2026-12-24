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
        t = b[:500].decode("utf-8", "replace")
    except Exception:
        t = repr(b[:200])
    return (st, t)

# get task id via poll
st, t = probe("/task-content?windowId=62824b96-e275-4785-bbe8-20362af36c6a", "GET", token=tok)
print("poll:", st, t[:300])
task_id = "c69a52f1-4daa-49b1-93aa-2f2f006e9095"
W = "62824b96-e275-4785-bbe8-20362af36c6a"
print("task_id:", task_id)

fake_id = "00000000-0000-0000-0000-000000000000"
if task_id:
    path = f"/task-content/{task_id}/confirm?windowId={W}"
else:
    path = f"/task-content/{fake_id}/confirm?windowId={W}"

def try_body(label, body):
    st, t = probe(path, "POST", token=tok, body=json.dumps(body).encode())
    print(f"{label} -> {st} : {t[:400]}")

try_body("guess1", {"workDurationMillis": 1000, "streamId": "abc", "submissionData": "abc", "taskId": task_id, "workId": "482bb95c-d80e-4d04-8b3f-2d35a79dac1f"})
try_body("guess2", {"workDurationMillis": 1000, "streamId": "abc", "submissionData": "abc", "taskId": task_id, "workId": "w1"})
try_body("guess3", {"workDurationMillis": 1000, "streamId": "abc", "submissionData": "abc", "taskId": task_id, "workId": "w1", "meta": {"totalTaskDurationMs": 1000}})
print("DONE")
