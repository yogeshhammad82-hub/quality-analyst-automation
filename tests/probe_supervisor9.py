"""Supervisor round 6: input-type introspection + fixed dynamic bogus probes.
bulkCrowdUsers(other user) PII read, crowdUsers vendor list, skill-update
bogus, itemPayloads/items/tasks/getUOWItems bogus, feedbackItems viewer test."""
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
OTHER = "00185492-894c-4588-b1fa-dd6c72952397"
BOGUS = "00000000-0000-0000-0000-000000000000"
today = time.strftime("%Y-%m-%d", time.gmtime())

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

def tstr(to):
    if not to: return "String"
    k = to.get("kind"); nm = to.get("name"); inner = to.get("ofType") or {}
    if k == "NON_NULL": return (inner.get("name") or tstr(inner)) + "!"
    if k == "LIST": return "[" + tstr(inner) + "]"
    return nm or "String"

def base_type_str(to):
    while to and to.get("kind") in ("NON_NULL", "LIST"):
        to = to.get("ofType") or {}
    return (to or {}).get("name")

def heur_value(name, bt, user=BOGUS):
    low = name.lower()
    if "vendor" in low: return "201"
    if "user" in low or "keycloak" in low: return user
    if "email" in low: return ""
    if "date" in low or "time" in low: return today + "T00:00:00Z"
    if "skill" in low: return "0"
    if "value" in low: return 0 if bt in ("Int", "Float") else "0"
    if "config" in low: return BOGUS
    if "page" in low or "offset" in low: return 0 if bt == "Int" else "0"
    if "limit" in low or "size" in low or "count" in low: return 2 if bt == "Int" else "2"
    if low == "id" or low.endswith("id"): return BOGUS
    if bt in ("String", "ID"): return ""
    if bt in ("Int", "Float"): return 0
    if bt == "Boolean": return False
    return ""

def input_type_fields(tname):
    q = 'query T { __type(name: "%s") { inputFields { name type { name kind ofType { name kind ofType { name kind } } } } } }' % tname
    st, t = gql("T", q)
    fields = []
    try:
        for f in (json.loads(t)["data"]["__type"] or {}).get("inputFields") or []:
            fields.append((f["name"], f["type"]))
    except Exception:
        print(f"inputFields {tname} err {t[:200]}", flush=True)
    print(f"INPUT {tname}: {[(n, tstr(ty)) for n, ty in fields]}", flush=True)
    return fields

def heur_input(tname, user=BOGUS):
    obj = {}
    for n, ty in input_type_fields(tname):
        bt = base_type_str(ty)
        if bt and bt.endswith("Filter") or (bt and "Input" in bt):
            obj[n] = {}
        elif ty.get("kind") == "LIST" or (ty.get("ofType") or {}).get("kind") == "LIST":
            obj[n] = []
        else:
            obj[n] = heur_value(n, bt, user=user)
    return obj

# 1. bulkCrowdUsers cross-user read (known shape)
show("bulkCrowdUsers(OTHER)", *gql("BulkCrowdUsersQuery",
    "query BulkCrowdUsersQuery($users: [String!]!) { bulkCrowdUsers(users: $users) { users { userId email fullName firstName lastName keycloakId providerId } errors { error userRef } } }",
    {"users": [OTHER]}), 800)

# 2. crowdUsers vendor list (typename probe then real fields if object)
show("crowdUsers(vendor201)", *gql("CrowdUsers",
    "query CrowdUsers($vendorId: String, $page: Int, $size: Int) { crowdUsers(vendorId: $vendorId, page: $page, size: $size) { __typename } }",
    {"vendorId": "201", "page": 0, "size": 2}), 500)

# 3. aamUserSkillUpdate bogus (providerId idmsac, user bogus)
body_obj = heur_input("UserSkillUpdateInput")
show("aamUserSkillUpdate(bogus user)", *gql("SkillUpdate",
    "mutation SkillUpdate($providerId: String, $userId: String, $body: UserSkillUpdateInput!) { aamUserSkillUpdate(providerId: $providerId, userId: $userId, body: $body) { __typename } }",
    {"providerId": "idmsac", "userId": BOGUS, "body": body_obj}), 700)

# 4. itemPayloads bogus
show("itemPayloads(bogus)", *gql("Dyn",
    "query Dyn($workspace: String, $itemIds: [String!]!) { itemPayloads(workspace: $workspace, itemIds: $itemIds) { __typename } }",
    {"workspace": "", "itemIds": [BOGUS]}), 500)

# 5. items bogus filter
ifilt = heur_input("ItemFilter")
show("items(bogus filter)", *gql("Dyn",
    "query Dyn($filter: ItemFilter!, $limit: Int) { items(filter: $filter, limit: $limit) { __typename } }",
    {"filter": ifilt, "limit": 2}), 500)

# 6. tasks bogus filter
tfilt = heur_input("TaskFilter")
show("tasks(bogus filter)", *gql("Dyn",
    "query Dyn($filter: TaskFilter!, $limit: Int) { tasks(filter: $filter, limit: $limit) { __typename } }",
    {"filter": tfilt, "limit": 2}), 500)

# 7. getUOWItems bogus task
show("getUOWItems(bogus taskID)", *gql("Dyn",
    "query Dyn($taskID: String) { getUOWItems(taskID: $taskID) { __typename } }",
    {"taskID": BOGUS}), 500)

# 8. feedbackItems viewerCanManage (product probe)
show("feedbackItems(probe product)", *gql("FeedbackItems",
    "query FeedbackItems($product: String!, $limit: Int) { feedbackItems(product: $product, limit: $limit) { viewerCanManage nextCursor } }",
    {"product": "probe", "limit": 1}), 500)

# 9. workspace typename
show("workspace", *gql("Dyn", "query Dyn { workspace { __typename } }"), 400)
print("\nDONE")
