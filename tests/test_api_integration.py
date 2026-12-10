from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from app.core.database import engine, get_db
from app.core.security import AuthenticatedActor, get_current_actor
from app.main import app
from app.models.entities import Company, DiscoveryRun, EmailDraft, SuppressionEntry
from app.services import discovery
from app.services.discovery import process_discovery_run
from app.services.llm import LLMError


@pytest.fixture()
def db_session():
    """Isolated transaction that rolls back after each test."""
    connection = engine.connect()
    transaction = connection.begin()
    TestingSessionLocal = sessionmaker(
        bind=connection,
        autocommit=False,
        autoflush=False,
        join_transaction_mode="create_savepoint",
    )
    session = TestingSessionLocal()

    @event.listens_for(session, "after_transaction_end")
    def restart_savepoint(sess, trans):
        if trans.nested and not trans._parent.nested:
            sess.begin_nested()

    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture()
def client(db_session):
    def _override_get_db():
        yield db_session

    def _override_actor():
        return AuthenticatedActor(username="pytest-admin", role="admin", user_id=1)

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_current_actor] = _override_actor
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_unauthenticated_requests_are_rejected():
    app.dependency_overrides.clear()
    with TestClient(app) as raw_client:
        assert raw_client.get("/health").status_code == 200
        assert raw_client.get("/auth/status").status_code == 200
        assert raw_client.get("/companies/").status_code == 401
        assert raw_client.get("/campaigns/").status_code == 401
        assert raw_client.get("/outreach/drafts").status_code == 401


FULL = {
    "name": None, "is_business": True, "is_match": True, "location_ok": True, "fit_score": 92, "fit_reason": "Bakery in Lyon",
    "need_score": 80, "needs": [{"problem": "No online orders", "evidence": "Phone only", "solution": "s", "priority": "high"}],
    "summary": "A bakery.", "country": "France", "city": "Lyon", "industry": "Bakery", "business_model": "B2C",
    "company_size": "Small", "services": ["Bread", "Cakes"], "target_customers": [], "observations": [],
    "buying_signals": [{"signal_type": "hiring", "description": "Hiring a baker", "confidence": "high"}],
    "business_growth_evidence": ["New shop"], "ability_to_pay_indicators": ["Two shops"], "emails": [], "phones": [],
    "outreach_angle": "", "confidence": "high", "limitations": [], "level": "full",
}


def make_run(db, **kw):
    run = DiscoveryRun(**{"campaign_name": "Bakeries", "offer": "oven repair", "custom_keywords": ["bakeries"],
                          "target_countries": ["France"], "target_locations": ["Lyon"], "hunt_modes": ["businesses"],
                          "prospect_limit": 30, "minimum_score": 50, "status": "pending", **kw})
    db.add(run)
    db.commit()
    return run


def run_hunt(db, run, pages, analyze=None, bad=()):
    """Run a hunt against a fake internet. `pages` is a list of search-result batches."""
    feed = iter(pages)

    def fake_site(url):
        if any(b in url for b in bad):
            raise ValueError("Website hostname could not be resolved")
        return {"final_url": url, "title": "t", "combined_text": "bakeries Lyon", "evidence_urls": [url],
                "emails": ["hi@" + url.split("//")[1]], "phones": [], "social": {}, "technical": {"contact_page_url": None}}

    with (
        patch("app.services.search.configured", return_value=["tavily"]),
        patch("app.services.search.search_web", side_effect=lambda *a, **k: [
            {"title": f"Bakery {d}", "url": f"https://{d}/", "content": "bakery"} for d in next(feed, [])]),
        patch("app.services.llm.available", return_value=True),
        patch("app.services.llm.complete_json", side_effect=LLMError("no planning in tests")),
        patch("app.services.discovery.extract_website_bundle", side_effect=fake_site),
        patch("app.services.discovery.analyze", side_effect=analyze or (lambda *a: dict(FULL))),
        patch("app.services.sources_osm.find_businesses", side_effect=RuntimeError("busy")),
    ):
        return process_discovery_run(db, run.id)


def test_hunt_keeps_searching_until_the_target_is_met(db_session):
    """v2 stopped after one pass, which is why it found so few clients."""
    run = make_run(db_session)
    pages = [[f"b{p}x{i}.fr" for i in range(4)] for p in range(40)]
    out = run_hunt(db_session, run, pages)
    assert out["status"] == "completed" and out["companies_discovered"] == 30
    assert run.companies_qualified == 30 and run.progress_percent == 100


