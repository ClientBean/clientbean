"""Meta ads and Hunter, against recorded-shape answers. No network."""
import httpx
import pytest

from app.core.database import SessionLocal
from app.models.entities import Company, Lead
from app.services import discovery, hunter, planner, search, sources_meta
from app.services.planner import HuntSpec, Plan


@pytest.fixture
def keys(monkeypatch):
    values = {}
    monkeypatch.setattr("app.core.env_store.get", lambda name, *a: values.get(name, ""))
    hunter.resume()
    return values


def fake(monkeypatch, module, handler, base=""):
    monkeypatch.setattr(module, "_client", httpx.Client(transport=httpx.MockTransport(handler), base_url=base))


def test_ads_become_one_business_per_page(keys, monkeypatch):
    keys["SEARCHAPI_API_KEY"] = "k"
    seen = []

    def handler(req):
        seen.append(req)
        if "next_page_token" in req.url.params:
            return httpx.Response(200, json={"ads": [{"page_id": "3", "snapshot": {"page_name": "Third", "link_url": "https://t.co/x"}}]})
        return httpx.Response(200, json={"ads": [
            {"page_id": "1", "page_name": "Bright Smile", "snapshot": {"link_url": "https://www.brightsmile.example/offer?utm=1", "body": {"text": "Dental implants"}, "page_categories": ["Dentist"]}},
            {"page_id": "1", "page_name": "Bright Smile", "snapshot": {"link_url": "http://fb.me/x", "body": None, "cards": None}},
            {"page_id": "2", "page_name": "Chat Only", "snapshot": {"link_url": "https://api.whatsapp.com/send?phone=919812345678", "body": {"text": "{{product.brand}}"}}},
        ], "pagination": {"next_page_token": "n"}})

    fake(monkeypatch, sources_meta, handler)
    found = {b["name"]: b for b in sources_meta.find_advertisers("dental", "India")}
    assert found["Bright Smile"]["website"] == "https://www.brightsmile.example"
    assert found["Bright Smile"]["ads"] == 2 and found["Bright Smile"]["kind"] == "Dentist"
    assert found["Chat Only"]["website"] is None and found["Chat Only"]["phones"] == ["+919812345678"]
    assert found["Third"]["website"] is None
    assert seen[0].url.params["country"] == "IN" and "k" not in dict(seen[0].url.params).values()


def test_official_library_only_where_it_works(keys):
    keys["META_ACCESS_TOKEN"] = "t"
    assert sources_meta.usable("Germany") == ["meta_official"]
    assert sources_meta.usable("India") == []
    spec = HuntSpec(keywords=["gyms"], countries=["India", "Germany"])
    got = list(planner.ad_searches(spec, Plan(["gyms"], spec.places()), set()))
    assert [g[2]["country"] for g in got] == ["Germany"]


def test_expired_meta_token_is_explained_without_leaking(keys, monkeypatch):
    keys["META_ACCESS_TOKEN"] = "secret"
    fake(monkeypatch, sources_meta, lambda r: httpx.Response(400, json={"error": {"code": 190}}))
    with pytest.raises(search.SearchError) as e:
        sources_meta.find_advertisers("gyms", "Germany")
    assert "expired" in str(e.value) and "secret" not in str(e.value)


EMAILS = [
    {"value": "jo@acme-x.example", "first_name": "Jo", "last_name": "Li", "position": "Engineer", "confidence": 90},
    {"value": "sam@acme-x.example", "first_name": "Sam", "last_name": "Roe", "position": "Co-Founder & CEO", "confidence": 94},
    {"value": "info@acme-x.example", "type": "generic", "confidence": 80},
]


def test_hunter_puts_the_owner_first(keys, monkeypatch):
    keys["HUNTER_API_KEY"] = "k"
    fake(monkeypatch, hunter, lambda r: httpx.Response(200, json={"data": {"emails": EMAILS}}), "https://api.hunter.io/v2")
    r = hunter.find_people("acme-x.example")
    assert [p["name"] for p in r["people"]] == ["Sam Roe", "Jo Li"] and r["emails"] == ["info@acme-x.example"]
    assert hunter.rank("Assistant to the CEO") > 0 and hunter.rank("Vice President, Sales") == 1


def test_hunter_looks_up_the_owner_named_on_the_site(keys, monkeypatch):
    keys["HUNTER_API_KEY"] = "k"

    def handler(r):
        if r.url.path.endswith("email-finder"):
            return httpx.Response(200, json={"data": {"first_name": "Ana", "last_name": "Paz", "email": "ana@acme-x.example", "score": 88}})
        return httpx.Response(200, json={"data": {"emails": EMAILS[:1]}})

    fake(monkeypatch, hunter, handler, "https://api.hunter.io/v2")
    r = hunter.find_people("acme-x.example", [{"name": "Ana Paz", "title": "Owner"}])
    assert r["people"][0]["email"] == "ana@acme-x.example" and r["people"][0]["title"] == "Owner"


def test_hunter_stops_when_out_of_credits(keys, monkeypatch):
    keys["HUNTER_API_KEY"] = "k"
    fake(monkeypatch, hunter, lambda r: httpx.Response(429, json={"errors": []}), "https://api.hunter.io/v2")
    with pytest.raises(search.SearchError):
        hunter.find_people("acme-x.example")
    assert not hunter.ready()
    hunter.resume()


def test_a_hunt_saves_the_advertiser_and_its_owner(keys, monkeypatch):
    keys["HUNTER_API_KEY"] = "k"
    fake(monkeypatch, hunter, lambda r: httpx.Response(200, json={"data": {"emails": EMAILS}}), "https://api.hunter.io/v2")
    monkeypatch.setattr(discovery, "extract_website_bundle", lambda u: {
        "final_url": "https://acme-x.example", "title": "Acme dental clinics", "combined_text": "dental clinics in India", "evidence_urls": ["https://acme-x.example"],
        "emails": ["info@acme-x.example"], "phones": [], "social": {}, "technical": {}})
    cand = discovery._business_candidate(
        {"name": "Acme", "website": "https://acme-x.example", "source": "meta_ads", "source_ref": "meta:9", "ads": 4, "snippet": "dental clinics", "social": {}},
        {"place": "", "country": "India"}, False, "meta:k")
    r = discovery.qualify(HuntSpec(keywords=["dental clinics"], countries=["India"], offer="websites", min_score=30), cand)
    assert "skip" not in r, r
    assert r["contacts"]["emails"][0] == "sam@acme-x.example"
    db = SessionLocal()
    try:
        c = discovery.save_company(db, None, r)
        discovery.save_people(db, c, r["people"])  # a second look adds nobody twice
        db.commit()
        assert db.get(Company, c.id).contact_email == "sam@acme-x.example"
        people = {(l.full_name, l.source) for l in db.query(Lead).filter(Lead.company_id == c.id)}
        assert people == {("Sam Roe", "hunter"), ("Jo Li", "hunter")}
    finally:
        db.close()
