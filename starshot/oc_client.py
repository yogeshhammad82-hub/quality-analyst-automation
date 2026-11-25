"""Call the free OpenCode model through the local HTTP API.

Verified against the running OpenCode v2.0.26 server:
  POST /api/session                          -> create session
  POST /api/session/{id}/prompt  {text}      -> send message
  POST /api/experimental/session/{id}/wait   -> wait until drain finishes
  GET  /api/session/{id}/message             -> read messages

Every call goes through `opencode api` so authentication and server
discovery are handled by OpenCode itself.
"""
import json
import subprocess
import shutil
import time

CALL_TIMEOUT = 180


def resolve_opencode_exe():
    """Return a directly-executable opencode; avoid the .cmd shim.

    On Windows, subprocess can't CreateProcess a .cmd directly, so it wraps
    through cmd.exe, which mangles quotes/pipes/newlines in arguments.
    Pointing at opencode.exe bypasses cmd.exe entirely.
    """
    import os
    import shutil
    appdata = os.environ.get("APPDATA") or ""
    candidates = [
        os.path.join(appdata, "npm", "node_modules", "@opencode", "cli", "bin", "opencode.exe"),
    ]
    which = shutil.which("opencode.exe")
    if which:
        candidates.insert(0, which)
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    # fall back to cmd shim (argument mangling risk for long/complex prompts)
    return shutil.which("opencode.cmd") or shutil.which("opencode") or "opencode"


def _opencode_api(method, path, body=None, timeout=60):
    exe = resolve_opencode_exe()
    cmd = [exe, "api", method, path]
    if body is not None:
        cmd += ["--data", json.dumps(body, ensure_ascii=False)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                          shell=False, encoding="utf-8", errors="replace")
    out = (proc.stdout or "").strip()
    if proc.returncode != 0:
        raise RuntimeError(f"opencode api {method} {path} failed: "
                           f"{(proc.stderr or out)[:600]}")
    if not out:
        return {}
    try:
        return json.loads(out)
    except Exception:
        return {"_raw": out}


def _split_model(model):
    """'opencode/muse-spark-...' -> ('opencode', 'muse-spark-...')"""
    if "/" in model:
        prov, mid = model.split("/", 1)
        return prov, mid
    return "opencode", model


def _assistant_text(messages_payload):
    texts = []
    data = messages_payload.get("data") or messages_payload.get("messages") or []
    if isinstance(data, dict):
        data = list(data.values())
    for m in data:
        for p in (m.get("parts") or m.get("content") or []):
            if not isinstance(p, dict):
                continue
            if p.get("type") in ("text", "text-delta") and isinstance(p.get("text"), str):
                texts.append(p["text"])
    return "".join(texts)


def ask_model(prompt, model, timeout=CALL_TIMEOUT):
    """Send one prompt in a fresh session, return the assistant's final text."""
    prov, mid = _split_model(model)

    # 1) create session pinned to our model
    s = _opencode_api("post", "/api/session", {
        "title": "qa-automation",
        "model": {"id": mid, "providerID": prov},
    })
    sid = (s.get("data") or {}).get("id") or s.get("id") or (s.get("session") or {}).get("id")
    if not sid or not str(sid).startswith("ses"):
        raise RuntimeError(f"could not create session: {json.dumps(s)[:400]}")

    # 2) admit the prompt
    _opencode_api("post", f"/api/session/{sid}/prompt", {"text": prompt})

    # 3) wait for the agent loop to finish (fall back to polling messages)
    deadline = time.time() + timeout
    waited = False
    try:
        _opencode_api("post", f"/api/experimental/session/{sid}/wait", {}, timeout=timeout)
        waited = True
    except Exception:
        pass

    # 4) read messages
    last = {}
    while time.time() < deadline:
        try:
            msgs = _opencode_api("get", f"/api/session/{sid}/message")
            last = msgs
            txt = _assistant_text(msgs)
            if txt.strip():
                return txt.strip()
        except Exception:
            pass
        if waited:
            # wait returned => drain done; give one more read then stop
            if time.time() < deadline:
                time.sleep(2)
                try:
                    msgs = _opencode_api("get", f"/api/session/{sid}/message")
                    last = msgs
                    txt = _assistant_text(msgs)
                    if txt.strip():
                        return txt.strip()
                except Exception:
                    pass
            break
        time.sleep(3)
    raise RuntimeError(f"no assistant text for session {sid}: {json.dumps(last)[:600]}")
