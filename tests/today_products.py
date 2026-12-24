import sys, re, collections
sys.stdout.reconfigure(encoding='utf-8')
ls = open('logs/run_20261224.log', encoding='utf-8', errors='replace').readlines()
prods = []
for x in ls:
    if '--- task' in x:
        m = re.search(r"product='([^']*)'", x)
        if m:
            prods.append(m.group(1))
print('task headers:', len(prods))
print(collections.Counter(prods))
