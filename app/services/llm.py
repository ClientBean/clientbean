"""One interface to every AI provider in app/providers.json, with retries and automatic fallback."""
import json
import logging
import re
import threading
import time
from functools import lru_cache
from pathlib import Path

import httpx

from app.core import env_store

logger = logging.getLogger(__name__)

REGISTRY_PATH = Path(__file__).resolve().parents[1] / "providers.json"
TIMEOUT = httpx.Timeout(90.0, connect=10.0)
LOCAL_TIMEOUT = httpx.Timeout(600.0, connect=10.0)  # slow computers need time

_client = httpx.Client(timeout=TIMEOUT, limits=httpx.Limits(max_connections=30))
_slots = threading.BoundedSemaphore(max(1, int(env_store.get("LLM_CONCURRENCY", "4") or 4)))
_local = threading.BoundedSemaphore(1)  # a model on this computer answers one question at a time
_state_lock = threading.Lock()
_cooldown: dict[str, float] = {}          # provider id -> monotonic time it may be used again
_last_error: dict[str, str] = {}
_resolved_model: dict[str, str] = {}      # provider id -> model picked when the default is gone


class LLMError(RuntimeError):
    pass


class _ProviderError(Exception):
    def __init__(self, status: int, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


@lru_cache
def registry() -> dict:
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))


def provider(pid: str) -> dict | None:
    return next((p for p in registry()["llm"] if p["id"] == pid), None)


def base_url(p: dict) -> str:
    return (env_store.get(f"{p['id'].upper()}_BASE_URL") or p["base_url"]).rstrip("/")


def model_name(p: dict) -> str:
    return _resolved_model.get(p["id"]) or env_store.get(f"{p['id'].upper()}_MODEL") or p["model"]


def api_key(p: dict) -> str:
    return env_store.get(p["env"])


def is_configured(p: dict) -> bool:
    if p.get("local"):
        # Local servers need no key, so they only count once the user picks them.
        picked = p["id"] in (env_store.get("LLM_PROVIDER"), *_fallback_ids())
        return picked and bool(base_url(p))
    return bool(api_key(p))


def _fallback_ids() -> list[str]:
    return [x.strip() for x in env_store.get("LLM_FALLBACKS").split(",") if x.strip()]


def chain() -> list[dict]:
    """Providers in the order they will be tried: chosen one, named fallbacks, then any other with a key."""
    ids = [env_store.get("LLM_PROVIDER"), *_fallback_ids(), *[p["id"] for p in registry()["llm"]]]
    out, seen = [], set()
    for pid in ids:
        p = provider(pid) if pid else None
        if p and pid not in seen and is_configured(p):
            seen.add(pid)
            out.append(p)
    return out


def available() -> bool:
    return bool(chain())


def forget(pid: str) -> None:
    """Clear cached errors after the user changes a provider's settings."""
    with _state_lock:
        _cooldown.pop(pid, None)
        _last_error.pop(pid, None)
        _resolved_model.pop(pid, None)


def last_error(pid: str) -> str | None:
    return _last_error.get(pid)


def _headers(p: dict) -> dict:
    key = api_key(p)
    if p["kind"] == "anthropic":
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}
    return {"Authorization": f"Bearer {key}"} if key else {}


def _raise_for(resp: httpx.Response) -> None:
    if resp.status_code < 400:
        return
    try:
        body = resp.json()
        body = body[0] if isinstance(body, list) and body else body
        err = body.get("error", body)
        msg = err.get("message") if isinstance(err, dict) else str(err)
    except Exception:
        msg = resp.text
    retry_after = None
    try:
        retry_after = float(resp.headers.get("retry-after", ""))
    except ValueError:
        pass
    raise _ProviderError(resp.status_code, (msg or f"HTTP {resp.status_code}")[:300], retry_after)


