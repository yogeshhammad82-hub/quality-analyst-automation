"""Token-validation matrix: does the server verify signature / expiry /
audience / alg, or merely decode presence?

Discriminators:
- payments POST /payments/query/user-daily-summary: 401 = auth rejected,
  400/200 = auth gate passed (params checked after auth).
- supervisor GraphQL {__typename}: 401 Unauthorized vs 200.
"""
import json, urllib.request, urllib.error, sys, base64, copy
sys.stdout.reconfigure(encoding='utf-8')

def b64u(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")

def b64d(s):
    s += "=" * (-len(s) % 4)
    return json.loads(base64.urlsafe_b64decode(s))

def enc(obj):
    return b64u(json.dumps(obj, separators=(",", ":")).encode())

tok = ""
for l in open("tests/captured_confirm2.jsonl", encoding="utf-8"):
    if l.strip():
        a = json.loads(l).get("authorization") or ""
        if a.lower().startswith("bearer "):
            tok = a[7:]
assert tok, "no token in capture file"
h, p, s = tok.split(".")
hdr, pay = b64d(h), b64d(p)
print("real token: alg", hdr.get("alg"), "aud", pay.get("aud"), "azp", pay.get("azp"), "exp", pay.get("exp"))
print("realm_access:", json.dumps(pay.get("realm_access"))[:250])
sub = pay.get("sub")
today = __import__("time").strftime("%Y-%m-%d", __import__("time").gmtime())
pay_body = json.dumps({"users": [{"providerId": "idmsac", "userId": sub}],
                       "startTime": today + "T00:00:00Z", "endTime": today + "T23:59:59Z"}).encode()

# forged variants
pay_admin = copy.deepcopy(pay)
ra = pay_admin.get("realm_access") or {}
ra["roles"] = list(ra.get("roles") or []) + ["permission_admin", "permission_ops-admin"]
pay_admin["realm_access"] = ra
pay_aud = copy.deepcopy(pay); pay_aud["aud"] = "supervisor"
pay_exp = copy.deepcopy(pay); pay_exp["exp"] = 1000000000  # 2001

variants = [
    ("none", None),
    ("garbage", "garbage"),
    ("a.b.c", "a.b.c"),
    ("REAL", tok),
    ("tampered+admin-roles (orig sig)", enc(hdr) + "." + enc(pay_admin) + "." + s),
    ("tampered+admin-roles (empty sig)", enc(hdr) + "." + enc(pay_admin) + "."),
    ("alg=none admin (empty sig)", enc({"alg": "none", "typ": "JWT"}) + "." + enc(pay_admin) + "."),
    ("alg=none real claims (empty sig)", enc({"alg": "none", "typ": "JWT"}) + "." + enc(pay) + "."),
    ("wrong-aud supervisor (orig sig)", enc(hdr) + "." + enc(pay_aud) + "." + s),
    ("expired 2001 (orig sig)", enc(hdr) + "." + enc(pay_exp) + "." + s),
]

def http(method, url, body=None, authval=None, extra=None):
    r = urllib.request.Request(url, data=body, method=method)
    if body is not None:
        r.add_header("Content-Type", "application/json")
    if authval is not None:
        r.add_header("Authorization", authval)
    if extra:
        for k, v in extra.items():
            r.add_header(k, v)
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:
        return -1, repr(e)[:150]

PAY = "https://starshot.scilliance.com/payments/query/user-daily-summary"
GQL = "https://task-viewer-service.scilliance.com/v0/graphql"
GQLDEV = "https://task-viewer-service.dev01.scilliance.com/v0/graphql"
gqlbody = json.dumps({"query": "{__typename}"}).encode()

print("\n--- payments endpoint ---")
for label, t in variants:
    authval = ("Bearer " + t) if t is not None else None
    st, b = http("POST", PAY, pay_body, authval)
    print(f"{label:38} -> {st} : {b[:130]}")

print("\n--- supervisor graphql {__typename} ---")
for label, t in variants:
    authval = ("Bearer " + t) if t is not None else None
    st, b = http("POST", GQL, gqlbody, authval)
    print(f"{label:38} -> {st} : {b[:130]}")

print("\n--- header-shape variants (payments) ---")
st, b = http("POST", PAY, pay_body, tok)  # raw JWT, no Bearer prefix
print(f"{'raw JWT no Bearer':38} -> {st} : {b[:130]}")
st, b = http("POST", PAY, pay_body, None, extra={"X-Access-Token": tok})
print(f"{'X-Access-Token only':38} -> {st} : {b[:130]}")
st, b = http("POST", PAY, pay_body, "Bearer")
print(f"{'Bearer alone':38} -> {st} : {b[:130]}")
st, b = http("POST", PAY, pay_body, "bearer " + tok)
print(f"{'lowercase bearer':38} -> {st} : {b[:130]}")

print("\n--- dev01 graphql ---")
for label, t in [("noauth", None), ("REAL prod token", tok)]:
    authval = ("Bearer " + t) if t else None
    st, b = http("POST", GQLDEV, gqlbody, authval)
    print(f"dev01 {label:20} -> {st} : {b[:160]}")
print("DONE")
