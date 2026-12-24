import re, sys
sys.stdout.reconfigure(encoding='utf-8')

pat = re.compile(r'real=(\d+)ms -> patched=(\d+)ms \(shrunk=\w+\) net=(\d+)->(\d+) act=(\d+)->(\d+) idle=(\d+)->(\d+)')
# server-credited avg s/task measured directly via /payments/query/user-daily-summary (probe_daycheck)
server = {
    '20261119': 70.6, '20261126': 42.5, '20261210': 60.3,
    '20261214': 116.8, '20261221': 118.4,
}
for day, credited in server.items():
    p = f'logs/run_{day}.log'
    try:
        txt = open(p, encoding='utf-8', errors='replace').read()
    except Exception as e:
        print(day, 'no log', e); continue
    rows = [tuple(map(int, m.groups())) for m in pat.finditer(txt)]
    if not rows:
        print(day, 'no patch rows; server credited', credited); continue
    n = len(rows)
    real = sum(r[0] for r in rows)/n/1000
    patched = sum(r[1] for r in rows)/n/1000
    p_act = sum(r[5] for r in rows)/n/1000
    p_net = sum(r[3] for r in rows)/n/1000
    p_idle = sum(r[6] for r in rows)/n/1000
    o_act = sum(r[4] for r in rows)/n/1000
    o_net = sum(r[2] for r in rows)/n/1000
    o_idle = sum(r[6] for r in rows)/n/1000  # idle before = group7? careful below
    # groups: real, patched, net0, net1, act0, act1, idle0, idle1
    o_idle = sum(r[6] for r in rows)/n/1000
    shrunk = txt.count('shrunk=True')
    print(f"{day}: n={n} server_credited={credited}s | avg_real={real:.1f}s avg_patched={patched:.1f}s | "
          f"patched_act+net={p_act+p_net:.1f}s patched_idle={p_idle:.1f}s | orig_act+net={o_act+o_net:.1f}s shrunk={shrunk}")
print('DONE')
