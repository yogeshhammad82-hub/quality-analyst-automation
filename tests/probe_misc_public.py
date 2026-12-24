import urllib.request, urllib.error, sys
sys.stdout.reconfigure(encoding='utf-8')

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

opener = urllib.request.build_opener(NoRedirect)
for url in [
    "https://starshot.scilliance.com/version.json",
    "https://starshot.scilliance.com/manifest.json",
    "https://supervisor.scilliance.com/version.json",
    "https://task-viewer-service.scilliance.com/version.json",
    "https://task-viewer-service.scilliance.com/health",
    "https://task-viewer-service.scilliance.com/ready",
]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with opener.open(req, timeout=10) as r:
            print(url, "->", r.status, r.headers.get("Content-Type", "")[:30], r.read(250))
    except urllib.error.HTTPError as e:
        print(url, "->", e.code, e.read(200))
    except Exception as e:
        print(url, "-> ERR", repr(e)[:120])
print("DONE")
