"""Add all in-scope vanalyst-imerit-remote skills to self via bulk update.
Batches of 10, read-back after each. CDP automation tab, GraphQL only."""
import json, urllib.request, sys
sys.stdout.reconfigure(encoding='utf-8')
import websocket

targets = json.loads(urllib.request.urlopen('http://127.0.0.1:9222/json/list', timeout=10).read())
pages = [t for t in targets if t.get('type') == 'page' and 'starshot.scilliance.com' in (t.get('url') or '')]
assert pages, 'no starshot page on CDP'
ws = websocket.create_connection(pages[0]['webSocketDebuggerUrl'], timeout=15)
ws.settimeout(120)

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
  const GQL = 'https://task-viewer-service.scilliance.com/v0/graphql';
  const SELF = '94030ba3-68a1-49a1-93ab-05258dee03c5';
  async function gql(op, q, v) {
    const resp = await fetch(GQL, {method:'POST', headers:{'Content-Type':'application/json','Authorization':'Bearer '+tok}, body:JSON.stringify({operationName:op,query:q,variables:v||{}})});
    const t = await resp.text();
    return {status: resp.status, text: t};
  }
  const out = [];
  async function mySkillIds(label) {
    const r = await gql('GetAnnotatorAccount', 'query GetAnnotatorAccount($userId: String, $page: Int, $perPage: Int) { aamAnnotators(filter: {vendorId: [], skillId: [], status: "", nameContains: "", userId: $userId, sortBy: "", orderBy: "", full: true}, page: $page, perPage: $perPage) { accounts { skills { skillId } } } }', {userId: SELF, page: 0, perPage: 1});
    let ids = [];
    try { ids = (JSON.parse(r.text).data.aamAnnotators.accounts[0].skills || []).map(s => s.skillId); } catch(e){}
    out.push(label + ': count=' + ids.length + ' ids=' + ids.join(','));
    return ids;
  }
  async function bulk(updates, label) {
    const q = 'mutation bulkSkillUpdate { aamUsersSkillBatchUpdate(body: {reason: "add-all-in-group", users: ["' + SELF + '"], skillRemovals: [], skillUpdates: ' + JSON.stringify(updates) + '}) { modifiedUsers errors { error userRef } } }';
    const r = await gql('bulkSkillUpdate', q);
    out.push(label + ': HTTP ' + r.status + ' ' + r.text.slice(0, 500));
    return r.text;
  }
  const batches = [
    ['25938','25934','25949','25933','25958','25939','25930','25940','25957','25951'],
    ['25942','25962','25932','25953','25931','25950','25956','25936','25943','25928'],
    ['25948','25959','25961','25946','25937','25945','25944','25954','25947','25935']
  ];
  await mySkillIds('BEFORE');
  for (let i = 0; i < batches.length; i++) {
    await bulk(batches[i], 'BATCH ' + (i+1));
    await mySkillIds('AFTER BATCH ' + (i+1));
  }
  return out.join('\n');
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
