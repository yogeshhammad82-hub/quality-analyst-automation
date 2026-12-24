import re, sys
sys.stdout.reconfigure(encoding='utf-8')
d = open('tests/supervisor_js/index-CuDzyYZJ.js', encoding='utf-8', errors='replace').read()
for name in ['HasVendorPermissions', 'UserCapabilities', 'GetTelemetryUserDailySummary',
             'GetTelemetryVendorUserDailySummary', 'GetGraderAccountsByEmail',
             'GetAnnotatorAccount', 'GetVendors', 'ScoreExportList']:
    print('#####', name)
    seen = []
    for m in re.finditer(re.escape(name), d):
        s = max(0, m.start()-400); e = min(len(d), m.end()+600)
        frag = d[s:e].replace('\n', ' ')
        if frag in seen: continue
        seen.append(frag)
        print(frag[:1000])
        print('---')
        if len(seen) >= 2: break
