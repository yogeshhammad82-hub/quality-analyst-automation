import json, time, urllib.request, sys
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
n = [0]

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

def send(method, params):
    n[0] += 1
    ws.send(json.dumps({"id": n[0], "method": method, "params": params}))

send("Network.enable", {"captureRequestPostData": True})
send("Page.enable", {})

reqs = []

def handle(m):
    if m.get("method") != "Network.requestWillBeSent":
        return
    p = m.get("params") or {}
    req = p.get("request") or {}
    r = {
        "method": req.get("method"),
        "url": req.get("url") or "",
        "postData": req.get("postData") or "",
        "headers": {k: v for k, v in (req.get("headers") or {}).items()
                    if k.lower() in ("authorization", "content-type")},
    }
    reqs.append(r)

send("Page.navigate", {"url": "https://starshot.scilliance.com/"})

start = time.time()
N = 25
end = start + N
while time.time() < end:
    for m in pump(1):
        if m.get("method") == "Network.requestWillBeSent":
            handle(m)

with open("tests/traffic_dump.jsonl", "w", encoding="utf-8") as f:
    for r in reqs:
        f.write(json.dumps(r) + "\n")

print("captured", len(reqs))
for r in reqs:
    print(r["method"], r["url"][:160])
    if r.get("postData"):
        print("   POST:", r["postData"][:250])
