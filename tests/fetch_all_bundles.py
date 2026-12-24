import re, os, urllib.request

BASE = "https://starshot.scilliance.com"
os.makedirs("tests/bundles", exist_ok=True)

known = set()
pending = ["tests/bundles/" + f for f in os.listdir("tests/bundles")]
# start from home scripts list
html = open("tests/home.html", encoding="utf-8").read()
urls = sorted(set(re.findall(r'(?:src|href)="([^"]+)"', html)))
urls = [u for u in urls if u.endswith(".js")]
seen = set()
queue = list(urls)
fetch_re = re.compile(r'\.js')
while queue:
    u = queue.pop(0)
    if u in seen or not fetch_re.search(u):
        continue
    seen.add(u)
    try:
        data = urllib.request.urlopen(urllib.request.Request(BASE + u, headers={"User-Agent": "Mozilla/5.0"}), timeout=15).read()
    except Exception as e:
        print(f"FAIL {u}: {e}")
        continue
    fn = "tests/bundles/" + u.split("/")[-1]
    open(fn, "wb").write(data)
    for m in re.findall(r'"([^"]+\.js)"', data.decode("utf-8", "replace")):
        if m.startswith("/"):
            queue.append(m)
        elif not m.startswith("http"):
            queue.append(m)  # relative

print("downloaded:", sorted(seen))
