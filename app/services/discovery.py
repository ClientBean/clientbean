"""Runs a hunt: plan, search, read websites, qualify, save, and repeat until the target is met."""
import json
import logging
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core import env_store
from app.core.database import SessionLocal
from app.models.entities import (
    BuyingSignal, Company, CompanyOpportunity, CompanyScore, DemandPost, DiscoveryRun, Lead, ResearchSource, RunEvent,
)
from app.services import hunter, llm, planner, search, sources_demand, sources_meta, sources_osm
from app.services.candidate_filter import filter_and_extract_candidates, is_listicle_or_directory_result, mine_list_page
from app.services.planner import HuntSpec
from app.services.research import analyze, analyze_basic, clean_emails, clean_phones, extract_website_bundle, rank_posts
from app.services.scoring import CATEGORIES, calculate_prospect_score
from app.services.url_security import normalize_domain, safe_fetch_html

logger = logging.getLogger(__name__)

WORKERS = 8              # websites read at the same time
QUERIES_PER_ROUND = 6
MAX_ROUNDS = 60
MAX_DRY_ROUNDS = 4       # stop after this many rounds with nothing new
MAX_USED = 4000
MAX_AD_SEARCHES = 8      # per run, so one hunt cannot use up a whole ads plan

_hunts = ThreadPoolExecutor(max_workers=3, thread_name_prefix="hunt")
_lock = threading.Lock()
_active: set[int] = set()
_stop: set[int] = set()
_quitting = threading.Event()


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def active_ids() -> set[int]:
    with _lock:
        return set(_active)


def _should_stop(run_id: int) -> bool:
    return run_id in _stop or _quitting.is_set()


class Feed:
    """The live activity log the dashboard shows during a hunt."""

    def __init__(self, db: Session, run_id: int):
        self.db, self.run_id, self._once = db, run_id, set()

    def say(self, agent: str, message: str, level: str = "info", once: str | None = None) -> None:
        if once:
            if once in self._once:
                return
            self._once.add(once)
        self.db.add(RunEvent(run_id=self.run_id, agent=agent, level=level, message=message[:600], created_at=utcnow()))
        self.db.commit()

    def trim(self, keep: int = 400) -> None:
        last = (self.db.query(RunEvent.id).filter(RunEvent.run_id == self.run_id)
                .order_by(RunEvent.id.desc()).offset(keep).limit(1).scalar())
        if last:
            self.db.query(RunEvent).filter(RunEvent.run_id == self.run_id, RunEvent.id <= last).delete()
            self.db.commit()


class Known:
    """Everything already saved, so no one is found twice."""

    def __init__(self, db: Session):
        self.domains, self.refs, self.names = set(), set(), set()
        for domain, ref, name, city in db.query(Company.normalized_domain, Company.source_ref, Company.name, Company.city):
            self.domains.add(domain)
            self.refs.add(ref)
            self.names.add(self._name(name, city))

    @staticmethod
    def _name(name, city):
        return f"{(name or '').strip().lower()}|{(city or '').strip().lower()}"

    def take(self, c: dict) -> bool:
        """True (and remembered) if this candidate is new."""
        domain, ref, name = c.get("normalized_domain"), c.get("source_ref"), self._name(c["company_name"], c.get("city"))
        if (domain and domain in self.domains) or (ref and ref in self.refs) or (not domain and name in self.names):
            return False
        self.domains.add(domain)
        self.refs.add(ref)
        self.names.add(name)
        return True


def _business_candidate(b: dict, place: dict, map_match: bool, key: str) -> dict:
    return {
        "company_name": b["name"], "website": b.get("website"), "discovered_url": b.get("website"),
        "normalized_domain": normalize_domain(b["website"]) or None if b.get("website") else None,
        "search_title": b["name"], "search_snippet": b.get("snippet", ""), "source": b["source"],
        "source_ref": b.get("source_ref"), "emails": b.get("emails") or [], "phones": b.get("phones") or [],
        "social": b.get("social") or {}, "address": b.get("address"), "city": b.get("city") or place.get("place"),
        "target_country": b.get("country") or place.get("country"), "target_place": place.get("place"),
        "kind": b.get("kind"), "map_match": map_match, "key": key,
        "ads": b.get("ads", 0),
    }


