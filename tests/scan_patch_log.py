import re, sys, glob
sys.stdout.reconfigure(encoding='utf-8')
pat = re.compile(r'real=(\d+)ms -> patched=(\d+)ms')
rows = []
for p in sorted(glob.glob('logs/*.log')):
    try:
        txt = open(p, encoding='utf-8', errors='replace').read()
    except Exception:
        continue
    for m in pat.finditer(txt):
        rows.append((p, int(m.group(1)), int(m.group(2))))
print('total confirms logged:', len(rows))
small = [r for r in rows if r[1] < 30000]
print('real<30s:', len(small))
for r in small[:20]:
    print(r)
big = [r for r in rows if r[1] >= 60000]
print('real>=60s:', len(big))
# distribution buckets
import collections
b = collections.Counter()
for _, real, _ in rows:
    b[real // 30000 * 30] += 1
print(sorted(b.items()))
