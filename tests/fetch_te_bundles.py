import re, os, urllib.request, sys
BASE = "https://starshot.scilliance.com"
os.makedirs("tests/te_bundles", exist_ok=True)
seen = set()

def fetch(u):
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
    try:
        return urllib.request.urlopen(req, timeout=20).read()
    except Exception as e:
        print("FAIL", u, e)
        return None

def resolve(u):
    if u.startswith("http"): return u
    return BASE + "/plugin/contrib/task-editor/1.3/task-editor/" + u.lstrip("./")

def walk(u, depth=0):
    if depth > 5 or u in seen: return
    seen.add(u)
    d = fetch(u)
    if d is None: return
    html = d.decode("utf-8", "replace")
    for s in re.findall(r'(?:src|href)="([^"]+\.js)"', html):
        u2 = resolve(s)
        fn = "tests/te_bundles/" + u2.split("/")[-1]
        try:
            data = fetch(u2)
            if data: open(fn, "wb").write(data)
        except Exception:
            pass
        walk(u2, depth+1)

walk(BASE + "/plugin/contrib/task-editor/1.3/task-editor/")
print("done", len(seen))
