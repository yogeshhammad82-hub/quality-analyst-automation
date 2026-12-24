import re, sys, glob, collections
sys.stdout.reconfigure(encoding='utf-8')

# 1) duration-patch lines: real vs patched split into net/act/idle (site's own clock at submit)
pat = re.compile(r'real=(\d+)ms -> patched=(\d+)ms \(shrunk=\w+\) net=(\d+)->(\d+) act=(\d+)->(\d+) idle=(\d+)->(\d+)')
rows = []
for p in sorted(glob.glob('logs/run_202612*.log')):
    try:
        txt = open(p, encoding='utf-8', errors='replace').read()
    except Exception:
        continue
    for m in pat.finditer(txt):
        real, patched, net0, net1, act0, act1, idle0, idle1 = map(int, m.groups())
        rows.append((p, real, patched, net0, act0, idle0))
print(f"patched confirms across Dec logs: {len(rows)}")
for p in sorted(glob.glob('logs/run_20261221.log')):
    day = [r for r in rows if r[0] == p]
    if not day: continue
    real = sum(r[1] for r in day); act = sum(r[3] for r in day); net = sum(r[4] for r in day); idle = sum(r[5] for r in day)
    wall = act + net + idle
    credited = act + net
    print(f"{p}: n={len(day)} wall_sum={wall/1000:.0f}s credited(act+net)={credited/1000:.0f}s idle={idle/1000:.0f}s "
          f"credited/wall={credited/max(wall,1):.3f} avg_wall/task={wall/len(day)/1000:.1f}s avg_credited/task={credited/len(day)/1000:.1f}s")

# 2) inter-task gaps from '[HH:MM:SS +Xs]' task-start lines in today's log
p = 'logs/run_20261221.log'
try:
    lines = open(p, encoding='utf-8', errors='replace').readlines()
except Exception:
    lines = []
start_re = re.compile(r'\[(\d{2}:\d{2}:\d{2}) \+\s*([\d.]+)s\]\s*$')
task_re = re.compile(r'--- task (\d+):')
starts = []
for ln in lines:
    tm = task_re.search(ln)
    if tm:
        m = start_re.search(ln)
        if m:
            h, mi, s = map(int, m.group(1).split(':'))
            starts.append((int(tm.group(1)), h*3600+mi*60+s))
gaps = []
for (n1, t1), (n2, t2) in zip(starts, starts[1:]):
    if n2 == n1 + 1:
        gaps.append(t2 - t1)
if gaps:
    gaps_sorted = sorted(gaps)
    print(f"\ntask cycle (start-to-start): n={len(gaps)} median={gaps_sorted[len(gaps)//2]:.0f}s "
          f"mean={sum(gaps)/len(gaps):.1f}s min={gaps_sorted[0]}s p90={gaps_sorted[int(len(gaps)*0.9)]}s max={gaps_sorted[-1]}s")
    print("cycles >180s:", sum(1 for g in gaps if g > 180), "of", len(gaps))

# 3) queue-empty checks today
empty = [ln for ln in lines if 'queue still empty' in ln]
print(f"\nqueue-empty checks today: {len(empty)}")
if empty:
    print("first:", empty[0].strip()[:120])
    print("last:", empty[-1].strip()[:120])
