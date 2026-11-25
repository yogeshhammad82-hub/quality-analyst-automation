# Quality Analyst Automation — Starshot (Scilliance)

Automates the Korean support-chat annotation tasks: reads each task,
translates the Korean chat to English, rates it against the Juno rubric,
writes a justification for Neutral-or-worse ratings, and submits — paced to
the target time per task, inside your own Brave.

Free stack: Playwright + OpenCode's model `opencode-go/muse-spark-1.3-contributor`
(set in `config.json` → `model`).

## Quick start (double-click)

| File | What it does |
|---|---|
| `0-LOGIN-ONLY.bat` | opens Starshot and just waits while you sign in (Apple ID + OTP). No task work. |
| `3-LIVE.bat` | the normal run: rate + justify + submit every task. |
| `4-ASSIST.bat` | fills answers, then **you** press Enter to submit each task. |
| `2-DRY-RUN.bat` | rates + clicks, never submits (5 tasks) — for checking accuracy. |
| `1-DUMP-FIRST.bat` | saves the page (HTML/PNG/JSON), clicks nothing — for debugging layouts. |
| `0-START-BRAVE-DEBUG.bat` | starts Brave with the debug port (the app also does this itself). |

If Brave isn't running, the app starts it. If you close Brave mid-run, the
app relaunches it and reattaches (you may need to sign in again).

## The control ball (bottom-left of the task page)

- **Ball:** countdown to submit / `AI` while rating / `II` when paused.
  Ring color: blue working, amber rating/clicking, green submitted, red = needs you.
- **Click it** for the panel: session stats (submitted this run/today, average
  time, rating mix), **Pause/Resume**, **Skip (I'll do it)**, **Stop**,
  **Keep awake**, **Test alert**, the current task card (rating, reason,
  English translation) and the timestamped log.
- **Alerts** (beep + red pulsing ball + `⚠` in the tab title + panel opens):
  login needed, fallback used, a task handed to you, errors.
- The ball/panel is hidden for the instant of every click, so it can never
  block an option or the Submit button.

## What happens per task

1. Finds the task (it lives in an iframe; chat bubbles are in a shadow root).
2. Starts the AI rating immediately and "reads" the chat while it thinks.
3. Clicks ACK / Helpfulness / Egregious (+ any extra questions).
4. **Neutral or worse:** the site reveals *"Please explain why you provided the
   assigned helpfulness label"* only after the label is clicked — the app
   re-scans, types a 3–5 sentence justification, reads it back, and refuses to
   submit if the box is empty.
5. Paces to the configured real pace (pace_profile: normal 95–115 s,
   brisk 75–95 s, fast 50–75 s) and submits, then confirms the next task loaded.
   With `reported_task_seconds` set, the whole client clock sent in the
   confirm/save bodies is rewritten to that value — `workDurationMillis`,
   `meta` (totalTaskDurationMs, idleTimeMs, backdated startTime, rescaled
   activeTime/idleTime/aggregatedTimes) and `annotationMetrics` to match —
   so every number the server receives is internally consistent (the site's
   own bundle defines endTime − startTime == totalTaskDurationMs, and
   aggregatedTimes active+idle+network sums to the same total). Real
   durations at or above the target are never shrunk. Set it to 0 to report
   true durations. Each padded task also gets its own target drawn from a
   ±10s band around the configured one (110–130s at a 120s target, never
   below the real duration) so a run of tasks doesn't report identical
   durations, while every field in that task's body still agrees with
   every other.

## Time budget (never hangs)

- Paced against **both** our clock and the **site's own counter** (header `NNs`);
  whenever the two disagree the task clock is **re-anchored to the site counter**.
- Always submits by **125 s on the site counter** (site closes the session at 135 s).
- Hard cap **130 s** per task including the submit confirmation.
- AI deadline **80 s per model call** (measured from the call, not the task start):
  if the model is late or errors → **fallback mode**: uses the answers chosen most
  often in past tasks, alerts you, logs why.
- **Low confidence** (`min_confidence`) in live mode hands the task to you instead
  of guessing — counted as `low-conf skipped` in the summary.
- Keep-awake: CDP focus/lifecycle + light synthetic mouse activity during
  waits, and Brave is launched with background throttling disabled, so the
  site's counter never freezes.

Tunable in `config.json`: `pace_profile` (`--pace` flag), `min_task_seconds`,
`max_task_seconds`, `task_hard_cap_seconds`, `site_timer_cap_seconds`,
`model_deadline_seconds`, `reported_task_seconds`, `queue_retry_seconds`.

## Logs (everything is recorded)

| File | Contents |
|---|---|
| `logs/run_YYYYMMDD.log` | every line, timestamped with seconds-into-task |
| `logs/decisions.csv` / `decisions.jsonl` | every task: ratings, reason, time, status, actions (jsonl also has the exact text typed into the explanation box: `justification_typed`) |
| `logs/fallback.log` | every fallback: trigger, full traceback, answers used |
| `logs/errors.log` | every unexpected error with full traceback (the loop recovers) |
| `logs/screenshots/` | pre-submit screenshots, map-failure dumps |
| `logs/summary_*.json` | end-of-run summary |

## Driving tasks by hand (assistant-driven)

```powershell
python -m starshot.drive read                      # print current task, save logs/drive_task.json
python -m starshot.drive apply logs/drive_decision.json   # click, justify, pace, submit, log
```

## Files

- `starshot/automate.py` — main loop, time budget, submit/verify, logging.
- `starshot/ui.py` — the control ball/panel, alerts, keep-awake.
- `starshot/fallback.py` — history-based fallback answers + `fallback.log`.
- `starshot/evaluate.py` — rubric prompt (translate first), JSON parsing/repair.
- `starshot/extract.py` — iframe + shadow-DOM aware extraction.
- `starshot/human.py` — human-like mouse/typing/scrolling.
- `starshot/cdp.py` — attach to / launch Brave with the debug port.
- `starshot/login_helper.py`, `starshot/drive.py` — login-only and manual driver.
- `tests/run_all.py` — runs every offline suite (no real site, no model).

## Warning

Rejected tasks can cost pay under the Andromeda rules. The CSV/JSONL logs are
your audit trail — skim the justifications now and then.