class Scout:
    """Keeps handing out fresh candidates from every available source until there are none left."""

    def __init__(self, spec: HuntSpec, plan: planner.Plan, used: set[str], known: Known, feed: Feed, pool: ThreadPoolExecutor):
        self.plan, self.used, self.known, self.feed, self.pool = plan, used, known, feed, pool
        self.queries = planner.web_queries(spec, plan, used)
        self.map = planner.map_targets(spec, plan, used)
        self.places = iter(plan.places if search.places_configured() else [])
        self.ads = planner.ad_searches(spec, plan, used)
        self.ad_searches = 0
        self.leftover: list[dict] = []
        self.map_job = None
        self.lists_read: set[str] = set()

    def _start_map(self):
        if self.map_job is None and (target := next(self.map, None)):
            key, place, tags, like, wide = target
            self.feed.say("scout", f"Checking the map {'around' if wide else 'in'} {place['place']}")
            self.map_job = (key, place, bool(tags), self.pool.submit(
                sources_osm.find_businesses, tags, place, like, wide=wide))

    def _collect_map(self, block: bool) -> list[dict]:
        if self.map_job is None or not (block or self.map_job[3].done()):
            return []
        key, place, exact, job = self.map_job
        self.map_job = None
        try:
            rows = job.result(timeout=300)
        except Exception as exc:
            self.feed.say("scout", f"Could not read the map for {place['place']}, moving on ({str(exc)[:80] or type(exc).__name__})", "warn")
            return []
        self.used.add(key)
        found = [c for c in (_business_candidate(b, place, exact, key) for b in rows) if self.known.take(c)]
        if found:
            self.feed.say("scout", f"Found {len(found)} businesses on the map in {place['place']}")
        return found

    def _read_list(self, url: str) -> list[dict]:
        try:
            final, html = safe_fetch_html(url, timeout=10)
            return mine_list_page(html, final)
        except Exception:
            return []

    def _web(self) -> list[dict]:
        if not search.configured():
            return []
        batch = [q for _, q in zip(range(QUERIES_PER_ROUND), self.queries)]
        if not batch:
            return []
        self.feed.say("scout", f"Searching the web: {batch[0][0]}" + (f" (+{len(batch) - 1} more)" if len(batch) > 1 else ""))
        jobs = [(self.pool.submit(search.search_web, q, 20, country), q, country, place) for q, country, place in batch]
        hits, lists = [], []
        for job, q, country, place in jobs:
            try:
                results = job.result(timeout=120)
            except Exception as exc:
                self.feed.say("scout", f"Web search problem: {exc or type(exc).__name__}", "warn", once=f"search:{exc}")
                continue
            for h in results:
                h.update(query=q, target_country=country, target_place=place)
                hits.append(h)
                if is_listicle_or_directory_result(h["url"], h["title"]) and h["url"] not in self.lists_read:
                    self.lists_read.add(h["url"])
                    lists.append(h)
        for h, job in [(h, self.pool.submit(self._read_list, h["url"])) for h in lists[:6]]:
            mined = job.result()
            for m in mined:
                m.update(query=h["query"], target_country=h["target_country"], target_place=h["target_place"],
                         content=f"Listed on: {h['title']}")
            if mined:
                self.feed.say("scout", f"Pulled {len(mined)} company links out of \"{h['title'][:60]}\"")
            hits += mined
        out = []
        for c in filter_and_extract_candidates(hits, limit=400):
            c.update(source="web_search", phones=[], emails=[], social={}, city=None)
            if self.known.take(c):
                out.append(c)
        return out

    def _google(self) -> list[dict]:
        place = next(self.places, None)
        if not place:
            return []
        out = []
        for topic in self.plan.topics[:2]:
            key = f"places:{topic}:{place['query']}".lower()
            if key in self.used:
                continue
            try:
                found = search.google_places(f"{topic} in {place['query']}")
            except search.SearchError as exc:
                self.feed.say("scout", str(exc), "warn", once="places")
                self.places = iter([])
                break
            self.used.add(key)
            out += [c for c in (_business_candidate(b, place, True, key) for b in found) if self.known.take(c)]
        if out:
            self.feed.say("scout", f"Found {len(out)} businesses on Google in {place['place']}")
        return out

    def _meta_ads(self) -> list[dict]:
        out = []
        while self.ad_searches < MAX_AD_SEARCHES and not out and (item := next(self.ads, None)):
            key, q, place, pages = item
            self.ad_searches += pages
            self.feed.say("scout", f"Checking who is advertising on Facebook: {q}")
            try:
                found = sources_meta.find_advertisers(q, place.get("country"), pages)
            except search.SearchError as exc:
                self.feed.say("scout", str(exc), "warn", once="meta")
                self.ads = iter([])
                break
            self.used.add(key)
            out = [c for c in (_business_candidate(b, place, False, key) for b in found) if self.known.take(c)]
            if out:
                self.feed.say("scout", f"Found {len(out)} businesses running ads now")
        return out

    def next_batch(self, want: int) -> list[dict]:
        """Up to `want` new candidates. An empty list means this round turned up nothing."""
        self._start_map()
        if len(self.leftover) < want:
            fresh = self._meta_ads() + self._web() + self._google()
            # Wait for the slow map server only when nothing else turned up.
            fresh += self._collect_map(block=not fresh and not self.leftover)
            # People who can be contacted first.
            self.leftover = sorted(self.leftover + fresh, key=lambda c: not (c["website"] or c["phones"] or c["emails"]))
        batch, self.leftover = self.leftover[:want], self.leftover[want:]
        return batch

    def exhausted(self) -> bool:
        return not self.leftover and self.map_job is None

    def release(self) -> None:
        """Searches with unread results stay available for the next run."""
        for c in self.leftover:
            self.used.discard(c.get("key"))


