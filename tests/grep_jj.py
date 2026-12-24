import re, sys
sys.stdout.reconfigure(encoding='utf-8')
d = open('tests/supervisor_js/index-CuDzyYZJ.js', encoding='utf-8', errors='replace').read()
for pat in [r'\bJj="[^"]+"', r'\bJj=\'[^\']+\'', r'product:Jj', r'\bJj\b.{0,40}']:
    print('#####', pat)
    for m in list(re.finditer(pat, d))[:5]:
        print(d[max(0, m.start()-140):m.end()+140].replace('\n', ' ')[:320])
