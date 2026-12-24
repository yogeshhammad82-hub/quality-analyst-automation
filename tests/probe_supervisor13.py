"""Supervisor round 9: UserSkillUpdateError detail + skill VALUE writability.
Set Juno skill value=999999 -> readback -> EXPERT attempt w/ error detail ->
revert value=0, cert=NONE -> readback confirm original."""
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

def b64d(s):
    s += "=" * (-len(s) % 4)
    return json.loads(base64.urlsafe_b64decode(s))
sub = b64d(tok.split(".")[1]).get("sub")
print("exp-in:", b64d(tok.split(".")[1]).get("exp", 0) - int(time.time()), "s", flush=True)
SKILL = "30129"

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

def base_type_str(to):
    while to and to.get("kind") in ("NON_NULL", "LIST"):
        to = to.get("ofType") or {}
    return (to or {}).get("name")

# error type fields
q = 'query F { __type(name: "UserSkillUpdateError") { fields { name } } }'
st, t = gql("F", q)
err_fields = []
try:
    err_fields = [f["name"] for f in json.loads(t)["data"]["__type"]["fields"]]
except Exception:
    pass
print("UserSkillUpdateError fields:", err_fields, flush=True)
err_sel = " ".join(err_fields) if err_fields else "__typename"

def read_skill(label):
    q = """query GetAnnotatorAccount($userId: String, $page: Int, $perPage: Int) {
      aamAnnotators(filter: {vendorId: [], skillId: [], status: "", nameContains: "", userId: $userId, sortBy: "", orderBy: "", full: true}, page: $page, perPage: $perPage) {
        accounts { userId skills { skillId skillName value certification } }
      } }"""
    st, t = gql("GetAnnotatorAccount", q, {"userId": sub, "page": 0, "perPage": 1})
    cur = None
    try:
        for s in json.loads(t)["data"]["aamAnnotators"]["accounts"][0]["skills"]:
            if str(s["skillId"]) == SKILL: cur = s
    except Exception:
        pass
    print(f"{label}: status={st} skill={cur}", flush=True)
    return cur

def set_skill(value, cert):
    q = ("mutation SkillUpdate($providerId: String, $userId: String, $body: UserSkillUpdateInput!) "
         "{ aamUserSkillUpdate(providerId: $providerId, userId: $userId, body: $body) { modifiedUsers error { " + err_sel + " } } }")
    body = {"skillId": SKILL, "mode": "ASSIGN", "value": value, "certification": cert, "reason": "authz-proof-value"}
    st, t = gql("SkillUpdate", q, {"providerId": "idmsac", "userId": sub, "body": body})
    print(f"set value={value} cert={cert} -> {st} : {t[:700]}", flush=True)
    return t

before = read_skill("BEFORE")
set_skill(999999, "NONE")
mid = read_skill("AFTER VALUE=999999")
set_skill(999999, "EXPERT")
mid2 = read_skill("AFTER EXPERT ATTEMPT (value set)")
set_skill(0, "NONE")
after = read_skill("AFTER REVERT")
print("\nSUMMARY before:", before, "| mid:", mid, "| mid2:", mid2, "| after:", after, flush=True)
print("DONE")
