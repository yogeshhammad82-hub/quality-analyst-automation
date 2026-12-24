"""Passive capture: listen on ALL starshot page targets for /confirm requests.
Includes the Authorization header so the replay probe can reuse the token
without navigating the tab. No page reloads."""
import json, time, urllib.request, sys
sys.stdout.reconfigure(encoding='utf-8')
import websocket

BASE = "http://127.0.0.1:9222"

def get(url, timeout=15):
    return urllib.request.urlopen(url, timeout=timeout).read()

targets = json.loads(get(BASE + "/json/list"))
mine = [t for t in targets if t.get("type") == "page" and "starshot.scilliance.com" in (t.get("url") or "")]
print("starshot page targets:", [(t["id"][:8], t["url"][:60]) for t in mine], "total targets:", len(targets))
assert mine, "no starshot tab"

socks = []
for t in mine:
    ws = websocket.create_connection(t["webSocketDebuggerUrl"], timeout=10)
    ws.settimeout(0.3)
    ws.send(json.dumps({"id": 1, "method": "Network.enable", "params": {"captureRequestPostData": True}}))
    socks.append(ws)
print("listening on", len(socks), "targets for up to 6 minutes...", flush=True)

end = time.time() + 360
hits = 0
while time.time() < end and hits < 2:
    for ws in socks:
        try:
            raw = ws.recv()
        except websocket.WebSocketTimeoutException:
            continue
        except Exception:
            continue
        try:
            m = json.loads(raw)
        except Exception:
            continue
        if m.get("method") != "Network.requestWillBeSent":
            continue
        req = (m.get("params") or {}).get("request") or {}
        url = req.get("url") or ""
        if "/task-content/" in url and ("/confirm" in url or "/save" in url):
            hdrs = req.get("headers") or {}
            auth_hdr = ""
            for k, v in hdrs.items():
                if k.lower() == "authorization":
                    auth_hdr = v
            rec = {"method": req.get("method"), "url": url,
                   "postData": req.get("postData") or "", "authorization": auth_hdr}
            hits += 1
            print("HIT", url[:140], "bodylen", len(rec["postData"]), "auth", bool(auth_hdr), flush=True)
            with open("tests/captured_confirm2.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")
print("captured", hits)
