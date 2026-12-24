import os, re

base = "tests/te_bundles2"
for f in os.listdir(base):
    p = os.path.join(base, f)
    d = open(p, "rb").read()
    s = set(re.findall(rb'[ -~]{6,}', d))
    print("=====", f)
    for x in s:
        t = x.decode()
        if re.search(r'save|skip|reject|payments/query|task-content|workDuration', t):
            print(t)
