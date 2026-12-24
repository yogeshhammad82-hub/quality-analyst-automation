"""Supervisor GraphQL authorization mapping with the starshot-client token.
Read-only operations: introspection (field names), vendors, annotator
accounts (self + minimal list sample), telemetry summary (self + one other
user if enumeration yields one)."""
import json, urllib.request, urllib.error, sys, base64, time
sys.stdout.reconfigure(encoding='utf-8')

tok = ""
for l in open("tests/captured_confirm2.jsonl", encoding="utf-8"):
    if l.strip():
        a = json.loads(l).get("authorization") or ""
        if a.lower().startswith("bearer "):
            tok = a[7:]
assert tok, "no token"

def b64d(s):
    s += "=" * (-len(s) % 4)
    return json.loads(base64.urlsafe_b64decode(s))
claims = b64d(tok.split(".")[1])
sub = claims.get("sub")
print("azp:", claims.get("azp"), "aud:", claims.get("aud"), "roles:", (claims.get("realm_access") or {}).get("roles"), "sub:", sub)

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

# 1. introspection: field names only
q_intro = """query Introspect { __schema { queryType { fields { name } } mutationType { fields { name } } } }"""
st, t = gql("Introspect", q_intro)
print("\nINTROSPECTION ->", st)
try:
    d = json.loads(t)
    schema = d.get("data", {}).get("__schema", {})
    qt = [f["name"] for f in (schema.get("queryType") or {}).get("fields") or []]
    mt = [f["name"] for f in (schema.get("mutationType") or {}).get("fields") or []]
    print("QUERY fields:", qt)
    print("MUTATION fields:", mt)
    if d.get("errors"):
        print("errors:", json.dumps(d["errors"])[:400])
except Exception as e:
    print("parse err", e, t[:400])

# 2. vendors
st, t = gql("GetVendors", "query GetVendors { aamVendors { id name userCount } }")
print("\nGetVendors ->", st, t[:500])

# 3. annotator account: self
q_acc = """query GetAnnotatorAccount($userId: String, $dsId: String, $emailExact: [String], $status: String, $page: Int, $perPage: Int) {
  aamAnnotators(filter: { vendorId: [], skillId: [], status: $status, nameContains: "", userId: $userId, dsId: $dsId, emailExact: $emailExact, sortBy: "", orderBy: "", full: true }, page: $page, perPage: $perPage) {
    accounts { userId keycloakId providerId email fullName status vendor { id name } }
    pagination { totalItems totalPages pageNumber perPage }
  } }"""
st, t = gql("GetAnnotatorAccount", q_acc, {"userId": sub, "dsId": "", "status": "", "page": 0, "perPage": 1})
print("\nGetAnnotatorAccount(self) ->", st, t[:700])

# 4. annotator enumeration sample: no user filter, tiny page
st, t = gql("GetAnnotatorAccount", q_acc, {"userId": "", "dsId": "", "status": "", "page": 0, "perPage": 2})
print("\nGetAnnotatorAccount(list, perPage=2) ->", st, t[:900])
other_id = None
try:
    d = json.loads(t)
    for acc in (d.get("data") or {}).get("aamAnnotators", {}).get("accounts") or []:
        if acc.get("userId") and acc["userId"] != sub:
            other_id = acc["userId"]
            break
except Exception:
    pass
print("other userId from list:", other_id)

# 5. telemetry: self, then other user if available
today = time.strftime("%Y-%m-%d", time.gmtime())
q_tel = """query GetTelemetryUserDailySummary($ProviderId: String!, $UserId: String!, $StartTime: String!, $EndTime: String!, $Timezone: String) {
  telemetryPaymentUserDailySummary(ProviderId: $ProviderId, UserId: $UserId, StartTime: $StartTime, EndTime: $EndTime, Timezone: $Timezone) {
    data { providerId userId date totalSubmissions skippedSubmissions totalActiveTimeMs totalNetworkTimeMs totalBillableTimeMs }
  } }"""
st, t = gql("GetTelemetryUserDailySummary", q_tel,
            {"ProviderId": "idmsac", "UserId": sub, "StartTime": today + "T00:00:00Z", "EndTime": today + "T23:59:59Z"})
print("\nTelemetry(self) ->", st, t[:600])
if other_id:
    st, t = gql("GetTelemetryUserDailySummary", q_tel,
                {"ProviderId": "idmsac", "UserId": other_id, "StartTime": today + "T00:00:00Z", "EndTime": today + "T23:59:59Z"})
    print("\nTelemetry(OTHER user) ->", st, t[:600])
print("\nDONE")