def _blocked(spec: HuntSpec, *texts: str | None) -> bool:
    blob = " ".join(t for t in texts if t).lower()
    return any(x.strip().lower() in blob for x in spec.exclude if x.strip())


def _owner_first(people: list[dict], emails: list[str]) -> list[str]:
    """Write to the person in charge when their address is a safe bet, otherwise keep the public one."""
    boss = next((p["email"] for p in people if p.get("email") and p["rank"] < 2 and p.get("confidence", 0) >= 70), None)
    return [boss, *(e for e in emails if e != boss)] if boss in emails else emails


def save_people(db: Session, company: Company, people: list[dict]) -> None:
    """Add people to a lead, updating the ones already there."""
    if not people:
        return
    rows = db.query(Lead).filter(Lead.company_id == company.id).all()
    for p in people[:10]:
        row = next((r for r in rows if (p.get("email") and r.email == p["email"] and r.job_title != "Public business contact")
                    or (r.full_name or "").lower() == p["name"].lower()), None)
        if row is None:
            row = Lead(company_id=company.id, status="new")
            db.add(row)
        row.full_name, row.job_title = p["name"][:255], p.get("title") or row.job_title
        row.email, row.phone = p.get("email") or row.email, p.get("phone") or row.phone
        row.linkedin_url = p.get("linkedin") or row.linkedin_url
        row.source, row.priority = p.get("source"), "high" if p["rank"] == 0 else "medium"


