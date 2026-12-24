import os, re, sys

roots = ["tests/bundles", "tests/te_bundles", "tests/te_bundles2"]
pats = ["task-content", "payments/query", "confirm", "workDurationMillis",
        "totalTaskDurationMs", "totalBillableTimeMs", "mutation", "Mutation",
        "graphql", "/tasks/", "/annotations/"]
seen = set()
for root in roots:
    for dirpath, _, files in os.walk(root):
        for f in files:
            p = os.path.join(dirpath, f)
            if p in seen:
                continue
            seen.add(p)
            try:
                d = open(p, "rb").read()
            except Exception:
                continue
            txt = d.decode("utf-8", "replace")
            for pat in pats:
                for m in re.finditer(re.escape(pat), txt):
                    s = max(0, m.start() - 60)
                    e = min(len(txt), m.end() + 80)
                    frag = " ".join(txt[s:e].split())
                    if (p, pat) not in seen or True:
                        key = (p, pat)
                        if key not in seen:
                            seen.add(key)
                            print(f"{p} :: {pat} :: {frag[:220]}")
