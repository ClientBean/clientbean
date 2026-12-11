"""Follow-ups, replies, taste, email checks, website checks and the morning message."""
import email
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app.models.entities import AppSetting, Company, EmailDraft, SuppressionEntry
from app.services import emailcheck, followups, inbox, notify, sitecheck, taste
from tests.test_api_integration import client, db_session  # noqa: F401


def _ago(**k):
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(**k)


def _sent(db, name="Moinho", days=6, **k):
    c = Company(name=name, contact_email=f"hi@{name.lower()}.test", pipeline_stage="contacted", lead_score=70)
    db.add(c)
    db.flush()
    d = EmailDraft(company_id=c.id, recipient_email=c.contact_email, subject="Boxes", body="Hello", status="sent",
                   sent_at=_ago(days=days), **k)
    db.add(d)
    db.commit()
    return c, d


@pytest.fixture(autouse=True)
def clean_and_offline():
    from app.core.database import engine
    with engine.begin() as conn:
        for table in (AppSetting, EmailDraft, SuppressionEntry, Company):
            conn.execute(table.__table__.delete())
    with patch("app.services.llm.available", return_value=False):
        yield


def test_followup_life(client, db_session):
    company, draft = _sent(db_session)
    _, early = _sent(db_session, "Early", days=1)
    _, answered = _sent(db_session, "Answered", replied_at=_ago(days=1))
    _sent(db_session, "Blocked")
    db_session.add(SuppressionEntry(email="hi@blocked.test", reason="x"))
    db_session.commit()
    assert [x["draft_id"] for x in client.get("/outreach/followups").json()] == [draft.id]
    assert client.post(f"/outreach/drafts/{early.id}/followup").status_code == 400

    made = client.post(f"/outreach/drafts/{draft.id}/followup").json()
    assert made["kind"] == "followup" and made["subject"] == "Re: Boxes" and made["status"] == "draft"
    assert client.get("/outreach/followups").json() == []          # one is already being written

    assert client.post(f"/outreach/drafts/{made['id']}/mark-sent").json()["status"] == "sent"
    assert client.get("/outreach/followups").json() == []          # too soon
    for n in (2,):                                                 # two follow-ups at most
        row = db_session.get(EmailDraft, made["id"])
        row.sent_at = _ago(days=6)
        db_session.commit()
        due = client.get("/outreach/followups").json()
        assert due[0]["number"] == n
        made = client.post(f"/outreach/drafts/{due[0]['draft_id']}/followup").json()
        client.post(f"/outreach/drafts/{made['id']}/mark-sent")
        db_session.get(EmailDraft, made["id"]).sent_at = _ago(days=6)
        db_session.commit()
    assert client.get("/outreach/followups").json() == []


def test_followups_can_be_stopped(client, db_session):
    _, a = _sent(db_session)
    client.post(f"/outreach/drafts/{a.id}/no-followup")
    assert client.get("/outreach/followups").json() == []
    c, _ = _sent(db_session, "Won")
    c.pipeline_stage = "won"
    db_session.commit()
    assert client.get("/outreach/followups").json() == []
    _sent(db_session, "Off")
    assert client.get("/outreach/followups").json()
    client.put("/settings", json={"followups_on": False})
    assert client.get("/outreach/followups").json() == []
    assert client.put("/settings", json={"sender_name": "Sam"}).json()["followups_on"] is False   # kept


def test_mark_sent_moves_the_lead(client, db_session):
    c = Company(name="New", pipeline_stage="new")
    db_session.add(c)
    db_session.flush()
    d = EmailDraft(company_id=c.id, recipient_email="a@new.test", subject="s", body="b", status="draft")
    db_session.add(d)
    db_session.commit()
    client.post(f"/outreach/drafts/{d.id}/mark-sent")
    db_session.refresh(c)
    assert c.pipeline_stage == "contacted"
    assert client.post(f"/outreach/drafts/{d.id}/mark-sent").status_code == 400


def _msg(**h):
    m = email.message.Message()
    for k, v in h.items():
        m[k.replace("_", "-")] = v
    m["Date"] = email.utils.format_datetime(datetime.now(timezone.utc))
    return m


