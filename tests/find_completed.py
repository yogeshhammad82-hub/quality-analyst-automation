import re, sys, glob
sys.stdout.reconfigure(encoding='utf-8')
pat = re.compile(r'task-content/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})')
found = {}
for p in sorted(glob.glob('logs/run_202612*.log') + glob.glob('logs/live_run*.log')):
    try:
        txt = open(p, encoding='utf-8', errors='replace').read()
    except Exception:
        continue
    for m in pat.finditer(txt):
        found.setdefault(m.group(1), []).append(p)
print('ids found:', len(found))
for k, v in list(found.items())[-10:]:
    print(k, v[:2])
# also search decisions.jsonl for uuid-like task ids
txt = open('logs/decisions.jsonl', encoding='utf-8', errors='replace').read()
mm = re.findall(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', txt)
from collections import Counter
c = Counter(mm)
print('decisions uuids:', len(c), c.most_common(5))
