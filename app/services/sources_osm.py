"""Free local-business leads from OpenStreetMap. No key needed. Data © OpenStreetMap contributors (ODbL)."""
import logging
import re
import threading
import time

import httpx

logger = logging.getLogger(__name__)

UA = {"User-Agent": "ClientBean/3.1 (self-hosted lead finder)"}
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
_client = httpx.Client(headers=UA, timeout=httpx.Timeout(75.0, connect=10.0))
_geo_lock = threading.Lock()
_geo_cache: dict[str, tuple | None] = {}
_last_geo = 0.0

# What people type -> how OpenStreetMap labels it.
_TAGS = """
dentist|dental|orthodont: amenity=dentist, healthcare=dentist
doctor|clinic|medical|physician|dermatolog|pediatric: amenity=clinic, amenity=doctors, healthcare=clinic
hospital: amenity=hospital
pharmac|chemist|drugstore: amenity=pharmacy
veterinar|vet clinic|animal hospital: amenity=veterinary
physio|chiropract: healthcare=physiotherapist
optician|eyewear|optical: shop=optician
restaurant|eatery|diner|dining: amenity=restaurant
cafe|café|coffee: amenity=cafe, shop=coffee
bar|pub|brewery|nightclub: amenity=bar, amenity=pub, craft=brewery
fast food|pizza|burger: amenity=fast_food
bakery|bakeries|cake: shop=bakery, shop=pastry
hotel|resort|hospitality|motel: tourism=hotel, tourism=motel
guest house|homestay|bed and breakfast|hostel|villa: tourism=guest_house, tourism=hostel
gym|fitness|crossfit: leisure=fitness_centre
yoga|pilates: sport=yoga, leisure=fitness_centre
spa|massage|wellness: leisure=spa, shop=massage
salon|hairdresser|barber|beauty|nail: shop=hairdresser, shop=beauty
tattoo: shop=tattoo
real estate|realtor|estate agent|property: office=estate_agent
law firm|lawyer|attorney|solicitor|legal: office=lawyer
account|bookkeep|tax|chartered: office=accountant, office=tax_advisor
insurance: office=insurance
financial|wealth|investment: office=financial, office=financial_advisor
bank|credit union: amenity=bank
architect: office=architect
interior design: shop=interior_decoration, office=architect
engineer: office=engineer
it company|software|tech company|saas|startup: office=it, office=company
marketing|advertising|agency|digital agenc: office=advertising_agency
consult: office=consulting
recruit|staffing|employment: office=employment_agency
ngo|nonprofit|non-profit|charit: office=ngo, office=charity
travel|tour operator|tourism: shop=travel_agency, office=travel_agent
coworking|co-working: amenity=coworking_space, office=coworking
manufactur|factory|factories|industrial|plant|fabricat|machin|plastic|mould|mold|steel|metal|textile|packaging|chemical: man_made=works, landuse=industrial+name, building=factory+name
warehouse|logistic|freight|courier|shipping|transport: office=logistics, building=warehouse+name, amenity=post_depot
wholesal|distribut|export|import: shop=wholesale, shop=trade
car dealer|automobile|dealership|auto dealer|used car: shop=car
car repair|mechanic|garage|auto repair|auto service: shop=car_repair
car rental: amenity=car_rental
car wash|detailing: amenity=car_wash
motorcycle|bike dealer: shop=motorcycle
bicycle: shop=bicycle
plumb: craft=plumber
electrician|electrical contractor: craft=electrician
carpent|joiner|woodwork: craft=carpenter
roof: craft=roofer
paint: craft=painter
hvac|air condition|heating: craft=hvac
construct|builder|contractor|developer: office=construction_company, craft=builder
landscap|garden|nursery|plant nurser: craft=gardener, shop=garden_centre
clean: craft=cleaning, shop=laundry
laundry|dry clean: shop=laundry, shop=dry_cleaning
photograph|videograph|wedding photo: craft=photographer, shop=photo
wedding|event|banquet: amenity=events_venue, shop=wedding
print|signage|sign maker: shop=copyshop, craft=signmaker, craft=printer
security: shop=security, office=security
solar|renewable|energy: office=energy_supplier, craft=electrician
school|k-12: amenity=school
college|university|higher education: amenity=college, amenity=university
kindergarten|preschool|daycare|nursery school|child care|childcare: amenity=kindergarten, amenity=childcare
tutor|coaching|training|test prep|institute: amenity=prep_school, office=educational_institution, amenity=training
language school: amenity=language_school
driving school: amenity=driving_school
music school|dance: amenity=music_school, leisure=dance
church|mosque|temple|religious: amenity=place_of_worship
fashion|clothing|boutique|apparel|garment: shop=clothes, shop=boutique
jewel: shop=jewelry
shoe|footwear: shop=shoes
furniture: shop=furniture
electronic|computer shop|mobile shop|phone shop: shop=electronics, shop=computer, shop=mobile_phone
hardware store|building material|home improvement: shop=hardware, shop=doityourself
florist|flower: shop=florist
book shop|bookstore: shop=books
toy: shop=toys
pet: shop=pet, shop=pet_grooming
supermarket|grocer|convenience|kirana: shop=supermarket, shop=convenience
butcher|meat: shop=butcher
wine|liquor|alcohol: shop=alcohol, shop=wine, craft=winery
sport: shop=sports, leisure=sports_centre
retail|e-commerce|ecommerce|online store|shop: shop=clothes, shop=gift, shop=furniture, shop=electronics
art gallery|gallery|art: tourism=gallery, shop=art
museum: tourism=museum
farm|agricultur: shop=farm, shop=agrarian
cosmetic|perfume: shop=cosmetics, shop=perfumery
healthcare|health: amenity=clinic, amenity=doctors, amenity=dentist
funeral: shop=funeral_directors
childbirth|maternity: healthcare=birthing_centre
storage: shop=storage_rental
professional services: office=lawyer, office=accountant, office=consulting, office=architect
startup: office=company, office=it
company|companies|business|office|corporate: office=company
"""

