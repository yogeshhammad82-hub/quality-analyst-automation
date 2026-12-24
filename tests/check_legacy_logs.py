import re, sys, os, json
sys.stdout.reconfigure(encoding='utf-8')
d = open('tests/bundles/bootstrap-BcbD1vKl.js', encoding='utf-8', errors='replace').read()
for pat in ['BACKEND_URL', 'BROKER_URL', 'OLD_BROKER_FLAG']:
    print('#####', pat)
    seen = []
    for m in re.finditer(re.escape(pat), d):
        s = max(0, m.start()-120); e = min(len(d), m.end()+160)
        frag = d[s:e].replace('\n', ' ')
        if frag in seen: continue
        seen.append(frag)
        print('---', frag[:300])
        if len(seen) >= 4: break

print('\n##### logs')
for root in ['logs']:
    if not os.path.isdir(root):
        print('no logs dir'); continue
    for f in sorted(os.listdir(root)):
        p = os.path.join(root, f)
        if os.path.isfile(p):
            print(p, os.path.getsize(p))
# peek decisions.jsonl keys
p = 'logs/decisions.jsonl'
if os.path.exists(p):
    lines = open(p, encoding='utf-8', errors='replace').readlines()
    print('decisions lines:', len(lines))
    if lines:
        try:
            last = json.loads(lines[-1])
            print('last keys:', sorted(last.keys()))
            print('last:', json.dumps(last)[:600])
        except Exception as e:
            print('parse err', e)
