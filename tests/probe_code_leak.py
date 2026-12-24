"""Read-only server-code exfiltration checks: .git/.env, actuator, swagger,
source maps, backup artifacts. GET only, short timeouts."""
import urllib.request, urllib.error, sys
sys.stdout.reconfigure(encoding='utf-8')

hosts = [
    "https://starshot.scilliance.com",
    "https://supervisor.scilliance.com",
    "https://task-viewer-service.scilliance.com",
]
paths = [
    "/.git/HEAD", "/.git/config", "/.env", "/.svn/entries",
    "/actuator/health", "/actuator/env", "/actuator/info", "/actuator/mappings",
    "/swagger-ui.html", "/swagger-ui/index.html", "/v3/api-docs", "/openapi.json",
    "/robots.txt", "/sitemap.xml",
    "/assets/bootstrap-BcbD1vKl.js.map",
    "/plugin/contrib/task-editor/1.3/task-editor/static/js/index.js.map",
    "/static/index-CuDzyYZJ.js.map",
    "/backup.zip", "/app.zip", "/server.zip",
]

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

opener = urllib.request.build_opener(NoRedirect)

for host in hosts:
    print(f"\n==== {host} ====")
    for p in paths:
        url = host + p
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with opener.open(req, timeout=8) as r:
                body = r.read(300)
                ct = r.headers.get("Content-Type", "")[:40]
                print(f"{p:55} -> {r.status} ct={ct} body={body[:120]!r}")
        except urllib.error.HTTPError as e:
            body = e.read(200)
            print(f"{p:55} -> {e.code} body={body[:100]!r}")
        except Exception as e:
            print(f"{p:55} -> ERR {e!r:.100}")
print("\nDONE")
