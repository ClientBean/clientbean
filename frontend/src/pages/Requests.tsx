import { Bookmark, Check, ExternalLink, EyeOff } from "lucide-react";
import { useEffect, useState } from "react";
import { ago, api, query, safeUrl, useApi } from "../lib/api";
import type { Post } from "../lib/types";
import { Empty, Head, Link, Pill, Score, useRun } from "../ui";

export function Requests() {
  const [status, setStatus] = useState("");
  const [source, setSource] = useState("");
  const [search, setSearch] = useState("");
  const [limit, setLimit] = useState(50);
  useEffect(() => setLimit(50), [status, source, search]);
  const { data, reload } = useApi<{ total: number; sources: string[]; posts: Post[] }>(`/demand${query({ status, source, search, limit })}`, 15000);
  const { run } = useRun();
  const mark = (p: Post, s: string) => run("mark", async () => { await api.patch(`/demand/${p.id}`, { status: p.status === s ? "new" : s }); await reload(); });
  return (
    <div className="page">
      <Head title="Live requests" sub="People publicly asking for what you sell. Reply quickly, these go cold in days." />
      <div className="filters">
        <input type="search" aria-label="Search requests" placeholder="Search requests…" value={search} onChange={(e) => setSearch(e.target.value)} />
        <select aria-label="Source" value={source} onChange={(e) => setSource(e.target.value)}><option value="">Every source</option>{data?.sources.map((s) => <option key={s}>{s}</option>)}</select>
        {([["", "All"], ["new", "New"], ["saved", "Saved"], ["contacted", "Replied"], ["hidden", "Hidden"]] as const).map(([k, n]) => <Pill key={k} on={status === k} set={() => setStatus(k)}>{n}</Pill>)}
      </div>
      {data && !data.posts.length && <Empty title="No requests here" action={<Link className="btn primary" to="/hunts/new">Start a hunt</Link>}>Hunts with “Find live requests” switched on collect them.</Empty>}
      <div className="posts">{data?.posts.map((p) => (
        <article key={p.id} className="panel post">
          <Score value={p.match_score || 0} />
          <div>
            <h3>{safeUrl(p.url) ? <a href={safeUrl(p.url)} target="_blank" rel="noreferrer">{p.title || "Untitled"}</a> : p.title}</h3>
            <p className="meta">{[p.source, p.budget, p.location, ago(p.posted_at || p.created_at)].filter(Boolean).join(" · ")}</p>
            {p.body && <p className="body">{p.body}</p>}
            {p.match_reason && <p className="reason">{p.match_reason}</p>}
            <div className="row wrap">
              {safeUrl(p.url) && <a className="btn" href={safeUrl(p.url)} target="_blank" rel="noreferrer"><ExternalLink size={15} />Open and reply</a>}
              <button className={`btn quiet ${p.status === "contacted" ? "on" : ""}`} onClick={() => mark(p, "contacted")}><Check size={15} />Replied</button>
              <button className={`btn quiet ${p.status === "saved" ? "on" : ""}`} onClick={() => mark(p, "saved")}><Bookmark size={15} />{p.status === "saved" ? "Saved" : "Save"}</button>
              <button className="btn quiet" onClick={() => mark(p, "hidden")}><EyeOff size={15} />{p.status === "hidden" ? "Show again" : "Hide"}</button>
            </div>
          </div>
        </article>
      ))}</div>
      {data && data.total > limit && limit < 200 && <button className="btn wide" onClick={() => setLimit(200)}>Show more</button>}
    </div>
  );
}
