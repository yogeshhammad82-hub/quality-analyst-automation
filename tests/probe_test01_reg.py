"""Test01/dev01 Keycloak dynamic registration attempt + (if issued)
client_credentials token -> test01 GraphQL {__typename}/introspection."""
import json, urllib.request, urllib.error, urllib.parse, sys, base64
sys.stdout.reconfigure(encoding='utf-8')

def req(method, url, body=None, ctype='application/json', timeout=20):
    r = urllib.request.Request(url, data=body, method=method)
    if body is not None: r.add_header('Content-Type', ctype)
    r.add_header('User-Agent', 'Mozilla/5.0')
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:
        return -1, repr(e)[:200]

def b64d(s):
    s += '=' * (-len(s) % 4)
    return json.loads(base64.urlsafe_b64decode(s))

for env, auth_host in [('test01', 'auth.test01.scilliance.com'), ('dev01', 'auth.dev01.scilliance.com')]:
    reg_url = f'https://{auth_host}/auth/realms/tag-crowd/clients-registrations/openid-connect'
    payload = {"redirect_uris": ["https://starshot.test01.scilliance.com/"],
               "client_name": "authz-probe", "grant_types": ["authorization_code", "client_credentials"],
               "response_types": ["code"], "token_endpoint_auth_method": "client_secret_post", "scope": "openid"}
    st, t = req('POST', reg_url, json.dumps(payload).encode())
    print(f"\n{env} REGISTRATION -> {st} : {t[:500]}", flush=True)
    if st not in (200, 201):
        continue
    try:
        d = json.loads(t)
    except Exception:
        continue
    cid = d.get('client_id'); secret = d.get('client_secret')
    print(f"{env} client_id={cid} secret_present={bool(secret)} keys={list(d.keys())}", flush=True)
    if not (cid and secret):
        continue
    # client_credentials
    form = urllib.parse.urlencode({'grant_type': 'client_credentials', 'client_id': cid, 'client_secret': secret}).encode()
    tok_url = f'https://{auth_host}/auth/realms/tag-crowd/protocol/openid-connect/token'
    st2, t2 = req('POST', tok_url, form, ctype='application/x-www-form-urlencoded')
    print(f"{env} CLIENT_CREDENTIALS -> {st2} : {t2[:300]}", flush=True)
    if st2 != 200:
        continue
    try:
        at = json.loads(t2).get('access_token') or ''
        c = b64d(at.split('.')[1])
        print(f"{env} token aud={c.get('aud')} azp={c.get('azp')} iss={c.get('iss')} realm_roles={(c.get('realm_access') or {}).get('roles')} resource_keys={list((c.get('resource_access') or {}).keys())}", flush=True)
    except Exception as e:
        print('decode err', e); continue
    base = f'https://task-viewer-service.{env}.scilliance.com/v0/graphql'
    body = json.dumps({'query': '{__typename}'}).encode()
    r = urllib.request.Request(base, data=body, method='POST', headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + at})
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            print(f"{env} GRAPHQL {{__typename}} -> {resp.status} : {resp.read()[:300]}", flush=True)
    except urllib.error.HTTPError as e:
        print(f"{env} GRAPHQL {{__typename}} -> {e.code} : {e.read()[:300]}", flush=True)
    # introspection field names if accepted
    q = 'query Intro { __schema { queryType { fields { name } } mutationType { fields { name } } } }'
    body2 = json.dumps({'operationName': 'Intro', 'query': q, 'variables': {}}).encode()
    r2 = urllib.request.Request(base, data=body2, method='POST', headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + at})
    try:
        with urllib.request.urlopen(r2, timeout=25) as resp:
            txt = resp.read().decode('utf-8', 'replace')
            print(f"{env} INTROSPECT -> {resp.status} : {txt[:600]}", flush=True)
    except urllib.error.HTTPError as e:
        print(f"{env} INTROSPECT -> {e.code} : {e.read()[:300]}", flush=True)
print('\nDONE')
