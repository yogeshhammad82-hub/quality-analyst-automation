"""Inspect broker poll response keys (GET only, no skip) via CDP automation tab.
Looks for queue depth/position fields in the assignment payload."""
import json, urllib.request, sys
sys.stdout.reconfigure(encoding='utf-8')
import websocket

targets = json.loads(urllib.request.urlopen('http://127.0.0.1:9222/json/list', timeout=10).read())
pages = [t for t in targets if t.get('type') == 'page' and 'starshot.scilliance.com' in (t.get('url') or '')]
assert pages, 'no starshot page on CDP'
ws = websocket.create_connection(pages[0]['webSocketDebuggerUrl'], timeout=15)
ws.settimeout(90)

EXPR = r"""
(async () => {
  let kcObj = null;
  const seen = new Set();
  function scan(v, d) {
    if (!v || d > 7 || seen.has(v)) return;
    if (typeof v !== 'object') return;
    seen.add(v);
    try { if (typeof v.updateToken === 'function' && typeof v.token === 'string') kcObj = v; } catch(e){}
    let ks; try { ks = Object.keys(v); } catch(e){ return; }
    for (const k of ks.slice(0, 40)) {
      if (k === 'return' || k === '_owner' || k === 'child' || k === 'sibling') continue;
      try { scan(v[k], d + 1); } catch(e){}
      if (kcObj) return;
    }
  }
  const els = document.querySelectorAll('*');
  let roots = []; let cnt = 0;
  for (const el of els) { if (cnt++ > 300) break; for (const k of Object.keys(el)) { if (k.includes('__reactContainer') || k.includes('__reactFiber')) roots.push(el[k]); } if (roots.length > 5) break; }
  let nodes = 0; const stack = roots.slice();
  while (stack.length && nodes < 6000 && !kcObj) {
    const f = stack.pop(); if (!f) continue; nodes++;
    try { scan(f.memoizedState, 0); scan(f.pendingProps, 0); scan(f.memoizedProps, 0); } catch(e){}
    try { if (f.child) stack.push(f.child); if (f.sibling) stack.push(f.sibling); if (f.current) stack.push(f.current); } catch(e){}
  }
  if (!kcObj) return 'KC NOT FOUND';
  try { await kcObj.updateToken(30); } catch(e) { return 'KC REFRESH FAIL: ' + e; }
  const tok = kcObj.token;
  const W = crypto.randomUUID();
  const resp = await fetch('https://starshot.scilliance.com/task-content?windowId=' + W, {headers: {'Authorization': 'Bearer ' + tok}});
  const txt = await resp.text();
  let summary = 'HTTP ' + resp.status + ' len=' + txt.length;
  try {
    const d = JSON.parse(txt);
    const keys = Object.keys(d);
    const queueish = [];
    (function walk(o, p) {
      if (!o || typeof o !== 'object') return;
      for (const k of Object.keys(o)) {
        if (/queue|position|depth|ahead|waiting/i.test(k)) queueish.push(p + k + '=' + JSON.stringify(o[k]).slice(0, 80));
        if (typeof o[k] === 'object') walk(o[k], p + k + '.');
      }
    })(d, '');
    summary += '\nkeys=' + keys.join(',');
    summary += '\ncollectionId=' + d.collectionId + ' streamId=' + d.streamId;
    summary += '\nqueueish=' + (queueish.length ? queueish.join(' | ') : 'NONE');
  } catch(e) { summary += '\nnon-json: ' + txt.slice(0, 200); }
  return summary;
})()
"""

ws.send(json.dumps({'id': 1, 'method': 'Runtime.evaluate', 'params': {
    'expression': EXPR, 'awaitPromise': True, 'returnByValue': True}}))
r = json.loads(ws.recv())
ws.close()
res = r.get('result') or {}
if res.get('exceptionDetails'):
    print('EXCEPTION:', json.dumps(res['exceptionDetails'])[:600])
print(((res.get('result') or {}).get('value')) or '')