def test_replies_are_matched(db_session):
    c, d = _sent(db_session, message_id="<abc@me.test>")
    _, auto = _sent(db_session, "Auto")
    _, bounced = _sent(db_session, "Bounced")
    _, other = _sent(db_session, "Other")
    n = inbox.match(db_session, [
        _msg(From="Someone <boss@elsewhere.test>", In_Reply_To="<abc@me.test>"),
        _msg(From="hi@auto.test", Auto_Submitted="auto-replied"),
        _msg(From="mailer-daemon@x.test", X_Failed_Recipients="hi@bounced.test"),
        _msg(From="mailer-daemon@x.test", X_Failed_Recipients="stranger@nowhere.test"),
        _msg(From="HI@OTHER.test"), _msg(From="spam@nobody.test")])
    assert n == 2
    for x in (c, d, auto, bounced, other):
        db_session.refresh(x)
    assert d.replied_at and other.replied_at and not auto.replied_at and not bounced.replied_at
    assert c.pipeline_stage == "talking"
    assert [e for (e,) in db_session.query(SuppressionEntry.email)] == ["hi@bounced.test"]
    assert inbox.match(db_session, [_msg(From="hi@other.test")]) == 0   # counted once


def test_old_mail_is_not_a_reply(db_session):
    _, d = _sent(db_session)
    m = email.message.Message()
    m["From"], m["Date"] = "hi@moinho.test", email.utils.format_datetime(datetime.now(timezone.utc) - timedelta(days=30))
    assert inbox.match(db_session, [m]) == 0


def test_emailcheck():
    assert emailcheck.check("nope")["status"] == "bad"
    assert "gmail.com" in emailcheck.check("sam@gmial.com")["reason"]
    import dns.resolver
    for exc, want in ((dns.resolver.NXDOMAIN(), "bad"), (dns.resolver.NoNameservers(), "unknown")):
        emailcheck._cache.clear()
        with patch("dns.resolver.Resolver.resolve", side_effect=exc):
            assert emailcheck.check("a@somewhere-real.com")["status"] == want


def test_send_refuses_dead_addresses(client, db_session):
    _, d = _sent(db_session)
    d.status, d.sent_at, d.approved_at = "approved", None, _ago(days=0)
    db_session.commit()
    with patch("app.core.config.Settings.email_provider_configured", "smtp"), \
         patch("app.services.emailcheck.check", return_value={"status": "bad", "reason": "gone"}), \
         patch("app.services.outreach.deliver") as deliver:
        assert client.post(f"/outreach/drafts/{d.id}/send", json={"confirm_send": True}).status_code == 400
        deliver.assert_not_called()
    with patch("app.core.config.Settings.email_provider_configured", "smtp"), \
         patch("app.services.emailcheck.check", return_value={"status": "good", "reason": ""}), \
         patch("app.services.outreach.deliver", return_value=("smtp", "<id@x>")):
        r = client.post(f"/outreach/drafts/{d.id}/send", json={"confirm_send": True})
        assert r.status_code == 200 and r.json()["status"] == "sent"
    db_session.refresh(d)
    assert d.message_id == "<id@x>"


def test_followup_email_is_threaded():
    from app.services import outreach
    with patch("app.services.outreach.get_settings") as s, patch("smtplib.SMTP") as smtp:
        s.return_value.email_provider_configured = "smtp"
        s.return_value.smtp_from_name, s.return_value.smtp_from_email = "Sam", "sam@me.test"
        _, mid = outreach.deliver("a@b.test", "Re: Hi", "x", "<first@me.test>")
        sent = smtp.return_value.__enter__.return_value.send_message.call_args[0][0]
    assert sent["In-Reply-To"] == "<first@me.test>" and mid.endswith("@me.test>") and sent["Message-ID"] == mid


