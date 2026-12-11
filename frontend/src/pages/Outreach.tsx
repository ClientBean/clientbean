import { BellOff, Check, CheckCheck, Copy, Mail, MessageCircle, Send, Sprout, Trash2, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { ago, api, useApi } from "../lib/api";
import { replace } from "../lib/router";
import type { Draft, FollowUp, Providers } from "../lib/types";
import { Danger, Empty, Field, Head, Link, useRun, useToast } from "../ui";

const NAME: Record<string, string> = { draft: "To review", approved: "Ready to send", sent: "Sent", rejected: "Discarded" };

export function Outreach({ params }: { params: URLSearchParams }) {
  const { data: drafts, reload } = useApi<Draft[]>("/outreach/drafts?limit=200");
  const id = Number(params.get("id")) || drafts?.find((d) => d.status === "draft")?.id || drafts?.[0]?.id;
  const draft = drafts?.find((d) => d.id === id);
  const { data: due, reload: reloadDue } = useApi<FollowUp[]>("/outreach/followups", 60000);
  const { busy, run } = useRun();
  const refresh = async () => { await Promise.all([reload(), reloadDue()]); };
  const follow = (f: FollowUp) => run(`f${f.draft_id}`, async () => {
    const d = await api.post<Draft>(`/outreach/drafts/${f.draft_id}/followup`);
    await refresh();
    replace(`/outreach?id=${d.id}`);
  });
  return (
    <div className="page">
      <Head title="Emails" sub="Written from what the agents learned. Nothing is sent until you press send." />
      {drafts && !drafts.length ? <Empty title="No emails yet" action={<Link className="btn primary" to="/leads">Pick a lead</Link>}>Open a lead and choose “Write an email”.</Empty> : (<>
        {due && due.length > 0 && <section className="panel followups">
          <div className="panel-head"><h2><Sprout size={17} />Time to follow up</h2><span className="muted">{due.length}</span></div>
          <ul className="rows">{due.map((f) => <li key={f.draft_id}><div><span><b>{f.company_name || f.recipient_email}</b><small>No reply for {f.days} days. {f.number === 1 ? "First" : `Number ${f.number}`} follow-up.</small></span>
            <button className="btn primary" disabled={Boolean(busy)} onClick={() => follow(f)}>{busy === `f${f.draft_id}` ? "Writing…" : "Write follow-up"}</button>
            <button className="btn quiet" disabled={Boolean(busy)} onClick={() => run("stop", async () => { await api.post(`/outreach/drafts/${f.draft_id}/no-followup`); await reloadDue(); }, "It will not ask again")}><BellOff size={15} />Skip</button></div></li>)}</ul>
        </section>}
        <div className="mail">
          <ul className="panel rows">{drafts?.map((d) => <li key={d.id}><button className={d.id === id ? "on" : ""} onClick={() => replace(`/outreach?id=${d.id}`)}><span><b>{d.company_name || d.recipient_email}</b><small>{d.subject}</small></span><em className={`status ${d.replied_at ? "completed" : d.status}`}>{d.replied_at ? "Replied" : NAME[d.status || ""] || d.status}</em></button></li>)}</ul>
          {draft && <Editor key={draft.id} draft={draft} reload={refresh} />}
        </div></>
      )}
    </div>
  );
}

function Editor({ draft, reload }: { draft: Draft; reload: () => Promise<void> }) {
  const [to, setTo] = useState(draft.recipient_email || "");
  const [subject, setSubject] = useState(draft.subject || "");
  const [body, setBody] = useState(draft.body || "");
  useEffect(() => { setTo(draft.recipient_email || ""); setSubject(draft.subject || ""); setBody(draft.body || ""); }, [draft.recipient_email, draft.subject, draft.body]);
  const { data: p } = useApi<Providers>("/providers");
  const { busy, run } = useRun();
  const say = useToast();
  const editable = draft.status === "draft" || draft.status === "approved";
  const changed = to !== (draft.recipient_email || "") || subject !== draft.subject || body !== draft.body;
  const save = () => api.patch(`/outreach/drafts/${draft.id}`, { subject, body, ...(to ? { recipient_email: to } : {}) });
  const [mail, setMail] = useState<{ status: string; reason: string } | null>(null);
  useEffect(() => {
    setMail(null);
    if (!editable || !/^\S+@\S+\.\S+$/.test(to)) return;
    let live = true;
    const t = setTimeout(() => api.get<{ status: string; reason: string }>(`/outreach/check-email?email=${encodeURIComponent(to)}`).then((r) => live && setMail(r)).catch(() => {}), 500);
    return () => { live = false; clearTimeout(t); };
  }, [to, editable]);
  const canSend = p && p.email.mode !== "none";
  const send = () => run("send", async () => {
    if (changed) await save();
    if (changed || draft.status !== "approved") await api.post(`/outreach/drafts/${draft.id}/approve`);
    try { await api.post(`/outreach/drafts/${draft.id}/send`, { confirm_send: true }); } finally { await reload(); }
  }, "Sent");
  return (
    <section className="panel editor">
      <Field label="To"><input type="email" value={to} readOnly={!editable} onChange={(e) => setTo(e.target.value)} placeholder="No email found. Type one." /></Field>
      {mail && mail.status !== "unknown" && <p className={`mailcheck ${mail.status}`}>{mail.status === "good" ? <CheckCheck size={15} /> : <TriangleAlert size={15} />}{mail.reason}</p>}
      <Field label="Subject"><input value={subject} readOnly={!editable} onChange={(e) => setSubject(e.target.value)} /></Field>
      <Field label="Message"><textarea rows={14} value={body} readOnly={!editable} onChange={(e) => setBody(e.target.value)} /></Field>
      {draft.translation && <details className="translation"><summary>Read it in English</summary><p>{draft.translation}</p>{body !== draft.body && <small>You changed the message, so this may be out of date.</small>}</details>}
      {draft.status === "sent" && <p className="notice good"><Check size={15} /> {draft.replied_at ? `They replied ${ago(draft.replied_at)}` : `Sent ${ago(draft.sent_at)}`}</p>}
      {draft.status === "sent" && !draft.replied_at && <div className="row wrap">
        <button className="btn" disabled={Boolean(busy)} onClick={() => run("replied", async () => { await api.post(`/outreach/drafts/${draft.id}/replied`); await reload(); }, "Moved to Talking")}><MessageCircle size={15} />They replied</button>
        {!draft.no_followup && <button className="btn quiet" disabled={Boolean(busy)} onClick={() => run("stop", async () => { await api.post(`/outreach/drafts/${draft.id}/no-followup`); await reload(); }, "It will not ask again")}><BellOff size={15} />No follow-ups</button>}
      </div>}
      {editable && <div className="row wrap">
        {canSend ? <Confirm busy={Boolean(busy)} to={to} send={send} /> : <a className="btn primary" href={`mailto:${to}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`}><Mail size={16} />Open in my email app</a>}
        {!canSend && <button className="btn" disabled={Boolean(busy)} onClick={() => run("mark", async () => { if (changed) await save(); await api.post(`/outreach/drafts/${draft.id}/mark-sent`); await reload(); }, "Marked as sent. You will be reminded to follow up.")}><CheckCheck size={15} />I sent it</button>}
        <button className="btn" disabled={!changed || Boolean(busy)} onClick={() => run("save", async () => { await save(); await reload(); }, "Saved")}>Save</button>
        <button className="btn quiet" onClick={() => navigator.clipboard.writeText(`${subject}\n\n${body}`).then(() => say("Copied"))}><Copy size={15} />Copy</button>
        <Danger icon={<Trash2 size={15} />} label="Discard" confirm="Discard it?" act={() => run("no", async () => { await api.post(`/outreach/drafts/${draft.id}/reject`, {}); await reload(); })} />
      </div>}
      {editable && p && !canSend && <p className="muted small">To send straight from here, <Link to="/settings?tab=email">connect your email</Link>.</p>}
    </section>
  );
}

function Confirm({ busy, to, send }: { busy: boolean; to: string; send: () => void }) {
  const [sure, setSure] = useState(false);
  useEffect(() => setSure(false), [to]);
  return sure
    ? <><button className="btn primary" disabled={busy} onClick={() => { setSure(false); send(); }}><Send size={16} />Yes, send to {to}</button><button className="btn quiet" onClick={() => setSure(false)}>Not yet</button></>
    : <button className="btn primary" disabled={busy || !to} onClick={() => setSure(true)}><Send size={16} />{busy ? "Sending…" : "Send"}</button>;
}