def test_hunt_skips_known_dead_and_wrong_leads(db_session):
    run = make_run(db_session, exclude_keywords=["chain"])
    db_session.add(Company(name="Old", normalized_domain="known.fr"))
    db_session.commit()

    def judge(spec, cand, bundle):
        return {**FULL, "location_ok": "paris" not in cand["website"], "is_match": "news" not in cand["website"]}

    out = run_hunt(db_session, run, [["known.fr", "good.fr", "good.fr", "dead.fr", "paris.fr", "news.fr", "chain.fr"]],
                   analyze=judge, bad=["dead.fr"])
    assert out["companies_discovered"] == 1
    assert run.rejected_candidates == 3 and run.failed_candidates == 1


def test_hunt_saves_leads_when_the_ai_is_down(db_session):
    run = make_run(db_session)

    def broken(*a):
        raise LLMError("quota")

    out = run_hunt(db_session, run, [["a.fr", "b.fr"]], analyze=broken)
    assert out["companies_discovered"] == 2
    assert db_session.query(Company).filter(Company.normalized_domain == "a.fr").one().research_level == "basic"


def test_247_hunt_schedules_the_next_sweep(db_session):
    run = make_run(db_session, continuous=True, interval_minutes=30)
    assert run_hunt(db_session, run, [["first247.fr"]])["companies_discovered"] == 1
    assert run.next_run_at is not None and run.run_count == 1
    used = list(run.queries_executed)
    run_hunt(db_session, run, [["first247.fr", "second247.fr"]])
    assert run.companies_discovered == 2 and len(run.queries_executed) >= len(used)


def test_custom_hunt_api(client, db_session):
    body = {"campaign_name": "Wedding florists", "offer": "flower wholesale", "custom_keywords": ["florists"],
            "target_locations": ["Bristol"], "audience": "busy wedding season", "must_have": ["phone"]}
    res = client.post("/campaigns", json=body)
    assert res.status_code == 201, res.text
    hunt = res.json()
    assert hunt["target_services"] == [] and hunt["prospect_limit"] == 50
    assert client.post("/campaigns", json={"campaign_name": "Empty"}).status_code == 422
    r = client.patch(f"/campaigns/{hunt['id']}", json={"continuous": True, "interval_minutes": 120})
    assert r.json()["continuous"] is True
    with patch("app.services.discovery._hunts.submit"):
        assert client.post(f"/campaigns/{hunt['id']}/run").status_code == 202
        assert client.post(f"/campaigns/{hunt['id']}/run").status_code == 409
        assert client.delete(f"/campaigns/{hunt['id']}").status_code == 409
    discovery._active.discard(hunt["id"])
    assert client.post(f"/campaigns/{hunt['id']}/stop").json()["status"] == "paused"
    assert client.delete(f"/campaigns/{hunt['id']}").status_code == 200


def test_leads_pipeline_bulk_and_csv(client, db_session):
    a, b = Company(name="=cmd()", contact_phone="+44 20 7946 0000"), Company(name="Beta")
    db_session.add_all([a, b])
    db_session.commit()
    assert client.patch(f"/companies/{a.id}", json={"pipeline_stage": "won", "starred": True}).json()["pipeline_stage"] == "won"
    assert client.patch(f"/companies/{a.id}", json={"pipeline_stage": "nope"}).status_code == 422
    csv = client.get("/companies/export.csv", params={"stage": "won"}).text
    assert "'=cmd()" in csv and ",+44 20 7946 0000" in csv and "Beta" not in csv
    assert client.post("/companies/bulk", json={"ids": [a.id, b.id], "action": "delete"}).json()["changed"] == 2


def test_provider_keys_are_never_returned(client, monkeypatch, tmp_path):
    from app.core import env_store
    monkeypatch.setattr(env_store, "ENV_PATH", tmp_path / ".env")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    r = client.put("/providers/llm/groq", json={"key": "gsk_verysecretvalue1234", "use": True})
    assert r.status_code == 200 and "verysecret" not in r.text
    groq = next(p for p in r.json()["llm"] if p["id"] == "groq")
    assert groq["active"] and groq["key_hint"].endswith("1234")
    assert client.put("/providers/llm/custom", json={"base_url": "file:///etc"}).status_code == 422
    assert "GROQ_API_KEY" not in client.delete("/providers/llm/groq").text
    for k in ("GROQ_API_KEY", "LLM_PROVIDER"):
        monkeypatch.delenv(k, raising=False)