def qualify(spec: HuntSpec, cand: dict) -> dict:
    """Read and judge one candidate. Runs in a worker thread, so it never touches the database."""
    try:
        bundle, must = None, set(spec.must_have)
        if "no_website" in must and cand.get("website"):
            return {"skip": "has a website"}
        if cand.get("website"):
            try:
                bundle = extract_website_bundle(cand["website"])
            except Exception as exc:
                # A refusal (403) still proves the site exists. Anything else with no contact details is a dead end.
                if not (cand["phones"] or cand["emails"]) and "client error" not in str(exc).lower():
                    return {"skip": "website unreachable"}

        own = normalize_domain(bundle["final_url"]) if bundle else (cand.get("normalized_domain") or "")
        emails = clean_emails([*cand["emails"], *(bundle or {}).get("emails", [])], own)
        phones = clean_phones([*cand["phones"], *(bundle or {}).get("phones", [])])
        if _blocked(spec, cand["company_name"], cand.get("search_snippet"), (bundle or {}).get("title")):
            return {"skip": "on your exclude list", "judged": True}
        # Hunter may still find the missing email, so do not give up on it yet.
        hopeful = bool(own and bundle and hunter.ready())
        if ("email" in must and not emails and not hopeful) or ("phone" in must and not phones) or \
           ("website" in must and not cand.get("website")):
            return {"skip": "missing contact details you require"}

        ai_error = result = None
        if bundle and llm.available():
            try:
                result = analyze(spec, cand, bundle)
            except llm.LLMError as exc:
                ai_error = str(exc)
        if result is None:
            result = analyze_basic(spec, cand, bundle)
        if not result["is_match"] or not result["location_ok"]:
            return {"skip": result["fit_reason"] or "not a match", "judged": True}

        emails = clean_emails([*emails, *result.get("emails", [])], own)
        phones = clean_phones([*phones, *result.get("phones", [])])
        contacts = {"emails": emails, "phones": phones, "social": {**cand["social"], **(bundle or {}).get("social", {})},
                    "contact_page_url": ((bundle or {}).get("technical") or {}).get("contact_page_url")}
        if cand.get("source") == "meta_ads":
            n = cand.get("ads", 0)
            result["buying_signals"] = [{"signal_type": "advertising", "confidence": "high", "description":
                                         f"Running {n} ads on Facebook or Instagram right now" if n > 1 else
                                         "Running an ad on Facebook or Instagram right now"}, *result["buying_signals"]]
            result["ability_to_pay_indicators"] = ["Already pays for advertising", *result["ability_to_pay_indicators"]]
        score = calculate_prospect_score(result, contacts)
        # Without AI, only a clear keyword match is worth saving.
        if result["level"] == "basic" and spec.topics() and score["opportunity_fit"] < 12:
            return {"skip": "not a clear match", "judged": True}
        people, hunter_error = [{**p, "rank": hunter.rank(p["title"]), "source": "website"} for p in result.get("people", [])], None
        # Each lookup costs a credit, so only good leads get one.
        if hopeful and score["total_score"] >= (30 if "email" in must and not emails else max(45, min(65, spec.min_score))):
            try:
                found = hunter.find_people(own, people)
                people = found["people"] or people
                contacts["emails"] = _owner_first(people, clean_emails([*emails, *found["emails"], *(p["email"] for p in people if p.get("email"))], own))
                score = calculate_prospect_score(result, contacts)
            except search.SearchError as exc:
                hunter_error = str(exc)
        if "email" in must and not contacts["emails"]:
            return {"skip": "missing contact details you require"}
        return {"cand": cand, "bundle": bundle, "research": result, "contacts": contacts, "score": score,
                "people": people, "ai_error": ai_error, "hunter_error": hunter_error}
    except Exception as exc:
        logger.exception("qualifying %s failed", cand.get("website"))
        return {"skip": f"error: {type(exc).__name__}"}


