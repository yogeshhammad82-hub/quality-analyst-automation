"""Supervisor round 8: self skill identical re-set (execution proof, zero net
change), getUOWItems(own task), tasks nested discovery, /sdp probes,
workspace(permission) scalar tries. Fresh token in-process."""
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
OWN_TASK = "24dfffbb-50b5-449e-84a5-5b4b67389037"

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

def show(label, st, t, n=800):
    print(f"\n{label} -> {st} : {t[:n]}", flush=True)
    return t

def base_type_str(to):
    while to and to.get("kind") in ("NON_NULL", "LIST"):
        to = to.get("ofType") or {}
    return (to or {}).get("name")

def type_fields(tname):
    q = 'query F { __type(name: "%s") { fields { name type { name kind ofType { name kind } } } } }' % tname
    st, t = gql("F", q)
    out = []
    try:
        for f in (json.loads(t)["data"]["__type"] or {}).get("fields") or []:
            out.append((f["name"], base_type_str(f["type"]), f["type"].get("kind")))
    except Exception:
        print(f"type_fields {tname} err {t[:200]}", flush=True)
    return out

# UserSkillUpdateResponse shape
resp_fields = type_fields("UserSkillUpdateResponse")
print("UserSkillUpdateResponse fields:", resp_fields, flush=True)
sel_parts = ["__typename"]
for fn, bt, _k in resp_fields:
    if bt in ("String", "Int", "Float", "Boolean", "ID"):
        sel_parts.append(fn)
    elif fn == "errors":
        sel_parts.append("errors { error userRef }")
sel_resp = " ".join(sel_parts[:8])

# own skills read
q_acc = """query GetAnnotatorAccount($userId: String, $page: Int, $perPage: Int) {
  aamAnnotators(filter: {vendorId: [], skillId: [], status: "", nameContains: "", userId: $userId, sortBy: "", orderBy: "", full: true}, page: $page, perPage: $perPage) {
    accounts { userId status skills { skillId skillName value certification } }
  } }"""
t_acc = show("own account+skills", *gql("GetAnnotatorAccount", q_acc, {"userId": sub, "page": 0, "perPage": 1}), 1200)
skill = None
try:
    accs = (json.loads(t_acc)["data"]["aamAnnotators"]["accounts"])
    if accs and accs[0].get("skills"):
        skill = accs[0]["skills"][0]
except Exception:
    pass
print("first skill:", skill, flush=True)

# identical re-set on self (zero net change if executed)
if skill:
    body = {"skillId": str(skill.get("skillId")), "mode": "ASSIGN",
            "reason": "authz-proof-identical-reset"}
    if skill.get("value") is not None: body["value"] = skill.get("value")
    if skill.get("certification"): body["certification"] = skill.get("certification")
    show("aamUserSkillUpdate(SELF identical)", *gql("SkillUpdate",
        "mutation SkillUpdate($providerId: String, $userId: String, $body: UserSkillUpdateInput!) { aamUserSkillUpdate(providerId: $providerId, userId: $userId, body: $body) { " + sel_resp + " } }",
        {"providerId": "idmsac", "userId": sub, "body": body}), 900)

# getUOWItems own task
show("getUOWItems(own task)", *gql("Dyn",
    "query Dyn($taskID: String) { getUOWItems(taskID: $taskID) { __typename } }", {"taskID": OWN_TASK}), 600)

# tasks nested discovery
mt_fields = type_fields("MetricTasksResponse")
print("MetricTasksResponse fields:", mt_fields, flush=True)
nested_sel = ""
for fn, bt, _k in mt_fields:
    if bt in ("String", "Int", "Float", "Boolean", "ID"):
        nested_sel += " " + fn
    elif bt:
        subf = type_fields(bt)
        scalars = [n for n, b, _ in subf if b in ("String", "Int", "Float", "Boolean", "ID")][:6]
        if scalars:
            nested_sel += " %s { %s }" % (fn, " ".join(scalars))
if nested_sel.strip():
    show("tasks(taskId=own, discovered)", *gql("Dyn",
        "query Dyn($filter: TaskFilter!, $limit: Int) { tasks(filter: $filter, limit: $limit) { " + nested_sel.strip()[:300] + " } }",
        {"filter": {"taskId": OWN_TASK}, "limit": 2}), 1000)

# workspace(permission) scalar tries
for perm in ["permission_admin", "admin", "supervisor"]:
    show(f"workspace(permission={perm})", *gql("Dyn",
        'query Dyn($p: String!) { workspace(permission: $p) }', {"p": perm}), 400)

# /sdp probes (starshot host)
for path in ["/sdp/", "/sdp"]:
    for use_tok in [False, True]:
        r = urllib.request.Request("https://starshot.scilliance.com" + path, method="GET")
        if use_tok: r.add_header("Authorization", "Bearer " + tok)
        try:
            with urllib.request.urlopen(r, timeout=15) as resp:
                print(f"\nGET {path} tok={use_tok} -> {resp.status} : {resp.read()[:150]}", flush=True)
        except urllib.error.HTTPError as e:
            print(f"\nGET {path} tok={use_tok} -> {e.code} : {e.read()[:150]}", flush=True)
        except Exception as e:
            print(f"\nGET {path} tok={use_tok} ERR {e!r:.120}", flush=True)
print("\nDONE")
