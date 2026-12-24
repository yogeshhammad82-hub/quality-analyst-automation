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

send("Runtime.enable", {})
send("Network.enable", {})
cnt = 0
start = time.time()
end = start + 8
while time.time() < end:
    for m in pump(0.5):
        cnt += 1
        r = m.get("method")
        if r in ("Network.requestWillBeSent", "Network.responseReceived"):
            p = m.get("params") or {}
            req = p.get("request") or p.get("response") or {}
            print(r, (req.get("url") or req.get("request") or {}).get("url") if isinstance(req, dict) else req)
        else:
            print(r, str(m)[:150])
print("msgs", cnt)
