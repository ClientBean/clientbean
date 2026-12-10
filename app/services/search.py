"""Web search through whichever search APIs the user has connected."""
import logging
import threading
import time
from urllib.parse import urlsplit

import httpx

from app.core import env_store
from app.services.llm import registry

logger = logging.getLogger(__name__)

_client = httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0))
_lock = threading.Lock()
_blocked_until: dict[str, float] = {}
_last_error: dict[str, str] = {}
_turn = 0

SOCIAL = ["facebook.com", "instagram.com", "linkedin.com", "youtube.com", "x.com", "twitter.com",
          "pinterest.com", "tiktok.com", "wikipedia.org", "reddit.com", "quora.com"]


class SearchError(RuntimeError):
    pass


def _hit(title, url, content) -> dict:
    return {"title": title or "", "url": url or "", "content": (content or "")[:1200]}


def _tavily(key, q, n, country, sites):
    body = {"query": q[:390], "search_depth": "basic", "max_results": min(n, 20), "include_answer": False}
    if sites:
        body["include_domains"] = sites
    else:
        body["exclude_domains"] = SOCIAL
        if country:
            body["country"] = country.lower()
    r = _client.post("https://api.tavily.com/search", json=body, headers={"Authorization": f"Bearer {key}"})
    if r.status_code == 400 and "country" in body:  # Tavily only knows some country names
        body.pop("country")
        r = _client.post("https://api.tavily.com/search", json=body, headers={"Authorization": f"Bearer {key}"})
    r.raise_for_status()
    return [_hit(x.get("title"), x.get("url"), x.get("content")) for x in r.json().get("results", [])]


def _with_sites(q, sites):
    return f"{q} ({' OR '.join('site:' + s for s in sites)})" if sites else q


def _brave(key, q, n, country, sites):
    r = _client.get("https://api.search.brave.com/res/v1/web/search",
                    params={"q": _with_sites(q, sites)[:390], "count": min(n, 20)},
                    headers={"X-Subscription-Token": key, "Accept": "application/json"})
    r.raise_for_status()
    return [_hit(x.get("title"), x.get("url"), x.get("description"))
            for x in (r.json().get("web") or {}).get("results", [])]


def _serper(key, q, n, country, sites):
    r = _client.post("https://google.serper.dev/search", json={"q": _with_sites(q, sites), "num": min(n, 20)},
                     headers={"X-API-KEY": key})
    r.raise_for_status()
    return [_hit(x.get("title"), x.get("link"), x.get("snippet")) for x in r.json().get("organic", [])]


def _exa(key, q, n, country, sites):
    body = {"query": q, "numResults": min(n, 25), "contents": {"text": {"maxCharacters": 800}}}
    body["includeDomains" if sites else "excludeDomains"] = sites or SOCIAL
    r = _client.post("https://api.exa.ai/search", json=body, headers={"x-api-key": key})
    r.raise_for_status()
    return [_hit(x.get("title"), x.get("url"), x.get("text")) for x in r.json().get("results", [])]


def _serpapi(key, q, n, country, sites):
    # SerpApi only accepts its key as a query parameter.
    r = _client.get("https://serpapi.com/search.json",
                    params={"engine": "google", "q": _with_sites(q, sites), "num": min(n, 20), "api_key": key})
    r.raise_for_status()
    return [_hit(x.get("title"), x.get("link"), x.get("snippet")) for x in r.json().get("organic_results", [])]


def _firecrawl(key, q, n, country, sites):
    r = _client.post("https://api.firecrawl.dev/v1/search", json={"query": _with_sites(q, sites), "limit": min(n, 20)},
                     headers={"Authorization": f"Bearer {key}"})
    r.raise_for_status()
    return [_hit(x.get("title"), x.get("url"), x.get("description")) for x in r.json().get("data", [])]


def _searxng(url, q, n, country, sites):
    r = _client.get(f"{url.rstrip('/')}/search", params={"q": _with_sites(q, sites), "format": "json"})
    r.raise_for_status()
    return [_hit(x.get("title"), x.get("url"), x.get("content")) for x in r.json().get("results", [])[:n]]


ENGINES = {"tavily": _tavily, "brave": _brave, "serper": _serper, "exa": _exa,
           "serpapi": _serpapi, "firecrawl": _firecrawl, "searxng": _searxng}


def _meta(pid: str) -> dict:
    return next(p for p in registry()["search"] if p["id"] == pid)


