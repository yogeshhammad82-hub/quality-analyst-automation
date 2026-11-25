"""On-page control panel for the automation (floating ball + panel).

Everything the user sees and controls lives here:
  - ball (bottom-left): countdown to submit / "AI" while rating / "II" when
    paused, ring color = state, pulses red when it needs you
  - panel (click the ball): session stats, Pause/Resume, Skip (I'll do it),
    Stop, Keep-awake toggle, the live task card, and the timestamped log
  - alerts: Windows beep + browser notification + red ball + tab title flash
  - keep-awake: CDP focus emulation + lifecycle "active" + light synthetic
    mouse activity during waits, so the tab never idles/sleeps and the site's
    own task clock keeps running

Commands flow page -> Python through a queue (window.__ssaCmds) that the
Python side drains on every tick; state flows Python -> page through one
render() call. No page click is ever needed for the automation itself.
"""
import random
import threading
import time
from datetime import datetime

BLUE = "#2196f3"
AMBER = "#f4c542"
GREEN = "#2e7d32"
RED = "#d32f2f"

_WIDGET_JS = r"""(st) => {
  const D = document;
  try { const old = D.getElementById('starshot-auto-status'); if (old) old.remove(); } catch (e) {}
  if (!D.getElementById('ssa-style')) {
    const s = D.createElement('style'); s.id = 'ssa-style';
    s.textContent =
      '#ssa-ball{transition:transform .15s}#ssa-ball:hover{transform:scale(1.08)}' +
      '@keyframes ssaAlert{0%,100%{box-shadow:0 0 0 0 rgba(211,47,47,.7)}50%{box-shadow:0 0 0 12px rgba(211,47,47,0)}}' +
      '#ssa-ball.ssa-alert{animation:ssaAlert 1.2s ease-out infinite}' +
      '#ssa-panel button{background:#2a2a2a;color:#fff;border:1px solid #444;border-radius:6px;' +
      'padding:4px 8px;font:600 11px system-ui,sans-serif;cursor:pointer;margin:0 4px 4px 0}' +
      '#ssa-panel button:hover{background:#3a3a3a}' +
      '#ssa-panel .ssa-k{color:#9aa;display:inline-block;min-width:78px}' +
      '#ssa-panel .ssa-sec{padding:6px 10px;border-top:1px solid #2c2c2c}';
    D.documentElement.appendChild(s);
  }
  const __ss = { get: (k) => { try { return sessionStorage.getItem(k); } catch (e) { return window['__ssa_' + k] || null; } },
                 set: (k, v) => { try { sessionStorage.setItem(k, v); } catch (e) { window['__ssa_' + k] = v; } } };
  window.__ssaCmds = window.__ssaCmds || [];
  const send = (c) => {
    window.__ssaCmds.push(c);
    try {
      if (window.Notification && Notification.permission === 'default') Notification.requestPermission();
    } catch (e) {}
  };
  let ball = D.getElementById('ssa-ball');
  if (!ball) {
    ball = D.createElement('div'); ball.id = 'ssa-ball';
    ball.style.cssText = 'position:fixed;left:14px;bottom:14px;z-index:2147483647;width:48px;height:48px;' +
      'border-radius:50%;background:rgba(17,17,17,.95);color:#fff;cursor:pointer;display:flex;' +
      'align-items:center;justify-content:center;font:700 14px system-ui,sans-serif;' +
      'box-shadow:0 2px 12px rgba(0,0,0,.45);user-select:none;border:3px solid #2196f3;';
    const panel = D.createElement('div'); panel.id = 'ssa-panel';
    panel.style.cssText = 'position:fixed;left:14px;bottom:72px;z-index:2147483647;width:min(420px,92vw);' +
      'max-height:62vh;overflow-y:auto;background:rgba(17,17,17,.97);color:#eee;border-radius:10px;' +
      'box-shadow:0 4px 20px rgba(0,0,0,.5);font:400 11px/1.5 system-ui,sans-serif;' +
      'display:' + (__ss.get('ssa-open') === '1' ? 'block' : 'none') + ';';
    panel.innerHTML =
      '<div id="ssa-head" style="position:sticky;top:0;background:#000;padding:6px 10px;font-weight:700;border-radius:10px 10px 0 0"></div>' +
      '<div id="ssa-stats" class="ssa-sec"></div>' +
      '<div class="ssa-sec" id="ssa-ctrl">' +
        '<button data-c="toggle_pause" id="ssa-b-pause"></button>' +
        '<button data-c="skip" title="Stop handling this task; I will do it myself">Skip (I\'ll do it)</button>' +
        '<button data-c="stop" title="Finish and stop the automation (tab stays open)">Stop</button>' +
        '<button data-c="toggle_awake" id="ssa-b-awake"></button>' +
        '<button data-c="test_alert" title="Play the alert so you know what it sounds like">Test alert</button>' +
      '</div>' +
      '<div id="ssa-card" class="ssa-sec"></div>' +
      '<div class="ssa-sec" style="color:#9aa;font-weight:700">Log</div>' +
      '<div id="ssa-list" style="padding:0 10px 8px;font:400 11px/1.5 ui-monospace,Consolas,monospace"></div>';
    D.documentElement.appendChild(panel);
    D.documentElement.appendChild(ball);
    ball.onclick = () => {
      const open = panel.style.display === 'none';
      panel.style.display = open ? 'block' : 'none';
      __ss.set('ssa-open', open ? '1' : '0');
      if (open) panel.scrollTop = panel.scrollHeight;
      send('ack_alert');
    };
    panel.querySelectorAll('button[data-c]').forEach(b => {
      b.onclick = (ev) => { ev.stopPropagation(); send(b.getAttribute('data-c')); b.style.opacity = '.5'; setTimeout(() => b.style.opacity = '1', 400); };
    });
  }
  const panel = D.getElementById('ssa-panel');
  // ball
  ball.textContent = st.ball;
  ball.style.borderColor = st.color;
  ball.title = 'STARSHOT AUTO \u2022 ' + st.status + ' (click for panel)';
  ball.classList.toggle('ssa-alert', !!st.alert);
  // header + stats
  D.getElementById('ssa-head').textContent = 'STARSHOT AUTO \u2022 ' + st.status;
  const S = st.stats || {};
  const stats = D.getElementById('ssa-stats'); stats.textContent = '';
  const row = (parent, k, v) => {
    const d = D.createElement('div'); const a = D.createElement('span'); a.className = 'ssa-k'; a.textContent = k;
    const b = D.createElement('span'); b.textContent = v; d.appendChild(a); d.appendChild(b); parent.appendChild(d);
  };
  row(stats, 'Submitted', (S.run || 0) + ' this run \u2022 ' + (S.today || 0) + ' today');
  row(stats, 'Avg TPT', S.tpt ? (S.tpt + 's (target ' + (S.target || 120) + 's)') : '-');
  row(stats, 'Ratings', S.mix || '-');
  row(stats, 'Mode', (st.paused ? 'PAUSED' : 'running') + ' \u2022 keep-awake ' + (st.awake ? 'ON' : 'off'));
  // buttons
  D.getElementById('ssa-b-pause').textContent = st.paused ? '\u25b6 Resume' : '\u23f8 Pause';
  D.getElementById('ssa-b-awake').textContent = 'Keep awake: ' + (st.awake ? 'ON' : 'off');
  // task card
  const card = D.getElementById('ssa-card'); card.textContent = '';
  const C = st.card || {};
  if (C.product) {
    const t = D.createElement('div'); t.style.cssText = 'font-weight:700;color:#fff;margin-bottom:3px';
    t.textContent = 'Current task: ' + C.product + (C.symptom ? ' \u2014 ' + C.symptom : ''); card.appendChild(t);
    if (C.rating) row(card, 'Rating', C.rating);
    if (C.confidence) row(card, 'Confidence', C.confidence);
    if (C.rationale) row(card, 'Why', C.rationale);
    if (C.reason) row(card, 'Reason typed', C.reason);
    if (C.translation) {
      const tr = D.createElement('details'); const sm = D.createElement('summary');
      sm.textContent = 'English translation'; sm.style.cursor = 'pointer'; tr.appendChild(sm);
      const p = D.createElement('div'); p.style.cssText = 'white-space:pre-wrap;color:#ccc;margin-top:3px';
      p.textContent = C.translation; tr.appendChild(p); card.appendChild(tr);
    }
  } else {
    card.textContent = 'Current task: (waiting)';
  }
  // log
  const list = D.getElementById('ssa-list');
  if (list.dataset.v !== String(st.logv)) {
    list.dataset.v = String(st.logv);
    list.textContent = '';
    for (const L of (st.logs || [])) {
      const r = D.createElement('div');
      r.style.cssText = 'border-left:3px solid ' + L[2] + ';padding:1px 0 1px 7px;margin:2px 0;word-wrap:break-word';
      r.textContent = '[' + L[0] + '] ' + L[1]; list.appendChild(r);
    }
    if (panel.style.display !== 'none') panel.scrollTop = panel.scrollHeight;
  }
  // alerts: open panel, flash title, notification + beep once per alert id
  const baseTitle = window.__ssaTitle || (window.__ssaTitle = D.title.replace(/^\u26a0 /, ''));
  D.title = st.alert ? ('\u26a0 ' + baseTitle) : baseTitle;
  if (st.alertId && window.__ssaAlertSeen !== st.alertId) {
    window.__ssaAlertSeen = st.alertId;
    panel.style.display = 'block'; __ss.set('ssa-open', '1');
    panel.scrollTop = panel.scrollHeight;
    try {
      if (window.Notification && Notification.permission === 'granted')
        new Notification('Starshot automation needs you', { body: st.alertText || st.status });
    } catch (e) {}
    try {
      const ac = new (window.AudioContext || window.webkitAudioContext)();
      [0, 0.3].forEach(off => {
        const o = ac.createOscillator(), g = ac.createGain();
        o.frequency.value = 880; o.connect(g); g.connect(ac.destination);
        g.gain.setValueAtTime(0.15, ac.currentTime + off);
        o.start(ac.currentTime + off); o.stop(ac.currentTime + off + 0.18);
      });
    } catch (e) {}
  }
  return true;
}"""

