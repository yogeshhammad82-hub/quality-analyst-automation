"""Export session via raw CDP: Network.getAllCookies + localStorage dump.
Filters to scilliance.com / apple.com domains. Writes session.json (gitignored)."""
import json, urllib.request, sys, os
sys.stdout.reconfigure(encoding='utf-8')
import websocket

targets = json.loads(urllib.request.urlopen('http://127.0.0.1:9222/json/list', timeout=10).read())
pages = [t for t in targets if t.get('type') == 'page' and 'starshot.scilliance.com' in (t.get('url') or '')]
assert pages, 'no starshot page'
ws = websocket.create_connection(pages[0]['webSocketDebuggerUrl'], timeout=15)
ws.settimeout(20)
out = {'cookies': [], 'origins': []}

def call(method, params, ident):
    ws.send(json.dumps({'id': ident, 'method': method, 'params': params}))
    while True:
        m = json.loads(ws.recv())
        if m.get('id') == ident:
            return m

r = call('Network.enable', {}, 1)
r = call('Network.getAllCookies', {}, 2)
cookies = ((r.get('result') or {}).get('cookies')) or []
keep = []
for c in cookies:
    d = c.get('domain') or ''
    if 'scilliance.com' in d or 'apple.com' in d:
        keep.append({
            'name': c.get('name'), 'value': c.get('value'), 'domain': d,
            'path': c.get('path', '/'), 'expires': c.get('expires', -1),
            'httpOnly': bool(c.get('httpOnly')), 'secure': bool(c.get('secure')),
            'sameSite': c.get('sameSite', 'Lax'),
        })
out['cookies'] = keep

r = call('Runtime.evaluate', {'expression': 'JSON.stringify({origin: location.origin, ls: Object.entries(localStorage).map(([name,value]) => ({name, value}))})', 'returnByValue': True}, 3)
v = ((r.get('result') or {}).get('result') or {}).get('value') or '{}'
try:
    d = json.loads(v)
    if d.get('ls'):
        out['origins'].append({'origin': d.get('origin'), 'localStorage': d['ls']})
except Exception as e:
    print('ls parse err', e)
ws.close()

with open('session.json', 'w', encoding='utf-8') as f:
    json.dump(out, f, ensure_ascii=False, indent=2)
print('saved session.json bytes:', os.path.getsize('session.json'),
      'cookies:', len(keep),
      'domains:', sorted({c['domain'] for c in keep}),
      'origins:', len(out['origins']))