def configured() -> list[str]:
    ids = [p["id"] for p in registry()["search"] if p["id"] in ENGINES and env_store.get(p["env"])]
    first = env_store.get("SEARCH_PROVIDER")
    return sorted(ids, key=lambda i: i != first)


def places_configured() -> bool:
    return bool(env_store.get("GOOGLE_PLACES_API_KEY"))


def forget(pid: str) -> None:
    with _lock:
        _blocked_until.pop(pid, None)
        _last_error.pop(pid, None)


def set_error(pid: str, message: str) -> None:
    _last_error[pid] = message


def last_error(pid: str) -> str | None:
    return _last_error.get(pid)


def _explain(exc: Exception) -> tuple[str, float]:
    """A message without the request URL (some engines put the key in it), and how long to pause."""
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (401, 403):
            return "The key was rejected", 600
        if code in (402, 432, 433):
            return "Out of credits for this plan", 1800
        if code == 429:
            return "Rate limit reached", 30
        return f"Search returned HTTP {code}", 10
    return f"Could not connect ({type(exc).__name__})", 10


def search_web(query: str, max_results: int = 20, country: str | None = None,
               sites: list[str] | None = None) -> list[dict]:
    """Search with the connected engines in turn, so load and free credits are shared between them."""
    global _turn
    ids = configured()
    if not ids:
        raise SearchError("No search provider is connected")
    with _lock:
        _turn += 1
        offset = 0 if env_store.get("SEARCH_PROVIDER") in ids else _turn % len(ids)
    errors = []
    now = time.monotonic()
    for pid in ids[offset:] + ids[:offset]:
        if _blocked_until.get(pid, 0) > now:
            errors.append(f"{_meta(pid)['name']}: {_last_error.get(pid, 'paused')}")
            continue
        try:
            hits = ENGINES[pid](env_store.get(_meta(pid)["env"]), query, max_results, country, sites)
            _last_error.pop(pid, None)
            return [h for h in hits if urlsplit(h["url"]).scheme in ("http", "https")]
        except Exception as exc:
            msg, pause = _explain(exc)
            logger.warning("search via %s failed: %s", pid, msg)
            _last_error[pid] = msg
            _blocked_until[pid] = time.monotonic() + pause
            errors.append(f"{_meta(pid)['name']}: {msg}")
    raise SearchError("; ".join(errors))


def google_places(query: str) -> list[dict]:
    """Local businesses from the Google Places API, as ready-made candidates."""
    key = env_store.get("GOOGLE_PLACES_API_KEY")
    if not key:
        return []
    fields = "places.id,places.displayName,places.formattedAddress,places.websiteUri,places.internationalPhoneNumber,places.primaryTypeDisplayName"
    out, token = [], None
    for _ in range(3):  # Google allows 3 pages of 20
        body = {"textQuery": query, "pageSize": 20}
        if token:
            body["pageToken"] = token
        try:
            r = _client.post("https://places.googleapis.com/v1/places:searchText", json=body,
                             headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": fields + ",nextPageToken"})
            r.raise_for_status()
        except Exception as exc:
            msg, _ = _explain(exc)
            _last_error["google_places"] = msg
            if not out:
                raise SearchError(f"Google Places: {msg}") from None
            break
        data = r.json()
        for pl in data.get("places", []):
            out.append({
                "name": (pl.get("displayName") or {}).get("text", ""),
                "website": pl.get("websiteUri"),
                "phones": [pl["internationalPhoneNumber"]] if pl.get("internationalPhoneNumber") else [],
                "emails": [],
                "address": pl.get("formattedAddress"),
                "source": "google_places",
                "source_ref": f"places:{pl.get('id')}",
                "snippet": f"{(pl.get('primaryTypeDisplayName') or {}).get('text', '')}. {pl.get('formattedAddress', '')}",
            })
        token = data.get("nextPageToken")
        if not token:
            break
    return out


def test(pid: str) -> dict:
    from app.services import hunter, sources_meta  # they build on this module

    forget(pid)
    try:
        if pid == hunter.ID:
            n = hunter.test()
        elif pid in sources_meta.IDS:
            try:
                n = sources_meta.test(pid)
            except Exception as exc:
                raise SearchError(sources_meta.explain(exc)) from None
        elif pid == "google_places":
            n = len(google_places("coffee shop in London"))
        else:
            n = len(ENGINES[pid](env_store.get(_meta(pid)["env"]), "coffee roaster London", 3, None, None))
    except SearchError:
        raise
    except Exception as exc:
        raise SearchError(_explain(exc)[0]) from None
    return {"ok": True, "results": n}
