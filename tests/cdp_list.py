import urllib.request, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
try:
    txt = urllib.request.urlopen("http://127.0.0.1:9222/json/list", timeout=5).read().decode()
    print(txt)
except Exception as e:
    print("ERR", e)
