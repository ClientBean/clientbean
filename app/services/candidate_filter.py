import re
from urllib.parse import urlparse

from app.services.url_security import normalize_domain, validate_url_syntax

BLOCKED_DOMAINS = {
    # Social / Community
    "linkedin.com", "facebook.com", "instagram.com", "twitter.com", "x.com",
    "youtube.com", "youtu.be", "tiktok.com", "pinterest.com", "reddit.com",
    "quora.com", "medium.com", "substack.com", "tumblr.com",
    # Business Directories / Review Aggregators
    "clutch.co", "goodfirms.co", "designrush.com", "sortlist.com", "upcity.com",
    "manifest.co", "themanifest.com", "agencyvista.com", "selectedfirms.co",
    "yelp.com", "justdial.com", "indiamart.com", "sulekha.com", "tradeindia.com",
    "yellowpages.com", "bbb.org", "trustpilot.com", "g2.com", "capterra.com",
    "getapp.com", "softwareadvice.com", "glassdoor.com", "indeed.com", "mapquest.com", "foursquare.com", "chamberofcommerce.com", "manta.com", "thomasnet.com", "europages.co.uk", "europages.com", "kompass.com", "exportersindia.com", "expatriates.com", "scribd.com", "issuu.com", "slideshare.net", "researchgate.net", "statista.com", "mordorintelligence.com", "ibisworld.com", "apple.com", "microsoft.com", "archive.org", "eventbrite.com", "meetup.com",
    "naukri.com", "ambitionbox.com", "shine.com", "monster.com", "ziprecruiter.com",
    "crunchbase.com", "pitchbook.com", "zoominfo.com", "apollo.io", "owler.com",
    "dnb.com", "zaubacorp.com", "tofler.in", "tracxn.com", "angel.co", "wellfound.com",
    "houzz.com", "zomato.com", "swiggy.com", "practo.com", "lybrate.com",
    "magicbricks.com", "99acres.com", "housing.com", "nobroker.in", "zillow.com",
    "realtor.com", "makemytrip.com", "tripadvisor.com", "booking.com", "expedia.com",
    "wedmegood.com", "weddingwire.com", "theknot.com", "urbancompany.com",
    # Marketplaces / Tech Giants / Encyclopedias / Search
    "wikipedia.org", "wikidata.org", "wikimedia.org", "github.com", "gitlab.com",
    "google.com", "bing.com", "yahoo.com", "duckduckgo.com", "baidu.com",
    "amazon.com", "amazon.in", "amazon.co.uk", "flipkart.com", "ebay.com",
    "alibaba.com", "etsy.com", "shopify.com", "wix.com", "squarespace.com",
    "wordpress.com", "blogspot.com", "weebly.com", "godaddy.com",
    # News / Publications
    "forbes.com", "techcrunch.com", "bloomberg.com", "reuters.com", "bbc.com",
    "cnn.com", "cnbc.com", "businessinsider.com", "economictimes.indiatimes.com",
    "indiatimes.com", "livemint.com", "moneycontrol.com", "yourstory.com",
    "inc42.com", "entrepreneur.com", "hbr.org", "prnewswire.com", "businesswire.com",
    "globenewswire.com",
    # URL shorteners
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "rb.gy",
}

# Only paths that mark the page itself as a list. News or blog pages on a company's own site are
# still that company's site, so they are not rejected.
LISTICLE_PATH_PATTERNS = (
    r"/(top|best)-?\d*-",
    r"/list-of-",
    r"/(companies|agencies|firms|clinics|manufacturers|suppliers)-in-",
    r"/director(y|ies)/",
    r"/wiki/",
)

LISTICLE_TITLE_RE = re.compile(
    r"^\W*(the\s+)?(\d+\s+(best|top|leading)|(top|best|leading)\s+\d+|(top|best)\s+rated|list\s+of\s+|directory\s+of\s+)",
    re.IGNORECASE,
)

SUSPICIOUS_TLDS = (".tk", ".ml", ".ga", ".cf", ".gq", ".click", ".buzz", ".gov", ".mil")


def is_blocked_domain(domain: str) -> bool:
    if not domain:
        return True
    for blocked in BLOCKED_DOMAINS:
        if domain == blocked or domain.endswith("." + blocked):
            return True
    if any(domain.endswith(tld) for tld in SUSPICIOUS_TLDS):
        return True
    if "." not in domain:
        return True
    return False