_DRAIN_JS = "() => { const c = window.__ssaCmds || []; window.__ssaCmds = []; return c; }"


def _beep():
    """Windows-side beep (works even when the browser blocks page audio)."""
    def _run():
        try:
            import winsound
            for _ in range(2):
                winsound.Beep(880, 180)
                time.sleep(0.12)
        except Exception:
            pass
    threading.Thread(target=_run, daemon=True).start()


class Ui:
    def __init__(self):
        self.page = None
        self._cdp = None
        self.logs = []
        self.logv = 0
        self.status = "starting"
        self.color = BLUE
        self.ball = "\u25cf"
        self.paused = False
        self.awake = True
        self.alert = False
        self.alert_text = ""
        self.alert_id = 0
        self._abort = None
        self.card = {}
        self.stats = {"run": 0, "today": 0, "secs": [], "mix": {}, "target": 120}
        self._last_render = 0.0
        self._last_activity = 0.0
        self._last_life = 0.0
        self._next_activity_gap = 6.0
        self._vp = None

    # ---- wiring -----------------------------------------------------------
    def attach(self, page):
        if page is None or page is self.page:
            return
        self.page = page
        self._cdp = None
        self._vp = None
        self._wake(force=True)

    def _session(self):
        if self._cdp is None and self.page is not None:
            try:
                self._cdp = self.page.context.new_cdp_session(self.page)
            except Exception:
                self._cdp = None
        return self._cdp

    # ---- keep-awake -------------------------------------------------------
    def _wake(self, force=False):
        """Tell Chromium this tab is focused + active so it is never frozen."""
        if not self.awake or self.page is None:
            return
        now = time.time()
        if not force and now - self._last_life < 20:
            return
        self._last_life = now
        s = self._session()
        if s is None:
            return
        for method, params in (("Emulation.setFocusEmulationEnabled", {"enabled": True}),
                               ("Page.setWebLifecycleState", {"state": "active"})):
            try:
                s.send(method, params)
            except Exception:
                pass

    def _activity(self):
        """Light synthetic mouse movement so the site never sees the user idle.

        Synthetic CDP mouse events do not move the real OS cursor.
        """
        if not self.awake or self.page is None:
            return
        now = time.time()
        if now - self._last_activity < self._next_activity_gap:
            return
        self._last_activity = now
        self._next_activity_gap = random.uniform(4.0, 9.0)
        try:
            if self._vp is None:
                self._vp = self.page.evaluate("() => [window.innerWidth, window.innerHeight]")
            w, h = self._vp
            x = random.uniform(w * 0.30, w * 0.85)
            y = random.uniform(h * 0.20, h * 0.75)
            self.page.mouse.move(x, y, steps=random.randint(3, 8))
        except Exception:
            self._vp = None

    # ---- state ------------------------------------------------------------
    def log(self, text, color=BLUE):
        self.status = text
        self.color = color
        self.logs.append((datetime.now().strftime("%H:%M:%S"), text, color))
        self.logs = self.logs[-80:]
        self.logv += 1
        self.render(force=True)

    def set_ball(self, value):
        self.ball = str(value)[:4]

    def set_card(self, **kw):
        self.card.update({k: (str(v)[:900] if v is not None else "") for k, v in kw.items()})
        self.render(force=True)

    def clear_card(self):
        self.card = {}

    def alert_user(self, text):
        self.alert = True
        self.alert_text = text
        self.alert_id += 1
        self.log("NEEDS YOU: " + text, RED)
        _beep()

    def clear_alert(self):
        if self.alert:
            self.alert = False
            self.render(force=True)

    def load_today(self, csv_path):
        try:
            import csv
            today = datetime.now().strftime("%Y%m%d")
            n = 0
            with open(csv_path, encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    if str(r.get("ts", "")).startswith(today) and str(r.get("submitted")) == "True":
                        n += 1
            self.stats["today"] = n
        except Exception:
            pass

    def record(self, seconds, helpfulness, submitted):
        if submitted:
            self.stats["run"] += 1
            self.stats["today"] += 1
        self.stats["secs"].append(seconds)
        self.stats["mix"][helpfulness] = self.stats["mix"].get(helpfulness, 0) + 1
        self.render(force=True)

    def _state(self):
        secs = self.stats["secs"]
        short = {"Yes - Very Helpful": "VH", "Yes - Somewhat Helpful": "SH", "Neutral": "N",
                 "No - Somewhat Unhelpful": "SU", "No - Very Unhelpful": "VU"}
        mix = " ".join(f"{short.get(k, k)}:{v}" for k, v in self.stats["mix"].items())
        return {
            "ball": self.ball, "color": RED if self.alert else self.color,
            "status": self.status, "paused": self.paused, "awake": self.awake,
            "alert": self.alert, "alertId": self.alert_id, "alertText": self.alert_text,
            "logs": self.logs[-60:], "logv": self.logv, "card": self.card,
            "stats": {"run": self.stats["run"], "today": self.stats["today"],
                      "tpt": round(sum(secs) / len(secs)) if secs else 0,
                      "target": self.stats["target"], "mix": mix},
        }

    def render(self, force=False):
        if self.page is None:
            return
        now = time.time()
        if not force and now - self._last_render < 0.9:
            return
        self._last_render = now
        try:
            if not self.page.is_closed():
                self.page.evaluate(_WIDGET_JS, self._state())
        except Exception:
            pass

    # ---- control loop -----------------------------------------------------
    def poll(self):
        if self.page is None:
            return
        try:
            cmds = self.page.evaluate(_DRAIN_JS) or []
        except Exception:
            return
        for c in cmds:
            if c == "toggle_pause":
                self.paused = not self.paused
                self.log("paused by you" if self.paused else "resumed", AMBER if self.paused else GREEN)
            elif c == "skip":
                self._abort = "skip"
                self.log("skip requested -- leaving this task to you", AMBER)
            elif c == "stop":
                self._abort = "stop"
                self.log("stop requested -- finishing up (tab stays open)", AMBER)
            elif c == "toggle_awake":
                self.awake = not self.awake
                self.log(f"keep-awake {'ON' if self.awake else 'off'}", BLUE)
                if self.awake:
                    self._wake(force=True)
            elif c == "test_alert":
                self.alert_user("test alert -- this is what it sounds like")
            elif c == "ack_alert":
                self.clear_alert()

    def tick(self):
        self.poll()
        self._wake()
        self._activity()
        self.render()

    def peek_abort(self):
        return self._abort

    def take_abort(self):
        a, self._abort = self._abort, None
        return a

    def wait(self, seconds, countdown=False):
        """Sleep `seconds` while staying responsive. Pause extends the wait;
        Skip/Stop end it early (check take_abort() afterwards)."""
        end = time.time() + max(0.0, seconds)
        prev_ball = self.ball
        last = time.time()
        while True:
            now = time.time()
            if self._abort:
                break
            if self.paused:
                end += now - last
                self.ball = "II"
            elif countdown:
                self.ball = str(max(0, int(end - now)))
            last = now
            if now >= end and not self.paused:
                break
            self.tick()
            time.sleep(min(0.5, max(0.05, end - now)) if not self.paused else 0.5)
        if countdown or self.ball == "II":
            self.ball = prev_ball
        self.render(force=True)

    def run_blocking(self, fn, ball="AI"):
        """Run a slow non-browser call (the model) in a thread, staying live."""
        box = {}

        def _target():
            try:
                box["ok"] = fn()
            except Exception as e:  # re-raised on the main thread
                box["err"] = e
        th = threading.Thread(target=_target, daemon=True)
        th.start()
        prev = self.ball
        self.ball = ball
        while th.is_alive():
            self.tick()
            time.sleep(0.4)
        self.ball = prev
        self.render(force=True)
        if "err" in box:
            raise box["err"]
        return box.get("ok")

    def wait_while_paused(self):
        while self.paused and not self._abort:
            self.ball = "II"
            self.tick()
            time.sleep(0.5)


UI = Ui()
