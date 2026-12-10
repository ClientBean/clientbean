"""Owner names and work emails from Hunter.io: the same data its Chrome extension shows, without clicking."""
import re
import time

import httpx

from app.core import env_store
from app.services import search

ID, ENV = "hunter", "HUNTER_API_KEY"
_client = httpx.Client(base_url="https://api.hunter.io/v2", timeout=httpx.Timeout(25.0, connect=10.0))
_paused_until = 0.0

_OWNER = re.compile(r"\b(owner|founder|co-?founder|proprietor|chief executive|ceo|managing director|managing partner|president)\b", re.I)
_BOSS = re.compile(r"\b(director|partner|principal|chief|c[mot]o|head|general manager|vp|vice president)\b", re.I)


def rank(title: str | None, seniority: str | None = None) -> int:
    """0 runs the business, 1 makes decisions, 2 everyone else."""
    title = title or ""
    if _OWNER.search(title) and not re.search(r"vice president|assistant|\bto the\b", title, re.I):
        return 0
    return 1 if _BOSS.search(title) or seniority == "executive" else 2


def configured() -> bool:
    return bool(env_store.get(ENV))


def ready() -> bool:
    return configured() and time.monotonic() >= _paused_until


def resume() -> None:
    global _paused_until
    _paused_until = 0.0


def _get(path: str, **params) -> dict:
    """The answer, or a SearchError worth showing. Running out of credits pauses further lookups."""
    global _paused_until
    try:
        r = _client.get(path, params=params, headers={"X-API-KEY": env_store.get(ENV)})
    except httpx.HTTPError as exc:
        raise search.SearchError(f"Could not connect to Hunter ({type(exc).__name__})") from None
    if r.status_code == 200:
        return r.json().get("data") or {}
    if r.status_code in (404, 451):  # unknown, or the person asked Hunter to forget them
        return {}
    msg, pause = {401: ("The key was rejected", 900), 429: ("Out of credits for this plan", 6 * 3600),
                  403: ("Rate limit reached", 15)}.get(r.status_code, (f"Hunter returned HTTP {r.status_code}", 0))
    if pause:
        _paused_until = time.monotonic() + pause
    search.set_error(ID, msg)
    raise search.SearchError(f"Hunter: {msg}")


def _person(e: dict, email: str | None, score) -> dict:
    name = " ".join(x for x in (e.get("first_name"), e.get("last_name")) if x).strip()
    social = e.get("linkedin_url") or e.get("linkedin")
    if social and "://" not in social:
        social = f"https://www.linkedin.com/in/{social}"
    return {"name": name[:255], "title": (e.get("position") or "")[:255], "email": (email or "").lower()[:255] or None,
            "phone": (e.get("phone_number") or "")[:50] or None, "linkedin": social, "confidence": int(score or 0),
            "rank": rank(e.get("position"), e.get("seniority")), "source": "hunter"}


def find_people(domain: str, known: list[dict] | None = None) -> dict:
    """
    {"people": [...], "emails": [...]}, people who run the business first. Costs one credit.
    `known` are names read from the company's own site. If Hunter has no owner, the first of those is
    looked up by name, which only costs a credit when it finds something.
    """
    data = _get("/domain-search", domain=domain, limit=10)
    people, emails = [], []
    for e in data.get("emails") or []:
        bad = (e.get("verification") or {}).get("status") == "invalid"
        if not e.get("value") or bad:
            continue
        p = _person(e, e["value"], e.get("confidence"))
        if p["name"]:
            people.append(p)
        else:
            emails.append(p["email"])
    if not any(p["rank"] == 0 for p in people):
        owner = next((k for k in known or [] if rank(k.get("title")) == 0 and " " in k["name"].strip()), None)
        if owner:
            try:
                d = _get("/email-finder", domain=domain, full_name=owner["name"])
            except search.SearchError:
                d = {}
            people.append({**_person(d, d.get("email"), d.get("score")), "name": owner["name"],
                           "title": owner["title"], "rank": 0, "source": "hunter" if d.get("email") else "website"})
    people.sort(key=lambda p: (p["rank"], -p["confidence"]))
    return {"people": people, "emails": emails}


def test() -> int:
    """Checking the account is free."""
    resume()
    data = _get("/account")
    if not data:
        raise search.SearchError("Hunter did not recognise this key")
    credits = (data.get("requests") or {}).get("credits") or (data.get("requests") or {}).get("searches") or {}
    left = credits.get("remaining")
    if left is None:
        left = (credits.get("available") or 0) - (credits.get("used") or 0)
    return int(left)
