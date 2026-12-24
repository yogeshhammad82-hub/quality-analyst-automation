"""Skill-pool effect test (automation finished, reload grabs OK):
poll -> skip -> bulk-assign 4 foreign skills -> poll x3 (skip between) ->
bulk-remove -> verify restore. Plus items(other) narrow probe."""
import json, time, urllib.request, urllib.error, sys, base64, uuid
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
grab(20)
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
print("sub:", sub, "exp-in:", b64d(tok.split(".")[1]).get("exp", 0) - int(time.time()), flush=True)
OTHER = "00185492-894c-4588-b1fa-dd6c72952397"
W = str(uuid.uuid4())
BASEU = "https://starshot.scilliance.com"

def http(method, path, body=None, timeout=30):
    r = urllib.request.Request(BASEU + path, data=json.dumps(body).encode() if body is not None else None, method=method)
    r.add_header("Authorization", "Bearer " + tok)
    if body is not None: r.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:
        return -1, repr(e)[:200]

meta = {"totalTaskDurationMs": 1000, "idleTimeMs": 0, "startTime": "2026-12-21T00:00:00Z",
        "endTime": "2026-12-21T00:00:01Z", "utcOffset": 0,
        "timings": [{"name": "activeTime", "duration": 1000}],
        "aggregatedTimes": {"network": 0, "active": 1000, "idle": 0}}
metrics = {"totalTaskDurationMs": 1000, "idleTimeMs": 0, "startTime": "2026-12-21T00:00:00Z",
           "endTime": "2026-12-21T00:00:01Z", "utcOffset": 0,
           "timings": {"activeTime": [{"duration": 1000}], "aggregations": {"network": 0, "active": 1000, "idle": 0}},
           "aggregatedTimes": {"network": 0, "active": 1000, "idle": 0}}

def poll(label):
    st, t = http("GET", "/task-content?windowId=" + W)
    info = {}
    try:
        d = json.loads(t)
        info = {"id": d.get("id"), "collectionId": d.get("collectionId"), "streamId": d.get("streamId")}
        # stash workId for skip
        info["_workId"] = d.get("workId")
    except Exception:
        pass
    print(f"{label}: HTTP {st} {info} raw={t[:120]}", flush=True)
    return info

def skip(info, label):
    if not info.get("id"): return
    body = {"taskId": info["id"], "workId": info.get("_workId"), "streamId": info.get("streamId"),
            "rejectionReason": "probe", "rejectionDetail": "probe",
            "meta": json.dumps(meta), "annotationMetrics": metrics}
    st, t = http("POST", f"/task-content/{info['id']}/skip?windowId={W}", body)
    print(f"{label}: HTTP {st} {t[:150]}", flush=True)

GQL = "https://task-viewer-service.scilliance.com/v0/graphql"

def gql(opname, query, variables=None, timeout=30):
    b = json.dumps({"operationName": opname, "query": query, "variables": variables or {}}).encode()
    return http("POST", "/v0/graphql", b, timeout=timeout) if False else _gql(opname, query, variables, timeout)

def _gql(opname, query, variables=None, timeout=30):
    body = json.dumps({"operationName": opname, "query": query, "variables": variables or {}}).encode()
    r = urllib.request.Request(GQL, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:
        return -1, repr(e)[:200]

def read_skills(label):
    q = """query GetAnnotatorAccount($userId: String, $page: Int, $perPage: Int) {
      aamAnnotators(filter: {vendorId: [], skillId: [], status: "", nameContains: "", userId: $userId, sortBy: "", orderBy: "", full: true}, page: $page, perPage: $perPage) {
        accounts { userId skills { skillId skillName value certification } }
      } }"""
    st, t = _gql("GetAnnotatorAccount", q, {"userId": sub, "page": 0, "perPage": 1})
    cur = None
    try: cur = json.loads(t)["data"]["aamAnnotators"]["accounts"][0]["skills"]
    except Exception: pass
    print(f"{label}: {[s['skillId'] for s in cur] if cur else cur}", flush=True)
    return cur

def bulk(users, updates, removals, label):
    q = ('mutation bulkSkillUpdate { aamUsersSkillBatchUpdate(body: {reason: "pool-probe", '
         'users: %s, skillRemovals: %s, skillUpdates: %s}) { modifiedUsers errors { error userRef } } }'
         % (json.dumps(users), json.dumps(removals), json.dumps(updates)))
    st, t = _gql("bulkSkillUpdate", q)
    print(f"{label}: HTTP {st} {t[:300]}", flush=True)
    return t

# foreign skills from trophy (distinct, not held)
mine_ids = {"25941", "35865", "30129"}
foreign = []
seen = set()
for line in open("tests/trophy_vendor_directory/vendor_201_directory.jsonl", encoding="utf-8"):
    rec = json.loads(line)
    for sk in rec.get("skills") or []:
        sid = str(sk.get("skillId"))
        if sid not in mine_ids and sid not in seen and sid != "None":
            seen.add(sid); foreign.append((sid, sk.get("skillName")))
    if len(foreign) >= 4: break
print("foreign skills chosen:", foreign, flush=True)

before = read_skills("SKILLS BEFORE")
a = poll("POLL A (baseline)")
skip(a, "SKIP A")
bulk([sub], [f[0] for f in foreign], [], "BULK ASSIGN foreign")
mid = read_skills("SKILLS AFTER ASSIGN")
for i, lab in enumerate(["B", "C", "D"]):
    info = poll(f"POLL {lab}")
    skip(info, f"SKIP {lab}")
bulk([sub], [], [f[0] for f in foreign], "BULK REMOVE foreign (revert)")
after = read_skills("SKILLS AFTER REVERT")
print("skills restored:", after == before, flush=True)

# items narrow for OTHER with MetricItem discovery
def base_type_str(to):
    while to and to.get("kind") in ("NON_NULL", "LIST"):
        to = to.get("ofType") or {}
    return (to or {}).get("name")
q = 'query F { __type(name: "MetricItem") { fields { name type { name kind ofType { name kind } } } } }'
st, t = _gql("F", q)
scalars = []
try:
    for f in json.loads(t)["data"]["__type"]["fields"]:
        if base_type_str(f["type"]) in ("String", "Int", "Float", "Boolean", "ID"):
            scalars.append(f["name"])
except Exception:
    pass
print("MetricItem scalars:", scalars[:15], flush=True)
sel = " ".join(scalars[:8]) or "__typename"
yday = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400))
today = time.strftime("%Y-%m-%d", time.gmtime())
st, t = _gql("Dyn", "query Dyn($filter: ItemFilter!, $limit: Int) { items(filter: $filter, limit: $limit) { totalCount nodes { " + sel + " } } }",
             {"filter": {"userIds": [OTHER], "dateRange": [yday + "T00:00:00Z", today + "T23:59:59Z"]}, "limit": 2}, timeout=70)
print(f"\nitems(OTHER, fields) -> {st} : {t[:1200]}", flush=True)
print("\nDONE")
