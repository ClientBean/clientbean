"""Businesses paying for Facebook and Instagram ads right now, from Meta's public Ad Library.

Two ways in, both allowed: SearchApi (works for every country) and Meta's own API, which only
lists ordinary business ads for the EU and UK. Reading the Ad Library website directly breaks
Meta's terms and gets blocked, so it is not done here.
"""
import json
import re
from urllib.parse import parse_qs, urlsplit

import httpx

from app.core import env_store
from app.services import search
from app.services.candidate_filter import is_blocked_domain
from app.services.url_security import normalize_domain

_client = httpx.Client(timeout=httpx.Timeout(45.0, connect=10.0))
IDS = ("meta_searchapi", "meta_official")

# Places an ad can point to that are not the advertiser's own website.
_NOT_A_SITE = {"fb.com", "fb.me", "m.me", "wa.me", "whatsapp.com", "messenger.com", "fbcdn.net", "linktr.ee",
               "play.google.com", "forms.gle", "t.me", "onelink.me", "app.link", "calendly.com", "typeform.com"}

_CODES = """Afghanistan AF,Albania AL,Algeria DZ,Argentina AR,Armenia AM,Australia AU,Austria AT,Azerbaijan AZ,Bahamas BS,
Bahrain BH,Bangladesh BD,Barbados BB,Belarus BY,Belgium BE,Belize BZ,Benin BJ,Bhutan BT,Bolivia BO,Bosnia and Herzegovina BA,
Botswana BW,Brazil BR,Brunei BN,Bulgaria BG,Burkina Faso BF,Cambodia KH,Cameroon CM,Canada CA,Chile CL,China CN,Colombia CO,
Congo CG,Costa Rica CR,Croatia HR,Cyprus CY,Czechia CZ,Denmark DK,Dominican Republic DO,Ecuador EC,Egypt EG,El Salvador SV,
Estonia EE,Ethiopia ET,Fiji FJ,Finland FI,France FR,Georgia GE,Germany DE,Ghana GH,Greece GR,Guatemala GT,Guyana GY,Haiti HT,
Honduras HN,Hong Kong HK,Hungary HU,Iceland IS,India IN,Indonesia ID,Iraq IQ,Ireland IE,Israel IL,Italy IT,Jamaica JM,Japan JP,
Jordan JO,Kazakhstan KZ,Kenya KE,Kuwait KW,Kyrgyzstan KG,Laos LA,Latvia LV,Lebanon LB,Libya LY,Liechtenstein LI,Lithuania LT,
Luxembourg LU,Madagascar MG,Malawi MW,Malaysia MY,Maldives MV,Mali ML,Malta MT,Mauritius MU,Mexico MX,Moldova MD,Monaco MC,
Mongolia MN,Montenegro ME,Morocco MA,Mozambique MZ,Myanmar MM,Namibia NA,Nepal NP,Netherlands NL,New Zealand NZ,Nicaragua NI,
Niger NE,Nigeria NG,North Macedonia MK,Norway NO,Oman OM,Pakistan PK,Panama PA,Papua New Guinea PG,Paraguay PY,Peru PE,
Philippines PH,Poland PL,Portugal PT,Qatar QA,Romania RO,Rwanda RW,Saudi Arabia SA,Senegal SN,Serbia RS,Singapore SG,
Slovakia SK,Slovenia SI,South Africa ZA,South Korea KR,Spain ES,Sri Lanka LK,Suriname SR,Sweden SE,Switzerland CH,Taiwan TW,
Tajikistan TJ,Tanzania TZ,Thailand TH,Togo TG,Trinidad and Tobago TT,Tunisia TN,Turkey TR,Uganda UG,Ukraine UA,
United Arab Emirates AE,United Kingdom GB,United States US,Uruguay UY,Uzbekistan UZ,Venezuela VE,Vietnam VN,Yemen YE,
Zambia ZM,Zimbabwe ZW"""
CODES = {name.strip().lower(): code for name, code in (x.strip().rsplit(" ", 1) for x in _CODES.split(","))}
_OFFICIAL = set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE GB".split())


def _key(pid: str) -> str:
    return env_store.get(search._meta(pid)["env"])


def configured() -> list[str]:
    return [pid for pid in IDS if _key(pid)]


def usable(country: str | None) -> list[str]:
    """The connected services that cover this country. No country means worldwide."""
    code = CODES.get((country or "").lower())
    if country and not code:
        return []
    return [p for p in configured() if p == "meta_searchapi" or code is None or code in _OFFICIAL]


def _site(url: str | None) -> str | None:
    if not url or "{{" in url:
        return None
    if "://" not in url:
        url = "https://" + url.strip().lower()
    try:
        host = normalize_domain(url)
    except ValueError:
        return None
    if not host or is_blocked_domain(host) or any(host == x or host.endswith("." + x) for x in _NOT_A_SITE):
        return None
    return f"https://{urlsplit(url).netloc}"


def _whatsapp(url: str | None) -> str | None:
    """Ads that open a chat carry the phone number in the link."""
    try:
        parts = urlsplit(url or "")
    except ValueError:
        return None
    if parts.netloc.lower() == "wa.me":
        digits = parts.path.strip("/")
    elif parts.netloc.lower().endswith("whatsapp.com"):
        digits = (parse_qs(parts.query).get("phone") or [""])[0].lstrip("+")
    else:
        return None
    return "+" + digits if re.fullmatch(r"\d{8,15}", digits) else None