def save_company(db: Session, run_id: int | None, r: dict, company: Company | None = None) -> Company:
    cand, bundle, res, contacts, score = r["cand"], r["bundle"], r["research"], r["contacts"], r["score"]
    if company is None:
        company = Company(discovery_run_id=run_id, pipeline_stage="new",
                          name=(res.get("name") or cand["company_name"])[:255],
                          normalized_domain=cand.get("normalized_domain") or None,
                          source=cand.get("source"), source_ref=cand.get("source_ref") or None)
        db.add(company)
    website = bundle["final_url"] if bundle else cand.get("website") or company.website
    company.website = website[:500] if website else None
    company.industry = (res.get("industry") or cand.get("target_industry") or company.industry or "")[:150] or None
    company.country = (res.get("country") or cand.get("target_country") or company.country or "")[:100] or None
    company.city = (res.get("city") or cand.get("city") or company.city or "")[:150] or None
    company.location = ", ".join(x for x in (company.city, company.country) if x)[:255] or None
    company.address = (cand.get("address") or company.address or "")[:500] or None
    company.business_model = res.get("business_model")
    company.company_size = res.get("company_size")
    company.business_summary = res.get("summary")
    company.services_offered = res.get("services")
    company.target_customers = res.get("target_customers")
    company.website_observations = res.get("observations")
    company.research_confidence = res.get("confidence")
    company.research_limitations = res.get("limitations")
    company.research_level = res.get("level")
    company.fit_reason = res.get("fit_reason")
    company.outreach_angle = res.get("outreach_angle")
    company.emails, company.phones = contacts["emails"], contacts["phones"]
    company.social_links = contacts["social"]
    company.contact_email = contacts["emails"][0][:255] if contacts["emails"] else company.contact_email
    company.contact_phone = contacts["phones"][0][:100] if contacts["phones"] else company.contact_phone
    company.website_status = "reachable" if bundle else ("unreachable" if cand.get("website") else "none")
    company.last_researched_at = utcnow()
    company.lead_score = score["total_score"]
    company.qualification_status = score["grade"]
    db.flush()

    link = bundle["final_url"] if bundle else (cand.get("discovered_url") or None)
    db.add(ResearchSource(company_id=company.id, discovery_run_id=run_id, source_type=cand.get("source"),
                          title=(cand.get("search_title") or company.name)[:500], source_url=cand.get("discovered_url") or link,
                          findings=json.dumps({"query": cand.get("search_query"), "snippet": cand.get("search_snippet")},
                                              ensure_ascii=False)))
    db.add(CompanyScore(company_id=company.id, discovery_run_id=run_id, total_score=score["total_score"],
                        grade=score["grade"], reasoning=score["reasoning"], **{k: score[k] for k in CATEGORIES}))
    seen = {d for (d,) in db.query(BuyingSignal.description).filter(BuyingSignal.company_id == company.id)}
    for s in res["buying_signals"]:
        if s["description"] not in seen:
            db.add(BuyingSignal(company_id=company.id, discovery_run_id=run_id, signal_type=s["signal_type"],
                                description=s["description"], evidence_url=link, confidence_label=s["confidence"],
                                confidence={"high": 0.9, "medium": 0.65, "low": 0.35}[s["confidence"]]))
    seen = {d for (d,) in db.query(CompanyOpportunity.problem_identified).filter(CompanyOpportunity.company_id == company.id)}
    for n in res["needs"]:
        if n["problem"] not in seen:
            db.add(CompanyOpportunity(company_id=company.id, discovery_run_id=run_id, service_type="need",
                                      problem_identified=n["problem"], proposed_solution=n.get("solution"),
                                      evidence_url=n.get("evidence_url") or link, evidence_summary=n.get("evidence"),
                                      priority=n.get("priority", "medium")))
    save_people(db, company, r.get("people") or [])
    db.flush()
    if contacts["emails"] and not db.query(Lead.id).filter(Lead.company_id == company.id).first():
        db.add(Lead(company_id=company.id, full_name=f"{company.name} team"[:255], job_title="Public business contact",
                    email=contacts["emails"][0][:255], phone=contacts["phones"][0][:50] if contacts["phones"] else None,
                    source=cand.get("source"), status="new"))
    db.commit()
    return company


def _find_demand(db: Session, run: DiscoveryRun, spec: HuntSpec, plan: planner.Plan, feed: Feed) -> int:
    place = spec.locations[0] if spec.locations else (spec.countries[0] if len(spec.countries) == 1 else "")
    posts: dict[str, dict] = {}
    feed.say("listener", f"Looking for people asking for {', '.join(plan.demand_terms[:3]) or 'what you sell'}")
    for term in plan.demand_terms[:4]:
        if _should_stop(run.id):
            break
        found, errors = sources_demand.find_posts(term, place)
        posts.update({p["url"]: p for p in found})
        for e in errors:
            feed.say("listener", f"{e} did not answer, skipping it", "warn", once=f"demand:{e}")
    urls, old = list(posts), set()
    for i in range(0, len(urls), 400):
        old |= {u for (u,) in db.query(DemandPost.url).filter(DemandPost.url.in_(urls[i : i + 400]))}
    ranked = rank_posts(spec, [p for u, p in posts.items() if u not in old][:90])
    for p in ranked:
        when = p["posted_at"].replace(tzinfo=None) if p["posted_at"] else None
        db.add(DemandPost(**{**p, "posted_at": when}, discovery_run_id=run.id))
    db.commit()
    if ranked:
        feed.say("listener", f"{len(ranked)} people are asking for this right now", "success")
    return len(ranked)


def _totals(db: Session, run: DiscoveryRun) -> None:
    db.flush()
    q = db.query(func.count(Company.id)).filter(Company.discovery_run_id == run.id)
    run.companies_discovered = q.scalar()
    run.companies_qualified = q.filter(Company.lead_score >= (run.minimum_score or 0)).scalar()
    run.posts_found = db.query(func.count(DemandPost.id)).filter(DemandPost.discovery_run_id == run.id).scalar()


