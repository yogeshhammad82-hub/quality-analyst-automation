# AGENTS.md — Starshot QA Automation

## What this is
Browser automation that rates Korean Apple support chats on Starshot/Scilliance against the Juno rubric. Attaches to the user's Brave via CDP, extracts chat from an iframe + shadow DOM, calls an AI model to evaluate, clicks radio answers + types justifications, patches reported durations, and submits.

## Run commands
```powershell
# Tests (offline, no browser/model needed):
python tests/run_all.py

# Live automation (turbo mode):
python -m starshot.automate --live --pace turbo

# Other modes:
python -m starshot.automate --live          # normal paced
python -m starshot.automate --assist        # fills answers, you press Enter to submit
python -m starshot.automate --dry-run       # clicks but never submits
python -m starshot.automate --dump-only     # saves HTML/PNG/JSON, clicks nothing
```
The `.bat` files in root are shortcuts for these. `--pace turbo` zeroes all waits.

## Architecture (file → role)
- `starshot/automate.py` — main loop, mode resolution, clicking, submit/retry, duration patch, pacing, recovery. **2500+ lines, the core.**
- `starshot/evaluate.py` — builds the prompt, calls AI (Gemini direct or opencode fallback), parses/repairs JSON, normalizes decisions.
- `starshot/gemini_client.py` — direct Gemini REST API with ALB: 2 API keys × 4 models, predictive routing, instant failover on 429/503.
- `starshot/groq_client.py` — Groq API client (secondary, tight free tier).
- `starshot/extract.py` — DOM extraction: iframe resolution, shadow-DOM piercing, radio/checkbox/custom widget detection, Korean chat bubble extraction.
- `starshot/oc_client.py` — OpenCode local API client (session create → prompt → wait → read messages). Used as fallback when Gemini fails.
- `starshot/ui.py` — floating control ball/panel injected into the page via JS. Singleton `UI`.
- `starshot/human.py` — humanized mouse/typing/scrolling. Turbo mode bypasses most of this.
- `starshot/fallback.py` — safe history-based answers from `decisions.jsonl` when all models fail.
- `starshot/cdp.py` — Brave launch/attach via CDP port 9222. Windows-only (`tasklist`/`taskkill`).
- `starshot/login_helper.py` — opens site, waits for login, exits.
- `starshot/drive.py` — manual read/apply driver.

## Critical details

### Model pipeline
One API call per task. The prompt sends Korean chat + rubric, model evaluates internally and returns JSON with ratings + justification. No translation in the output (saves tokens). Primary: Gemini `gemini-3.5-flash-lite` direct REST API. Fallback chain: other Gemini models via ALB → opencode free models.

### Duration patch (`_install_duration_patch`)
Intercepts the POST to `/task-content/*/confirm` via Playwright route and rewrites `workDurationMillis` to ~120s. Also patches `annotationMetrics`, `localStorage` billing keys (`STARSHOT_DAILY`, `STARSHOT_TASKS`, `STARSHOT_TASKS_DURATION`), and the stats API (`/payments/query/user-daily-summary`). The `_patch_localStorage_billing` call after submit ensures the dashboard header reflects patched times.

### Turbo mode (`turbo_fill: true` in config)
When active: `fill()` instead of humanized typing, `click(force=True)` instead of mouse movement, no `simulate_reading`, no pacing waits, shorter `wait_for_questions` timeout. Set via `pace_profile: "turbo"` in config.json.

### Gemini ALB (`gemini_client.py`)
Tracks per-(key, model) request timestamps in a 60s sliding window. Picks the slot with most RPM headroom. On 429/503, instantly tries the next slot. `_get_api_keys()` reads `gemini_api_keys` array from config.json.

### Truncated JSON repair (`evaluate.py`)
When Gemini output is cut off mid-JSON but contains `"ack"` and `"helpfulness"`, the parser strips the incomplete trailing field and closes braces. Prevents 80s fallback cascades.

### The task page structure
The task lives in a same-origin **iframe** (`/plugin/contrib/task-editor/...`). Chat bubbles render inside an **open shadow root**. All extraction uses `__deepAll()` to pierce shadow DOM. `extract.py:task_frame()` resolves the iframe; callers never query the top frame directly.

### Config.json
- `gemini_api_keys`: array of Google AI Studio keys (free tier, no credit card)
- `model`: primary model (`gemini/...` triggers direct API; `opencode/...` goes through OpenCode)
- `fallback_models`: ordered list of opencode models tried after primary fails
- `pace_profile`: `"turbo"` | `"fast"` | `"brisk"` | `"normal"` — overrides timing fields
- `reported_task_seconds`: target for duration patch (default 120)
- `turbo_fill`: auto-set by turbo pace profile — enables instant clicks/typing

### Testing
`python tests/run_all.py` runs 13 suites via subprocess. Tests use Playwright against local mock HTML files — no real site, no model, no API keys needed. The `STARSHOT_FAKE_DECISION` env var bypasses the model in integration tests. Exit code 1 from a stale `Task was destroyed` warning is harmless (Playwright cleanup race).

### Windows-only
`cdp.py` uses `tasklist`/`taskkill`, `ui.py` uses `winsound`. Test paths use `AppData`. No Linux/macOS support.

### Logs
`logs/decisions.csv` + `decisions.jsonl` are the audit trail. `logs/fallback.log` records every fallback trigger with traceback. `logs/errors.log` records unexpected errors. All are gitignored.

## Gotchas
- `config.json` contains API keys — never commit to public repos.
- The `"scilliance.com"` domain is hardcoded in several places in `automate.py` outside of `_SITE_MARK`. If the site URL changes, grep for it.
- `_PATCHED_PAGES` list (duration patch) is never pruned — minor memory leak on very long sessions.
- `human.py` line 50: `"it's"` → `"its"` replacement creates grammatical errors (contraction vs possessive).
- Gemini `maxOutputTokens` is 1200. If justifications get truncated, bump it. Too high wastes latency.
