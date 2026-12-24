"""Run every offline/E2E suite (no real site, no model) in one go."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

SUITES = [
    ("unit / parsing / config", "test_all.py"),
    ("session export/restore helpers", "test_session.py"),
    ("mock widgets E2E", "test_mock_e2e.py"),
    ("iframe task-frame E2E", "test_iframe_e2e.py"),
    ("reason enforcement E2E", "test_reason_e2e.py"),
    ("control panel UI", "test_ui_panel.py"),
    ("live-layout headings + fast typing", "test_live_layout.py"),
    ("end of queue stops cleanly", "test_close_end.py"),
    ("empty queue -> Try Again -> resume", "test_queue_empty.py"),
    ("submit-flow E2E", "test_flow_e2e.py"),
    ("full main loop (fake model)", "test_run_loop.py"),
    ("dump-only & assist modes", "test_modes_smoke.py"),
    ("CDP attach safety", "test_cdp_e2e.py"),
    ("edge cases & submit retry", "test_edge_cases.py"),
]

failed = []
for label, script in SUITES:
    print(f"===== {label} ({script}) =====", flush=True)
    # Capture child output (suites are verbose) and print ONE status line
    # per suite so automated capture budgets see the whole run. Full
    # per-suite output remains available by running the script directly.
    r = subprocess.run([sys.executable, str(HERE / script)], cwd=str(HERE.parent),
                       capture_output=True, text=True, errors="replace")
    verdict = "PASS" if r.returncode == 0 else "FAIL"
    last = [l for l in (r.stdout or "").splitlines() if "PASS" in l or "ERROR" in l or "Traceback" in l]
    print(f"[{verdict}] {script}" + (f" :: {last[-1].strip()}" if last else ""), flush=True)
    if r.returncode != 0:
        failed.append(script)
        print("--- stderr tail ---")
        for line in (r.stderr or "").splitlines()[-12:]:
            print(line)

print("\n===== SUMMARY =====")
if failed:
    print("FAILED:", ", ".join(failed))
    sys.exit(1)
print("ALL SUITES PASSED")
