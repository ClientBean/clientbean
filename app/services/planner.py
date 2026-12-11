"""Turns what the user asked for into searches. Works without AI, and gets sharper with it."""
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.services import llm, sources_meta
from app.services.locations import CITIES, places_for
from app.services.sources_osm import TAG_RE, tags_for

logger = logging.getLogger(__name__)


@dataclass
class HuntSpec:
    """Exactly what the user wants found."""
    name: str = ""
    offer: str = ""                                   # what the user sells
    audience: str = ""                                # free-text description of the ideal client
    keywords: list[str] = field(default_factory=list)
    industries: list[str] = field(default_factory=list)
    needs: list[str] = field(default_factory=list)    # problems the client should have
    countries: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    must_have: list[str] = field(default_factory=list)  # email | phone | website | no_website
    modes: list[str] = field(default_factory=lambda: ["businesses", "demand"])
    limit: int = 50
    min_score: int = 50
    taste: dict | None = None                         # learned from thumbs up and down

    @classmethod
    def from_campaign(cls, c) -> "HuntSpec":
        offer = (c.offer or "").strip()
        if not offer and c.target_services:
            offer = ", ".join(s.replace("_", " ") for s in c.target_services)
        return cls(
            name=c.campaign_name or "", offer=offer, audience=(c.audience or "").strip(),
            keywords=list(c.custom_keywords or []), industries=list(c.target_industries or []),
            needs=list(c.client_needs or []), countries=list(c.target_countries or []),
            locations=list(c.target_locations or []), exclude=list(c.exclude_keywords or []),
            must_have=list(c.must_have or []), modes=list(c.hunt_modes or ["businesses", "demand"]),
            limit=c.prospect_limit or 50, min_score=c.minimum_score if c.minimum_score is not None else 50)

    def topics(self) -> list[str]:
        seen, out = set(), []
        for t in [*self.keywords, *self.industries]:
            t = t.strip()
            if t and t.lower() not in seen:
                seen.add(t.lower())
                out.append(t)
        if not out and self.audience:
            out = [self.audience[:80]]
        return out

    def places(self) -> list[dict]:
        return places_for(self.locations, self.countries)

    def brief(self) -> str:
        lines = [
            ("What the user sells", self.offer or "not specified"),
            ("Kind of client wanted", "; ".join(self.topics()) or "any"),
            ("Client description", self.audience),
            ("Problems or needs the client should have", "; ".join(self.needs)),
            ("Places", "; ".join(self.locations + self.countries) or "anywhere"),
            ("Never include", "; ".join(self.exclude)),
        ]
        return "\n".join(f"- {k}: {v}" for k, v in lines if v)


@dataclass
class Plan:
    topics: list[str]
    places: list[dict]
    queries: list[str] = field(default_factory=list)     # extra AI-written queries
    osm_tags: list[str] = field(default_factory=list)
    demand_terms: list[str] = field(default_factory=list)


_STOP = re.compile(r"^(?:i (?:do|sell|offer|provide)|we (?:do|sell|offer|provide)|our)\s+", re.I)


def _demand_terms(spec: HuntSpec) -> list[str]:
    """Short phrases for what a buyer would ask for."""
    terms = [n.strip() for n in spec.needs if len(n.split()) <= 5]
    for part in re.split(r"[,;/]| and | & ", spec.offer):
        part = _STOP.sub("", part.strip()).strip(" .")
        if part and len(part.split()) <= 4:
            terms.append(part)
    if not terms:
        terms = spec.topics()
    return list(dict.fromkeys(t.lower() for t in terms))[:6]


