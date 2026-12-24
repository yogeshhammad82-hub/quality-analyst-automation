import re, sys
sys.stdout.reconfigure(encoding='utf-8')
d = open('tests/supervisor_js/index-CuDzyYZJ.js', encoding='utf-8', errors='replace').read()
seen = []
for m in re.finditer(r'product:\s*"([^"]+)"', d):
    v = m.group(1)
    if v in seen: continue
    seen.append(v)
    print(v, '::', d[max(0, m.start()-120):m.end()+120].replace('\n', ' ')[:280])
print('---feedback contexts---')
for m in list(re.finditer(r'feedbackItems', d))[:4]:
    print(d[max(0, m.start()-200):m.end()+200].replace('\n', ' ')[:420])
    print('===')
