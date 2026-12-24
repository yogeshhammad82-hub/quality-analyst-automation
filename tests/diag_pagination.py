"""Diagnose aamAnnotators pagination: perPage sweep with pull selection."""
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
    tok = ""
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
grab(15)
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
print("token ready", flush=True)

GQL = "https://task-viewer-service.scilliance.com/v0/graphql"

def gql(query, variables):
    body = json.dumps({"operationName": "GetAnnotatorAccount", "query": query, "variables": variables}).encode()
    r = urllib.request.Request(GQL, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(r, timeout=40) as resp:
            return resp.status, resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:
        return -1, repr(e)[:200]

SEL_BIG = "accounts { acAccountName adsid ccUid creationTime crowd displayLocale dsid email firstName fullName keycloakId keycloakUsername lastName location modifiedTime personType providerId skills { skillCategory skillDescription skillId skillName value certification } status svp svpDirect userId vendor { description id name } }"
SEL_SMALL = "accounts { userId keycloakId providerId email fullName status vendor { id name } }"
PAG = "pagination { totalItems totalPages pageNumber pageSize }"

def q(sel):
    return ("query GetAnnotatorAccount($userId: String, $dsId: String, $emailExact: [String], $status: String, $page: Int, $perPage: Int) "
            "{ aamAnnotators(filter: {vendorId: [], skillId: [], status: $status, nameContains: \"\", userId: $userId, dsId: $dsId, emailExact: $emailExact, sortBy: \"\", orderBy: \"\", full: true}, page: $page, perPage: $perPage) { "
            + sel + " " + PAG + " } }")

for label, sel, pp in [("small pp=2", SEL_SMALL, 2), ("big pp=2", SEL_BIG, 2), ("big pp=100", SEL_BIG, 100), ("big pp=1000", SEL_BIG, 1000), ("small pp=1000", SEL_SMALL, 1000)]:
    st, t = gql(q(sel), {"userId": "", "dsId": "", "status": "", "page": 0, "perPage": pp})
    info = ""
    try:
        d = json.loads(t)
        accs = ((d.get("data") or {}).get("aamAnnotators") or {}).get("accounts")
        pag = ((d.get("data") or {}).get("aamAnnotators") or {}).get("pagination")
        info = f"accounts={None if accs is None else len(accs)} pagination={pag} errors={json.dumps(d.get('errors'))[:300]}"
    except Exception:
        info = t[:300]
    print(f"{label}: HTTP {st} {info}", flush=True)
print("DONE")
