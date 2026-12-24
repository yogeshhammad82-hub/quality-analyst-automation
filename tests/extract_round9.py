import re, sys
sys.stdout.reconfigure(encoding='utf-8')
d = open('tests/supervisor_js/index-CuDzyYZJ.js', encoding='utf-8', errors='replace').read()
for name in ['crowdUsers', 'bulkCrowdUsers', 'ItemFilter', 'TaskFilter', 'UserSkillUpdateInput',
             'workflowBasicInfo', 'getUOWItems', 'itemPayloads', 'query Tasks', 'query Items']:
    print('#####', name)
    seen = []
    for m in re.finditer(re.escape(name), d):
        s = max(0, m.start()-280); e = min(len(d), m.end()+520)
        frag = d[s:e].replace('\n', ' ')
        if frag in seen: continue
        seen.append(frag)
        print(frag[:820])
        print('---')
        if len(seen) >= 2: break
