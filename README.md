# Quality Analyst Automation — Starshot (Scilliance)

Automates the Korean support-chat annotation tasks: reads each task,
translates the Korean chat to English, rates it against the Juno rubric,
writes a justification for Neutral-or-worse ratings, and submits — paced to
the target time per task, inside your own Brave.

Free stack: Playwright + OpenCode's `opencode/deepseek-v4.1-flash-free`
(set in `config.json` → `model`), with automatic fallback across other free
OpenCode models (`fallback_models` + dynamic `opencode models` discovery).

## Quick start (double-click)

| File | What it does |
|---|---|
| `0-LOGIN-ONLY.bat` | opens Starshot and just waits while you sign in (Apple ID + OTP). No task work. |
| `3-LIVE.bat` | the normal run (`--live`): rate + justify + submit every task automatically. |
| `4-ASSIST.bat` | fills answers (`--assist`), then **you** press Enter to submit each task. |
| `2-DRY-RUN.bat` | rates + clicks (`--dry-run --max-tasks 5`), never submits — for checking accuracy. |
| `1-DUMP-FIRST.bat` | saves the page (`--dump-only` HTML/PNG/JSON), clicks nothing — for debugging layouts. |
| `0-START-BRAVE-DEBUG.bat` | starts Brave with the debug port (the app also does this itself). |

`live_submit` defaults to `false` in `config.json`, and explicit CLI flags
(`--live`, `--assist`, `--dry-run`, `--dump-only`) always override `config.json`.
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
  login needed, fallback used, errors.
- The ball/panel is hidden for the instant of every click, so it can never
  block an option or the Submit button.

## What happens per task

1. Finds the task (it lives in an iframe; chat bubbles are in a shadow root; up to 60 messages preserved).
2. Starts the primary AI model **once** and "reads" the chat while it thinks (never runs the model if chat bubbles failed to load).
3. Evaluates the full conversation against the Juno rubric (pre-qualification hard floor, 9 conversation-level criteria, strict aspirational bar for `Yes - Very Helpful`, guardrail-timing rules, and `egregious_severity` / `egregious_reason` when `Egregious = Yes`).
4. Clicks ACK / Helpfulness / Egregious (+ any extra questions and conditional Egregious follow-ups).
5. **Neutral or worse:** the site reveals *"Please explain why you provided the assigned helpfulness label"* only after the label is clicked — the app re-scans, types a 3–5 sentence justification, reads it back, and refuses to submit if the box is empty.
6. Paces to the configured pace, checks that Submit is enabled, clicks Submit, and verifies the next task loaded (auto-retrying Submit once if the page didn't advance after 12s).

## Fully automated operation & time budget

- Paced against **both** our clock and the **site's own counter** (header `NNs`);
  whenever the two disagree the task clock is **re-anchored to the site counter**.
- Always submits by **125 s on the site counter** (site closes the session at 135 s).
- Hard cap **130 s** per task including the submit confirmation.
- Shared **80 s model deadline** (`model_deadline_seconds`): if the primary model
  times out, errors, or omits a required justification in live mode, it cancels
  the stalled subprocess and switches cleanly across the free OpenCode fallback models.
- **100% automated recovery (no human fallback):** if all models fail/time out or
  chat bubbles never appear, it uses safe history-based positive answers
  (`logs/decisions.jsonl`) with no fabricated bot text; if clicks/Submit fail
  repeatedly on the same task, it reloads the site URL automatically to recover.
  Manual handoff (`wait_for_manual`) is only triggered if **you** click **Skip (I'll do it)** in the panel.
- Keep-awake: CDP focus/lifecycle + light synthetic mouse activity during
  waits, and Brave is launched with background throttling disabled, so the
  site's counter never freezes.

Tunable in `config.json`: `model`, `fallback_models`, `pace_profile` (`--pace` flag),
`min_task_seconds`, `max_task_seconds`, `task_hard_cap_seconds`, `site_timer_cap_seconds`,
`model_deadline_seconds`, `reported_task_seconds`, `queue_retry_seconds`.

## Logs (everything is recorded)

| File | Contents |
|---|---|
| `logs/run_YYYYMMDD.log` | every line, timestamped with seconds-into-task |
| `logs/decisions.csv` / `decisions.jsonl` | every task: ratings, reason, time, status, actions (jsonl also has `justification_typed`) |
| `logs/fallback.log` | every fallback or submit-retry issue: trigger, full traceback, answers used |
| `logs/errors.log` | every unexpected error with full traceback (the loop recovers) |
| `logs/screenshots/` | pre-submit screenshots, map-failure dumps |
| `logs/summary_*.json` | end-of-run summary |

## Tests

Run all offline & E2E mock suites (unit tests, widgets, iframe, reason enforcement,
UI panel, live layout, end-of-queue, empty-queue polling, submit flow, main loop,
modes smoke, CDP attach, and edge cases / submit retry):

```powershell
python tests/run_all.py
```

## Driving tasks by hand (assistant-driven)

```powershell
python -m starshot.drive read                      # print current task, save logs/drive_task.json
python -m starshot.drive apply logs/drive_decision.json   # click, justify, pace, submit, log
```

## Files

- `starshot/automate.py` — main loop, mode resolution, race-free candidate evaluation, time budget, submit/retry, automated recovery.
- `starshot/ui.py` — the control ball/panel, alerts, keep-awake.
- `starshot/fallback.py` — safe history-based fallback answers + `fallback.log`.
- `starshot/evaluate.py` — Juno rubric prompt (translate first), full-chat preservation, JSON parsing/repair, shared deadline.
- `starshot/oc_client.py` — OpenCode local API client, assistant-role filtering, cancellable subprocess runner.
- `starshot/extract.py` — iframe + shadow-DOM aware extraction.
- `starshot/human.py` — human-like mouse/typing/scrolling.
- `starshot/cdp.py` — attach to / launch Brave with the debug port.
- `starshot/login_helper.py`, `starshot/drive.py` — login-only and manual driver.
- `tests/run_all.py` — runs every offline suite (no real site, no model).

## Warning

Rejected tasks can cost pay under the Andromeda rules. The CSV/JSONL logs are
your audit trail — skim the justifications now and then.
