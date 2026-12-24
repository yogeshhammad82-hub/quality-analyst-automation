"""Direct Groq API client for ultra-fast inference.

Groq's LPU hardware delivers ~500-1000 tokens/sec. Free tier is tight
(8K TPM, 1K RPD) so this is a secondary option behind Gemini.
"""
import json
import os
import time
import urllib.request
import urllib.error

GROQ_MODELS = [
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
]

_API_URL = "https://api.groq.com/openai/v1/chat/completions"


def _get_api_key():
    key = os.environ.get("GROQ_API_KEY") or ""
    if not key:
        cfg_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.json")
        try:
            with open(cfg_path, encoding="utf-8") as f:
                key = json.load(f).get("groq_api_key", "")
        except Exception:
            pass
    return key.strip()


def ask_groq(prompt, model=None, timeout=30, cancel_event=None):
    """Send a prompt to Groq and return the response text."""
    api_key = _get_api_key()
    if not api_key:
        raise RuntimeError("No Groq API key (set GROQ_API_KEY or groq_api_key in config.json)")

    model = model or GROQ_MODELS[0]

    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "max_tokens": 1024,
        "response_format": {"type": "json_object"},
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
        raise RuntimeError(f"Groq API error {e.code}: {err_body}") from e

    result = json.loads(raw)
    choices = result.get("choices", [])
    if not choices:
        raise RuntimeError(f"Groq returned no choices: {raw[:500]}")

    text = choices[0].get("message", {}).get("content", "")
    if not text.strip():
        raise RuntimeError(f"Groq returned empty content: {raw[:500]}")

    return text.strip()


def is_available():
    return bool(_get_api_key())
