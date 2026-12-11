import { ArrowRight, KeyRound, Search as SearchIcon, Sprout } from "lucide-react";
import { useState } from "react";
import { Feed } from "../Feed";
import { api, useApi } from "../lib/api";
import { go } from "../lib/router";
import type { FollowUp, Overview, Sys } from "../lib/types";
import { Contours, Link, Score, useRun } from "../ui";

const IDEAS = [
  "Dental clinics in Pune that need a website",
  "Hotels in Dubai that need linen supply",
  "Small law firms in Texas that need bookkeeping",
  "Cafes in Melbourne without a website",
];

export const PREFILL = "clientbean_prefill";

export function Home({ sys }: { sys: Sys | null }) {
  const { data: o } = useApi<Overview>("/dashboard/overview", 6000);
  const { data: due } = useApi<FollowUp[]>("/outreach/followups", 60000);
  const [text, setText] = useState("");
  const { busy, run } = useRun();
  const start = (t: string) => run("parse", async () => {
    sessionStorage.setItem(PREFILL, JSON.stringify(await api.post("/campaigns/parse", { text: t })));
    go("/hunts/new");
  });
  return (
    <div className="page">
      <section className="hero">
        <Contours seed={1.4} rings={14} />
        <h1>Who do you want as a client?</h1>
        <form onSubmit={(e) => { e.preventDefault(); if (text.trim().length > 2) start(text); }}>
          <input aria-label="Describe the clients you want" value={text} onChange={(e) => setText(e.target.value)} placeholder="Restaurants in Lisbon that need better photos" maxLength={1000} />
          <button className="btn primary" disabled={Boolean(busy)}>{busy ? "Reading…" : "Hunt"}<ArrowRight size={17} /></button>
        </form>
        <div className="ideas">{IDEAS.map((i) => <button key={i} onClick={() => start(i)}>{i}</button>)}<Link to="/hunts/new">More ready-made hunts</Link></div>
      </section>

      {due && due.length > 0 && <section className="nudges"><Link className="nudge" to="/outreach"><Sprout size={19} /><span><b>{due.length === 1 ? "1 person has not replied yet" : `${due.length} people have not replied yet`}</b><small>A short follow-up often gets the answer. Nothing is sent until you press send.</small></span><ArrowRight size={17} /></Link></section>}

      {sys && (!sys.ai_ready || !sys.search_ready) && (
        <section className="nudges">
          {!sys.search_ready && <Link className="nudge" to="/settings?tab=search"><SearchIcon size={19} /><span><b>Connect web search for far more leads</b><small>Right now only maps and public forums are searched. Tavily and Serper have free plans.</small></span><ArrowRight size={17} /></Link>}
          {!sys.ai_ready && <Link className="nudge" to="/settings?tab=ai"><KeyRound size={19} /><span><b>Connect an AI to judge each lead</b><small>It reads their website, explains the fit and writes your first email. Gemini and Groq are free to start.</small></span><ArrowRight size={17} /></Link>}
        </section>
      )}

      <section className="stats">
        <Stat to="/leads" n={o?.total_companies} label="Leads found" sub={`${o?.new_today ?? 0} today`} />
        <Stat to="/leads?min=65" n={o?.qualified_prospects} label="Strong matches" sub="score 65 or more" />
        <Stat to="/leads?has=contact" n={o?.with_contact} label="Ready to contact" sub="have email or phone" />
        <Stat to="/requests" n={o?.demand_posts} label="Open requests" sub="people asking right now" />
      </section>

      <div className="cols">
        <section className="panel">
          <div className="panel-head"><h2>Best leads to contact next</h2><Link to="/leads">All leads</Link></div>
          {o?.top_leads.length ? <ul className="rows">{o.top_leads.map((l) => (
            <li key={l.id}><Link to={`/leads?open=${l.id}`}><Score value={l.lead_score} /><span><b>{l.name}</b><small>{[l.location, l.contact_email || l.contact_phone].filter(Boolean).join(" · ")}</small></span><ArrowRight size={15} /></Link></li>
          ))}</ul> : <p className="muted pad">Your first hunt will fill this in.</p>}
        </section>
        <section className="panel">
          <div className="panel-head"><h2>Agents at work</h2>{sys?.running ? <span className="live">live</span> : null}</div>
          <Feed />
        </section>
      </div>
      <section className="panel"><div className="panel-head"><h2>New leads per day</h2><span className="muted">last 14 days</span></div><Bars data={o?.daily || []} /></section>
    </div>
  );
}

function Stat({ n, label, sub, to }: { n?: number; label: string; sub: string; to: string }) {
  return <Link to={to} className="stat"><span>{label}</span><b>{n === undefined ? "–" : n.toLocaleString()}</b><small>{sub}</small></Link>;
}

function Bars({ data }: { data: { day: string; count: number }[] }) {
  const max = Math.max(1, ...data.map((d) => d.count));
  const name = (d: string) => new Date(d + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
  return (
    <div className="bars" role="img" aria-label={`New leads per day: ${data.map((d) => `${name(d.day)} ${d.count}`).join(", ")}`}>
      {data.map((d, i) => (
        <div key={d.day} className="bar" data-tip={`${name(d.day)}: ${d.count} ${d.count === 1 ? "lead" : "leads"}`}>
          {d.count > 0 && (d.count === max || i === data.length - 1) && <em>{d.count}</em>}
          <i style={{ height: `${(d.count / max) * 100}%` }} /><small>{i % 2 === data.length % 2 ? "" : name(d.day)}</small>
        </div>
      ))}
    </div>
  );
}