def is_listicle_or_directory_result(url: str, title: str = "") -> bool:
    parsed = urlparse(url)
    path_lower = (parsed.path or "").lower()
    for pat in LISTICLE_PATH_PATTERNS:
        if re.search(pat, path_lower):
            return True
    clean_title = (title or "").strip()
    if clean_title and LISTICLE_TITLE_RE.search(clean_title):
        return True
    return False


def clean_company_name(title: str, domain: str) -> str:
    """Derive a clean company name from page/search title or domain."""
    raw = (title or "").strip()
    if raw:
        # Take segment before common title separators
        for sep in (" | ", " - ", " — ", " – ", " : ", " :: "):
            if sep in raw:
                candidate = raw.split(sep, 1)[0].strip()
                if len(candidate) >= 2:
                    raw = candidate
                    break
        raw = re.sub(r"^(home|welcome to|official website of)\s*[:\-]?\s*", "", raw, flags=re.IGNORECASE).strip()
        raw = re.sub(r"^(contact( us)?|about( us)?)\s*[-:|]?\s*", "", raw, flags=re.IGNORECASE).strip()
        is_tagline = bool(re.search(r"(#1|best\s+|leading\s+|top\s+\d+|india'?s\s+#?\d*)", raw, re.IGNORECASE))
        generic = raw.lower() in {"website", "visit website", "visit site", "home", "here", "link", "click here", "read more", "learn more", "official site"} or raw.startswith("http")
        if not is_tagline and not generic and 2 <= len(raw) <= 80:
            return raw

    base = domain.split(".")[0] if domain else "Unknown Company"
    return base.replace("-", " ").replace("_", " ").title()


def filter_and_extract_candidates(
    search_results: list[dict],
    existing_domains: set[str] | None = None,
    limit: int = 10,
) -> list[dict]:
    """
    Filter raw search results into unique, verifiable company website candidates.
    Rejects directories, listicles, social profiles, news aggregators, and duplicates.
    """
    seen_domains = set(existing_domains or set())
    candidates: list[dict] = []

    for item in search_results:
        raw_url = (item.get("url") or "").strip()
        title = (item.get("title") or "").strip()
        snippet = (item.get("content") or "").strip()

        if not raw_url:
            continue

        try:
            valid_url = validate_url_syntax(raw_url)
        except ValueError:
            continue

        domain = normalize_domain(valid_url)
        if not domain or domain in seen_domains or is_blocked_domain(domain):
            continue

        if is_listicle_or_directory_result(valid_url, title):
            continue

        parsed = urlparse(valid_url)
        root_url = f"{parsed.scheme}://{parsed.netloc}"

        seen_domains.add(domain)
        candidates.append({
            "company_name": clean_company_name(title, domain),
            "website": root_url,
            "discovered_url": valid_url,
            "normalized_domain": domain,
            "search_title": title,
            "search_snippet": snippet,
            "search_query": item.get("query", ""),
            "target_country": item.get("target_country"),
            "target_industry": item.get("target_industry"),
        })

        if len(candidates) >= limit:
            break

    return candidates


# Generic link hosts that show up on every list page.
_LINK_NOISE = re.compile(r"(cdn|static|assets|analytics|doubleclick|gravatar|cloudflare|googletag|fonts|gstatic|"
                         r"apps\.apple|play\.google|schema\.org|w3\.org|wa\.me|maps\.)", re.I)


def mine_list_page(html: str, page_url: str, limit: int = 40) -> list[dict]:
    """
    Pull the company websites out of a "Top 20 dentists in Pune" page. These pages are not leads,
    but each one links to many.
    """
    from urllib.parse import urljoin

    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    for el in soup(["script", "style", "nav", "footer", "header", "aside"]):
        el.decompose()
    own = normalize_domain(page_url)
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        url = urljoin(page_url, a["href"].strip())
        if not url.startswith("http") or _LINK_NOISE.search(url):
            continue
        domain = normalize_domain(url)
        if not domain or domain == own or domain.endswith("." + own) or domain in seen or is_blocked_domain(domain):
            continue
        seen.add(domain)
        out.append({"title": a.get_text(" ", strip=True)[:120], "url": f"https://{urlparse(url).netloc}", "content": ""})
        if len(out) >= limit:
            break
    return out
