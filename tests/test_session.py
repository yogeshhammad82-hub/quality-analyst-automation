import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from starshot import session as S  # noqa: E402

STATE = {
    "cookies": [
        {"name": "kc", "domain": ".scilliance.com", "value": "1"},
        {"name": "other", "domain": ".google.com", "value": "2"},
    ],
    "origins": [
        {"origin": "https://app.scilliance.com",
         "localStorage": [{"name": "access_token", "value": "t"}]},
        {"origin": "https://github.com",
         "localStorage": [{"name": "x", "value": "y"}]},
    ],
}


def test_trim_keeps_only_platform_domain():
    out = S.trim_state(STATE)
    assert [c["name"] for c in out["cookies"]] == ["kc"], out
    assert [o["origin"] for o in out["origins"]] == ["https://app.scilliance.com"], out


def test_origin_helper():
    assert S._origin("https://app.scilliance.com/tasks/1?x=2") == "https://app.scilliance.com"
    assert S._origin("") == ""


def test_trim_does_not_mutate_input():
    S.trim_state(STATE)
    assert len(STATE["cookies"]) == 2 and len(STATE["origins"]) == 2, STATE


def test_apply_restores_cookies_and_local_storage():
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "session.json"
        path.write_text(json.dumps({
            "cookies": [{"name": "kc", "value": "1", "domain": "app.scilliance.com", "path": "/"}],
            "origins": [{"origin": "https://app.scilliance.com",
                         "localStorage": [{"name": "access_token", "value": "tok"}]}],
        }), encoding="utf-8")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            ctx = browser.new_context()
            # serve every request from memory so the page has a real https origin
            ctx.route("**/*", lambda r: r.fulfill(body="<html><body>mock</body></html>",
                                                 content_type="text/html"))
            page = ctx.new_page()
            S.apply(ctx, page, str(path), "https://app.scilliance.com/tasks")
            assert page.evaluate("localStorage.getItem('access_token')") == "tok"
            assert any(c["name"] == "kc" for c in ctx.cookies()), ctx.cookies()
            browser.close()


if __name__ == "__main__":
    test_trim_keeps_only_platform_domain()
    test_origin_helper()
    test_trim_does_not_mutate_input()
    test_apply_restores_cookies_and_local_storage()
    print("PASS session helpers")
