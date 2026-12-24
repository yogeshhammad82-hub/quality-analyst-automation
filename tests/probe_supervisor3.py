"""Fresh-token supervisor authorization mapping, single process:
passive CDP listen for any Authorization header (fallback: tab reload),
then immediately run GraphQL reads with the starshot token."""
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
print("passive listen 90s for fresh bearer...", flush=True)
grab(90)
if not tok:
    print("passive got nothing; reload-capture fallback", flush=True)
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
print("token len", len(tok), flush=True)

def b64d(s):
    s += "=" * (-len(s) % 4)
    return json.loads(base64.urlsafe_b64decode(s))
claims = b64d(tok.split(".")[1])
sub = claims.get("sub")
print("azp:", claims.get("azp"), "aud:", claims.get("aud"), "roles:", (claims.get("realm_access") or {}).get("roles"), "sub:", sub,
      "exp-in:", claims.get("exp", 0) - int(time.time()), "s")

GQL = "https://task-viewer-service.scilliance.com/v0/graphql"

def gql(opname, query, variables=None, bearer=None):
    body = json.dumps({"operationName": opname, "query": query, "variables": variables or {}}).encode() if opname else json.dumps({"query": query}).encode()
    r = urllib.request.Request(GQL, data=body, method="POST", headers={"Content-Type": "application/json"})
    if bearer:
        r.add_header("Authorization", "Bearer " + bearer)
    try:
        with urllib.request.urlopen(r, timeout=25) as resp:
            return resp.status, resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:
        return -1, repr(e)[:200]

st, t = gql(None, "{__typename}", bearer=tok)
print("\nCONTROL {__typename} (matrix shape) ->", st, t[:200])
st, t = gql("Introspect", "query Introspect { __typename }", bearer=tok)
print("CONTROL {__typename} (opname shape) ->", st, t[:200])

st, t = gql("Introspect", "query Introspect { __schema { queryType { fields { name } } mutationType { fields { name } } } }", bearer=tok)
print("\nINTROSPECTION ->", st)
try:
    d = json.loads(t)
    schema = d.get("data", {}).get("__schema", {})
    print("QUERY fields:", [f["name"] for f in (schema.get("queryType") or {}).get("fields") or []])
    print("MUTATION fields:", [f["name"] for f in (schema.get("mutationType") or {}).get("fields") or []])
    if d.get("errors"): print("errors:", json.dumps(d["errors"])[:400])
except Exception as e:
    print("parse err", e, t[:400])

st, t = gql("GetVendors", "query GetVendors { aamVendors { id name userCount } }", bearer=tok)
print("\nGetVendors ->", st, t[:600])

q_acc = """query GetAnnotatorAccount($userId: String, $dsId: String, $emailExact: [String], $status: String, $page: Int, $perPage: Int) {
  aamAnnotators(filter: { vendorId: [], skillId: [], status: $status, nameContains: "", userId: $userId, dsId: $dsId, emailExact: $emailExact, sortBy: "", orderBy: "", full: true }, page: $page, perPage: $perPage) {
    accounts { userId keycloakId providerId email fullName status vendor { id name } }
    pagination { totalItems totalPages pageNumber perPage }
  } }"""
st, t = gql("GetAnnotatorAccount", q_acc, {"userId": sub, "dsId": "", "status": "", "page": 0, "perPage": 1}, bearer=tok)
print("\nGetAnnotatorAccount(self) ->", st, t[:800])

st, t = gql("GetAnnotatorAccount", q_acc, {"userId": "", "dsId": "", "status": "", "page": 0, "perPage": 2}, bearer=tok)
print("\nGetAnnotatorAccount(list perPage=2) ->", st, t[:1000])
other_id = None
try:
    d = json.loads(t)
    for acc in (d.get("data") or {}).get("aamAnnotators", {}).get("accounts") or []:
        if acc.get("userId") and acc["userId"] != sub:
            other_id = acc["userId"]; break
except Exception:
    pass
print("other userId:", other_id)

today = time.strftime("%Y-%m-%d", time.gmtime())
q_tel = """query GetTelemetryUserDailySummary($ProviderId: String!, $UserId: String!, $StartTime: String!, $EndTime: String!, $Timezone: String) {
  telemetryPaymentUserDailySummary(ProviderId: $ProviderId, UserId: $UserId, StartTime: $StartTime, EndTime: $EndTime, Timezone: $Timezone) {
    data { providerId userId date totalSubmissions skippedSubmissions totalActiveTimeMs totalNetworkTimeMs totalBillableTimeMs }
  } }"""
st, t = gql("GetTelemetryUserDailySummary", q_tel,
            {"ProviderId": "idmsac", "UserId": sub, "StartTime": today + "T00:00:00Z", "EndTime": today + "T23:59:59Z"}, bearer=tok)
print("\nTelemetry(self) ->", st, t[:700])
if other_id:
    st, t = gql("GetTelemetryUserDailySummary", q_tel,
                {"ProviderId": "idmsac", "UserId": other_id, "StartTime": today + "T00:00:00Z", "EndTime": today + "T23:59:59Z"}, bearer=tok)
    print("\nTelemetry(OTHER) ->", st, t[:700])
print("\nDONE")
