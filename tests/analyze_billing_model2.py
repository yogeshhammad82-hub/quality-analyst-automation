import re, sys
sys.stdout.reconfigure(encoding='utf-8')

pat_full = re.compile(r'real=(\d+)ms -> patched=(\d+)ms \(shrunk=\w+\) net=(\d+)->(\d+) act=(\d+)->(\d+) idle=(\d+)->(\d+)')
pat_simple = re.compile(r'real=(\d+)ms -> patched=(\d+)ms')
server = {'20261119': 70.6, '20261126': 42.5, '20261210': 60.3, '20261214': 116.8, '20261221': 118.4}

for day, credited in server.items():
    p = f'logs/run_{day}.log'
    try:
        txt = open(p, encoding='utf-8', errors='replace').read()
    except Exception as e:
        print(day, 'no log'); continue
    full = [tuple(map(int, m.groups())) for m in pat_full.finditer(txt)]
    simple = [(int(a), int(b)) for a, b in pat_simple.findall(txt)]
    if full:
        n = len(full)
        real = sum(r[0] for r in full)/n/1000
        patched = sum(r[1] for r in full)/n/1000
        orig_bill = (sum(r[2] for r in full) + sum(r[4] for r in full))/n/1000
        patch_bill = (sum(r[3] for r in full) + sum(r[5] for r in full))/n/1000
        print(f"{day}: FULL n={n} server={credited}s real={real:.1f}s patched={patched:.1f}s orig_act+net={orig_bill:.1f}s patched_act+net={patch_bill:.1f}s")
    elif simple:
        n = len(simple)
        real = sum(r[0] for r in simple)/n/1000
        patched = sum(r[1] for r in simple)/n/1000
        print(f"{day}: SIMPLE n={n} server={credited}s real={real:.1f}s patched={patched:.1f}s (no act/net/idle split in old format)")
    else:
        print(f"{day}: no patch lines at all; server={credited}s")
print('DONE')
