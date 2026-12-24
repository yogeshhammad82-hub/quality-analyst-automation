"""Call the free OpenCode model through the local HTTP API.

Verified against the running OpenCode server:
  POST /api/session                          -> create session
  POST /api/session/{id}/prompt  {text}      -> send message
  POST /api/experimental/session/{id}/wait   -> wait until drain finishes
  GET  /api/session/{id}/message             -> read messages

Every call goes through `opencode api` so authentication and server
discovery are handled by OpenCode itself.
"""
import contextlib
import json
import os
import shutil
import subprocess
import threading
import time

CALL_TIMEOUT = 180


def resolve_opencode_exe():
    """Return a directly-executable opencode; avoid the .cmd shim.

    On Windows, subprocess can't CreateProcess a .cmd directly, so it wraps
    through cmd.exe, which mangles quotes/pipes/newlines in arguments.
    Pointing at opencode.exe bypasses cmd.exe entirely.
    """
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


def _kill_proc(proc, cmd):
    """Terminate a timed-out or cancelled subprocess (and process tree for .cmd/.bat)."""
    with contextlib.suppress(Exception):
        if cmd and str(cmd[0]).lower().endswith((".cmd", ".bat")) and proc.pid:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                timeout=5,
            )
    with contextlib.suppress(Exception):
        proc.kill()


def _run_subprocess(cmd, timeout, cancel_event=None):
    """Run a command with cooperative cancellation and a hard timeout.

    Uses a reader thread around proc.communicate() so Windows pipe buffers
    never deadlock while still honoring cancel_event and timeout promptly.
    """
    timeout_s = max(0.05, float(timeout))
    if cancel_event is not None and cancel_event.is_set():
        raise TimeoutError("opencode call cancelled")

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
    )
    res = {}

    def _reader():
        try:
            out, err = proc.communicate()
            res["out"] = out or ""
            res["err"] = err or ""
        except Exception as ex:
            res["exc"] = ex

    reader = threading.Thread(target=_reader, daemon=True)
    reader.start()

    deadline = time.monotonic() + timeout_s
    while reader.is_alive():
        if cancel_event is not None and cancel_event.is_set():
            _kill_proc(proc, cmd)
            reader.join(timeout=2)
            raise TimeoutError("opencode call cancelled")
        rem = deadline - time.monotonic()
        if rem <= 0:
            _kill_proc(proc, cmd)
            reader.join(timeout=2)
            raise TimeoutError(f"opencode call timed out after {timeout_s:.1f}s")
        reader.join(timeout=min(0.25, rem))

    if "exc" in res:
        raise res["exc"]
    return proc.returncode, res.get("out", ""), res.get("err", "")


def _opencode_api(method, path, body=None, timeout=60, cancel_event=None):
    exe = resolve_opencode_exe()
    cmd = [exe, "api", method, path]
    if body is not None:
        cmd += ["--data", json.dumps(body, ensure_ascii=False)]
    rc, stdout, stderr = _run_subprocess(cmd, timeout=timeout, cancel_event=cancel_event)
    out = (stdout or "").strip()
    if rc != 0:
        raise RuntimeError(f"opencode api {method} {path} failed: "
                           f"{(stderr or out)[:600]}")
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
    """Extract concatenated text parts ONLY from assistant-role messages."""
    texts = []
    data = messages_payload.get("data") or messages_payload.get("messages") or []
    if isinstance(data, dict):
        data = list(data.values())
    for m in data:
        if not isinstance(m, dict):
            continue
        role = (
            m.get("role")
            or (m.get("info") or {}).get("role")
            or m.get("type")
            or ""
        )
        role = str(role).strip().lower()
        if role and role != "assistant":
            continue
        for p in (m.get("parts") or m.get("content") or []):
            if not isinstance(p, dict):
                continue
            if p.get("type") in ("text", "text-delta") and isinstance(p.get("text"), str):
                texts.append(p["text"])
    return "".join(texts)


def _sleep_cancelable(seconds, deadline, cancel_event=None):
    """Sleep up to `seconds`, waking early on deadline or cancel_event."""
    end = min(deadline, time.monotonic() + max(0.0, float(seconds)))
    while True:
        if cancel_event is not None and cancel_event.is_set():
            raise TimeoutError("opencode call cancelled")
        rem = end - time.monotonic()
        if rem <= 0:
            break
        time.sleep(min(0.25, rem))


def ask_model(prompt, model, timeout=CALL_TIMEOUT, cancel_event=None):
    """Send one prompt in a fresh session, return the assistant's final text."""
    prov, mid = _split_model(model)
    deadline = time.monotonic() + max(1.0, float(timeout))

    def _rem():
        if cancel_event is not None and cancel_event.is_set():
            raise TimeoutError("opencode call cancelled")
        r = deadline - time.monotonic()
        if r <= 0:
            raise TimeoutError(f"opencode call timed out after {float(timeout):.1f}s")
        return r

    # 1) create session pinned to our model
    s = _opencode_api("post", "/api/session", {
        "title": "qa-automation",
        "model": {"id": mid, "providerID": prov},
    }, timeout=min(15.0, _rem()), cancel_event=cancel_event)
    sid = (s.get("data") or {}).get("id") or s.get("id") or (s.get("session") or {}).get("id")
    if not sid or not str(sid).startswith("ses"):
        raise RuntimeError(f"could not create session: {json.dumps(s)[:400]}")

    # 2) admit the prompt
    _opencode_api("post", f"/api/session/{sid}/prompt", {"text": prompt},
                  timeout=min(20.0, _rem()), cancel_event=cancel_event)

    # 3) wait for the agent loop to finish (fall back to polling messages)
    waited = False
    try:
        _opencode_api("post", f"/api/experimental/session/{sid}/wait", {},
                      timeout=_rem(), cancel_event=cancel_event)
        waited = True
    except TimeoutError:
        raise
    except Exception:
        pass

    # 4) read messages
    last = {}
    while True:
        rem = deadline - time.monotonic()
        if cancel_event is not None and cancel_event.is_set():
            raise TimeoutError("opencode call cancelled")
        if rem <= 0:
            break
        try:
            msgs = _opencode_api("get", f"/api/session/{sid}/message",
                                 timeout=min(15.0, rem), cancel_event=cancel_event)
            last = msgs
            txt = _assistant_text(msgs)
            if txt.strip():
                return txt.strip()
        except TimeoutError:
            raise
        except Exception:
            pass
        if waited:
            # wait returned => drain done; give one more read then stop
            if deadline - time.monotonic() > 0.5:
                _sleep_cancelable(2.0, deadline, cancel_event)
                rem2 = deadline - time.monotonic()
                if rem2 > 0:
                    try:
                        msgs = _opencode_api("get", f"/api/session/{sid}/message",
                                             timeout=min(15.0, rem2), cancel_event=cancel_event)
                        last = msgs
                        txt = _assistant_text(msgs)
                        if txt.strip():
                            return txt.strip()
                    except TimeoutError:
                        raise
                    except Exception:
                        pass
            break
        _sleep_cancelable(3.0, deadline, cancel_event)
    if deadline - time.monotonic() <= 0:
        raise TimeoutError(f"opencode call timed out for session {sid}")
    raise RuntimeError(f"no assistant text for session {sid}: {json.dumps(last)[:600]}")
