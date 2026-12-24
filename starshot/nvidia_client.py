"""Direct NVIDIA NIM API client (OpenAI-compatible endpoint).

Hosts Qwen and other open models. One call per task; the model id comes from
config's `model` (e.g. "nvidia/qwen/qwen3-30b-a3b") or NVIDIA_MODEL.
"""
import json
import os
import urllib.error
import urllib.request

_DEFAULT_MODEL = "qwen/qwen3-30b-a3b"
_API_URL = "https://integrate.api.nvidia.com/v1/chat/completions"


def _get_api_key():
    key = os.environ.get("NVIDIA_API_KEY") or ""
    if not key:
        cfg_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.json")
        try:
            with open(cfg_path, encoding="utf-8") as f:
                key = json.load(f).get("nvidia_api_key", "")
        except Exception:
            pass
    return key.strip()


def ask_nvidia(prompt, model=None, timeout=30, cancel_event=None):
    """Send a prompt to NVIDIA NIM and return the response text."""
    api_key = _get_api_key()
    if not api_key:
        raise RuntimeError("No NVIDIA API key (set NVIDIA_API_KEY or nvidia_api_key in config.json)")

    model = model or os.environ.get("NVIDIA_MODEL") or _DEFAULT_MODEL

    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "max_tokens": 1024,
        # no response_format: not every NIM-hosted model accepts it; the prompt
        # already demands JSON and evaluate.py repairs malformed output.
    }

    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        _API_URL,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8")[:500]
        except Exception:
            pass
        raise RuntimeError(f"NVIDIA API error {e.code}: {err_body}") from e

    result = json.loads(raw)
    choices = result.get("choices", [])
    if not choices:
        raise RuntimeError(f"NVIDIA returned no choices: {raw[:500]}")

    text = choices[0].get("message", {}).get("content", "")
    if not text.strip():
        raise RuntimeError(f"NVIDIA returned empty content: {raw[:500]}")

    return text.strip()


def is_available():
    return bool(_get_api_key())