def test_taste(client, db_session):
    ids = []
    for i, t in enumerate((1, 1, -1)):
        c = Company(name=f"R{i}", industry="Bakery" if t == 1 else "Gym", lead_score=60)
        db_session.add(c)
        db_session.flush()
        ids.append(c.id)
        assert client.patch(f"/companies/{c.id}", json={"taste": t}).json()["taste"] == t
    learned = taste.learn(db_session)
    base = {"total_score": 60, "grade": "C", "reasoning": {"grade": "C"}}
    assert taste.nudge(learned, base, {"industry": "Artisan bakery"})["total_score"] > 60
    assert taste.nudge(learned, base, {"industry": "Gym"})["total_score"] < 60
    assert taste.nudge(learned, base, {"industry": "Florist"}) is base
    assert taste.nudge({**learned, "count": 2}, base, {"industry": "Gym"}) is base
    assert "LIKED" in taste.prompt_block(learned)
    shown = {p["id"] for p in client.get("/companies/prospects").json()["prospects"]}
    assert ids[2] not in shown and ids[0] in shown
    assert {p["id"] for p in client.get("/companies/prospects?has=disliked").json()["prospects"]} == {ids[2]}


GOOD = """<html><head><title>Padaria do Cais, bakery in Lisbon</title><meta name="viewport" content="width=device-width">
<meta name="description" content="Fresh bread every morning and gift boxes sent across Portugal since 1962."><meta property="og:image" content="x">
</head><body><img src=a alt="bread"><a href="tel:+351555">Call</a><p>© 2026</p></body></html>"""


def test_site_check(client, db_session):
    good = sitecheck.inspect(GOOD, "https://x.test", 0.4, 2026)
    assert good["score"] == 100
    bad = sitecheck.inspect("<title>Home</title><img src=a><p>Copyright 2016</p>", "http://x.test", 6, 2026)
    assert bad["score"] == 0
    c = Company(name="<script>alert(1)</script>", website="http://x.test")
    db_session.add(c)
    db_session.commit()
    assert client.get(f"/companies/{c.id}/site-check.html").status_code == 404
    with patch("app.services.sitecheck.check", return_value=bad):
        assert client.post(f"/companies/{c.id}/site-check").json()["site_check"]["score"] == 0
    page = client.get(f"/companies/{c.id}/site-check.html")
    assert "<script>" not in page.text and "Not set up for phones" in page.text
    from app.services.outreach import collect_company_evidence
    assert any(e["type"] == "website_check" for e in collect_company_evidence(db_session, c))


def test_morning(db_session):
    _sent(db_session)
    db_session.add(Company(name="Padaria", lead_score=88, pipeline_stage="new", contact_email="a@p.test"))
    db_session.add(AppSetting(key="platform_defaults", value={"digest_on": True, "digest_hour": 8, "digest_offset": 330}))
    db_session.commit()
    text = notify.morning_text(db_session)
    assert "Padaria" in text and "1 follow-up to send" in text
    with patch("app.services.notify.send", return_value=["telegram"]) as send:
        at = lambda h, m=0: datetime(2026, 12, 11, h, m, tzinfo=timezone.utc)  # noqa: E731
        assert notify.morning_if_due(db_session, at(2)) == []               # 7:30 in India
        assert notify.morning_if_due(db_session, at(2, 31)) == ["telegram"]  # 8:01
        assert notify.morning_if_due(db_session, at(3)) == []               # once a day
        assert notify.morning_if_due(db_session, at(16)) == []              # 21:30 is too late
        assert send.call_count == 1


def test_telegram_needs_start():
    with patch("app.services.notify.telegram", return_value={"result": []}), pytest.raises(RuntimeError, match="press Start"):
        notify.connect_telegram("1:abc")


def test_local_language(db_session):
    from app.services.outreach import generate_email_draft
    c = Company(name="Padaria", contact_email="a@p.test", location="Lisbon, Portugal")
    db_session.add(c)
    db_session.commit()
    with patch("app.services.llm.complete_json", return_value={"subject": "Olá", "body": "Bom dia", "english": "Good morning"}) as ai:
        d = generate_email_draft(db_session, company_id=c.id, service_focus="boxes", language="Portuguese")
    assert "in Portuguese" in ai.call_args[0][0] and d.translation == "Good morning"