def make_plan(spec: HuntSpec) -> Plan:
    topics = spec.topics()
    plan = Plan(topics=topics, places=spec.places(), demand_terms=_demand_terms(spec))
    for t in topics:
        plan.osm_tags += [x for x in tags_for(t) if x not in plan.osm_tags]
    if not llm.available():
        return plan

    prompt = f"""You plan searches that find potential clients for a business.

{spec.brief()}

Return ONLY JSON:
{{
  "business_types": ["6 to 10 short search phrases naming the kinds of business that match, in plain words a web search understands, including close synonyms and the local language when the place is not English-speaking"],
  "search_queries": ["12 specific web-search queries likely to return individual company websites, or lists of such companies, matching every requirement above. No search operators, no quotes."],
  "openstreetmap_tags": ["up to 5 key=value OpenStreetMap tags for these businesses, such as amenity=dentist; empty if none fit"],
  "buyer_phrases": ["4 short noun phrases for what a client would post online when asking to buy what the user sells, such as: logo designer"],
  "cities": ["only if the places above are whole countries or regions: up to 15 cities there where such clients are concentrated, as 'City, Country'"]
}}"""
    try:
        data = llm.complete_json(prompt, max_tokens=4000, temperature=0.5)
    except llm.LLMError as exc:
        logger.warning("AI planning skipped: %s", exc)
        return plan

    def strs(key, n):
        return [str(x).strip()[:160] for x in (data.get(key) or []) if isinstance(x, (str, int)) and str(x).strip()][:n]

    plan.topics = list(dict.fromkeys([*topics, *strs("business_types", 10)]))
    plan.queries = strs("search_queries", 14)
    plan.osm_tags += [t for t in strs("openstreetmap_tags", 5) if TAG_RE.match(t) and t not in plan.osm_tags]
    plan.demand_terms = list(dict.fromkeys([*strs("buyer_phrases", 4), *plan.demand_terms]))[:6]
    if not spec.locations:
        known = {p["query"].lower() for p in plan.places}
        extra = []
        for city in strs("cities", 15):
            country = next((c for c in spec.countries if c.lower() in city.lower()), None)
            if country and city.lower() not in known:
                extra.append({"place": city.split(",")[0].strip(), "country": country, "query": city})
        # Put AI-chosen cities first only where the built-in list knows nothing.
        unknown = {c for c in spec.countries if c not in CITIES}
        plan.places = [e for e in extra if e["country"] in unknown] + plan.places + \
                      [e for e in extra if e["country"] not in unknown]
    return plan


# Plain phrases, because the common search APIs ignore quotes and -site: operators.
_TEMPLATES = [
    "{topic} in {place}",
    "{topic} {place} contact us email phone",
    "list of {topic} in {place}",
    "small independent {topic} {place} official website",
    "{topic} {place} {need}",
    "new {topic} opening or expanding in {place}",
    "{topic} companies near {place} about us",
    "family-run {topic} {place}",
    "{topic} {place} hiring team",
    "best rated {topic} {place}",
    "{topic} {place} get a quote",
    "local {topic} serving {place}",
    "top {topic} {place} directory",
    "affordable {topic} {place}",
    "premium {topic} {place}",
    "{topic} {place} our team",
    "{topic} {place} customer reviews",
    "established {topic} {place} since",
    "{topic} {place} association members",
    "{topic} {place} new branch announcement",
]


def web_queries(spec: HuntSpec, plan: Plan, used: set[str]):
    """Yield (query, country, place), skipping anything in `used`."""
    # Once every phrasing has been used, start over: search results change from week to week.
    templates = [t for t in _TEMPLATES if spec.needs or "{need}" not in t]
    web_used = {u for u in used if not u.startswith(("osm:", "places:", "meta:"))}
    if len(web_used) >= len(templates) * max(1, len(plan.topics)) * max(1, len(plan.places)):
        used -= web_used

    def emit(q, country, place):
        q = re.sub(r"\s+", " ", q).strip()
        if q.lower() not in used:
            used.add(q.lower())
            return (q, country, place)

    country0 = spec.countries[0] if len(spec.countries) == 1 else None
    places = plan.places or [{"place": "", "country": None, "query": ""}]
    for q in plan.queries:
        if item := emit(q, country0, ""):
            yield item
    for template in templates:
        # Rotate places and topics together so early results are varied.
        for pi, pl in enumerate(places):
            for k, topic in enumerate(plan.topics):
                need = spec.needs[(pi + k) % len(spec.needs)] if spec.needs else ""
                label = pl["query"] if pl["place"] else ""
                q = template.format(topic=topic, place=label, need=need)
                if not label:
                    q = re.sub(r"\b(in|near)\s*$", "", q.strip())
                if item := emit(q, pl["country"], pl["place"]):
                    yield item


def _stem(topic: str) -> str:
    word = max(re.findall(r"[^\W\d_]+", topic), key=len, default="")
    return word[:5] if len(word) > 6 else word.removesuffix("s")


def map_targets(spec: HuntSpec, plan: Plan, used: set[str]):
    """
    Yield (key, place, tags, name_like, wide) for OpenStreetMap: every place first, then the area
    around the places the user named, in case the town itself is sparsely mapped.
    """
    stem = _stem(spec.topics()[0]) if spec.topics() else ""
    passes = [False, True] if spec.locations else [False]
    for wide in passes:
        for pl in plan.places:
            key = f"osm:{pl['query']}:{','.join(plan.osm_tags) or stem}{':wide' if wide else ''}".lower()
            if (plan.osm_tags or stem) and key not in used:
                yield key, pl, plan.osm_tags, stem, wide


