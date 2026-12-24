"""Direct Google Gemini API client with automatic load balancing.

Each free Gemini model has its own rate limit (~15 RPM). The ALB tracks
per-model request timestamps, picks the model with the most headroom,
and on 429/503 instantly retries on the next-best model — no wasted time.
"""
import json
import os
import time
import threading
import urllib.request
import urllib.error

_POOL = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite",
]
GEMINI_MODELS = _POOL

# ALB state: per-model request timestamps (last 60s window)
_lock = threading.Lock()
_history = {m: [] for m in _POOL}  # model -> [timestamp, ...]
_errors = {m: 0 for m in _POOL}   # model -> consecutive error count
_RPM_LIMIT = 14  # stay under 15 RPM per model

_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def _get_api_keys():
    """Return list of API keys from config or env."""
    keys = []
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        keys.append(env_key)
    cfg_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.json")
    try:
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)
        # support both single key and array
        if "gemini_api_keys" in cfg:
            for k in cfg["gemini_api_keys"]:
                k = str(k).strip()
                if k and k not in keys:
                    keys.append(k)
        elif "gemini_api_key" in cfg:
            k = str(cfg["gemini_api_key"]).strip()
            if k and k not in keys:
                keys.append(k)
    except Exception:
        pass
    return keys


def _get_api_key():
    keys = _get_api_keys()
    return keys[0] if keys else ""


def _slot_key(api_key, model):
    return f"{api_key[-6:]}:{model}"


def _pick_slot():
    """Pick the (api_key, model) combo with the most rate-limit headroom."""
    keys = _get_api_keys()
    if not keys:
        raise RuntimeError("No Gemini API keys configured")
    now = time.time()
    best_key, best_model, best_score = keys[0], _POOL[0], -999
    with _lock:
        for key in keys:
            for m in _POOL:
                sk = _slot_key(key, m)
                ts = _history.get(sk, [])
                _history[sk] = [t for t in ts if now - t < 60]
                used = len(_history[sk])
                errs = _errors.get(sk, 0)
                score = (_RPM_LIMIT - used) - errs * 3
                if score > best_score:
                    best_key, best_model, best_score = key, m, score
    return best_key, best_model


def _record_request(api_key, model):
    with _lock:
        sk = _slot_key(api_key, model)
        _history.setdefault(sk, []).append(time.time())
        _errors[sk] = 0


def _record_error(api_key, model):
    with _lock:
        sk = _slot_key(api_key, model)
        _errors[sk] = _errors.get(sk, 0) + 1


def ask_gemini(prompt, model=None, timeout=30, cancel_event=None):
    """Send a prompt to Gemini via the ALB.

    Picks the least-loaded (key, model) slot. On 429/503, instantly tries
    the next-best slot. 2 keys × 4 models = 8 slots × ~14 RPM = ~112 RPM total.
    """
    keys = _get_api_keys()
    if not keys:
        raise RuntimeError("No Gemini API key found")

    body_dict = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.3,
            "maxOutputTokens": 1200,
        },
    }
    data = json.dumps(body_dict).encode("utf-8")

    t0 = time.monotonic()
    tried = set()
    last_err = None
    max_attempts = len(keys) * len(_POOL)

    for _ in range(max_attempts):
        if time.monotonic() - t0 > timeout - 2:
            break
        api_key, pick = _pick_slot()
        slot = _slot_key(api_key, pick)
        if slot in tried:
            # find any untried slot
            found = False
            for k in keys:
                for m in _POOL:
                    s = _slot_key(k, m)
                    if s not in tried:
                        api_key, pick, slot = k, m, s
                        found = True
                        break
                if found:
                    break
            if not found:
                break
        tried.add(slot)

        url = f"{_API_BASE}/{pick}:generateContent?key={api_key}"
        req = urllib.request.Request(url, data=data,
            headers={"Content-Type": "application/json"}, method="POST")
        per_req_timeout = min(25, timeout)  # fail fast, try next slot
        try:
            with urllib.request.urlopen(req, timeout=per_req_timeout) as resp:
                raw = resp.read().decode("utf-8")
            _record_request(api_key, pick)
            break
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8")[:500]
            except Exception:
                pass
            _record_error(api_key, pick)
            last_err = RuntimeError(f"Gemini ALB {e.code} ({pick}): {err_body}")
            if e.code in (429, 503):
                continue
            raise last_err from e
        except (TimeoutError, OSError) as e:
            _record_error(api_key, pick)
            last_err = RuntimeError(f"Gemini ALB timeout ({pick}): {e}")
            continue  # try next slot immediately
    else:
        raise last_err or RuntimeError("All Gemini slots exhausted")

    elapsed = time.monotonic() - t0

    result = json.loads(raw)
    # extract text from the response
    candidates = result.get("candidates", [])
    if not candidates:
        raise RuntimeError(f"Gemini returned no candidates: {raw[:500]}")

    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts)

    if not text.strip():
        raise RuntimeError(f"Gemini returned empty text (elapsed {elapsed:.1f}s): {raw[:500]}")

    return text.strip()


def is_available():
    """Check if Gemini is configured."""
    return bool(_get_api_key())