def _hunt_businesses(db: Session, run: DiscoveryRun, spec: HuntSpec, plan: planner.Plan, feed: Feed, best: list[str]) -> int:
    saved, dry = 0, 0
    used, known = set(run.queries_executed or []), Known(db)
    with ThreadPoolExecutor(max_workers=WORKERS + 4, thread_name_prefix=f"hunt{run.id}") as pool:
        scout = Scout(spec, plan, used, known, feed, pool)
        for _ in range(MAX_ROUNDS):
            if saved >= spec.limit or _should_stop(run.id):
                break
            run.current_stage = "searching"
            db.commit()
            batch = scout.next_batch(min(40, max(8, (spec.limit - saved) * 2)))
            if not batch:
                dry += 1
                if scout.exhausted() and dry >= MAX_DRY_ROUNDS:
                    break
                continue
            dry = 0
            run.total_candidates += len(batch)
            run.current_stage = "qualifying"
            db.commit()

            pending: dict = {}
            while batch or pending:
                enough = saved >= spec.limit or _should_stop(run.id)
                if enough:
                    scout.leftover = batch + scout.leftover
                    batch = []
                    for f in [f for f in pending if f.cancel()]:
                        pending.pop(f)
                while batch and len(pending) < WORKERS:
                    c = batch.pop(0)
                    pending[pool.submit(qualify, spec, c)] = c
                if not pending:
                    break
                done, _pending = wait(pending, timeout=240, return_when=FIRST_COMPLETED)
                if not done:
                    logger.warning("hunt %s: gave up on %s slow candidates", run.id, len(pending))
                    break
                for f in done:
                    c = pending.pop(f)
                    r = f.result()
                    run.processed_candidates += 1
                    if r.get("ai_error"):
                        feed.say("analyst", f"AI unavailable, using basic scoring: {r['ai_error']}", "warn", once="ai")
                    if r.get("hunter_error"):
                        feed.say("analyst", f"Could not look up owners. {r['hunter_error']}", "warn", once="hunter")
                    if "skip" in r:
                        if r.get("judged"):
                            run.rejected_candidates += 1
                            feed.say("analyst", f"Passed on {c['company_name'][:60]}: {r['skip'][:140]}", "skip")
                        else:
                            run.failed_candidates += 1
                        continue
                    if saved >= spec.limit:
                        scout.leftover.append(c)
                        continue
                    try:
                        company = save_company(db, run.id, r)
                    except Exception:
                        db.rollback()
                        logger.exception("saving %s failed", c["company_name"])
                        run.failed_candidates += 1
                        continue
                    saved += 1
                    if r["score"]["total_score"] >= 65:
                        best.append(f"{company.name} ({r['score']['total_score']})")
                    boss = next((p["name"] for p in r.get("people") or [] if p["rank"] == 0), None)
                    contact = company.contact_email or company.contact_phone
                    feed.say("analyst", f"{company.name}: {r['score']['total_score']}/100" + (f", {boss}" if boss else "") + (f", {contact}" if contact else ""), "success")
                _totals(db, run)
                run.progress_percent = min(97, 5 + int(92 * saved / max(1, spec.limit)))
                db.commit()
        scout.release()
        run.queries_executed = list(used)[-MAX_USED:]
        db.commit()
    return saved


