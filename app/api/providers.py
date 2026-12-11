"""Connect AI and search providers. Keys are write-only: they are never sent back to the browser."""
import re
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core import env_store
from app.core.config import get_settings
from app.core.security import get_current_actor
from app.core.database import get_db
from app.services import hunter, inbox, llm, notify, search

router = APIRouter(prefix="/providers", tags=["Providers"], dependencies=[Depends(get_current_actor)])


class ProviderSave(BaseModel):
    key: str | None = Field(default=None, max_length=600)
    model: str | None = Field(default=None, max_length=200)
    base_url: str | None = Field(default=None, max_length=300)
    use: bool = False   # make this the main provider


class EmailSave(BaseModel):
    mode: str = Field(pattern="^(none|smtp|resend)$")
    host: str = ""
    port: int = Field(default=587, ge=1, le=65535)
    user: str = ""
    password: str | None = None
    from_email: str = ""
    from_name: str = ""
    resend_key: str | None = None


class NotifySave(BaseModel):
    webhook_url: str = Field(default="", max_length=500)


class InboxSave(BaseModel):
    on: bool
    host: str = Field(default="", max_length=200, pattern=r"^[A-Za-z0-9.-]*$")


class TelegramSave(BaseModel):
    token: str = Field(default="", max_length=120, pattern=r"^(\d+:[A-Za-z0-9_-]+)?$")


def _find(kind: str, pid: str) -> dict:
    item = next((p for p in llm.registry().get(kind, []) if p["id"] == pid), None)
    if not item:
        raise HTTPException(status_code=404, detail="Unknown provider")
    return item


def _check_url(url: str) -> str:
    if url and urlparse(url).scheme not in ("http", "https"):
        raise HTTPException(status_code=422, detail="The address must start with http:// or https://")
    return url


def _state() -> dict:
    chain = [p["id"] for p in llm.chain()]
    llms = [{
        **{k: p.get(k) for k in ("id", "name", "key_url", "tag", "group", "local", "needs_base_url")},
        "connected": llm.is_configured(p), "key_hint": env_store.mask(llm.api_key(p)), "model": llm.model_name(p),
        "base_url": llm.base_url(p), "active": bool(chain) and chain[0] == p["id"],
        "order": chain.index(p["id"]) + 1 if p["id"] in chain else None, "error": llm.last_error(p["id"]),
    } for p in llm.registry()["llm"]]
    engines = [{
        **{k: p.get(k) for k in ("id", "name", "key_url", "tag", "group", "is_url")},
        "connected": bool(env_store.get(p["env"])), "error": search.last_error(p["id"]),
        "key_hint": env_store.get(p["env"]) if p.get("is_url") else env_store.mask(env_store.get(p["env"])),
        "active": env_store.get("SEARCH_PROVIDER") == p["id"],
    } for p in llm.registry()["search"]]
    s = get_settings()
    return {
        "llm": llms, "search": engines, "ai_ready": bool(chain), "search_ready": bool(search.configured()),
        "email": {"mode": s.email_provider_configured, "host": s.smtp_host, "port": s.smtp_port, "user": s.smtp_user,
                  "from_email": s.smtp_from_email, "from_name": s.smtp_from_name,
                  "has_password": bool(s.smtp_password), "has_resend_key": bool(s.resend_api_key)},
        "webhook_set": bool(env_store.get("NOTIFY_WEBHOOK_URL")),
        "telegram_set": bool(env_store.get("TELEGRAM_BOT_TOKEN") and env_store.get("TELEGRAM_CHAT_ID")),
        "inbox": {"on": inbox.enabled(), "host": inbox.host() if s.smtp_host else "", "error": inbox.status["error"]},
    }


@router.get("")
def list_providers():
    return _state()


def _save(values: dict) -> None:
    try:
        env_store.set_many(values)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.put("/llm/{pid}")
def save_llm(pid: str, payload: ProviderSave):
    p = _find("llm", pid)
    values: dict = {}
    if payload.key and payload.key.strip():
        values[p["env"]] = payload.key.strip()
    if payload.model is not None:
        values[f"{pid.upper()}_MODEL"] = payload.model.strip() if payload.model.strip() != p["model"] else None
    if payload.base_url is not None and (p.get("local") or payload.base_url.strip()):
        url = _check_url(payload.base_url.strip())
        values[f"{pid.upper()}_BASE_URL"] = url if url.rstrip("/") != p["base_url"] else None
    if payload.use or not llm.available():
        values["LLM_PROVIDER"] = pid
    elif p.get("local"):
        ids = [x for x in env_store.get("LLM_FALLBACKS").split(",") if x]
        values["LLM_FALLBACKS"] = ",".join(dict.fromkeys([*ids, pid]))
    _save(values)
    llm.forget(pid)
    return _state()


