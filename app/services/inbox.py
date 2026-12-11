"""Notices replies. Reads only who wrote, the subject and the date, never the message, and changes nothing in the inbox."""
import email
import email.policy
import imaplib
import logging
import re
import threading
from datetime import datetime, timedelta, timezone
from email.utils import getaddresses, parsedate_to_datetime

from sqlalchemy.orm import Session

from app.core import env_store
from app.core.config import get_settings
from app.models.entities import Company, EmailDraft, OutreachEvent, SuppressionEntry

logger = logging.getLogger(__name__)
_busy = threading.Lock()
_FIELDS = "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE IN-REPLY-TO REFERENCES AUTO-SUBMITTED X-FAILED-RECIPIENTS)])"
status = {"error": "", "checked_at": None}


def host() -> str:
    h = get_settings().smtp_host
    return env_store.get("IMAP_HOST") or {"smtp.gmail.com": "imap.gmail.com", "smtp.office365.com": "outlook.office365.com"}.get(h, re.sub(r"^smtp\.", "imap.", h))


def enabled() -> bool:
    s = get_settings()
    return env_store.get("IMAP_ON") == "1" and bool(host() and s.smtp_user and s.smtp_password)


def _open() -> imaplib.IMAP4_SSL:
    s = get_settings()
    box = imaplib.IMAP4_SSL(host(), 993, timeout=20)
    try:
        box.login(s.smtp_user, s.smtp_password)
        ok, _ = box.select("INBOX", readonly=True)
        if ok != "OK":
            raise imaplib.IMAP4.error("no inbox")
        return box
    except Exception:
        try:
            box.logout()
        except Exception:
            pass
        raise


def test() -> None:
    try:
        _open().logout()
    except imaplib.IMAP4.error:
        raise RuntimeError("The inbox did not accept your email and password. Outlook blocks this; Gmail needs an app password.") from None
    except OSError:
        raise RuntimeError(f"Could not reach {host()}") from None


def _headers(since: datetime) -> list:
    box = _open()
    try:
        # IMAP wants English month names, whatever the computer's language is.
        month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[since.month - 1]
        _, found = box.uid("SEARCH", "SINCE", f"{since.day:02d}-{month}-{since.year}")
        ids = (found[0] or b"").split()[-500:]
        out = []
        for i in range(0, len(ids), 100):
            _, rows = box.uid("FETCH", b",".join(ids[i:i + 100]).decode(), _FIELDS)
            out += [email.message_from_bytes(r[1], policy=email.policy.compat32) for r in rows if isinstance(r, tuple)]
        return out
    finally:
        try:
            box.logout()
        except Exception:
            pass


def match(db: Session, messages: list) -> int:
    """Link messages to the emails that were sent. Returns how many new replies were found."""
    sent = db.query(EmailDraft).filter(EmailDraft.status == "sent", EmailDraft.sent_at.isnot(None)).order_by(EmailDraft.sent_at).all()
    by_email = {(d.recipient_email or "").lower(): d for d in sent if d.recipient_email}
    by_id = {d.message_id: d for d in sent if d.message_id}
    new = 0
    for m in messages:
        bounced = {a.lower() for _, a in getaddresses([str(m.get("X-Failed-Recipients") or "")])} & by_email.keys()
        for address in bounced:
            if not db.query(SuppressionEntry).filter(SuppressionEntry.email == address).first():
                db.add(SuppressionEntry(email=address, reason="bounced", source="inbox"))
                d = by_email[address]
                db.add(OutreachEvent(company_id=d.company_id, email_draft_id=d.id, recipient_email=address, event_type="bounced"))
                db.flush()
        if bounced or str(m.get("Auto-Submitted") or "no").strip().lower() not in ("", "no"):
            continue
        ids = re.findall(r"<[^<>\s]+>", f"{m.get('In-Reply-To') or ''} {m.get('References') or ''}")
        froms = [a.lower() for _, a in getaddresses([str(m.get("From") or "")])]
        draft = next((by_id[i] for i in ids if i in by_id), None) or next((by_email[a] for a in froms if a in by_email), None)
        if draft is None or draft.replied_at:
            continue
        try:
            at = parsedate_to_datetime(str(m.get("Date")))
            at = at.astimezone(timezone.utc).replace(tzinfo=None) if at.tzinfo else at
        except (TypeError, ValueError):
            at = datetime.now(timezone.utc).replace(tzinfo=None)
        if at < draft.sent_at.replace(tzinfo=None):  # an older conversation
            continue
        mark_replied(db, draft, at)
        new += 1
    db.commit()
    return new


def mark_replied(db: Session, draft: EmailDraft, at: datetime | None = None) -> None:
    draft.replied_at = at or datetime.now(timezone.utc).replace(tzinfo=None)
    db.add(OutreachEvent(company_id=draft.company_id, email_draft_id=draft.id, recipient_email=draft.recipient_email, event_type="replied"))
    company = db.get(Company, draft.company_id) if draft.company_id else None
    if company and company.pipeline_stage in (None, "new", "contacted"):
        company.pipeline_stage = "talking"


def check(db: Session) -> int:
    if not enabled():
        return 0
    if not _busy.acquire(blocking=False):
        return 0
    try:
        last = status["checked_at"]
        oldest = db.query(EmailDraft.sent_at).filter(EmailDraft.status == "sent", EmailDraft.sent_at.isnot(None),
                                                     EmailDraft.replied_at.is_(None)).order_by(EmailDraft.sent_at).first()
        if not oldest:
            return 0
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        since = last - timedelta(days=1) if last else max(oldest[0].replace(tzinfo=None), now - timedelta(days=60))
        n = match(db, _headers(since))
        status.update(error="", checked_at=now)
        return n
    except (imaplib.IMAP4.error, OSError) as exc:
        logger.warning("inbox check failed: %s", type(exc).__name__)
        status["error"] = "Could not read the inbox"
        return 0
    finally:
        _busy.release()