TAG_RULES: list[tuple[re.Pattern, list[str]]] = []
for _line in _TAGS.strip().splitlines():
    _k, _v = _line.rsplit(": ", 1)
    TAG_RULES.append((re.compile(rf"\b(?:{_k})", re.I), [t.strip() for t in _v.split(",")]))

TAG_RE = re.compile(r"^[a-z_:]{2,30}=[a-z0-9_]{2,40}(\+name)?$")


def tags_for(topic: str) -> list[str]:
    for pattern, tags in TAG_RULES:
        if pattern.search(topic):
            return tags
    return []


def geocode(place: str) -> tuple[float, float, float, float] | None:
    """(south, west, north, east) for a place name, trimmed to a city-sized box."""
    global _last_geo
    key = place.lower()
    with _geo_lock:  # Nominatim asks for at most one request a second
        if key in _geo_cache:
            return _geo_cache[key]
        time.sleep(max(0.0, 1.1 - (time.monotonic() - _last_geo)))
        _last_geo = time.monotonic()
        try:
            r = _client.get("https://nominatim.openstreetmap.org/search",
                            params={"q": place, "format": "jsonv2", "limit": 1}, timeout=20)
            r.raise_for_status()
            rows = r.json()
        except Exception as exc:
            logger.warning("geocoding %s failed: %s", place, type(exc).__name__)
            return None
        box = None
        if rows:
            s, n, w, e = (float(x) for x in rows[0]["boundingbox"])
            lat, lon = float(rows[0]["lat"]), float(rows[0]["lon"])
            half = 0.22
            box = (max(s, lat - half), max(w, lon - half), min(n, lat + half), min(e, lon + half))
            # A pinpoint result (a street or neighbourhood) still needs some room to search.
            if box[2] - box[0] < 0.04:
                box = (lat - 0.04, lon - 0.04, lat + 0.04, lon + 0.04)
        _geo_cache[key] = box
        return box


def _selector(tag: str) -> str:
    key, value = tag.removesuffix("+name").split("=", 1)
    return f'nwr["{key}"="{value}"]["name"]'


def _address(t: dict) -> str | None:
    parts = [" ".join(x for x in (t.get("addr:housenumber"), t.get("addr:street")) if x),
             t.get("addr:suburb"), t.get("addr:city"), t.get("addr:postcode")]
    return ", ".join(p for p in parts if p) or None


def _first(t: dict, *keys: str) -> str | None:
    return next((t[k].split(";")[0].strip() for k in keys if t.get(k)), None)


