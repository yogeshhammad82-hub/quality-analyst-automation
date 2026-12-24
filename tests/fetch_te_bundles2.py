import re, os, sys, urllib.request

BASE = "https://starshot.scilliance.com/plugin/contrib/task-editor/1.3/task-editor/"
OUT = "tests/te_bundles2"
os.makedirs(OUT, exist_ok=True)

def fetch(u):
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
    try:
        return urllib.request.urlopen(req, timeout=20).read()
    except Exception as e:
        print("FAIL", u, e)
        return None

def resolve(u):
    if u.startswith("http"):
        return u
    return BASE + u.lstrip("./")

seen = set()
def walk(url, depth=0):
    if depth > 6 or url in seen:
        return
    seen.add(url)
    d = fetch(url)
    if d is None:
        return
    if url.endswith(".js"):
        fn = os.path.join(OUT, url.split("/")[-1])
        try:
            open(fn, "wb").write(d)
        except Exception:
            pass
        # find relative js refs in the js text
        for m in re.findall(rb'"([^"]+\.js)"', d):
            s = m.decode()
            if s.startswith("./") or s.startswith("../") or s.startswith("/"):
                walk(resolve(s), depth + 1)
        for m in re.findall(rb"'([^']+\.js)'", d):
            s = m.decode()
            if s.startswith("./") or s.startswith("../") or s.startswith("/"):
                walk(resolve(s), depth + 1)
    else:
        html = d.decode("utf-8", "replace")
        for s in re.findall(r'(?:src|href)="([^"]+\.js)"', html):
            walk(resolve(s), depth + 1)

walk(BASE)
print("done", len(seen))
for u in sorted(seen):
    print(u)