def process_discovery_run(db: Session, run_id: int) -> dict:
    run = db.get(DiscoveryRun, run_id)
    if not run:
        raise ValueError(f"Hunt {run_id} not found")
    spec = HuntSpec.from_campaign(run)
    feed = Feed(db, run_id)
    run.status, run.current_stage, run.progress_percent = "running", "planning", 2
    run.started_at, run.completed_at, run.error_message = utcnow(), None, None
    run.processed_candidates = run.total_candidates = run.failed_candidates = run.rejected_candidates = 0
    db.commit()

    saved = posts = 0
    notes: list[str] = []
    best: list[str] = []
    try:
        feed.say("strategist", f"Planning the hunt for {', '.join(spec.topics()[:3]) or 'your clients'}")
        plan = planner.make_plan(spec)
        where = ", ".join(p["place"] for p in plan.places[:4]) or "anywhere"
        more = f" and {len(plan.places) - 4} more places" if len(plan.places) > 4 else ""
        feed.say("strategist", f"Looking for {len(plan.topics)} kinds of client in {where}{more}")
        if not llm.available():
            feed.say("strategist", "No AI provider connected, so leads are scored by keywords only", "warn")
        if not search.configured():
            feed.say("strategist", "No web-search provider connected, using free sources only", "warn")

        if "demand" in spec.modes:
            run.current_stage = "listening"
            db.commit()
            try:
                posts = _find_demand(db, run, spec, plan, feed)
            except Exception as exc:
                db.rollback()
                logger.exception("demand search failed")
                notes.append(f"The search for live requests failed ({type(exc).__name__}).")
        if "businesses" in spec.modes and spec.topics():
            saved = _hunt_businesses(db, run, spec, plan, feed, best)

        _totals(db, run)
        if _quitting.is_set():
            db.commit()  # still marked running, so it resumes on the next start
            return {"campaign_id": run_id, "status": "running", "companies_discovered": saved, "posts_found": posts}

        stopped = run_id in _stop
        run.run_count = (run.run_count or 0) + 1
        run.completed_at, run.progress_percent = utcnow(), 100
        if saved + posts == 0 and not stopped:
            if not plan.places and not search.configured():
                notes.append("Add a city or country so the free map search knows where to look.")
            elif not search.configured():
                notes.append("Connect a web-search provider in Settings to search far beyond the free sources.")
            else:
                notes.append("Nothing new turned up. Try broader keywords or more places.")
        run.status = run.current_stage = "paused" if stopped else "completed"
        run.error_message = " ".join(notes) or None
        again = run.continuous and not stopped
        run.next_run_at = utcnow() + timedelta(minutes=max(15, run.interval_minutes or 60)) if again else None
        db.commit()
        feed.say("strategist", f"{'Stopped' if stopped else 'Done'}: {saved} new clients and {posts} live requests",
                 "info" if stopped else "success")
    except Exception as exc:
        db.rollback()
        run = db.get(DiscoveryRun, run_id)
        if run is None:
            return {"status": "deleted"}
        logger.exception("hunt %s failed", run_id)
        run.status = run.current_stage = "failed"
        run.error_message = f"{type(exc).__name__}: {exc}"[:500]
        run.completed_at = utcnow()
        # A 24/7 hunt keeps trying after a bad patch.
        run.next_run_at = utcnow() + timedelta(minutes=15) if run.continuous else None
        db.commit()
        feed.say("strategist", f"The hunt hit a problem: {run.error_message}", "error")
    feed.trim()
    if saved or posts:
        _notify(run, saved, posts, best)
    return {"campaign_id": run_id, "status": run.status, "companies_discovered": saved, "posts_found": posts}


def _notify(run: DiscoveryRun, saved: int, posts: int, best: list[str]) -> None:
    url = env_store.get("NOTIFY_WEBHOOK_URL")
    if not url.startswith("https://"):
        return
    text = f"ClientBean found {saved} new clients and {posts} live requests for \"{run.campaign_name}\"."
    if best:
        text += " Best: " + ", ".join(best[:5])
    try:
        httpx.post(url, json={"text": text, "content": text}, timeout=10)
    except httpx.HTTPError as exc:
        logger.warning("webhook failed: %s", type(exc).__name__)


def _worker(run_id: int) -> None:
    db = SessionLocal()
    try:
        process_discovery_run(db, run_id)
    except Exception:
        logger.exception("hunt worker %s crashed", run_id)
    finally:
        db.close()
        with _lock:
            _active.discard(run_id)
            _stop.discard(run_id)


def launch_campaign_background(db: Session, run_id: int) -> DiscoveryRun:
    run = db.get(DiscoveryRun, run_id)
    if not run:
        raise LookupError(f"Hunt {run_id} not found")
    with _lock:
        if run_id in _active:
            raise ValueError("This hunt is already running")
        _active.add(run_id)
    run.status, run.current_stage, run.progress_percent = "running", "queued", 1
    run.error_message = None
    db.commit()
    db.refresh(run)
    _hunts.submit(_worker, run_id)
    return run


def stop_run(db: Session, run_id: int) -> DiscoveryRun:
    run = db.get(DiscoveryRun, run_id)
    if not run:
        raise LookupError(f"Hunt {run_id} not found")
    with _lock:
        if run_id in _active:
            _stop.add(run_id)
            run.current_stage = "stopping"
        else:
            run.status = run.current_stage = "paused"
    run.next_run_at = None
    db.commit()
    return run


def shutdown() -> None:
    _quitting.set()
    deadline = time.monotonic() + 3
    while active_ids() and time.monotonic() < deadline:
        time.sleep(0.1)
