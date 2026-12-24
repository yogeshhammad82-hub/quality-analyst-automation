import re, sys
sys.stdout.reconfigure(encoding='utf-8')
d = open('tests/supervisor_js/index-CuDzyYZJ.js', encoding='utf-8', errors='replace').read()
for name in ['submitFeedback', 'updateFeedback', 'voteFeedback', 'aamUsersSkillBatchUpdate',
             'aamUserSkillUpdate', 'createVendorScoreExport', 'setPinnedGuidelines']:
    print('#####', name)
    seen = []
    for m in re.finditer(r'mutation [A-Za-z]*[^`]*' + re.escape(name) , d):
        pass
    for m in re.finditer(re.escape(name), d):
        s = max(0, m.start()-350); e = min(len(d), m.end()+450)
        frag = d[s:e].replace('\n', ' ')
        if 'mutation' not in frag: continue
        if frag in seen: continue
        seen.append(frag)
        print(frag[:850])
        print('---')
        if len(seen) >= 2: break
