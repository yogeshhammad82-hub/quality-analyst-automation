"""Supervisor GraphQL audience/authorization probe.

Tests whether a starshot-client Keycloak token is accepted by
task-viewer-service /v0/graphql (prod + dev01), and if so, which
read operations answer for a low-privilege annotator token.
Read-only operations only.
"""
import json, time, urllib.request, urllib.error, sys, base64
sys.stdout.reconfigure(encoding='utf-8')

def gettok():
    import os
    p = "tests/captured_confirm2.jsonl"
    if os.path.exists(p):
        for l in open(p, encoding='utf-8'):
            if l.strip():
                a = json.loads(l).get("authorization") or ""
                if a.lower().startswith("bearer "):
                    return a[7:]
    # CDP fallback: reload tab and capture bearer (same pattern as probe_daycheck)
    import websocket
    BASE = "http://127.0.0.1:9222"
    targets = json.loads(urllib.request.urlopen(BASE + "/json/list", timeout=15).read())
    mine = [t for t in targets if t.get("type") == "page" and "starshot.scilliance.com" in (t.get("url") or "")]
    assert mine, "no tab"
    ws = websocket.create_connection(mine[0]["webSocketDebuggerUrl"], timeout=10)
    ws.settimeout(1)
    auth = {}
    def pump(seconds):
        end = time.time() + seconds
        while time.time() < end:
            try: raw = ws.recv()
            except websocket.WebSocketTimeoutException: continue
            except Exception: break
            try: msg = json.loads(raw)
            except Exception: continue
            yield msg
    def send(method, params, ident):
        ws.send(json.dumps({"id": ident, "method": method, "params": params}))
    send("Runtime.enable", {}, 10)
    send("Runtime.evaluate", {"expression": "location.href='https://starshot.scilliance.com/'", "returnByValue": True}, 101)
    end = time.time() + 3
    while time.time() < end:
        for m in pump(1): pass
        break
    send("Network.enable", {}, 1)
    for _ in range(20):
        for m in pump(1):
            if m.get("method") == "Network.requestWillBeSent":
                req = (m.get("params") or {}).get("request") or {}
                for k, v in (req.get("headers") or {}).items():
                    if k.lower() == "authorization" and v.lower().startswith("bearer "):
                        auth["token"] = v[7:]
        if auth.get("token"): break
    ws.close()
    return auth.get("token", "")

tok = gettok()
assert tok, "no token"
def b64d(s):
    s += "=" * (-len(s) % 4)
    return json.loads(base64.urlsafe_b64decode(s))
claims = b64d(tok.split(".")[1])
print("token aud:", claims.get("aud"), "azp:", claims.get("azp"))
print("realm_access:", json.dumps(claims.get("realm_access"))[:300])
print("resource_access keys:", list((claims.get("resource_access") or {}).keys()))
sub = claims.get("sub")
print("sub:", sub)

def gql(base, opname, query, variables=None, token=None):
    body = json.dumps({"operationName": opname, "query": query, "variables": variables or {}}).encode()
    r = urllib.request.Request(base + "/v0/graphql", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    if token:
        r.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:
        return -1, repr(e)[:200]

PROD = "https://task-viewer-service.scilliance.com"
DEV = "https://task-viewer-service.dev01.scilliance.com"

for label, base, token in [
    ("prod noauth", PROD, None),
    ("prod starshot-token", PROD, tok),
    ("dev01 noauth", DEV, None),
    ("dev01 starshot-token", DEV, tok),
]:
    st, t = gql(base, None, "{__typename}", token=token)
    print(f"{label:24} {{__typename}} -> {st} : {t[:220]}")

# whoami-style + basic reads on prod with starshot token
st, t = gql(PROD, "GetVendors", "query GetVendors { aamVendors { id name userCount } }", token=tok)
print("GetVendors ->", st, t[:400])

today = time.strftime("%Y-%m-%d", time.gmtime())
q = """query GetTelemetryUserDailySummary($ProviderId: String!, $UserId: String!, $StartTime: String!, $EndTime: String!, $Timezone: String) {
  telemetryPaymentUserDailySummary(ProviderId: $ProviderId, UserId: $UserId, StartTime: $StartTime, EndTime: $EndTime, Timezone: $Timezone) {
    data { providerId userId date totalSubmissions totalActiveTimeMs totalNetworkTimeMs totalBillableTimeMs }
  } }"""
st, t = gql(PROD, "GetTelemetryUserDailySummary", q,
            {"ProviderId": "idmsac", "UserId": sub, "StartTime": today + "T00:00:00Z", "EndTime": today + "T23:59:59Z"}, token=tok)
print("GetTelemetryUserDailySummary(self) ->", st, t[:500])

q2 = """query GetAnnotatorAccount($userId: String, $page: Int, $perPage: Int) {
  aamAnnotators(filter: {vendorId: [], skillId: [], status: "", nameContains: "", userId: $userId, sortBy: "", orderBy: "", full: true}, page: $page, perPage: $perPage) {
    accounts { userId keycloakId providerId email fullName status vendor { id name } }
    pagination { totalItems totalPages }
  } }"""
st, t = gql(PROD, "GetAnnotatorAccount", q2, {"userId": sub, "page": 0, "perPage": 1}, token=tok)
print("GetAnnotatorAccount(self) ->", st, t[:600])
print("DONE")
