import re, glob
pat = re.compile(r"task-editor|iframe.*src|urljoin|task_frame")
for f in glob.glob("starshot/*.py"):
    txt = open(f, encoding="utf-8", errors="replace").read()
    for i, line in enumerate(txt.splitlines(), 1):
        if pat.search(line):
            print(f"{f}:{i}: {line.strip()[:160]}")
