import { AtSign, ChevronLeft, ChevronRight, Download, ExternalLink, Globe, Mail, MessageCircle, Phone, Gauge, RefreshCw, Star, ThumbsDown, ThumbsUp, Trash2, UserSearch } from "lucide-react";
import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { ago, api, host, query, safeUrl, useApi } from "../lib/api";
import { go, replace } from "../lib/router";
import { STAGE_NAME, STAGES } from "../lib/types";
import type { Hunt, Lead, LeadDetail, Stage } from "../lib/types";
import { Danger, Drawer, Empty, Head, Link, Pill, Score, useRun, useToast } from "../ui";

const PAGE = 50;
export const LANGUAGES = ["English", "Arabic", "Bengali", "Chinese", "Dutch", "French", "German", "Hindi", "Indonesian", "Italian", "Japanese", "Korean", "Marathi", "Polish", "Portuguese", "Punjabi", "Russian", "Spanish", "Swedish", "Tamil", "Telugu", "Thai", "Turkish", "Urdu", "Vietnamese"];

export function Leads({ params }: { params: URLSearchParams }) {
  const get = (k: string) => params.get(k) || "";
  const [search, setSearch] = useState(get("q"));
  const put = (k: string, v: string) => {
    const p = new URLSearchParams(location.search);
    if (v) p.set(k, v); else p.delete(k);
    replace(`/leads${p.size ? `?${p}` : ""}`);
  };
  useEffect(() => {
    const t = setTimeout(() => { if (search !== get("q")) put("q", search); }, 250);
    return () => clearTimeout(t);
  }, [search]);
  const { data: hunts } = useApi<{ campaigns: Hunt[] }>("/campaigns");
  const filters = {
    search: get("q"), sort: get("sort") || "score", has: get("has"), min_score: get("min"), stage: get("stage"),
    starred: get("star") === "1", campaign_id: get("hunt"),
  };
  const open = Number(get("open")) || null;
  const csv = useRun();
  return (
    <div className="page">
      <Head title="Leads" sub="Everyone the agents found, best match first.">
        <button className="btn" disabled={Boolean(csv.busy)} onClick={() => csv.run("csv", () => api.download(`/companies/export.csv${query(filters)}`, "clientbean-leads.csv"))}><Download size={16} />Export to spreadsheet</button>
      </Head>
      <div className="filters">
        <input type="search" aria-label="Search leads" placeholder="Search name, city, industry…" value={search} onChange={(e) => setSearch(e.target.value)} />
        <select aria-label="Sort" value={filters.sort} onChange={(e) => put("sort", e.target.value === "score" ? "" : e.target.value)}><option value="score">Best match</option><option value="newest">Newest</option><option value="name">Name</option></select>
        <select aria-label="Stage" value={filters.stage} onChange={(e) => put("stage", e.target.value)}><option value="">Any stage</option>{STAGES.map((s) => <option key={s} value={s}>{STAGE_NAME[s]}</option>)}</select>
        {hunts && hunts.campaigns.length > 1 && <select aria-label="Hunt" value={get("hunt")} onChange={(e) => put("hunt", e.target.value)}><option value="">All hunts</option>{hunts.campaigns.map((h) => <option key={h.id} value={h.id}>{h.campaign_name}</option>)}</select>}
        <Pill on={filters.min_score === "65"} set={() => put("min", filters.min_score === "65" ? "" : "65")}>Strong</Pill>
        {([["contact", "Contactable"], ["email", "Email"], ["phone", "Phone"], ["no_website", "No website"], ["disliked", "Thumbs down"]] as const).map(([k, n]) => <Pill key={k} on={filters.has === k} set={() => put("has", filters.has === k ? "" : k)}>{n}</Pill>)}
        <Pill on={filters.starred} set={() => put("star", filters.starred ? "" : "1")}>Starred</Pill>
      </div>
      <LeadTable filters={filters} openId={open} setOpen={(id) => put("open", id ? String(id) : "")} every={8000} />
    </div>
  );
}

