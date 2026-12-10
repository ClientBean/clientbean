import { Copy, Pencil, Play, Plus, RotateCw, Square, Trash2 } from "lucide-react";
import { useState } from "react";
import { Feed } from "../Feed";
import { ago, api, useApi } from "../lib/api";
import { go } from "../lib/router";
import type { Hunt } from "../lib/types";
import { Danger, Empty, Head, Link, useRun } from "../ui";
import { PREFILL } from "./Home";
import { LeadTable } from "./Leads";

const STAGE: Record<string, string> = { queued: "Waiting to start", planning: "Planning", listening: "Reading requests", searching: "Searching", qualifying: "Checking leads", stopping: "Stopping" };
const STATUS: Record<string, string> = { pending: "Not started", running: "Hunting", completed: "Done", paused: "Stopped", failed: "Failed" };

export function statusText(h: Hunt) {
  if (h.status === "running") return STAGE[h.current_stage || ""] || "Hunting";
  if (h.continuous && h.next_run_at) return `24/7, next ${ago(h.next_run_at)}`;
  return STATUS[h.status] || h.status;
}

export function Hunts() {
  const { data } = useApi<{ campaigns: Hunt[] }>("/campaigns", 4000);
  return (
    <div className="page">
      <Head title="Hunts" sub="Each hunt is one kind of client you are looking for."><Link className="btn primary" to="/hunts/new"><Plus size={17} />New hunt</Link></Head>
      {data && !data.campaigns.length && <Empty title="No hunts yet" action={<Link className="btn primary" to="/hunts/new">Start your first hunt</Link>}>Say who you want as a client and the agents go looking.</Empty>}
      <div className="hunts">{data?.campaigns.map((h) => (
        <Link key={h.id} to={`/hunts/${h.id}`} className="panel hunt">
          <span className={`status ${h.status}`}>{statusText(h)}</span>
          <h3>{h.campaign_name}</h3>
          <p className="muted">{[...(h.target_locations || []), ...(h.target_countries || [])].slice(0, 4).join(", ") || "Anywhere"}</p>
          {h.status === "running" && <div className="meter"><i style={{ width: `${Math.max(4, h.progress_percent || 0)}%` }} /></div>}
          <dl><div><dt>Leads</dt><dd>{h.companies_discovered || 0}</dd></div><div><dt>Good</dt><dd>{h.companies_qualified || 0}</dd></div><div><dt>Requests</dt><dd>{h.posts_found || 0}</dd></div></dl>
        </Link>
      ))}</div>
    </div>
  );
}

export function HuntPage({ id }: { id: number }) {
  const { data: h, error, reload } = useApi<Hunt>(`/campaigns/${id}`, 2500);
  const { busy, run } = useRun();
  const [open, setOpen] = useState<number | null>(null);
  if (error && !h) return <Empty title={error} action={<Link className="btn" to="/hunts">All hunts</Link>} />;
  if (!h) return null;
  const on = h.status === "running";
  return (
    <div className="page">
      <Head title={h.campaign_name} sub={<><span className={`status ${h.status}`}>{statusText(h)}</span> {[...(h.custom_keywords || []), ...(h.target_industries || [])].join(", ")}{(h.target_locations?.length || h.target_countries?.length) ? ` in ${[...(h.target_locations || []), ...(h.target_countries || [])].slice(0, 5).join(", ")}` : ""}</>}>
        {on ? <button className="btn" disabled={Boolean(busy) || h.current_stage === "stopping"} onClick={() => run("stop", async () => { await api.post(`/campaigns/${id}/stop`); reload(); })}><Square size={15} />Stop</button>
          : <button className="btn primary" disabled={Boolean(busy)} onClick={() => run("run", async () => { await api.post(`/campaigns/${id}/run`); reload(); })}>{h.run_count ? <RotateCw size={16} /> : <Play size={16} />}{h.run_count ? "Find more" : "Start"}</button>}
        {!on && h.continuous && h.next_run_at && <button className="btn" onClick={() => run("off", async () => { await api.post(`/campaigns/${id}/stop`); reload(); }, "24/7 is paused")}><Square size={15} />Pause 24/7</button>}
        {!on && <Link className="btn" to={`/hunts/${id}/edit`}><Pencil size={15} />Edit</Link>}
        <button className="btn" onClick={() => {
          sessionStorage.setItem(PREFILL, JSON.stringify({ name: `${h.campaign_name} copy`, offer: h.offer || "", audience: h.audience || "", keywords: [...(h.custom_keywords || []), ...(h.target_industries || [])], needs: h.client_needs || [], countries: h.target_countries || [], locations: h.target_locations || [], exclude: h.exclude_keywords || [], must_have: h.must_have || [] }));
          go("/hunts/new");
        }}><Copy size={15} />Copy</button>
        {!on && <Danger icon={<Trash2 size={15} />} label="Delete" confirm="Delete hunt, keep leads?" act={() => run("del", async () => { await api.del(`/campaigns/${id}`); go("/hunts"); }, "Hunt deleted. Its leads were kept.")} />}
      </Head>
      {h.error_message && <p className={h.status === "failed" ? "notice bad" : "notice"}>{h.error_message}</p>}
      {on && <div className="meter big"><i style={{ width: `${Math.max(3, h.progress_percent || 0)}%` }} /></div>}
      <section className="stats">
        <div className="stat"><span>Leads found</span><b>{h.companies_discovered || 0}</b><small>of {h.prospect_limit} wanted per run</small></div>
        <div className="stat"><span>Good matches</span><b>{h.companies_qualified || 0}</b><small>score {h.minimum_score} or more</small></div>
        <div className="stat"><span>Live requests</span><b>{h.posts_found || 0}</b><small><Link to="/requests">read them</Link></small></div>
        <div className="stat"><span>Filtered out</span><b>{h.rejected_candidates || 0}</b><small>did not fit your rules</small></div>
      </section>
      <section className="panel"><div className="panel-head"><h2>Agents</h2>{on && <span className="live">live</span>}</div><Feed hunt={id} rows={200} /></section>
      <section><h2 className="gap">Leads from this hunt</h2><LeadTable filters={{ campaign_id: id }} openId={open} setOpen={setOpen} every={on ? 4000 : 0} /></section>
    </div>
  );
}