def _merge(ads: list[dict]) -> list[dict]:
    """One business per Facebook page."""
    pages: dict[str, dict] = {}
    for a in ads:
        pid, name = str(a.get("id") or ""), (a.get("name") or "").strip()
        if not pid or not name:
            continue
        b = pages.setdefault(pid, {
            "name": name[:200], "website": None, "phones": [], "emails": [], "kind": a.get("kind"),
            "social": {"facebook": a.get("profile") or f"https://www.facebook.com/{pid}"},
            "source": "meta_ads", "source_ref": f"meta:{pid}", "ad_text": "", "ads": 0})
        b["ads"] += 1
        for link in a.get("links") or []:
            b["website"] = b["website"] or _site(link)
            if (phone := _whatsapp(link)) and phone not in b["phones"]:
                b["phones"].append(phone)
        text = re.sub(r"\{\{.*?\}\}", "", a.get("text") or "").strip()
        if len(text) > len(b["ad_text"]):
            b["ad_text"] = text[:700]
    for b in pages.values():
        b["snippet"] = f"{b['kind'] + '. ' if b['kind'] else ''}Their ad says: {b['ad_text']}" if b["ad_text"] else b["kind"] or ""
    return list(pages.values())


def _d(x) -> dict:
    return x if isinstance(x, dict) else {}


def _text(x) -> str:
    return x if isinstance(x, str) else str(_d(x).get("text") or "")


def _searchapi(q: str, code: str | None, token: str | None) -> tuple[list[dict], str | None]:
    params = {"engine": "meta_ad_library", "q": q, "country": code or "ALL", "active_status": "active"}
    if token:
        params["next_page_token"] = token
    r = _client.get("https://www.searchapi.io/api/v1/search", params=params,
                    headers={"Authorization": f"Bearer {_key('meta_searchapi')}"})
    r.raise_for_status()
    data, ads = r.json(), []
    for ad in data.get("ads") or []:
        s = _d(ad.get("snapshot"))
        cards = [_d(c) for c in s.get("cards") or []]
        cats = [c for c in s.get("page_categories") or [] if isinstance(c, str)]
        ads.append({
            "id": ad.get("page_id") or s.get("page_id"), "name": ad.get("page_name") or s.get("page_name"),
            "profile": s.get("page_profile_uri"), "kind": cats[0] if cats else None,
            "links": [s.get("link_url"), *(c.get("link_url") for c in cards)],
            "text": " ".join(filter(None, [_text(s.get("title")), _text(s.get("body")), *(_text(c.get("body")) for c in cards[:1])])),
        })
    return ads, _d(data.get("pagination")).get("next_page_token")


def _official(q: str, code: str | None, token: str | None) -> tuple[list[dict], str | None]:
    params = {"search_terms": q[:100], "ad_type": "ALL", "ad_active_status": "ACTIVE", "limit": 60,
              "ad_reached_countries": json.dumps([code] if code else sorted(_OFFICIAL)),
              "fields": "page_id,page_name,ad_creative_bodies,ad_creative_link_captions,ad_creative_link_titles"}
    if token:
        params["after"] = token
    # Meta's older versions expire, so let it pick the newest one this token may use.
    r = _client.get("https://graph.facebook.com/ads_archive", params=params,
                    headers={"Authorization": f"Bearer {_key('meta_official')}"})
    r.raise_for_status()
    data = r.json()
    ads = [{"id": ad.get("page_id"), "name": ad.get("page_name"), "profile": None, "kind": None,
            "links": ad.get("ad_creative_link_captions") or [],
            "text": " ".join([*(ad.get("ad_creative_link_titles") or [])[:1], *(ad.get("ad_creative_bodies") or [])[:1]])}
           for ad in data.get("data") or []]
    paging = _d(data.get("paging"))
    return ads, _d(paging.get("cursors")).get("after") if paging.get("next") else None


_FETCH = {"meta_searchapi": _searchapi, "meta_official": _official}


def find_advertisers(q: str, country: str | None = None, pages: int = 2) -> list[dict]:
    code = CODES.get((country or "").lower())
    errors = []
    for pid in usable(country):
        ads, token = [], None
        try:
            for _ in range(pages):
                fresh, token = _FETCH[pid](q, code, token)
                ads += fresh
                if not token:
                    break
            search.forget(pid)
        except Exception as exc:
            msg = explain(exc)
            search.set_error(pid, msg)
            if not ads:
                errors.append(f"Meta ads: {msg}")
                continue
        return _merge(ads)
    if errors:
        raise search.SearchError("; ".join(errors))
    return []


def explain(exc: Exception) -> str:
    """Never repeats the request itself, since it can carry the key."""
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.url.host == "graph.facebook.com":
        try:
            code = _d(exc.response.json().get("error")).get("code")
        except ValueError:
            code = None
        if code == 190:
            return "The token was rejected or has expired"
        if code in (10, 200, 294, 2332002):
            return "Confirm your identity at facebook.com/ID first, then make a new token"
        if code in (4, 17, 613):
            return "Rate limit reached"
    return search._explain(exc)[0]


def test(pid: str) -> int:
    ads, _ = _FETCH[pid]("coffee", "GB", None)
    return len(ads)
