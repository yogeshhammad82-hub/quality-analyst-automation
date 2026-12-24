import os, sys
pats = ["payments/query", "task-content", "mutation", "Mutation", "totalBillable", "totalActive", "totalNetwork", "workDurationMillis", "windowId", "query/"]
base = sys.argv[1] if len(sys.argv) > 1 else "tests/bundles"
for root, dirs, files in os.walk(base):
    for f in files:
        fp = os.path.join(root, f)
        data = open(fp, "rb").read()
        for p in pats:
            if p.encode() in data:
                print(p, "->", fp)
                break
