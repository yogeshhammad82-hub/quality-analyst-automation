"""Changed-value write tests:
1. setPinnedGuidelines(["authz-probe-pin"]) -> read -> restore original -> read.
2. aamUsersSkillBatchUpdate with bogus user id (per-user error observation).
Fresh token in-process."""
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
tok = ""

def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        try: raw = ws.recv()
        except websocket.WebSocketTimeoutException: continue
        except Exception: break
        try: msg = json.loads(raw)
        except Exception: continue
        yield msg

def grab(seconds):
    global tok
    end = time.time() + seconds
    while time.time() < end and not tok:
        for m in pump(1):
            if m.get("method") == "Network.requestWillBeSent":
                req = (m.get("params") or {}).get("request") or {}
                for k, v in (req.get("headers") or {}).items():
                    if k.lower() == "authorization" and v.lower().startswith("bearer "):
                        tok = v[7:]
        if tok: break

def send(method, params, ident):
    ws.send(json.dumps({"id": ident, "method": method, "params": params}))

send("Network.enable", {}, 1)
grab(30)
if not tok:
    send("Runtime.enable", {}, 10)
    send("Runtime.evaluate", {"expression": "location.href='https://starshot.scilliance.com/'", "returnByValue": True}, 101)
    end = time.time() + 3
    while time.time() < end:
        for m in pump(1): pass
        break
    send("Network.enable", {}, 2)
    grab(25)
ws.close()
assert tok, "no token"
print("exp-in:", 0, flush=True)

GQL = "https://task-viewer-service.scilliance.com/v0/graphql"

def gql(opname, query, variables=None):
    body = json.dumps({"operationName": opname, "query": query, "variables": variables or {}}).encode()
    r = urllib.request.Request(GQL, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(r, timeout=25) as resp:
            return resp.status, resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:
        return -1, repr(e)[:200]

def show(label, st, t, n=700):
    print(f"\n{label} -> {st} : {t[:n]}", flush=True)
    return t

def read_pins(label):
    t = show(label, *gql("PinnedGuidelines", "query PinnedGuidelines { pinnedGuidelines { guidelineIds } }"), 400)
    try:
        return (json.loads(t)["data"]["pinnedGuidelines"]["guidelineIds"]) or []
    except Exception:
        return None

def set_pins(ids, label):
    return show(label, *gql("SetPinnedGuidelines",
        "mutation SetPinnedGuidelines($guidelineIds: [String!]!) { setPinnedGuidelines(guidelineIds: $guidelineIds) { guidelineIds } }",
        {"guidelineIds": ids}), 600)

orig = read_pins("PINS BEFORE")
print("original pins:", orig, flush=True)
if orig is not None:
    set_pins(["authz-probe-pin"], "SET BOGUS PIN")
    mid = read_pins("PINS AFTER BOGUS SET")
    print("mid pins:", mid, flush=True)
    set_pins(orig, "RESTORE ORIGINAL PINS")
    after = read_pins("PINS AFTER RESTORE")
    print("restored pins:", after, "| match:", after == orig, flush=True)

BOGUS = "00000000-0000-0000-0000-000000000000"
q_bulk = ('mutation bulkSkillUpdate { aamUsersSkillBatchUpdate(body: {reason: "authz-probe", '
          'users: ["%s"], skillRemovals: [], skillUpdates: ["30129"]}) { modifiedUsers errors { error userRef } } }' % BOGUS)
show("bulkSkillUpdate(bogus user)", *gql("bulkSkillUpdate", q_bulk), 800)
print("\nDONE")
