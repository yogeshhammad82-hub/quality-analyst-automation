"""Login-only helper: attach to Brave, open the site, and WAIT for you.

Does NOT evaluate, click, or submit anything. Use this to finish Apple ID +
OTP sign-in without the automation ever exiting mid-login. When a loaded
task appears (or you press Enter), it prints the detected task and exits,
leaving the tab open. Then run the main automation.
"""
import contextlib
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from playwright.sync_api import sync_playwright  # noqa: E402
from starshot import automate as A  # noqa: E402
from starshot import extract as X  # noqa: E402
from starshot.cdp import ensure_brave_debug  # noqa: E402


def main():
    """Launch/attach to Brave, open Starshot, and wait until a task loads."""
    cfg = A.load_config(HERE / "config.json")
    A._set_site(cfg.get("site_url"))
    print("Login helper: opening the site and waiting for you (no task processing).")
    print("Finish Apple ID + phone OTP in the tab that opens, take as long as you need.")

    cdp_url = ensure_brave_debug(cfg, A._pause)
    with sync_playwright() as pw:
        b = pw.chromium.connect_over_cdp(cdp_url)
        try:
            ctx = b.contexts[0] if b.contexts else b.new_context()
            page = ctx.new_page()
            with contextlib.suppress(Exception):
                page.bring_to_front()
            page.goto(cfg["site_url"], wait_until="domcontentloaded", timeout=60000)
            A.show_status(page, "login helper: sign in (OTP ok, take your time) -- no task work here",
                          A._STATUS_AMBER)
            found = A.wait_for_task_page(ctx, page, timeout_s=1800, status=True)
            if found is not None and not found.is_closed():
                t = X.extract_task(found)
                print("\nDETECTED:")
                print("  product:", repr(t["product"][:80]))
                print("  msgs:", len(t["messages"]), "groups:", len(t["questions"]["groups"]))
                print("\nTab stays open. Now run the live automation (e.g. 3-LIVE.bat) -- it reuses this tab.")
                with contextlib.suppress(Exception):
                    A.show_status(found, "login done -- start the live run now (3-LIVE.bat)", A._STATUS_GREEN)
            else:
                print("\nNo task tab detected before exit.")
        finally:
            with contextlib.suppress(Exception):
                b.close()


if __name__ == "__main__":
    main()