@router.delete("/llm/{pid}")
def remove_llm(pid: str):
    p = _find("llm", pid)
    ids = [x for x in env_store.get("LLM_FALLBACKS").split(",") if x and x != pid]
    values = {p["env"]: None, f"{pid.upper()}_MODEL": None, f"{pid.upper()}_BASE_URL": None, "LLM_FALLBACKS": ",".join(ids)}
    if env_store.get("LLM_PROVIDER") == pid:
        values["LLM_PROVIDER"] = None
    _save(values)
    llm.forget(pid)
    return _state()


@router.post("/llm/{pid}/test")
def test_llm(pid: str):
    _find("llm", pid)
    try:
        return llm.test(pid)
    except llm.LLMError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/llm/{pid}/models")
def models(pid: str):
    _find("llm", pid)
    try:
        return {"models": llm.list_models(pid)[:500]}
    except Exception:
        raise HTTPException(status_code=400, detail="Could not load this provider's models. Type a model name instead.")


@router.put("/search/{pid}")
def save_search(pid: str, payload: ProviderSave):
    p = _find("search", pid)
    values: dict = {}
    if payload.key and payload.key.strip():
        key = payload.key.strip()
        values[p["env"]] = _check_url(key) if p.get("is_url") else key
    if payload.use:
        # Choosing the active one again goes back to taking turns.
        values["SEARCH_PROVIDER"] = None if env_store.get("SEARCH_PROVIDER") == pid else pid
    _save(values)
    search.forget(pid)
    hunter.resume()
    return _state()


@router.delete("/search/{pid}")
def remove_search(pid: str):
    p = _find("search", pid)
    values = {p["env"]: None}
    if env_store.get("SEARCH_PROVIDER") == pid:
        values["SEARCH_PROVIDER"] = None
    _save(values)
    search.forget(pid)
    return _state()


@router.post("/search/{pid}/test")
def test_search(pid: str):
    _find("search", pid)
    try:
        return search.test(pid)
    except search.SearchError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/email")
def save_email(payload: EmailSave):
    if payload.mode != "none" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", payload.from_email.strip()):
        raise HTTPException(status_code=422, detail="Enter the email address to send from")
    values: dict = {"SMTP_FROM_EMAIL": payload.from_email, "SMTP_FROM_NAME": payload.from_name}
    if payload.mode == "smtp":
        values |= {"SMTP_HOST": payload.host, "SMTP_PORT": str(payload.port), "SMTP_USER": payload.user, "RESEND_API_KEY": None}
        if payload.password:
            values["SMTP_PASSWORD"] = payload.password
    elif payload.mode == "resend":
        values["SMTP_HOST"] = None
        if payload.resend_key:
            values["RESEND_API_KEY"] = payload.resend_key
    else:
        values |= {"SMTP_HOST": None, "SMTP_PASSWORD": None, "RESEND_API_KEY": None}
    _save(values)
    return _state()


@router.put("/notify")
def save_notify(payload: NotifySave):
    url = payload.webhook_url.strip()
    if url and not url.startswith("https://"):
        raise HTTPException(status_code=422, detail="The webhook address must start with https://")
    _save({"NOTIFY_WEBHOOK_URL": url})
    return _state()


@router.put("/inbox")
def save_inbox(payload: InboxSave):
    if not payload.on:
        _save({"IMAP_ON": None})
        return _state()
    if get_settings().email_provider_configured != "smtp":
        raise HTTPException(status_code=400, detail="Connect Gmail or another SMTP account first, and save it")
    _save({"IMAP_HOST": payload.host or None})
    try:
        inbox.test()
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    _save({"IMAP_ON": "1"})
    return _state()


@router.put("/telegram")
def save_telegram(payload: TelegramSave):
    if not payload.token:
        _save({"TELEGRAM_BOT_TOKEN": None, "TELEGRAM_CHAT_ID": None})
        return _state()
    try:
        notify.connect_telegram(payload.token)
        notify.telegram("sendMessage", chat_id=env_store.get("TELEGRAM_CHAT_ID"), text="🌱 ClientBean is connected.")
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _state()


@router.post("/morning/test")
def test_morning(db: Session = Depends(get_db)):
    sent = notify.morning(db)
    if not sent:
        raise HTTPException(status_code=400, detail="Connect Telegram, a webhook or your email first")
    return {"sent": sent}
