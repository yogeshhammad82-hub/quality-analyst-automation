import urllib.request, re, os

BASE = "https://starshot.scilliance.com"
html = open("tests/home.html", encoding="utf-8").read()

scripts = sorted(set(re.findall(r'(?:src|href)="([^"]+)"', html)))
urls = [s for s in scripts if s.endswith(".js")]
os.makedirs("tests/bundles", exist_ok=True)

interesting = re.compile(r"payments|telemetry|graphql|task-content|user-daily-summary|fetch\(|axios|/api/|/v0/|supervisord|daily-summary|totalBillable|hours|billable", re.I)

for u in urls:
    try:
        data = urllib.request.urlopen(urllib.request.Request(BASE + u, headers={"User-Agent": "Mozilla/5.0"}), timeout=15).read()
    except Exception as e:
        print(f"FAIL {u}: {e}")
        continue
    fn = "tests/bundles/" + u.split("/")[-1]
    open(fn, "wb").write(data)
    print(f"== {u} ({len(data)} bytes)")
    text = data.decode("utf-8", "replace")
    for line in text.splitlines():
        if interesting.search(line):
            print("   ", line[:300])
