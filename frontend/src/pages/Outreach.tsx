import { Check, Copy, Mail, Send, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { ago, api, useApi } from "../lib/api";
import { replace } from "../lib/router";
import type { Draft, Providers } from "../lib/types";
import { Danger, Empty, Field, Head, Link, useRun, useToast } from "../ui";

const NAME: Record<string, string> = { draft: "To review", approved: "Ready to send", sent: "Sent", rejected: "Discarded" };

export function Outreach({ params }: { params: URLSearchParams }) {
  const { data: drafts, reload } = useApi<Draft[]>("/outreach/drafts?limit=200");
  const id = Number(params.get("id")) || drafts?.find((d) => d.status === "draft")?.id || drafts?.[0]?.id;
  const draft = drafts?.find((d) => d.id === id);
  return (
    <div className="page">
      <Head title="Emails" sub="Written from what the agents learned. Nothing is sent until you press send." />
      {drafts && !drafts.length ? <Empty title="No emails yet" action={<Link className="btn primary" to="/leads">Pick a lead</Link>}>Open a lead and choose “Write an email”.</Empty> : (
        <div className="mail">
          <ul className="panel rows">{drafts?.map((d) => <li key={d.id}><button className={d.id === id ? "on" : ""} onClick={() => replace(`/outreach?id=${d.id}`)}><span><b>{d.company_name || d.recipient_email}</b><small>{d.subject}</small></span><em className={`status ${d.status}`}>{NAME[d.status || ""] || d.status}</em></button></li>)}</ul>
          {draft && <Editor key={draft.id} draft={draft} reload={reload} />}
        </div>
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
  const canSend = p && p.email.mode !== "none";
  const send = () => run("send", async () => {
    if (changed) await save();
    if (changed || draft.status !== "approved") await api.post(`/outreach/drafts/${draft.id}/approve`);
    try { await api.post(`/outreach/drafts/${draft.id}/send`, { confirm_send: true }); } finally { await reload(); }
  }, "Sent");
  return (
    <section className="panel editor">
      <Field label="To"><input type="email" value={to} readOnly={!editable} onChange={(e) => setTo(e.target.value)} placeholder="No email found. Type one." /></Field>
      <Field label="Subject"><input value={subject} readOnly={!editable} onChange={(e) => setSubject(e.target.value)} /></Field>
      <Field label="Message"><textarea rows={14} value={body} readOnly={!editable} onChange={(e) => setBody(e.target.value)} /></Field>
      {draft.status === "sent" && <p className="notice good"><Check size={15} /> Sent {ago(draft.sent_at)}</p>}
      {editable && <div className="row wrap">
        {canSend ? <Confirm busy={Boolean(busy)} to={to} send={send} /> : <a className="btn primary" href={`mailto:${to}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`}><Mail size={16} />Open in my email app</a>}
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
