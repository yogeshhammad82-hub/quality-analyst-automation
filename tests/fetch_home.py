import urllib.request, re

url = "https://starshot.scilliance.com/"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0 Safari/537.36"})
html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "replace")
open("tests/home.html", "w", encoding="utf-8").write(html)
for m in re.findall(r'(?:src|href)="([^"]+)"', html):
    print(m)
