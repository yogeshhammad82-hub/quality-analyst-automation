"""Supervisor mutation authorization probes (bogus/no-op inputs only):
error-ordering distinguishes Forbidden (enforced) from validation/not-found
(callable). Plus export-download IDOR check (headers only, no file fetch).
Read PinnedGuidelines first; re-set identical value = harmless proof."""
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

def show(label, st, t, n=600):
    print(f"\n{label} -> {st} : {t[:n]}", flush=True)
    return t

# input type shapes
for tn in ["SubmitFeedbackInput", "UpdateFeedbackInput", "CreateVendorScoreExportInput"]:
    q = 'query T { __type(name: "%s") { inputFields { name type { name kind ofType { name kind } } } } }' % tn
    show(f"__type {tn}", *gql("T", q), 900)

# current pins (read), then identical re-set
t_pins = show("PinnedGuidelines(read)", *gql("PinnedGuidelines", "query PinnedGuidelines { pinnedGuidelines { guidelineIds } }"))
pins = []
try:
    pins = (json.loads(t_pins).get("data") or {}).get("pinnedGuidelines", {}).get("guidelineIds") or []
except Exception:
    pass
print("current pins:", pins, flush=True)

BOGUS = "00000000-0000-0000-0000-000000000000"
show("voteFeedback(bogus id)", *gql("VoteFeedback",
     "mutation VoteFeedback($id: ID!) { voteFeedback(id: $id) { __typename } }", {"id": BOGUS}))
show("updateFeedback(bogus id, empty input)", *gql("UpdateFeedback",
     "mutation UpdateFeedback($id: ID!, $input: UpdateFeedbackInput!) { updateFeedback(id: $id, input: $input) { __typename } }",
     {"id": BOGUS, "input": {}}))
show("submitFeedback(empty input)", *gql("SubmitFeedback",
     "mutation SubmitFeedback($input: SubmitFeedbackInput!) { submitFeedback(input: $input) { __typename } }",
     {"input": {}}))
show("bulkSkillUpdate(empty users)", *gql("bulkSkillUpdate",
     'mutation bulkSkillUpdate { aamUsersSkillBatchUpdate(body: {reason: "authz-probe", users: [], skillRemovals: [], skillUpdates: []}) { modifiedUsers errors { error userRef } } }'))
show("createVendorScoreExport(bogus vendor)", *gql("CreateVendorScoreExport",
     "mutation CreateVendorScoreExport($input: CreateVendorScoreExportInput!) { createVendorScoreExport(input: $input) { __typename } }",
     {"input": {"vendorId": "999999", "evaluationConfigIds": [], "startDate": "2026-01-01", "endDate": "2026-01-02", "includeUserDetails": False}}))
show("setPinnedGuidelines(identical re-set)", *gql("SetPinnedGuidelines",
     "mutation SetPinnedGuidelines($guidelineIds: [String!]!) { setPinnedGuidelines(guidelineIds: $guidelineIds) { guidelineIds } }",
     {"guidelineIds": pins}))

# export list + download probe (headers only)
t_exp = show("scoreExportList(201)", *gql("ScoreExportList",
     "query ScoreExportList($vendorId: String, $limit: Int) { scoreExportList(type: VENDOR, vendorId: $vendorId, limit: $limit) { total exports { id status vendorId } } }",
     {"vendorId": "201", "limit": 3}), 900)
exp_id = None
try:
    exps = (json.loads(t_exp).get("data") or {}).get("scoreExportList", {}).get("exports") or []
    if exps: exp_id = exps[0].get("id")
except Exception:
    pass

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

opener = urllib.request.build_opener(NoRedirect)
for eid in [x for x in ["1", "0", BOGUS, exp_id] if x]:
    r = urllib.request.Request(f"https://task-viewer-service.scilliance.com/v0/exports/{eid}/download", method="GET",
                                 headers={"Authorization": "Bearer " + tok})
    try:
        with opener.open(r, timeout=20) as resp:
            print(f"\nGET /v0/exports/{eid}/download -> {resp.status} Location: {resp.headers.get('Location')} len={resp.headers.get('Content-Length')}", flush=True)
    except urllib.error.HTTPError as e:
        print(f"\nGET /v0/exports/{eid}/download -> {e.code} Location: {e.headers.get('Location')} body: {e.read()[:150]}", flush=True)
    except Exception as e:
        print(f"\nGET /v0/exports/{eid}/download -> ERR {e!r:.150}", flush=True)
print("\nDONE")