def test_one_time_sign_in_code(db_session):
    app.dependency_overrides[get_db] = lambda: db_session
    service = AuthenticatedActor(username="cli", role="admin", is_service=True)
    app.dependency_overrides[get_current_actor] = lambda: service
    try:
        with TestClient(app) as c:
            code = c.post("/auth/cli-code").json()["code"]
            assert c.post("/auth/exchange", json={"code": code}).status_code == 200
            assert c.post("/auth/exchange", json={"code": code}).status_code == 401
            service.is_service = False
            assert c.post("/auth/cli-code").status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_old_databases_upgrade_in_place(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    from app.core import database
    old = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with old.begin() as c:
        c.execute(text("CREATE TABLE companies (id INTEGER PRIMARY KEY, name VARCHAR NOT NULL, normalized_domain VARCHAR)"))
        c.execute(text("INSERT INTO companies (name) VALUES ('Kept')"))
        database.ensure_schema(c)
    assert {"pipeline_stage", "source_ref", "lead_score"} <= {c["name"] for c in inspect(old).get_columns("companies")}
    with old.connect() as c:
        assert c.execute(text("SELECT name, pipeline_stage FROM companies")).one() == ("Kept", "new")


def test_the_server_refuses_other_hostnames():
    from app.server import server
    c = TestClient(server)
    assert c.get("/api/health", headers={"host": "evil.example"}).status_code == 400
    assert c.get("/api/health", headers={"host": "localhost:4747"}).status_code == 200
    assert c.get("/..%2f..%2f.env", headers={"host": "localhost"}).text.find("JWT_SECRET") == -1


def test_email_approval_and_suppression_gates(client, db_session):
    comp = Company(
        name="SafeGate Test Corp",
        website="https://safegate.example.com",
        normalized_domain="safegate.example.com",
        contact_email="hello@safegate.example.com",
        website_observations=["Site uses static contact form"],
    )
    db_session.add(comp)
    db_session.flush()

    draft = EmailDraft(
        company_id=comp.id,
        recipient_email="hello@safegate.example.com",
        recipient_name="SafeGate Team",
        subject="Booking workflow idea",
        body="Hello, saw your contact form...",
        evidence_used=[{"type": "website_observation", "text": "Static form"}],
        status="draft",
    )
    db_session.add(draft)
    db_session.commit()
    db_session.refresh(draft)

    # 1. Cannot send unapproved draft
    r_unapproved = client.post(f"/outreach/drafts/{draft.id}/send", json={"confirm_send": True})
    assert r_unapproved.status_code == 403

    # 2. Approve draft
    r_app = client.post(f"/outreach/drafts/{draft.id}/approve")
    assert r_app.status_code == 200
    assert r_app.json()["status"] == "approved"

    # 3. Editing an approved draft resets approval
    r_edit = client.patch(f"/outreach/drafts/{draft.id}", json={"subject": "Edited subject"})
    assert r_edit.status_code == 200
    assert r_edit.json()["status"] == "draft"

    # 4. Re-approve, then require confirm_send=True
    client.post(f"/outreach/drafts/{draft.id}/approve")
    r_no_confirm = client.post(f"/outreach/drafts/{draft.id}/send", json={"confirm_send": False})
    assert r_no_confirm.status_code == 400

    # 5. Suppression blocks sending even if approved
    db_session.add(SuppressionEntry(email="hello@safegate.example.com", reason="unsubscribed"))
    db_session.commit()
    r_suppressed = client.post(f"/outreach/drafts/{draft.id}/send", json={"confirm_send": True})
    assert r_suppressed.status_code == 403


def test_overview_and_settings(client):
    ov = client.get("/dashboard/overview").json()
    assert len(ov["daily"]) == 14 and "pipeline" in ov
    assert client.put("/settings", json={"sender_name": "Sam"}).json()["sender_name"] == "Sam"
    assert client.get("/settings").json()["sender_name"] == "Sam"


def test_auth_setup_and_login_flow(db_session):
    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as raw_client:
            status_r = raw_client.get("/auth/status")
            assert status_r.status_code == 200
            if status_r.json()["needs_setup"]:
                setup_r = raw_client.post(
                    "/auth/setup",
                    json={"username": "testadmin", "password": "StrongPassword123!"},
                )
                assert setup_r.status_code == 201
                token = setup_r.json()["access_token"]

                # Second setup must fail with 403
                setup_2 = raw_client.post(
                    "/auth/setup",
                    json={"username": "attacker", "password": "StrongPassword123!"},
                )
                assert setup_2.status_code == 403

                # Login works
                login_r = raw_client.post(
                    "/auth/login",
                    json={"username": "testadmin", "password": "StrongPassword123!"},
                )
                assert login_r.status_code == 200
                me_r = raw_client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
                assert me_r.status_code == 200
                assert me_r.json()["username"] == "testadmin"
    finally:
        app.dependency_overrides.clear()

