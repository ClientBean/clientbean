from unittest.mock import patch

import pytest

from app.services.candidate_filter import (
    clean_company_name,
    filter_and_extract_candidates,
    is_blocked_domain,
    is_listicle_or_directory_result,
)
from app.services import llm, planner, research, search, sources_osm
from app.services.planner import HuntSpec
from app.services.scoring import calculate_prospect_score, grade_from_score
from app.services.url_security import (
    is_public_ip,
    normalize_domain,
    resolve_and_validate_host,
    validate_url_syntax,
)


def test_is_public_ip_blocks_private_loopback_metadata_and_mapped():
    assert is_public_ip("8.8.8.8") is True
    assert is_public_ip("1.1.1.1") is True

    # Loopback, private, Azure IMDS, CGNAT, unspecified, IPv4-mapped IPv6
    for bad in [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.0.1",
        "192.168.1.10",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "::1",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
        "fe80::1",
        "fc00::1",
    ]:
        assert is_public_ip(bad) is False, f"Expected {bad} to be blocked"


def test_validate_url_syntax_blocks_unsafe_schemes_ports_and_hosts():
    assert validate_url_syntax("https://example.com") == "https://example.com"
    assert validate_url_syntax("acme.co.uk") == "https://acme.co.uk"

    for bad in [
        "file:///etc/passwd",
        "ftp://example.com",
        "http://127.0.0.1:8000",
        "http://169.254.169.254/latest/meta-data/",
        "https://user:pass@example.com",
        "https://example.com:8443",
        "http://localhost/admin",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://internal.service.local",
    ]:
        with pytest.raises(ValueError):
            validate_url_syntax(bad)


def test_resolve_and_validate_host_blocks_dns_returning_private_ip():
    fake_addrinfo = [(2, 1, 6, "", ("10.0.0.4", 443))]
    with patch("app.services.url_security.socket.getaddrinfo", return_value=fake_addrinfo):
        with pytest.raises(ValueError, match="Private or non-public"):
            resolve_and_validate_host("rebind.attacker.example", 443)


def test_resolve_and_validate_host_returns_public_ip():
    fake_addrinfo = [(2, 1, 6, "", ("93.184.216.34", 443))]
    with patch("app.services.url_security.socket.getaddrinfo", return_value=fake_addrinfo):
        assert resolve_and_validate_host("example.com", 443) == "93.184.216.34"


def test_candidate_filter_rejects_directories_listicles_and_duplicates():
    assert is_blocked_domain("clutch.co") is True
    assert is_blocked_domain("sub.linkedin.com") is True
    assert is_blocked_domain("justdial.com") is True
    assert is_blocked_domain("acmehospital.in") is False

    assert is_listicle_or_directory_result("https://example.com/top-10-agencies-india", "Top 10 Agencies") is True
    assert is_listicle_or_directory_result("https://acmehospital.in/services", "Acme Hospital | Care") is False

    raw = [
        {"url": "https://clutch.co/agencies", "title": "Top Agencies", "content": "Directory"},
        {"url": "https://www.acmeclinic.com/about", "title": "Acme Clinic - Dental Care", "content": "Dental"},
        {"url": "https://acmeclinic.com/contact", "title": "Contact Acme Clinic", "content": "Duplicate domain"},
        {"url": "https://existing.com/", "title": "Existing Co", "content": "Already in DB"},
        {"url": "https://medtechindia.in/blog/top-10-clinics", "title": "Top 10 Clinics in Delhi", "content": "Listicle"},
    ]
    candidates = filter_and_extract_candidates(raw, existing_domains={"existing.com"}, limit=5)
    assert len(candidates) == 1
    assert candidates[0]["normalized_domain"] == "acmeclinic.com"
    assert candidates[0]["company_name"] == "Acme Clinic"
    assert normalize_domain("https://WWW.Example.COM/path") == "example.com"
    assert clean_company_name("Welcome to Apex Builders | Home", "apexbuilders.com") == "Apex Builders"


def spec(**kw):
    return HuntSpec(**{"offer": "fleet insurance", "keywords": ["trucking companies"], "countries": ["Germany", "Brazil"], **kw})


@pytest.fixture(autouse=True)
def no_providers(monkeypatch):
    """Tests never use real keys."""
    for p in [*llm.registry()["llm"], *llm.registry()["search"]]:
        monkeypatch.delenv(p["env"], raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)


def test_queries_follow_the_users_target_and_never_repeat():
    s = spec()
    plan = planner.make_plan(s)
    used = set()
    gen = planner.web_queries(s, plan, used)
    first = [q for q, _, _ in (next(gen) for _ in range(40))]
    assert len(set(first)) == 40
    assert any("Germany" in q for q in first) and any("Brazil" in q for q in first)
    assert all("truck" in q for q in first)
    assert not any(w in " ".join(first).lower() for w in ("website_development", "real estate", "-site:", '"'))
    # A second run carries on instead of repeating.
    again = [q for q, _, _ in (next(planner.web_queries(s, plan, used)) for _ in range(1))]
    assert not set(again) & set(first)


def test_named_cities_win_over_countries():
    places = planner.make_plan(spec(countries=["India"], locations=["Pune"])).places
    assert [p["place"] for p in places] == ["Pune"]
    assert places[0]["query"] == "Pune, India"


