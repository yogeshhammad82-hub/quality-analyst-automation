"""Control panel test: ball, panel, buttons -> command queue, log, alerts,
and the overlay never blocking a coordinate click on the page."""
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from playwright.sync_api import sync_playwright  # noqa: E402
from starshot import ui as U  # noqa: E402
from starshot import human  # noqa: E402

with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    page = b.new_context(viewport={"width": 1366, "height": 768}).new_page()
    page.set_content('<div style="height:60px;background:#111;color:#fff">HEADER</div>'
                     '<button id="under" style="position:fixed;left:20px;bottom:20px;'
                     'width:300px;height:300px" onclick="window.hit=(window.hit||0)+1">'
                     'page button under the panel</button>')
    ui = U.Ui()
    ui.attach(page)
    ui.log("task 1: reading...", U.BLUE)
    ui.set_card(product="iPad Pro", symptom="Battery", rating="ACK Yes / Neutral / Egregious No")
    ui.record(112.0, "Neutral", True)

    assert page.locator("#ssa-ball").count() == 1
    assert page.locator("#ssa-panel").is_hidden(), "panel starts closed"
    page.locator("#ssa-ball").click()
    assert page.locator("#ssa-panel").is_visible(), "ball opens panel"
    assert "iPad Pro" in page.locator("#ssa-card").inner_text()
    assert "1 this run" in page.locator("#ssa-stats").inner_text()
    print("ball/panel/card/stats: OK")

    # buttons -> queue -> Python state
    page.locator("#ssa-b-pause").click()
    ui.poll()
    assert ui.paused, "pause button should pause"
    page.locator("#ssa-b-pause").click()
    ui.poll()
    assert not ui.paused, "second click resumes"
    page.locator("button[data-c=skip]").click()
    ui.poll()
    assert ui.take_abort() == "skip"
    page.locator("button[data-c=stop]").click()
    ui.poll()
    assert ui.take_abort() == "stop"
    print("pause/resume/skip/stop commands: OK")

    # alert opens the panel and turns the ball red
    page.locator("#ssa-ball").click()  # close
    ui.alert_user("login needed")
    ui.render(force=True)
    assert page.locator("#ssa-panel").is_visible(), "alert auto-opens panel"
    assert "ssa-alert" in (page.locator("#ssa-ball").get_attribute("class") or "")
    print("alert: OK")

    # overlay must never swallow a coordinate click meant for the page
    human.human_click_locator(page, page.locator("#under"), (0.05, 0.1))
    assert page.evaluate("() => window.hit || 0") == 1, "click was blocked by the panel"
    assert page.locator("#ssa-panel").is_visible(), "panel restored after click"
    print("click-through under the open panel: OK")

    # countdown wait shows seconds on the ball
    ui.wait(1.2, countdown=True)
    print("countdown wait: OK")
    b.close()

print("UI PANEL TEST PASSED")
