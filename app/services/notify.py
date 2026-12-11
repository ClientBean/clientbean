"""Messages to the user themself: hunt alerts and the morning message."""
import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy.orm import Session

from app.core import env_store
from app.core.config import get_settings
from app.models.entities import AppSetting, Company, DemandPost, EmailDraft

logger = logging.getLogger(__name__)
# httpx logs full addresses, and Telegram puts the bot's secret in them.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


def telegram(method: str, token: str = "", **body) -> dict:
    try:
        r = httpx.post(f"https://api.telegram.org/bot{token or env_store.get('TELEGRAM_BOT_TOKEN')}/{method}", json=body, timeout=15)
        data = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise RuntimeError("Could not reach Telegram") from None
    if not data.get("ok"):
        raise RuntimeError("Telegram did not accept that token" if r.status_code in (401, 404) else "Telegram refused the message")
    return data


def connect_telegram(token: str) -> None:
    """Find the chat where the user pressed Start."""
    updates = telegram("getUpdates", token).get("result") or []
    chats = [u["message"]["chat"]["id"] for u in updates if u.get("message", {}).get("chat", {}).get("type") == "private"]
    if not chats:
        raise RuntimeError("Open your bot in Telegram, press Start, then try again")
    env_store.set_many({"TELEGRAM_BOT_TOKEN": token, "TELEGRAM_CHAT_ID": str(chats[-1])})


def send(text: str, email_subject: str = "") -> list[str]:
    """Send to every place that is connected. Returns where it arrived."""
    done = []
    url = env_store.get("NOTIFY_WEBHOOK_URL")
    if url.startswith("https://"):
        try:
            httpx.post(url, json={"text": text, "content": text[:1950], "allowed_mentions": {"parse": []}}, timeout=10).raise_for_status()
            done.append("webhook")
        except httpx.HTTPError as exc:
            logger.warning("webhook failed: %s", type(exc).__name__)
    if env_store.get("TELEGRAM_BOT_TOKEN") and env_store.get("TELEGRAM_CHAT_ID"):
        try:
            telegram("sendMessage", chat_id=env_store.get("TELEGRAM_CHAT_ID"), text=text[:4000], disable_web_page_preview=True)
            done.append("telegram")
        except RuntimeError as exc:
            logger.warning("%s", exc)
    if email_subject and get_settings().email_provider_configured != "none":
        from app.services.outreach import deliver
        try:
            deliver(get_settings().smtp_from_email, email_subject, text)
            done.append("email")
        except Exception as exc:
            logger.warning("morning email failed: %s", type(exc).__name__)
    return done


def defaults(db: Session) -> dict:
    row = db.query(AppSetting).filter(AppSetting.key == "platform_defaults").first()
    return (row.value or {}) if row else {}


def morning_text(db: Session) -> str:
    from app.services import followups

    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)
    fresh = db.query(Company).filter(Company.created_at >= since, Company.pipeline_stage == "new",
                                     (Company.taste.is_(None)) | (Company.taste != -1))
    best = fresh.order_by(Company.lead_score.desc(), Company.id.desc()).limit(5).all()
    posts = db.query(DemandPost).filter(DemandPost.created_at >= since, DemandPost.status == "new").count()
    replies = db.query(EmailDraft).filter(EmailDraft.replied_at >= since).count()
    due = len(followups.due(db))
    out = ["🌱 Good morning from ClientBean", ""]
    if best:
        out.append(f"{fresh.count()} new leads since yesterday. The best:")
        for c in best:
            out.append(f"{c.lead_score}  {c.name}" + (f", {c.location}" if c.location else ""))
            if c.contact_email or c.contact_phone:
                out.append(f"    {c.contact_email or c.contact_phone}")
    else:
        out.append("No new leads since yesterday.")
    out.append("")
    for n, one, many in ((replies, "person replied", "people replied"), (due, "follow-up to send", "follow-ups to send"),
                         (posts, "person asking for help now", "people asking for help now")):
        if n:
            out.append(f"• {n} {one if n == 1 else many}")
    return "\n".join(out).strip()


def morning(db: Session) -> list[str]:
    return send(morning_text(db), "Your best new leads" if defaults(db).get("digest_email") else "")


def morning_if_due(db: Session, now: datetime | None = None) -> list[str]:
    d = defaults(db)
    if not d.get("digest_on"):
        return []
    local = (now or datetime.now(timezone.utc)) + timedelta(minutes=int(d.get("digest_offset") or 0))
    hour, today = int(d.get("digest_hour") or 0), str(local.date())
    # A short window, so turning a computer on at night does not send the morning message.
    if not hour <= local.hour < hour + 4:
        return []
    state = db.query(AppSetting).filter(AppSetting.key == "digest_state").first()
    if state and (state.value or {}).get("day") == today:
        return []
    if state is None:
        db.add(AppSetting(key="digest_state", value={"day": today}))
    else:
        state.value = {"day": today}
    db.commit()  # first, so a failure never sends twice
    return morning(db)
