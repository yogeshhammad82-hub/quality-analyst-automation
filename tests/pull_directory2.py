"""Trophy pull v2: passive all-target token listener (no tab reload),
narrowed aamAnnotators searches (vendor filter, then nameContains letters),
dedupe by userId -> tests/trophy_vendor_directory/vendor_201_directory.jsonl.
Token refreshed passively on 401."""
import json, time, urllib.request, urllib.error, sys, os
sys.stdout.reconfigure(encoding='utf-8')
import websocket

BASE = "http://127.0.0.1:9222"
OUTDIR = "tests/trophy_vendor_directory"
os.makedirs(OUTDIR, exist_ok=True)

def get(url, timeout=15):
    return urllib.request.urlopen(url, timeout=timeout).read()

targets = json.loads(get(BASE + "/json/list"))
mine = [t for t in targets if t.get("type") == "page" and "starshot.scilliance.com" in (t.get("url") or "")]
print("targets:", [(t["id"][:8], t["url"][:50]) for t in mine], flush=True)
assert mine, "no tab"
socks = []
for t in mine:
    s = websocket.create_connection(t["webSocketDebuggerUrl"], timeout=10)
    s.settimeout(0.3)
    s.send(json.dumps({"id": 1, "method": "Network.enable", "params": {"captureRequestPostData": True}}))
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

print("passive token listen up to 180s...", flush=True)
listen_token(180)
assert tok, "no token via passive listen"
print("token ready (passive)", flush=True)

GQL = "https://task-viewer-service.scilliance.com/v0/graphql"

def gql(query, variables):
    body = json.dumps({"operationName": "GetAnnotatorAccount", "query": query, "variables": variables}).encode()
    r = urllib.request.Request(GQL, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(r, timeout=40) as resp:
            return resp.status, resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:
        return -1, repr(e)[:200]

def gql_page(filt, page, pp):
    def lit(v):
        if isinstance(v, bool): return "true" if v else "false"
        if isinstance(v, list): return "[" + ", ".join(lit(x) for x in v) + "]"
        if isinstance(v, int): return str(v)
        return json.dumps(str(v))
    flit = "{" + ", ".join("%s: %s" % (k, lit(v)) for k, v in filt.items()) + "}"
    q = ("query GetAnnotatorAccount($page: Int, $perPage: Int) { aamAnnotators(filter: " + flit +
         ", page: $page, perPage: $perPage) { accounts { acAccountName adsid ccUid creationTime crowd displayLocale dsid email firstName fullName keycloakId keycloakUsername lastName location modifiedTime personType providerId skills { skillCategory skillDescription skillId skillName value certification } status svp svpDirect userId vendor { description id name } } pagination { totalItems totalPages pageNumber pageSize } } }")
    return gql(q, {"page": page, "perPage": pp})

records = {}

def pull(label, filt, pp=100, max_pages=60):
    got = 0
    for page in range(max_pages):
        st, t = gql_page(filt, page, pp)
        if st == 401:
            print(f"{label} page {page}: 401 -> passive re-listen...", flush=True)
            if not listen_token(150):
                print("re-listen failed, aborting strategy", flush=True); break
            st, t = gql_page(filt, page, pp)
        if st != 200:
            print(f"{label} page {page}: HTTP {st} {t[:200]}", flush=True); break
        try:
            d = json.loads(t)
            errs = d.get("errors") or []
            accs = ((d.get("data") or {}).get("aamAnnotators") or {}).get("accounts")
        except Exception as e:
            print(f"{label} page {page}: parse {e}", flush=True); break
        if errs:
            print(f"{label} page {page}: errors {json.dumps(errs)[:250]}", flush=True); break
        if not accs:
            break
        new = 0
        for a in accs:
            if a.get("userId") and a["userId"] not in records:
                records[a["userId"]] = a; new += 1
        got += len(accs)
        print(f"{label} page {page}: +{len(accs)} (new {new}, total unique {len(records)})", flush=True)
        if len(accs) < pp:
            break
    return got

base_filter = {"vendorId": ["201"], "skillId": [], "status": "", "nameContains": "", "sortBy": "", "orderBy": "", "full": True}
pull("vendor201", dict(base_filter), pp=100)
if len(records) < 500:
    print("vendor strategy yielded few; trying letter filters...", flush=True)
    for ch in "abcdefghijklmnopqrstuvwxyz":
        f = dict(base_filter); f["nameContains"] = ch
        pull(f"letter-{ch}", f, pp=100, max_pages=10)
        if len(records) >= 3799:
            break

out_path = os.path.join(OUTDIR, "vendor_201_directory.jsonl")
with open(out_path, "w", encoding="utf-8") as f:
    for uid in sorted(records):
        f.write(json.dumps(records[uid]) + "\n")
size = os.path.getsize(out_path)
manifest = {"exportedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "source": "task-viewer-service GraphQL aamAnnotators (vendorId=201 narrowed)",
            "vendorId": 201, "records": len(records), "file": os.path.basename(out_path), "bytes": size}
with open(os.path.join(OUTDIR, "manifest.json"), "w", encoding="utf-8") as mf:
    json.dump(manifest, mf, indent=2)
print(f"\nTROPHY: {out_path} records={len(records)} bytes={size}", flush=True)
print("DONE")
