# Optional free ONLINE AI brain (Google Gemini or Groq).
# Much faster and much better in Urdu, Hindi and Arabic than a small model on a laptop.
# You paste a free key in the sidebar. With no key or no internet, the local Ollama model is used.
import json
import os
import time
import urllib.error
import urllib.request

import config

PROVIDERS = {
    "gemini": {"name": "Google Gemini", "env": "GEMINI_API_KEY",
               "url": "https://generativelanguage.googleapis.com/v1beta/openai/",
               "prefer": ["gemini-flash-latest", "gemini-2.5-flash", "gemini-flash-lite-latest",
                          "gemini-2.5-flash-lite", "gemini-2.0-flash"],
               "word": "flash"},
    "groq": {"name": "Groq", "env": "GROQ_API_KEY",
             "url": "https://api.groq.com/openai/v1/",
             "prefer": ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "qwen/qwen3-32b",
                        "llama-3.1-8b-instant"],
             "word": "llama"},
}
KEY_FILE = os.path.join(config.DATA_DIR, "online_key.json")   # stays on your laptop only

provider, key, model = "", "", ""     # set by setup()
last_error = ""                       # shown on screen
_offline_until = 0                    # after a network problem, use Ollama for a while
_failed = {}                          # (provider, key) -> time of the last failed setup


def saved():
    """The provider and key saved on this laptop (or from an environment variable)."""
    try:
        with open(KEY_FILE, encoding="utf-8") as f:
            data = json.load(f)
            return data.get("provider", "gemini"), data.get("key", "")
    except Exception:
        for name, p in PROVIDERS.items():
            if os.environ.get(p["env"]):
                return name, os.environ[p["env"]]
    return "gemini", ""


def save(new_provider, new_key):
    os.makedirs(config.DATA_DIR, exist_ok=True)
    with open(KEY_FILE, "w", encoding="utf-8") as f:
        json.dump({"provider": new_provider, "key": new_key.strip()}, f)


def _request(path, body=None, timeout=20):
    p = PROVIDERS[provider]
    req = urllib.request.Request(p["url"] + path, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {key}",
                                          "Content-Type": "application/json"})
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="ignore")
        if "key" in text.lower() and e.code in (400, 401, 403):
            raise RuntimeError("Your online AI key is not valid. Paste it again in the sidebar.")
        if e.code == 429:
            raise RuntimeError("Free online limit reached for now. Using the offline AI for a minute.")
        raise RuntimeError(f"Online AI error {e.code}: {text[:200]}")


def setup(new_provider, new_key):
    """Pick the online model (the best fast one this key can use). Returns True if online works."""
    global provider, key, model, last_error
    if not new_key:
        provider, key, model, last_error = "", "", "", ""
        return False
    if (new_provider, new_key) == (provider, key) and model:
        return True
    if time.time() - _failed.get((new_provider, new_key), 0) < 60:
        return False                  # failed a moment ago: do not wait for it again on every click
    provider, key = new_provider, new_key.strip()
    try:
        names = [m["id"].replace("models/", "") for m in json.load(_request("models"))["data"]]
        p = PROVIDERS[provider]
        good = [n for n in names if p["word"] in n and not any(
            bad in n for bad in ("image", "tts", "audio", "live", "embed", "vision", "guard", "exp"))]
        model = next((n for n in p["prefer"] if n in names), good[0] if good else p["prefer"][0])
        last_error = ""
        return True
    except Exception as e:
        model, last_error = "", f"Online AI not available: {e}"
        _failed[(new_provider, new_key)] = time.time()
        return False


def active():
    """True when the online AI should be used right now."""
    return bool(model) and time.time() > _offline_until


def label():
    return f"{model} (online)" if active() else ""


def stream(messages, temperature, max_tokens):
    """Yield the reply text piece by piece (so the teacher can start speaking at once)."""
    global _offline_until, last_error
    body = {"model": model, "messages": messages, "stream": True,
            "temperature": temperature, "max_tokens": max_tokens}
    if provider == "gemini":     # no long "thinking": we want the first sentence fast
        body["reasoning_effort"] = "none" if "2.5" in model or "2.0" in model else "low"
    try:
        try:
            resp = _request("chat/completions", body, timeout=config.ONLINE_TIMEOUT)
        except RuntimeError as e:
            if "error 400" not in str(e) or "reasoning_effort" not in body:
                raise
            body.pop("reasoning_effort")          # this model does not know that setting
            resp = _request("chat/completions", body, timeout=config.ONLINE_TIMEOUT)
        for raw in resp:
            line = raw.decode("utf-8", errors="ignore").strip()
            if not line.startswith("data:") or line == "data: [DONE]":
                continue
            choices = json.loads(line[5:]).get("choices") or [{}]
            piece = (choices[0].get("delta") or {}).get("content")
            if piece:
                yield piece
        last_error = ""
    except Exception as e:
        last_error = str(e)
        _offline_until = time.time() + (600 if "not valid" in str(e) else 60)
        raise
