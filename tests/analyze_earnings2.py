import re, sys, glob, os
sys.stdout.reconfigure(encoding='utf-8')

files = sorted(glob.glob('logs/run_202612*.log'), key=lambda p: os.path.getmtime(p))
today_file = files[-1] if files else None
print('latest log:', today_file)

pat = re.compile(r'real=(\d+)ms -> patched=(\d+)ms \(shrunk=\w+\) net=(\d+)->(\d+) act=(\d+)->(\d+) idle=(\d+)->(\d+)')
for p in files:
    txt = open(p, encoding='utf-8', errors='replace').read()
    rows = [tuple(map(int, m.groups())) for m in pat.finditer(txt)]
    if not rows:
        continue
    real = sum(r[0] for r in rows); net0 = sum(r[2] for r in rows); act0 = sum(r[4] for r in rows); idle0 = sum(r[6] for r in rows)
    wall = act0 + net0 + idle0
    credited = act0 + net0
    print(f"{os.path.basename(p)}: n={len(rows)} avg_wall={wall/len(rows)/1000:.1f}s avg_credited={credited/len(rows)/1000:.1f}s "
          f"idle_share={idle0/max(wall,1):.1%} credited/wall={credited/max(wall,1):.3f}")

if not today_file:
    sys.exit(0)
lines = open(today_file, encoding='utf-8', errors='replace').readlines()

# task starts: timestamp-only line followed by '--- task N'
ts_re = re.compile(r'\[(\d{2}):(\d{2}):(\d{2}) \+\s*([\d.]+)s\]')
task_re = re.compile(r'--- task (\d+):')
starts = []
prev_ts = None
for ln in lines:
    m = ts_re.search(ln)
    if m and ln.strip().endswith(']'):
        prev_ts = int(m.group(1))*3600 + int(m.group(2))*60 + int(m.group(3))
        continue
    tm = task_re.search(ln)
    if tm and prev_ts is not None:
        starts.append((int(tm.group(1)), prev_ts))
        prev_ts = None

gaps = []
for (n1, t1), (n2, t2) in zip(starts, starts[1:]):
    if n2 == n1 + 1 and 0 < t2 - t1 < 3600:
        gaps.append(t2 - t1)
if gaps:
    gs = sorted(gaps)
    print(f"\ncycle start-to-start (today log): n={len(gaps)} median={gs[len(gs)//2]}s mean={sum(gaps)/len(gaps):.1f}s min={gs[0]}s p90={gs[int(len(gs)*0.9)]}s max={gs[-1]}s")
    print('cycles >180s:', sum(1 for g in gaps if g > 180), 'of', len(gaps))
    # utilization if credited ~115s/task at median cycle
    print(f"implied credited-hours per wall-hour at median cycle: {115/max(gs[len(gs)//2],1):.2f} (assuming ~115s credited/task)")

empty = [ln for ln in lines if 'queue still empty' in ln]
print(f"\nqueue-empty checks in latest log: {len(empty)}")
if empty:
    print('first:', empty[0].strip()[:130])
    print('last:', empty[-1].strip()[:130])

submit_ok = [ln for ln in lines if 'submitted OK' in ln]
print(f"submitted OK lines: {len(submit_ok)}")
timeouts = [ln for ln in lines if 'confirm_timeout' in ln or 'did not load within' in ln]
print(f"submit timeout lines: {len(timeouts)}")
