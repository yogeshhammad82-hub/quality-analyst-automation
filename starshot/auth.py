"""OAuth2 password-grant authentication for programmatic access.

Replaces manual Apple ID + OTP browser login with direct Keycloak
authentication. Khumbhakaran wakes up and authenticates in code — no waiting.
"""
import json
import urllib.error
import urllib.parse
import urllib.request


def get_access_token(token_url, client_id, username, password,
                     scope="openid email profile offline_access"):
    """Authenticate via Keycloak password grant, return token dict.

    Raises RuntimeError on auth failure.
    """
    data = {
        "grant_type": "password",
        "client_id": client_id,
        "username": username,
        "password": password,
        "scope": scope,
    }
    body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        token_url,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"Password grant failed ({e.code}): {err_body}")


def set_auth_storage(page, token_info, domain="scilliance.com"):
    """Store tokens in the page's localStorage/sessionStorage via CDP.

    So the browser session is authenticated immediately — no Apple OTP wait.
    """
    scripts = []
    for key in ("access_token", "id_token", "refresh_token"):
        val = token_info.get(key)
        if val:
            scripts.append(
                f"localStorage.setItem('{key}', {json.dumps(val)});"
            )
            scripts.append(
                f"sessionStorage.setItem('{key}', {json.dumps(val)});"
            )
    if not scripts:
        return
    try:
        page.evaluate("() => { " + " ".join(scripts) + " }")
    except Exception:
        pass


def api_get(token, url, timeout=30):
    """Authenticated GET to a platform API endpoint."""
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        try:
            return json.loads(resp.read().decode("utf-8"))
        except Exception:
            return resp.read()


def api_post(token, url, body=None, timeout=30):
    """Authenticated POST to a platform API endpoint."""
    data = None
    headers = {"Authorization": f"Bearer {token}"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        try:
            return json.loads(resp.read().decode("utf-8"))
        except Exception:
            return resp.read()
