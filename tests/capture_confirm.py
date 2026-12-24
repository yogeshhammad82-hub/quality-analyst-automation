"""Capture the next real /confirm request (full URL + body) from the starshot tab."""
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
        try: raw = ws.recv()
        except websocket.WebSocketTimeoutException: continue
        except Exception: break
        try: msg = json.loads(raw)
        except Exception: continue
        yield msg

def send(method, params):
    n[0] += 1
    ws.send(json.dumps({"id": n[0], "method": method, "params": params}))

send("Network.enable", {"captureRequestPostData": True})
print("capturing confirm requests for up to 8 minutes...", flush=True)
start = time.time()
end = start + 480
hits = []
while time.time() < end and len(hits) < 3:
    for m in pump(1):
        if m.get("method") != "Network.requestWillBeSent":
            continue
        req = (m.get("params") or {}).get("request") or {}
        url = req.get("url") or ""
        if "/task-content/" in url and ("/confirm" in url or "/save" in url):
            rec = {"method": req.get("method"), "url": url, "postData": req.get("postData") or ""}
            hits.append(rec)
            print("HIT", rec["method"], url[:140], "bodylen", len(rec["postData"]))
            with open("tests/captured_confirm.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")
print("captured", len(hits))
