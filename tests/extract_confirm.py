import re, sys
sys.stdout.reconfigure(encoding='utf-8')
d = open('tests/bundles/bootstrap-BcbD1vKl.js', encoding='utf-8', errors='replace').read()
for pat in ['submissionData', 'task-content/', '/confirm', 'workDurationMillis']:
    print('#####', pat)
    seen = []
    for m in re.finditer(re.escape(pat), d):
        s = max(0, m.start()-280); e = min(len(d), m.end()+280)
        frag = d[s:e]
        if frag in seen: continue
        seen.append(frag)
        print('---', frag.replace('\n',' ')[:600])
        if len(seen) >= 6: break
