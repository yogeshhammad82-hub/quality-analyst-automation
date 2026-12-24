import urllib.request, urllib.error, json, sys

BASE = "https://starshot.scilliance.com"

PATHS = [
    "/",
    "/api",
    "/graphql",
    "/v0/graphql",
    "/user-daily-summary",
    "/payments/query/user-daily-summary",
    "/task-content",
    "/tasks",
    "/telemetry",
    "/health",
    "/healthz",
    "/login",
    "/signin",
    "/register",
    "/openapi.json",
    "/docs",
    "/metrics",
    "/admin",
    "/config",
    "/plugin",
    "/plugin/contrib",
    "/plugin/contrib/task-editor",
    "/auth",
    "/favicon.ico",
]

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"

def probe(path):
    url = BASE + path
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            body = r.read()
            return r.status, dict(r.headers), body[:300]
    except urllib.error.HTTPError as e:
        body = e.read()
        return e.code, dict(e.headers), body[:300]
    except Exception as e:
        return -1, {}, str(e).encode()[:300]

for p in PATHS:
    try:
        status, hdrs, body = probe(p)
        print(f"{p} -> {status}")
        for k in ("Server", "X-Powered-By", "Content-Type"):
            if k in hdrs:
                print(f"   {k}: {hdrs[k]}")
        print(f"   body: {body[:200]!r}")
    except Exception as e:
        print(f"{p} -> EXC {e}")
