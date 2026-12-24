import os, sys
pats = ["save", "skip", "reject", "annotations/submit", "confirm", "workDurationMillis", "payments/query", "task-content", "windowId", "totalBillable", "startTime", "endTime"]
base = sys.argv[1] if len(sys.argv) > 1 else "tests/te_bundles"
for root, dirs, files in os.walk(base):
    for f in files:
        fp = os.path.join(root, f)
        data = open(fp, "rb").read()
        for p in pats:
            if p.encode() in data:
                print(p, "->", fp)
                break