def _parse(elements: list[dict], place: dict) -> list[dict]:
    out, seen = [], set()
    for el in elements:
        t = el.get("tags") or {}
        name = t.get("name:en") or t.get("name")
        # Chains run from a head office are poor prospects, and brand:wikidata marks them.
        if not name or t.get("brand:wikidata") or name.lower() in seen:
            continue
        seen.add(name.lower())
        site = _first(t, "website", "contact:website", "url")
        phone = _first(t, "phone", "contact:phone", "contact:mobile", "mobile")
        email = _first(t, "email", "contact:email")
        social = {k: v for k in ("facebook", "instagram", "linkedin", "twitter")
                  if (v := _first(t, f"contact:{k}", k)) and v.startswith("http")}
        if site and re.search(r"(facebook|instagram|linkedin|twitter|x)\.com/", site):
            social.setdefault(re.search(r"(facebook|instagram|linkedin|twitter|x)\.com", site).group(1), site)
            site = None
        if site and not site.startswith("http"):
            site = "https://" + site
        kind = next((f"{t[k]}".replace("_", " ") for k in
                     ("amenity", "shop", "office", "craft", "tourism", "leisure", "healthcare", "man_made", "industrial")
                     if t.get(k)), "business")
        out.append({
            "name": name, "website": site, "phones": [phone] if phone else [], "emails": [email] if email else [],
            "social": social, "address": _address(t), "city": t.get("addr:city") or place["place"],
            "country": place.get("country"), "kind": kind, "source": "openstreetmap",
            "source_ref": f"osm:{el.get('type')}/{el.get('id')}",
            "snippet": f"{name}: {kind} in {place['place']}. {t.get('description', '')}".strip(),
        })
    # Reachable businesses first: they make the best leads.
    out.sort(key=lambda c: (bool(c["website"]) + bool(c["phones"]) + bool(c["emails"])), reverse=True)
    return out


def find_businesses(tags: list[str], place: dict, name_like: str | None = None, limit: int = 400,
                    wide: bool = False) -> list[dict]:
    """
    Businesses with any of `tags` in a place. `name_like` also matches on the business name, which
    catches listings that were never filed under a category. `wide` covers the surrounding area.
    """
    box = geocode(place["query"])
    if not box:
        return []
    if wide:
        lat, lon = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        box = (lat - 0.6, lon - 0.6, lat + 0.6, lon + 0.6)
    bbox = ",".join(f"{x:.4f}" for x in box)
    parts = [f"{_selector(t)}({bbox});" for t in tags if TAG_RE.match(t)]
    if name_like:
        word = re.sub(r"[^\w\s-]", "", name_like).strip()
        if len(word) >= 3:
            for key in ("office", "shop", "craft", "man_made", "amenity", "healthcare"):
                parts.append(f'nwr["{key}"]["name"~"{word}",i]({bbox});')
    if not parts:
        return []
    query = f"[out:json][timeout:55];({''.join(parts)});out tags center {limit};"
    # The free servers fill up for short spells and ask callers to wait and retry.
    for pause in (0, 4, 12):
        time.sleep(pause)
        for url in OVERPASS:
            try:
                r = _client.post(url, data={"data": query})
                # A struggling server answers 200 with an HTML error page.
                if r.status_code == 200 and r.headers.get("content-type", "").startswith("application/json"):
                    data = r.json()
                    if data.get("elements") or "error" not in str(data.get("remark", "")).lower():
                        return _parse(data.get("elements", []), place)
            except Exception as exc:
                logger.warning("overpass %s failed: %s", url, type(exc).__name__)
    return _parse(_nominatim(tags, box), place)


def _nominatim(tags: list[str], box: tuple) -> list[dict]:
    """A smaller answer from OpenStreetMap's search service, for when the map servers are full."""
    global _last_geo
    out, answered = [], False
    for tag in [t for t in tags if TAG_RE.match(t)][:3]:
        with _geo_lock:
            time.sleep(max(0.0, 1.1 - (time.monotonic() - _last_geo)))
            _last_geo = time.monotonic()
            try:
                r = _client.get("https://nominatim.openstreetmap.org/search", timeout=25, params={
                    "q": f"[{tag.removesuffix('+name')}]", "viewbox": f"{box[1]},{box[2]},{box[3]},{box[0]}", "bounded": 1,
                    "format": "jsonv2", "extratags": 1, "addressdetails": 1, "limit": 40})
                r.raise_for_status()
                rows = r.json()
            except Exception as exc:
                logger.warning("nominatim failed: %s", type(exc).__name__)
                continue
        answered = True
        for x in rows:
            a = x.get("address") or {}
            out.append({"type": x.get("osm_type"), "id": x.get("osm_id"), "tags": {
                **(x.get("extratags") or {}), "name": x.get("name"), x.get("category") or "office": x.get("type"),
                "addr:street": a.get("road"), "addr:city": a.get("city") or a.get("town"), "addr:suburb": a.get("suburb"),
                "addr:postcode": a.get("postcode")}})
    if not answered:
        raise RuntimeError("The OpenStreetMap server is busy")
    return out