def _chat_anthropic(p: dict, model: str, prompt: str, max_tokens: int) -> str:
    resp = _client.post(
        f"{base_url(p)}/messages",
        headers=_headers(p),
        json={"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]},
    )
    _raise_for(resp)
    return "".join(b.get("text", "") for b in resp.json().get("content", []) if b.get("type") == "text")


def _chat_openai(p: dict, model: str, prompt: str, max_tokens: int, temperature: float, timeout=TIMEOUT) -> str:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    # Not every compatible API accepts every option, so drop the one it complains about and retry.
    for _ in range(5):
        resp = _client.post(f"{base_url(p)}/chat/completions", headers=_headers(p), json=body, timeout=timeout)
        if resp.status_code not in (400, 422):
            break
        text = resp.text.lower()
        if "max_tokens" in text and "max_tokens" in body:
            body["max_completion_tokens"] = body.pop("max_tokens")
        elif "temperature" in text and "temperature" in body:
            body.pop("temperature")
        elif ("response_format" in text or "json" in text) and "response_format" in body:
            body.pop("response_format")
        elif "response_format" in body:
            body.pop("response_format")
        else:
            break
    _raise_for(resp)
    choices = resp.json().get("choices") or []
    content = (choices[0].get("message") or {}).get("content") if choices else ""
    if isinstance(content, list):
        content = "".join(c.get("text", "") for c in content if isinstance(c, dict))
    return content or ""


def list_models(pid: str) -> list[str]:
    p = provider(pid)
    if not p or not base_url(p):
        return []
    resp = _client.get(f"{base_url(p)}/models", headers=_headers(p), timeout=15)
    _raise_for(resp)
    data = resp.json()
    items = data if isinstance(data, list) else (data.get("data") or data.get("models") or [])
    names = [str(m.get("id") or m.get("name") or "") if isinstance(m, dict) else str(m) for m in items]
    return sorted({n.removeprefix("models/") for n in names if n})


_NOT_CHAT = re.compile(r"embed|whisper|tts|audio|image|vision-preview|moderation|rerank|guard|realtime|transcri|dall|imagen|veo|live", re.I)


def _pick_model(p: dict) -> str | None:
    """The configured model no longer exists, so choose a close match from what the provider offers."""
    try:
        names = [n for n in list_models(p["id"]) if not _NOT_CHAT.search(n)]
    except Exception:
        return None
    for pattern in p.get("prefer", []):
        hits = [n for n in names if re.search(pattern, n, re.I)]
        if hits:
            return hits[-1]
    return names[0] if names else None


def _call(p: dict, prompt: str, max_tokens: int, temperature: float) -> str:
    model = model_name(p)
    try:
        if p["kind"] == "anthropic":
            return _chat_anthropic(p, model, prompt, max_tokens)
        if p.get("local"):
            with _local:
                return _chat_openai(p, model, prompt, max_tokens, temperature, timeout=LOCAL_TIMEOUT)
        return _chat_openai(p, model, prompt, max_tokens, temperature)
    except _ProviderError as exc:
        gone = exc.status == 404 or (exc.status == 400 and "model" in str(exc).lower())
        if gone and p["id"] not in _resolved_model:
            picked = _pick_model(p)
            if picked and picked != model:
                logger.info("%s: model %s unavailable, using %s", p["id"], model, picked)
                _resolved_model[p["id"]] = picked
                return _call(p, prompt, max_tokens, temperature)
        raise


def parse_json(raw: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S).strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("The AI did not return valid JSON")
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise ValueError("The AI did not return valid JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("The AI returned an unexpected response")
    return data


def complete_json(prompt: str, *, max_tokens: int = 6000, temperature: float = 0.2) -> dict:
    """Ask the configured AI for a JSON object. Tries every configured provider before giving up."""
    providers = chain()
    if not providers:
        raise LLMError("No AI provider is connected. Add one in Settings.")

    errors = []
    now = time.monotonic()
    ready = [p for p in providers if _cooldown.get(p["id"], 0) <= now] or providers[:1]
    for p in ready:
        for attempt in range(3):
            try:
                with _slots:
                    raw = _call(p, prompt, max_tokens, temperature)
                result = parse_json(raw)
                _last_error.pop(p["id"], None)
                return result
            except ValueError as exc:
                msg, transient, wait = str(exc), True, 0.0
            except _ProviderError as exc:
                msg = str(exc)
                transient = exc.status in (408, 429, 500, 502, 503, 504, 529)
                wait = min(exc.retry_after or 2.5 * (attempt + 1) ** 2, 25)
                if exc.status in (401, 402, 403):
                    with _state_lock:
                        _cooldown[p["id"]] = time.monotonic() + 300
            except httpx.HTTPError as exc:
                msg, transient, wait = f"Could not reach {p['name']} ({type(exc).__name__})", True, 1.5
            _last_error[p["id"]] = msg
            if not transient:
                break
            if attempt < 2 and wait:
                time.sleep(wait)
        else:
            with _state_lock:
                _cooldown[p["id"]] = time.monotonic() + 45
        errors.append(f"{p['name']}: {_last_error.get(p['id'], 'failed')}")
    raise LLMError("; ".join(errors)[:600])


def test(pid: str) -> dict:
    p = provider(pid)
    if not p:
        raise LLMError("Unknown provider")
    forget(pid)
    started = time.monotonic()
    try:
        # Big enough for models that think before answering.
        raw = _call(p, 'Reply with exactly this JSON: {"ok": true}', 1500, 0)
    except _ProviderError as exc:
        hint = "The key was rejected. " if exc.status in (401, 403) else ""
        raise LLMError(f"{hint}{exc}") from exc
    except httpx.HTTPError as exc:
        raise LLMError(f"Could not reach {base_url(p) or p['name']}. Is it running?") from exc
    if not raw.strip():
        raise LLMError("Connected, but the model returned an empty reply. Try another model.")
    return {"ok": True, "model": model_name(p), "ms": int((time.monotonic() - started) * 1000)}