def test_plain_english_request_without_ai():
    d = planner.parse_request("find plumbers in Austin, Dallas who need bookkeeping")
    assert d["keywords"] == ["plumbers"] and d["locations"] == ["Austin", "Dallas"] and d["needs"] == ["bookkeeping"]
    assert planner.parse_request("bakeries without a website in the UK")["must_have"] == ["no_website"]


def test_map_categories():
    assert "amenity=dentist" in sources_osm.tags_for("dental clinics")
    assert sources_osm.tags_for("quantum widget") == []


def test_list_pages_are_mined_for_companies():
    html = """<html><body><nav><a href="https://nav.example.org">x</a></nav><main>
      <a href="https://smiledental.in/?utm=1">Smile Dental</a> <a href="https://facebook.com/x">fb</a>
      <a href="/local">own</a> <a href="https://brightteeth.co.in">Visit website</a></main></body></html>"""
    from app.services.candidate_filter import mine_list_page
    assert [h["url"] for h in mine_list_page(html, "https://blog.com/top-10-dentists")] == [
        "https://smiledental.in", "https://brightteeth.co.in"]
    assert clean_company_name("Visit website", "bright-teeth.co.in") == "Bright Teeth"


def test_contacts_are_cleaned():
    assert research.clean_emails(["Info@Acme.com.", "logo@2x.png", "you@example.com", "a@gmail.com"], "acme.com") == [
        "info@acme.com", "a@gmail.com"]
    assert research.clean_phones(["+91 98231 82771", "098231 82771", "123"]) == ["+91 98231 82771"]


def test_ai_json_is_parsed_leniently():
    assert llm.parse_json('<think>hmm {</think>```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        llm.parse_json("sorry")


def test_llm_falls_back_to_the_next_provider(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k1")
    monkeypatch.setenv("OPENAI_API_KEY", "k2")
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    calls = []

    def fake(p, prompt, max_tokens, temperature):
        calls.append(p["id"])
        if p["id"] == "groq":
            raise llm._ProviderError(401, "bad key")
        return '{"ok": true}'

    monkeypatch.setattr(llm, "_call", fake)
    llm._cooldown.clear()
    assert llm.complete_json("hi") == {"ok": True}
    assert calls == ["groq", "openai"]
    llm.complete_json("hi")
    assert calls == ["groq", "openai", "openai"]  # the bad key is not retried straight away
    llm._cooldown.clear()


def test_search_errors_never_reveal_the_key(monkeypatch):
    import httpx
    monkeypatch.setenv("SERPAPI_API_KEY", "sk-super-secret")
    monkeypatch.setattr(search, "_client", httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401))))
    search._blocked_until.clear()
    with pytest.raises(search.SearchError) as err:
        search.search_web("x")
    assert "super-secret" not in str(err.value) and "rejected" in str(err.value)
    search._blocked_until.clear()


def test_ai_cannot_invent_contacts_or_evidence(monkeypatch):
    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: {
        "fit_score": 90, "need_score": "70", "is_match": True, "location_ok": "unknown",
        "needs": [{"problem": "Uninsured", "evidence": "x", "evidence_url": "https://evil.test"}],
        "emails": ["made@up.com", "real@acme.de"], "phones": ["+49 30 111111"], "services": "oops", "buying_signals": None})
    out = research.analyze(spec(), {"company_name": "Acme"}, {
        "combined_text": "Acme trucking. real@acme.de", "evidence_urls": ["https://acme.de"]})
    assert out["emails"] == ["real@acme.de"] and out["phones"] == []
    assert out["needs"][0]["evidence_url"] == "https://acme.de"
    assert out["services"] == [] and out["buying_signals"] == []


def test_score_reflects_the_hunt_not_a_fixed_industry():
    strong = calculate_prospect_score(
        {"fit_score": 95, "need_score": 90, "fit_reason": "German haulier", "needs": [{"problem": "p", "evidence": "e"}],
         "services": ["Freight"], "ability_to_pay_indicators": ["40 trucks", "3 depots"], "business_growth_evidence": ["hiring"]},
        {"emails": ["a@b.de"], "phones": ["+49301234567"], "contact_page_url": "x"})
    assert strong["grade"] == "A"
    weak = calculate_prospect_score({"fit_score": "junk", "need_score": None}, {})
    assert weak["total_score"] == 0 and weak["grade"] == "do_not_pursue"
    personal = calculate_prospect_score({"fit_score": 50, "is_business": False, "services": ["x"]}, {})
    assert personal["ability_to_pay"] == 0
    assert [grade_from_score(n) for n in (80, 79, 65, 64, 45, 44)] == ["A", "B", "B", "C", "C", "do_not_pursue"]


def test_env_store_round_trips_awkward_values(tmp_path, monkeypatch):
    from dotenv import dotenv_values

    from app.core import env_store
    monkeypatch.setattr(env_store, "ENV_PATH", tmp_path / ".env")
    for k in ("TEST_ONE", "TEST_TWO"):
        monkeypatch.delenv(k, raising=False)
    tricky = "a b#c'd$e\\f"
    env_store.set_many({"TEST_ONE": tricky, "TEST_TWO": "plain"})
    env_store.set_many({"TEST_TWO": None})
    assert dotenv_values(tmp_path / ".env") == {"TEST_ONE": tricky}
    for bad in ({"TEST_ONE": "x\nEVIL=1"}, {"bad key": "x"}):
        with pytest.raises(ValueError):
            env_store.set_many(bad)
    monkeypatch.delenv("TEST_ONE", raising=False)