export function LeadTable({ filters, openId, setOpen, every = 0 }: { filters: Record<string, unknown>; openId: number | null; setOpen: (id: number | null) => void; every?: number }) {
  const key = query(filters);
  const [page, setPage] = useState(0);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  useEffect(() => { setPage(0); setPicked(new Set()); }, [key]);
  const { data, error, reload } = useApi<{ total: number; prospects: Lead[] }>(`/companies/prospects${query({ ...filters, skip: page * PAGE, limit: PAGE })}`, every);
  const { busy, run } = useRun();
  const rows = data?.prospects || [];
  const all = rows.length > 0 && rows.every((r) => picked.has(r.id));
  const bulk = (action: string, stage?: string) => run("bulk", async () => {
    await api.post("/companies/bulk", { ids: [...picked], action, stage });
    setPicked(new Set());
    await reload();
  }, "Done");
  const star = (l: Lead) => run("star", async () => { await api.patch(`/companies/${l.id}`, { starred: !l.starred }); await reload(); });

  return (
    <>
      {error && <p className="notice bad">{error}</p>}
      {data && !rows.length ? <Empty title="No leads here yet" action={<Link className="btn primary" to="/hunts/new">Start a hunt</Link>}>Start a hunt, or loosen the filters.</Empty> : data && (
        <div className="panel table-wrap"><table>
          <thead><tr><th className="check"><input type="checkbox" aria-label="Select all on this page" checked={all} onChange={() => setPicked(all ? new Set() : new Set(rows.map((r) => r.id)))} /></th><th>Match</th><th>Business</th><th>Contact</th><th className="wide-only">Why it fits</th><th>Stage</th><th /></tr></thead>
          <tbody>{rows.map((l) => (
            <tr key={l.id} className={picked.has(l.id) ? "picked" : ""} onClick={(e) => { if (!(e.target as HTMLElement).closest("a,button,input,select")) setOpen(l.id); }}>
              <td className="check"><input type="checkbox" aria-label={`Select ${l.name}`} checked={picked.has(l.id)} onChange={() => { const n = new Set(picked); if (!n.delete(l.id)) n.add(l.id); setPicked(n); }} /></td>
              <td className="c-score"><Score value={l.lead_score} /></td>
              <td className="c-name"><button className="name" onClick={() => setOpen(l.id)}>{l.name}</button><small>{[l.industry, l.location].filter(Boolean).join(" · ")}</small></td>
              <td className="contact">{l.contact_email && <a href={`mailto:${l.contact_email}`}><AtSign size={13} />{l.contact_email}</a>}{l.contact_phone && <a href={`tel:${l.contact_phone.replace(/[^+\d]/g, "")}`}><Phone size={13} />{l.contact_phone}</a>}{safeUrl(l.website) ? <a href={safeUrl(l.website)} target="_blank" rel="noreferrer"><Globe size={13} />{host(l.website)}</a> : <small>No website</small>}</td>
              <td className="wide-only why">{l.fit_reason}</td>
              <td className="c-stage"><select className={`stage ${l.pipeline_stage}`} aria-label={`Stage of ${l.name}`} value={l.pipeline_stage || "new"} onChange={(e) => run("stage", async () => { await api.patch(`/companies/${l.id}`, { pipeline_stage: e.target.value }); await reload(); })}>{STAGES.map((s) => <option key={s} value={s}>{STAGE_NAME[s]}</option>)}</select></td>
              <td className="c-star"><button className={`icon star ${l.starred ? "on" : ""}`} aria-label={l.starred ? "Remove star" : "Star"} aria-pressed={Boolean(l.starred)} onClick={() => star(l)}><Star size={16} /></button></td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
      {data && data.total > PAGE && <div className="pager"><button className="btn" disabled={!page} onClick={() => setPage(page - 1)}><ChevronLeft size={16} />Back</button><span>{page * PAGE + 1}–{Math.min(data.total, (page + 1) * PAGE)} of {data.total}</span><button className="btn" disabled={(page + 1) * PAGE >= data.total} onClick={() => setPage(page + 1)}>Next<ChevronRight size={16} /></button></div>}
      {picked.size > 0 && (
        <div className="bulk"><b>{picked.size} selected</b>
          <select aria-label="Move to stage" value="" disabled={Boolean(busy)} onChange={(e) => bulk("stage", e.target.value)}><option value="" disabled>Move to…</option>{STAGES.map((s) => <option key={s} value={s}>{STAGE_NAME[s]}</option>)}</select>
          <button className="btn" onClick={() => bulk("star")}><Star size={15} />Star</button>
          <button className="btn" onClick={() => run("csv", () => api.download(`/companies/export.csv?ids=${[...picked].join(",")}`, "clientbean-leads.csv"))}><Download size={15} />Export</button>
          <Danger icon={<Trash2 size={15} />} label="Delete" confirm={`Delete ${picked.size}?`} act={() => bulk("delete")} />
          <button className="btn quiet" onClick={() => setPicked(new Set())}>Cancel</button>
        </div>
      )}
      {openId && <LeadDrawer key={openId} id={openId} close={() => setOpen(null)} changed={reload} />}
    </>
  );
}

interface Cat { label: string; score: number; max: number; reasons?: string[] }
const isCat = (x: unknown): x is Cat => Boolean(x && typeof x === "object" && "max" in x && "label" in x);

export function LeadDrawer({ id, close, changed }: { id: number; close: () => void; changed: () => void }) {
  const { data: l, error, reload } = useApi<LeadDetail>(`/companies/${id}`);
  const { busy, run } = useRun();
  const say = useToast();
  const [notes, setNotes] = useState<string | null>(null);
  const [language, setLanguage] = useState("");
  const patch = (b: object) => run("save", async () => { await api.patch(`/companies/${id}`, b); await reload(); changed(); });
  if (!l) return <Drawer close={close} label="Lead">{error ? <p className="notice bad">{error}</p> : <p className="muted">Loading…</p>}</Drawer>;
  const cats = Object.values(l.latest_score?.reasoning || {}).filter(isCat);
  const people = l.leads.filter((p) => p.source === "hunter" || p.source === "website").sort((a, b) => Number(b.priority === "high") - Number(a.priority === "high"));
  const emails = [...new Set([l.contact_email, ...(l.emails || [])].filter(Boolean))] as string[];
  const phones = [...new Set([l.contact_phone, ...(l.phones || [])].filter(Boolean))] as string[];
  return (
    <Drawer close={close} label={l.name}>
      <div className="lead-top"><Score value={l.lead_score} /><h2>{l.name}</h2><p className="muted">{[l.industry, l.address || l.location].filter(Boolean).join(" · ")}</p></div>
      <div className="row wrap">
        <button className="btn primary" disabled={Boolean(busy)} onClick={() => run("draft", async () => { const d = await api.post<{ id: number }>("/outreach/drafts/generate", { company_id: id, language: language || undefined }); go(`/outreach?id=${d.id}`); })}><Mail size={16} />{busy === "draft" ? "Writing…" : "Write an email"}</button>
        <select aria-label="Language of the email" value={language} onChange={(e) => setLanguage(e.target.value)}><option value="">In their language</option>{LANGUAGES.map((x) => <option key={x}>{x}</option>)}</select>
        <select className={`stage ${l.pipeline_stage}`} aria-label="Stage" value={l.pipeline_stage || "new"} onChange={(e) => patch({ pipeline_stage: e.target.value as Stage })}>{STAGES.map((s) => <option key={s} value={s}>{STAGE_NAME[s]}</option>)}</select>
        <button className={`icon star ${l.starred ? "on" : ""}`} aria-label="Star" aria-pressed={Boolean(l.starred)} onClick={() => patch({ starred: !l.starred })}><Star size={17} /></button>
        <button className={`icon thumb ${l.taste === 1 ? "on" : ""}`} aria-label="More like this" title="More like this" aria-pressed={l.taste === 1} onClick={() => patch({ taste: l.taste === 1 ? 0 : 1 })}><ThumbsUp size={17} /></button>
        <button className={`icon thumb down ${l.taste === -1 ? "on" : ""}`} aria-label="Not for me" title="Not for me" aria-pressed={l.taste === -1} onClick={() => patch({ taste: l.taste === -1 ? 0 : -1 })}><ThumbsDown size={17} /></button>
        {safeUrl(l.website) && <button className="btn" disabled={Boolean(busy)} onClick={() => run("site", async () => { await api.post(`/companies/${id}/site-check`); await reload(); })}><Gauge size={15} />{busy === "site" ? "Checking…" : "Check website"}</button>}
        {safeUrl(l.website) && <button className="btn" disabled={Boolean(busy)} onClick={() => run("again", async () => { await api.post(`/research/company/${id}`); await reload(); changed(); }, "Checked again")}><RefreshCw size={15} className={busy === "again" ? "spin" : ""} />Check again</button>}
        {safeUrl(l.website) && <button className="btn" disabled={Boolean(busy)} onClick={() => run("people", async () => {
          const r = await api.post<{ people: number }>(`/research/company/${id}/people`);
          await reload(); changed();
          say(r.people ? `Found ${r.people} ${r.people === 1 ? "person" : "people"}` : "Hunter knows no one at this business");
        })}><UserSearch size={15} />{busy === "people" ? "Looking…" : "Find owner"}</button>}
      </div>
      <div className="contacts">
        {emails.map((e) => <a key={e} href={`mailto:${e}`}><AtSign size={15} />{e}</a>)}
        {phones.map((p) => <span key={p}><a href={`tel:${p.replace(/[^+\d]/g, "")}`}><Phone size={15} />{p}</a>{p.trim().startsWith("+") && <a href={`https://wa.me/${p.replace(/\D/g, "")}`} target="_blank" rel="noreferrer" title="Message on WhatsApp"><MessageCircle size={15} />WhatsApp</a>}</span>)}
        {safeUrl(l.website) && <a href={safeUrl(l.website)} target="_blank" rel="noreferrer"><Globe size={15} />{host(l.website)}</a>}
        {Object.entries(l.social_links || {}).map(([n, u]) => safeUrl(u) && <a key={n} href={safeUrl(u)} target="_blank" rel="noreferrer"><ExternalLink size={15} />{n[0].toUpperCase() + n.slice(1)}</a>)}
        {!emails.length && !phones.length && !l.website && <span className="muted">No contact details were found.</span>}
      </div>
      {people.length > 0 && <Block title="People"><ul className="people">{people.map((p) => <li key={p.id}><b>{p.full_name}</b> {p.job_title}<span>{p.email && <a href={`mailto:${p.email}`}>{p.email}</a>}{p.phone && <a href={`tel:${p.phone.replace(/[^+\d]/g, "")}`}>{p.phone}</a>}{safeUrl(p.linkedin_url) && <a href={safeUrl(p.linkedin_url)} target="_blank" rel="noreferrer">LinkedIn</a>}</span></li>)}</ul></Block>}
      {l.fit_reason && <Block title="Why this one">{l.fit_reason}</Block>}
      {l.business_summary && l.business_summary !== l.fit_reason && <Block title="What they do">{l.business_summary}</Block>}
      {l.site_check && <Block title={`Their website: ${l.site_check.score}/100`}>
        <ul className="checks">{[...l.site_check.checks].sort((a, b) => Number(a.ok) - Number(b.ok)).map((c) => <li key={c.id} className={c.ok ? "ok" : ""}><b>{c.title}</b>{!c.ok && <small>{c.why}</small>}</li>)}</ul>
        <button className="btn" onClick={() => run("report", () => api.download(`/companies/${id}/site-check.html`, `website-check-${l.name.replace(/[^\p{L}\p{N}]+/gu, "-").slice(0, 40)}.html`))}><Download size={15} />Save report to send them</button>
        <small>Emails you write from now on will mention what is worth fixing.</small>
      </Block>}
      {l.outreach_angle && <Block title="How to open">{l.outreach_angle}</Block>}
      {l.opportunities.length > 0 && <Block title="What they need"><ul>{l.opportunities.map((o) => <li key={o.id}>{o.problem_identified || o.service_type}{o.proposed_solution && o.proposed_solution !== o.problem_identified && <small> You could offer: {o.proposed_solution}</small>}</li>)}</ul></Block>}
      {l.buying_signals.length > 0 && <Block title="Signs they are buying"><ul>{l.buying_signals.map((s) => <li key={s.id}>{s.description}{safeUrl(s.evidence_url) && <> <a href={safeUrl(s.evidence_url)} target="_blank" rel="noreferrer">source</a></>}</li>)}</ul></Block>}
      {cats.length > 0 && <Block title="How it scored"><div className="cats">{cats.map((c) => <div key={c.label}><span>{c.label}<b>{c.score}/{c.max}</b></span><i><u style={{ width: `${(c.score / c.max) * 100}%` }} /></i>{c.reasons && c.reasons.length > 0 && <small>{c.reasons.join(". ")}</small>}</div>)}</div></Block>}
      <Block title="Your notes"><textarea aria-label="Notes" rows={3} value={notes ?? l.notes ?? ""} placeholder="Called Tuesday, wants a quote…" onChange={(e) => setNotes(e.target.value)} onBlur={() => notes !== null && notes !== (l.notes || "") && patch({ notes })} /></Block>
      <p className="muted small">Found {ago(l.created_at)}{l.source ? ` through ${l.source}` : ""}</p>
    </Drawer>
  );
}

function Block({ title, children }: { title: string; children: ReactNode }) {
  return <section className="block"><h3>{title}</h3><div>{children}</div></section>;
}