def ad_searches(spec: HuntSpec, plan: Plan, used: set[str]):
    """Yield (key, query, place, pages) for Facebook ads. Ads change, so each search is fresh again every week."""
    week = "-".join(map(str, datetime.now(timezone.utc).isocalendar()[:2]))
    if spec.locations:
        places = plan.places
    else:  # ads are listed by country, so there is no point repeating the search for each city
        places = [{"place": "", "country": c, "query": c} for c in spec.countries] or [{"place": "", "country": None, "query": ""}]
    for place in places:
        for topic in spec.topics() or plan.topics[:2]:
            if not sources_meta.usable(place["country"]):
                continue
            q = f"{topic} {place['place']}".strip()
            key = f"meta:{week}:{place['country']}:{q}".lower()
            if key not in used:
                yield key, q, place, 2


def parse_request(text: str) -> dict:
    """Read a plain-English request ("find dentists in Pune who need a website") into hunt fields."""
    if llm.available():
        prompt = f"""Read this request from someone who wants to find clients and fill in the form.
Only use what they said or clearly implied. Leave a field empty when unsure.

REQUEST: {json.dumps(text)}

Return ONLY JSON:
{{"name": "short title, max 6 words", "offer": "what the user sells, or empty",
"keywords": ["kinds of business or client to find"], "audience": "one sentence on the ideal client: size, type, who they serve",
"needs": ["problems or needs those clients should have"], "countries": ["full English country names"],
"locations": ["cities or regions, only if named"], "exclude": ["things to avoid"],
"must_have": ["any of: email, phone, website, no_website"]}}"""
        try:
            d = llm.complete_json(prompt, max_tokens=2000, temperature=0)

            def lst(k):
                v = d.get(k) or []
                return [str(x).strip()[:100] for x in (v if isinstance(v, list) else [v]) if str(x).strip()][:12]

            if lst("keywords"):  # a weak model may miss the point, and then the simple reading is better
                return {"name": str(d.get("name") or text)[:80], "offer": str(d.get("offer") or "")[:500],
                        "audience": str(d.get("audience") or "")[:500], "keywords": lst("keywords"), "needs": lst("needs"),
                        "countries": lst("countries"), "locations": lst("locations"), "exclude": lst("exclude"),
                        "must_have": [m for m in lst("must_have") if m in ("email", "phone", "website", "no_website")],
                        "ai": True}
        except llm.LLMError:
            pass

    # Simple reading, for when no AI is connected yet.
    rest = re.sub(r"^\s*(?:please\s+)?(?:find|get|hunt|search|look)(?:\s+(?:me|for))?\s+", "", text.strip(), flags=re.I)
    needs, offer = [], ""
    if m := re.search(r"\b(?:who|that|which)\s+(?:need|want|require|are looking for)s?\s+(?:an?\s+)?(.+)$", rest, re.I):
        needs = [x.strip(" .") for x in re.split(r",| and ", m.group(1)) if x.strip(" .")]
        offer, rest = m.group(1).strip(" ."), rest[: m.start()].strip()
    must = []
    if re.search(r"\b(?:without|no|with no|lacking)\s+(?:an?\s+)?website", rest, re.I):
        must.append("no_website")
        rest = re.sub(r"\b(?:without|with no|no|lacking)\s+(?:an?\s+)?websites?", "", rest, flags=re.I)
    countries, locations, subject = [], [], rest
    if m := re.search(r"\s+(?:in|near|around|across|from)\s+(.+)$", rest, re.I):
        subject = rest[: m.start()]
        for part in re.split(r",| and |/", m.group(1)):
            part = part.strip(" .")
            if not part:
                continue
            alias = {"usa": "United States", "us": "United States", "america": "United States", "uk": "United Kingdom",
                     "uae": "United Arab Emirates"}.get(part.lower())
            match = alias or next((c for c in CITIES if c.lower() == part.lower().removeprefix("the ")), None)
            (countries if match else locations).append(match or part)
    keywords = [k.strip(" .") for k in re.split(r",| and ", subject) if k.strip(" .")]
    return {"name": text.strip()[:60], "offer": offer, "audience": "", "keywords": keywords[:6], "needs": needs[:6],
            "countries": countries, "locations": locations, "exclude": [], "must_have": must, "ai": False}
