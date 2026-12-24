"""Carry a logged-in browser session between machines via Playwright storage state.

Export on the machine where you're logged in (attaches to Brave over CDP):

    python -m starshot.session --out session.json

Then point config's `session_file` (or --session-file) at that JSON on the
other machine; automate.py restores it before the task loop starts.

The file contains live tokens: it is a full-account credential. Keep it out
of git and delete it when the run is done.
"""
import argparse
import json
import os
import urllib.parse

SITE_HOST = "scilliance.com"


def _origin(url):
    p = urllib.parse.urlsplit(url or "")
    return f"{p.scheme}://{p.netloc}" if p.scheme else ""


def trim_state(state, host=SITE_HOST):
    """Keep only cookies/localStorage belonging to the platform host."""
    out = dict(state)
    out["cookies"] = [c for c in state.get("cookies", []) if host in (c.get("domain") or "")]
    out["origins"] = [o for o in state.get("origins", []) if host in (o.get("origin") or "")]
    return out


def set_local_storage(page, state):
    """Write the exported localStorage entries for the page's current origin."""
    origin = _origin(page.url)
    for o in state.get("origins", []):
        if (o.get("origin") or "").rstrip("/") != origin:
            continue
        items = [[i["name"], i["value"]] for i in o.get("localStorage", [])]
        if items:
            page.evaluate(
                "items => { for (const [k, v] of items) localStorage.setItem(k, v); }", items
            )


def export(out_path="session.json", cdp_url=None, site_url=None, host=SITE_HOST):
    """Grab cookies + localStorage from the logged-in browser and save them."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(cdp_url)
        ctx = browser.contexts[0] if browser.contexts else browser.new_context()
        page = next((p for p in ctx.pages if host in (p.url or "")), None)
        if page is None:
            page = ctx.new_page()
            page.goto(site_url, wait_until="domcontentloaded", timeout=60000)
        state = trim_state(ctx.storage_state(), host)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    n_ls = sum(len(o.get("localStorage", [])) for o in state["origins"])
    print(f"session saved to {out_path}: {len(state['cookies'])} cookies, {n_ls} localStorage items")
    return out_path


def apply(context, page, session_file, site_url):
    """Restore an exported session into a fresh browser context/page."""
    if not os.path.exists(session_file):
        raise FileNotFoundError(f"session_file not found: {session_file}")
    with open(session_file, encoding="utf-8") as f:
        state = json.load(f)

    cookies = state.get("cookies") or []
    if cookies:
        context.add_cookies(cookies)

    host = urllib.parse.urlsplit(site_url).netloc
    if not page.url or host not in page.url:
        page.goto(site_url, wait_until="domcontentloaded", timeout=60000)

    set_local_storage(page, state)
    page.reload(wait_until="domcontentloaded", timeout=60000)
    print(f"session restored from {session_file} ({len(cookies)} cookies)")


def _load_config(path=None):
    path = path or os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Export the logged-in session from Brave")
    ap.add_argument("--out", default="session.json")
    ap.add_argument("--config")
    ap.add_argument("--cdp-url")
    ap.add_argument("--site-url")
    args = ap.parse_args(argv)

    cfg = _load_config(args.config) if (args.cdp_url is None or args.site_url is None) else {}
    cdp_url = args.cdp_url or cfg.get("cdp_url") or f"http://127.0.0.1:{cfg.get('cdp_port', 9222)}"
    site_url = args.site_url or cfg.get("site_url")

    from starshot.cdp import cdp_available, ensure_brave_debug
    if not cdp_available(cdp_url) and cfg:
        cdp_url = ensure_brave_debug(cfg, lambda m: print(m.strip()))

    export(args.out, cdp_url=cdp_url, site_url=site_url)


if __name__ == "__main__":
    main()
