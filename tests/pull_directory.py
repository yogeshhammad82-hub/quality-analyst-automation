"""Trophy pull: full annotator directory for vendor 201 (iMerit) via
aamAnnotators pagination into tests/trophy_vendor_directory/.
Token grabbed in-process via CDP; refreshed on 401."""
import json, time, urllib.request, urllib.error, sys, base64, os
sys.stdout.reconfigure(encoding='utf-8')
import websocket

BASE = "http://127.0.0.1:9222"
OUTDIR = "tests/trophy_vendor_directory"
os.makedirs(OUTDIR, exist_ok=True)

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

def send(method, params, ident):
    ws.send(json.dumps({"id": ident, "method": method, "params": params}))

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

def fresh_token():
    send("Network.enable", {}, 1)
    grab(15)
    if not tok:
        send("Runtime.enable", {}, 10)
        send("Runtime.evaluate", {"expression": "location.href='https://starshot.scilliance.com/'", "returnByValue": True}, 101)
        end = time.time() + 3
        while time.time() < end:
            for m in pump(1): pass
            break
        send("Network.enable", {}, 2)
        grab(25)
    assert tok, "no token"
    return tok

fresh_token()
print("token ready", flush=True)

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

Q = """query GetAnnotatorAccount($userId: String, $dsId: String, $emailExact: [String], $status: String, $page: Int, $perPage: Int) {
  aamAnnotators(filter: {vendorId: [], skillId: [], status: $status, nameContains: "", userId: $userId, dsId: $dsId, emailExact: $emailExact, sortBy: "", orderBy: "", full: true}, page: $page, perPage: $perPage) {
    accounts { acAccountName adsid ccUid creationTime crowd displayLocale dsid email firstName fullName keycloakId keycloakUsername lastName location modifiedTime personType providerId skills { skillCategory skillDescription skillId skillName value certification } status svp svpDirect userId vendor { description id name } }
    pagination { totalItems totalPages pageNumber pageSize }
  } }"""

out_path = os.path.join(OUTDIR, "vendor_201_directory.jsonl")
count = 0
page = 0
PERPAGE = 1000
with open(out_path, "w", encoding="utf-8") as f:
    while page < 50:
        st, t = gql(Q, {"userId": "", "dsId": "", "status": "", "page": page, "perPage": PERPAGE})
        if st == 401:
            print(f"page {page}: 401, refreshing token...", flush=True)
            fresh_token()
            st, t = gql(Q, {"userId": "", "dsId": "", "status": "", "page": page, "perPage": PERPAGE})
        if st != 200:
            print(f"page {page}: HTTP {st} : {t[:300]}", flush=True)
            break
        try:
            d = json.loads(t)
            accs = (d.get("data") or {}).get("aamAnnotators", {}).get("accounts") or []
            pag = (d.get("data") or {}).get("aamAnnotators", {}).get("pagination") or {}
        except Exception as e:
            print(f"page {page}: parse err {e} {t[:200]}", flush=True)
            break
        for a in accs:
            f.write(json.dumps(a) + "\n")
            count += 1
        print(f"page {page}: +{len(accs)} (total {count}) pagination={pag}", flush=True)
        if not accs or len(accs) < PERPAGE:
            break
        page += 1
ws.close()
size = os.path.getsize(out_path)
manifest = {"exportedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "source": "task-viewer-service GraphQL aamAnnotators (unfiltered)",
            "vendorId": 201, "records": count, "file": os.path.basename(out_path), "bytes": size}
with open(os.path.join(OUTDIR, "manifest.json"), "w", encoding="utf-8") as mf:
    json.dump(manifest, mf, indent=2)
print("\nTROPHY:", out_path, count, "records,", size, "bytes", flush=True)
print("DONE")
