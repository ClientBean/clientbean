"""Find people who are publicly asking for help right now, across several platforms."""
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from html import unescape

import httpx

from app.services import search

logger = logging.getLogger(__name__)
_client = httpx.Client(headers={"User-Agent": "ClientBean/3.1 (self-hosted lead finder)"}, timeout=25)

BUYER_RE = re.compile(
    r"\b(looking (?:for|to hire)|seeking|in (?:need|search) of|need(?:ing)? (?:a|an|some|help|someone)|"
    r"(?:can|could) (?:any|some)one (?:recommend|suggest)|recommend(?:ations?)? (?:for|a|an|me)|any recommendations|"
    r"want(?:ing)? to hire|who can (?:help|build|make|do)|hiring an? (?:freelance|agency|contractor)|"
    r"does anyone know|suggestions? for an?|we need|i need|\[hiring\]|request for proposal|\brfp\b)", re.I)
SELLER_RE = re.compile(
    r"(\[for hire\]|seeking work|available for (?:work|hire)|hire me|i(?:'m| am) an? (?:freelance|web|graphic|full)|"
    r"my (?:services|portfolio)|dm me for|we offer|i offer|open to work|looking for (?:a job|work|clients|opportunities)|"
    r"check out (?:my|our))", re.I)


def is_buyer_text(text: str) -> bool:
    return bool(BUYER_RE.search(text)) and not SELLER_RE.search(text)


def _clean(html: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html or ""))).strip()


def _post(source, url, title, body, author=None, budget=None, location=None, posted_at=None) -> dict:
    return {"source": source, "url": url[:700], "title": (title or body)[:300], "body": body[:3000],
            "author": author, "budget": budget, "location": location, "posted_at": posted_at}


def freelancer(q: str, limit: int = 30) -> list[dict]:
    """Open client projects on Freelancer.com."""
    r = _client.get("https://www.freelancer.com/api/projects/0.1/projects/active/", params={
        "query": q, "limit": limit, "compact": "true", "full_description": "true", "location_details": "true",
        "user_details": "true", "user_country_details": "true"})
    r.raise_for_status()
    result = r.json().get("result") or {}
    users = {str(k): v for k, v in (result.get("users") or {}).items()}
    out = []
    for p in result.get("projects") or []:
        b, sign = p.get("budget") or {}, (p.get("currency") or {}).get("sign", "")
        code = (p.get("currency") or {}).get("code", "")
        lo, hi = b.get("minimum"), b.get("maximum")
        budget = f"{sign}{lo:,.0f}" + (f" to {sign}{hi:,.0f}" if hi else "+") + f" {code}" if lo else None
        if budget and p.get("type") == "hourly":
            budget += " / hour"
        owner = users.get(str(p.get("owner_id"))) or {}
        country = ((owner.get("location") or {}).get("country") or {}).get("name")
        out.append(_post("Freelancer", f"https://www.freelancer.com/projects/{p.get('seo_url')}", p.get("title", ""),
                         _clean(p.get("description") or p.get("preview_description") or ""), budget=budget,
                         location=country, posted_at=datetime.fromtimestamp(p["time_submitted"], timezone.utc)
                         if p.get("time_submitted") else None))
    return out


def hacker_news(q: str, limit: int = 40) -> list[dict]:
    since = int(time.time() - 45 * 86400)
    r = _client.get("https://hn.algolia.com/api/v1/search_by_date", params={
        "query": f"looking for {q}", "tags": "(comment,ask_hn)", "hitsPerPage": limit,
        "numericFilters": f"created_at_i>{since}"})
    r.raise_for_status()
    out = []
    for h in r.json().get("hits", []):
        text = _clean(h.get("comment_text") or h.get("story_text") or "")
        if text and is_buyer_text(text[:600]):
            out.append(_post("Hacker News", f"https://news.ycombinator.com/item?id={h['objectID']}",
                             h.get("title") or text[:110], text, author=h.get("author"),
                             posted_at=datetime.fromtimestamp(h["created_at_i"], timezone.utc)))
    return out


def bluesky(q: str, limit: int = 40) -> list[dict]:
    out = []
    for phrase in (f'"looking for" {q}', f"need {q}"):
        r = _client.get("https://api.bsky.app/xrpc/app.bsky.feed.searchPosts",
                        params={"q": phrase, "limit": limit, "sort": "latest"})
        r.raise_for_status()
        for p in r.json().get("posts", []):
            text = (p.get("record") or {}).get("text", "")
            if not is_buyer_text(text):
                continue
            handle, rkey = p["author"]["handle"], p["uri"].rsplit("/", 1)[-1]
            when = None
            try:
                when = datetime.fromisoformat(p["record"]["createdAt"].replace("Z", "+00:00"))
            except Exception:
                pass
            if when and when < datetime.now(timezone.utc) - timedelta(days=60):
                continue
            out.append(_post("Bluesky", f"https://bsky.app/profile/{handle}/post/{rkey}", text[:110], text,
                             author=p["author"].get("displayName") or handle, posted_at=when))
    return out


WEB_SITES = [("Reddit", ["reddit.com"]), ("LinkedIn", ["linkedin.com"]), ("Quora", ["quora.com"]),
             ("X", ["x.com", "twitter.com"]), ("Upwork", ["upwork.com"]), ("Facebook", ["facebook.com"])]


def web_posts(q: str, place: str, sites: list[tuple[str, list[str]]] | None = None) -> list[dict]:
    """Posts on big platforms, read through the user's web-search provider."""
    out = []
    for source, domains in sites or WEB_SITES[:3]:
        try:
            hits = search.search_web(f"looking for {q} {place} recommendations needed hire".replace("  ", " "),
                                     max_results=10, sites=domains)
        except search.SearchError:
            break
        for h in hits:
            if not any(d in h["url"] for d in domains):
                continue
            text = f"{h['title']} {h['content']}"
            if source == "Upwork" or is_buyer_text(text):
                out.append(_post(source, h["url"], h["title"], h["content"]))
    return out


def find_posts(need: str, place: str = "", *, web_sites=None) -> tuple[list[dict], list[str]]:
    posts, errors = [], []
    jobs = [("Freelancer", lambda: freelancer(need)), ("Bluesky", lambda: bluesky(need)),
            ("Hacker News", lambda: hacker_news(need))]
    if search.configured():
        jobs.append(("the web", lambda: web_posts(need, place, web_sites)))
    for name, job in jobs:
        try:
            posts += job()
        except Exception as exc:
            logger.warning("demand source %s failed: %s", name, type(exc).__name__)
            errors.append(name)
    unique = {p["url"]: p for p in posts}
    return list(unique.values()), errors
