import json, time, urllib.request, base64, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import websocket

BASE = "http://127.0.0.1:9222"
targets = json.load(urllib.request.urlopen(BASE + "/json/list", timeout=5))
mine = [t for t in targets if t.get("type") == "page" and "starshot.scilliance.com" in (t.get("url") or "")]
assert mine, "no starshot tab"
ws = websocket.create_connection(mine[0]["webSocketDebuggerUrl"], timeout=10)
ws.settimeout(2)
auth = {}

def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        try: raw = ws.recv()
        except websocket.WebSocketTimeoutException: continue
        except Exception: break
        msg = json.loads(raw)
        if msg.get("method") == "Network.requestWillBeSent":
            req = (msg.get("params") or {}).get("request") or {}
            for k, v in (req.get("headers") or {}).items():
                if k.lower() == "authorization" and v.lower().startswith("bearer "):
                    auth["token"] = v[7:]  # keep latest/freshest

ws.send(json.dumps({"id": 1, "method": "Network.enable", "params": {}}))
pump(3)
print("listening for bearer (Khumbhakaran active traffic)...")
for _ in range(18):
    pump(10)
    if auth.get("token"): break
if auth.get("token"):
    time.sleep(20)  # ClickHouse ingestion lag
tok = auth.get("token", "")
print("BEARER:", bool(tok))
ws.close()
if not tok:
    print("NO BEARER CAPTURED (page idle? queue non-empty with no traffic?)")
    raise SystemExit(3)

def b64d(s):
    s += "=" * (-len(s) % 4); return json.loads(base64.urlsafe_b64decode(s))
sub = b64d(tok.split(".")[1]).get("sub")
print("SUB PRESENT:", bool(sub))

import datetime
today = datetime.datetime.now(datetime.timezone.utc).date()
def day(d): return d.isoformat() + "T00:00:00Z"
def eod(d): return d.isoformat() + "T23:59:59Z"
_ms = datetime.datetime.now().microsecond // 1000
windows = [("today+dynms", day(today)[:-1] + f".{_ms:03d}Z", eod(today)),
           ("last8d", day(today - datetime.timedelta(days=7)), eod(today))]
for label, st, en in windows:
    body = json.dumps({"users":[{"providerId":"idmsac","userId":sub}], "startTime":st, "endTime":en}).encode()
    req = urllib.request.Request("https://starshot.scilliance.com/payments/query/user-daily-summary",
                                 data=body, headers={"Content-Type":"application/json", "Authorization":"Bearer "+tok}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            txt = r.read().decode()
            print(f"\n=== {label} status={r.status} ===")
            d = json.loads(txt)
            print("source:", (d.get("metadata") or {}).get("source"), "executedAt:", (d.get("metadata") or {}).get("executedAt"))
            for e in (d.get("data") or []):
                if isinstance(e, dict) and "totalSubmissions" in e:
                    subs = int(e.get("totalSubmissions") or 0); bill = int(e.get("totalBillableTimeMs") or 0)
                    act = int(e.get("totalActiveTimeMs") or 0); net = int(e.get("totalNetworkTimeMs") or 0)
                    print(f"  ROW date={e.get('date')} subs={subs} billable={bill}ms -> {bill/max(subs,1)/1000:.2f}s/task (active={act} network={net})")
            if not d.get("data"): print("  (no rows)")
    except Exception as ex:
        print(f"\n=== {label} ERROR {ex} ===")
print("DONE")
