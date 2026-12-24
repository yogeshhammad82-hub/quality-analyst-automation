import json, time, urllib.request, sys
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

send("Network.enable", {}, 1)
reqs = {}
start = time.time()
N = 40
end = start + N
while time.time() < end:
    for m in pump(1):
        if m.get("method") == "Network.requestWillBeSent":
            req = (m.get("params") or {}).get("request") or {}
            url = req.get("url", "")
            method = req.get("method", "?")
            key = (method, url)
            if key not in reqs:
                post = req.get("postData") or ""
                reqs[key] = (post[:120])
        if time.time() > end:
            break

for (method, url), post in sorted(reqs.items(), key=lambda x: (x[0][0], x[0][1])):
    if "starshot.scilliance.com" not in url:
        continue
    if any(ext in url for ext in (".js", ".css", ".png", ".ico", ".svg", ".woff", ".woff2", ".map")):
        continue
    print(f"{method:7} {url}")
    if post:
        print(f"         POSTDATA: {post}")
ws.close()
print("TOTAL:", len(reqs))
