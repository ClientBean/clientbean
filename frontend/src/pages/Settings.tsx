import { Check, ExternalLink } from "lucide-react";
import { useEffect, useState } from "react";
import { api, safeUrl, token, useApi } from "../lib/api";
import { replace } from "../lib/router";
import type { Provider, Providers } from "../lib/types";
import { LANGUAGES } from "./Leads";
import { Danger, Drawer, Field, Head, Pill, Toggle, useRun } from "../ui";

const TABS = [["ai", "AI"], ["search", "Lead sources"], ["you", "You"], ["email", "Email"], ["alerts", "Alerts"], ["account", "Account"]];

export function Settings({ tab }: { tab: string }) {
  const { data, setData, error } = useApi<Providers>("/providers");
  return (
    <div className="page">
      <Head title="Settings" />
      <div className="tabs" role="tablist">{TABS.map(([k, n]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => replace(`/settings?tab=${k}`)}>{n}</button>)}</div>
      {error && <p className="notice bad">{error}</p>}
      {data && tab === "ai" && <List key="ai" kind="llm" items={data.llm} update={setData} intro="Pick whichever you already use. Connect more than one and ClientBean falls back to the next if the first fails or hits its limit." />}
      {data && tab === "search" && <List key="search" kind="search" items={data.search} update={setData} intro="Every hunt uses all of these on its own once connected. Web search engines take turns, so each free plan lasts longer." />}
      {tab === "you" && <You />}
      {data && tab === "email" && <Email p={data} update={setData} />}
      {data && tab === "alerts" && <Alerts p={data} update={setData} />}
      {tab === "account" && <Account />}
    </div>
  );
}

function List({ kind, items, update, intro }: { kind: "llm" | "search"; items: Provider[]; update: (p: Providers) => void; intro: string }) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const shown = items.filter((p) => `${p.name} ${p.tag || ""} ${p.group || ""}`.toLowerCase().includes(q.toLowerCase()));
  const groupOf = (p: Provider) => (p.connected ? "Connected" : p.group || "Available");
  const groups = [...new Set(shown.map(groupOf))].sort((a, b) => Number(b === "Connected") - Number(a === "Connected"));
  const item = items.find((p) => p.id === open);
  return (
    <>
      <p className="muted intro">{intro}</p>
      {items.length > 10 && <input type="search" className="narrow" aria-label="Find a provider" placeholder={`Search ${items.length} providers`} value={q} onChange={(e) => setQ(e.target.value)} />}
      {groups.map((g) => <section key={g}><h2 className="gap">{g}</h2><div className="providers">{shown.filter((p) => groupOf(p) === g).map((p) => (
        <button key={p.id} className={`provider ${p.connected ? "on" : ""}`} onClick={() => setOpen(p.id)}>
          <b>{p.name}</b><small>{p.error ? <span className="warn">{p.error}</span> : p.connected ? p.model || "Connected" : p.tag}</small>
          {p.connected && <em>{p.active ? (kind === "llm" ? "Main" : "First") : <Check size={14} />}</em>}
        </button>))}</div></section>)}
      {item && <Connect key={item.id} kind={kind} p={item} update={update} close={() => setOpen(null)} />}
    </>
  );
}

function Connect({ kind, p, update, close }: { kind: "llm" | "search"; p: Provider; update: (p: Providers) => void; close: () => void }) {
  const [key, setKey] = useState("");
  const [model, setModel] = useState(p.model || "");
  const [base, setBase] = useState(p.base_url || "");
  const [use, setUse] = useState(p.active);
  const [models, setModels] = useState<string[]>([]);
  const [works, setWorks] = useState(false);
  const { busy, run } = useRun();
  const path = `/providers/${kind}/${p.id}`;
  useEffect(() => {
    if (kind === "llm" && p.connected) api.get<{ models: string[] }>(`${path}/models`).then((r) => setModels(r.models)).catch(() => {});
  }, [p.connected]);
  const save = () => run("save", async () => {
    setWorks(false);
    const body: Record<string, unknown> = { key: key || undefined };
    if (kind === "llm") { body.model = model; body.use = use; if (p.local || p.needs_base_url) body.base_url = base; }
    else body.use = use !== p.active;
    update(await api.put<Providers>(path, body));
    setKey("");
    try { await api.post(`${path}/test`); setWorks(true); }
    finally { update(await api.get<Providers>("/providers")); }
  }, "Connected and working");
  return (
    <Drawer close={close} label={p.name}>
      <h2>{p.name}</h2>
      {p.tag && <p className="muted">{p.tag}</p>}
      <form className="stack" onSubmit={(e) => { e.preventDefault(); save(); }}>
        {(p.local || p.needs_base_url) && <Field label="Address"><input value={base} onChange={(e) => setBase(e.target.value)} placeholder="https://example.com/v1" /></Field>}
        {(!p.local || p.needs_base_url) && <Field label={p.is_url ? "Server address" : "Key"} hint={p.connected && p.key_hint ? <>Saved: {p.key_hint}. Leave empty to keep it.</> : "Stored only on the machine that runs ClientBean."}>
          <input type={p.is_url ? "url" : "password"} autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={p.connected ? "••••••••" : "Paste it here"} />
        </Field>}
        {safeUrl(p.key_url) && <a href={safeUrl(p.key_url)} target="_blank" rel="noreferrer" className="row small"><ExternalLink size={14} />{p.local ? "Get it" : "Get a key"}</a>}
        {kind === "llm" && <Field label="Model" hint={models.length ? `${models.length} available. Click to see them.` : undefined}><input list="models" value={model} onChange={(e) => setModel(e.target.value)} /><datalist id="models">{models.map((m) => <option key={m} value={m} />)}</datalist></Field>}
        {(kind === "llm" || p.group === "Web search") && <Toggle label={kind === "llm" ? "Use this one first" : "Always use this one"} hint={kind === "llm" ? "The others become the backup" : "Off means they take turns"} on={use} set={setUse} />}
        {works && <p className="notice good"><Check size={15} /> Working</p>}
        {p.error && !works && <p className="notice bad">{p.error}</p>}
        <button className="btn primary wide" disabled={Boolean(busy)}>{busy ? "Testing…" : p.connected ? "Save and test" : "Connect"}</button>
      </form>
      {p.connected && <Danger label="Disconnect" confirm="Disconnect it?" act={() => run("del", async () => { update(await api.del<Providers>(path)); close(); }, "Disconnected")} />}
    </Drawer>
  );
}

function You() {
  const { data, setData } = useApi<Record<string, string | number | boolean>>("/settings");
  const { busy, run } = useRun();
  if (!data) return null;
  const set = (k: string, v: string | number | boolean) => setData({ ...data, [k]: v });
  return (
    <form className="panel form" onSubmit={(e) => { e.preventDefault(); run("save", () => api.put("/settings", data), "Saved"); }}>
      <p className="muted">Used to sign the emails it writes for you.</p>
      <Field label="Your name"><input value={String(data.sender_name || "")} onChange={(e) => set("sender_name", e.target.value)} /></Field>
      <Field label="Business name"><input value={String(data.sender_business || "")} onChange={(e) => set("sender_business", e.target.value)} /></Field>
      <Field label="What you offer"><textarea rows={3} value={String(data.sender_offer || "")} onChange={(e) => set("sender_offer", e.target.value)} placeholder="One or two lines on what you do and why people pick you" /></Field>
      <Field label="Most emails to send in a day" hint="Staying low keeps you out of spam folders."><input type="number" min={1} max={500} value={Number(data.daily_send_cap ?? 25)} onChange={(e) => set("daily_send_cap", +e.target.value)} /></Field>
      <Field label="Language of your emails"><select value={String(data.email_language || "")} onChange={(e) => set("email_language", e.target.value)}><option value="">Whatever each business speaks</option>{LANGUAGES.map((x) => <option key={x}>{x}</option>)}</select></Field>
      <Toggle label="Remind me to follow up" hint="When someone has not replied" on={data.followups_on !== false} set={(v) => set("followups_on", v)} />
      {data.followups_on !== false && <>
        <Field label="Days to wait"><input type="number" min={1} max={30} value={Number(data.followup_days ?? 4)} onChange={(e) => set("followup_days", +e.target.value)} /></Field>
        <Field label="Most follow-ups per person"><input type="number" min={1} max={5} value={Number(data.followup_max ?? 2)} onChange={(e) => set("followup_max", +e.target.value)} /></Field></>}
      <button className="btn primary" disabled={Boolean(busy)}>Save</button>
    </form>
  );
}

function Email({ p, update }: { p: Providers; update: (p: Providers) => void }) {
  const e0 = p.email;
  const [f, setF] = useState({ mode: e0.mode, host: e0.host || "", port: e0.port || 587, user: e0.user || "", password: "", from_email: e0.from_email || "", from_name: e0.from_name || "", resend_key: "" });
  const set = (x: Partial<typeof f>) => setF({ ...f, ...x });
  const { busy, run } = useRun();
  return (<>
    <form className="panel form" onSubmit={(e) => { e.preventDefault(); run("save", async () => update(await api.put<Providers>("/providers/email", { ...f, password: f.password || null, resend_key: f.resend_key || null })), "Saved"); }}>
      <p className="muted">Optional. Lets you send emails from here. Each one still waits for you to press send.</p>
      <div className="pills">
        <Pill on={f.mode === "none"} set={() => set({ mode: "none" })}>Off</Pill>
        <Pill on={f.mode === "smtp" && f.host === "smtp.gmail.com"} set={() => set({ mode: "smtp", host: "smtp.gmail.com", port: 587 })}>Gmail</Pill>
        <Pill on={f.mode === "smtp" && f.host === "smtp.office365.com"} set={() => set({ mode: "smtp", host: "smtp.office365.com", port: 587 })}>Outlook</Pill>
        <Pill on={f.mode === "smtp" && !["smtp.gmail.com", "smtp.office365.com"].includes(f.host)} set={() => set({ mode: "smtp", host: "" })}>Other (SMTP)</Pill>
        <Pill on={f.mode === "resend"} set={() => set({ mode: "resend" })}>Resend</Pill>
      </div>
      {f.mode !== "none" && <><Field label="Send from"><input type="email" required value={f.from_email} onChange={(e) => set({ from_email: e.target.value })} /></Field><Field label="Shown as"><input value={f.from_name} onChange={(e) => set({ from_name: e.target.value })} /></Field></>}
      {f.mode === "smtp" && <>
        <Field label="Server"><input required value={f.host} onChange={(e) => set({ host: e.target.value })} /></Field>
        <Field label="Port"><input type="number" value={f.port} onChange={(e) => set({ port: +e.target.value })} /></Field>
        <Field label="Username"><input value={f.user} onChange={(e) => set({ user: e.target.value })} placeholder="Usually your email address" /></Field>
        <Field label="Password" hint={f.host === "smtp.gmail.com" ? "Gmail needs an app password: Google Account, Security, App passwords." : e0.has_password ? "Saved. Leave empty to keep it." : undefined}><input type="password" autoComplete="new-password" value={f.password} onChange={(e) => set({ password: e.target.value })} /></Field></>}
      {f.mode === "resend" && <Field label="Resend key" hint={e0.has_resend_key ? "Saved. Leave empty to keep it." : undefined}><input type="password" autoComplete="off" value={f.resend_key} onChange={(e) => set({ resend_key: e.target.value })} /></Field>}
      <button className="btn primary" disabled={Boolean(busy)}>Save</button>
    </form>
    {e0.mode === "smtp" && <section className="panel form">
      <h2>Notice replies</h2>
      <p className="muted">Checks your inbox every 10 minutes and moves people who answered to Talking. It reads who wrote, the subject and the date. Never the message.</p>
      <Toggle label={busy === "inbox" ? "Connecting…" : "Watch for replies"} on={p.inbox.on} set={(on) => run("inbox", async () => update(await api.put<Providers>("/providers/inbox", { on })), on ? "Watching for replies" : "Turned off")} />
      {p.inbox.error && <p className="notice bad">{p.inbox.error}</p>}
    </section>}
  </>);
}

function Alerts({ p, update }: { p: Providers; update: (p: Providers) => void }) {
  const [url, setUrl] = useState("");
  const { run } = useRun();
  const save = (u: string) => run("save", async () => { update(await api.put<Providers>("/providers/notify", { webhook_url: u })); setUrl(""); }, u ? "Saved" : "Turned off");
  return (<>
    <Morning p={p} />
    <Telegram p={p} update={update} />
    <form className="panel form" onSubmit={(e) => { e.preventDefault(); save(url); }}>
      <h2>Discord or Slack</h2>
      <p className="muted">Get a message when a hunt finishes. Paste a Discord or Slack webhook address.</p>
      <Field label="Webhook address" hint={p.webhook_set ? "One is saved." : undefined}><input type="url" required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://discord.com/api/webhooks/…" /></Field>
      <div className="row"><button className="btn primary">Save</button>{p.webhook_set && <button type="button" className="btn quiet" onClick={() => save("")}>Turn off</button>}</div>
    </form>
  </>);
}

function Morning({ p }: { p: Providers }) {
  const { data, setData } = useApi<Record<string, string | number | boolean>>("/settings");
  const { busy, run } = useRun();
  if (!data) return null;
  const save = (x: object) => run("save", async () => setData(await api.put("/settings", { ...x, digest_offset: -new Date().getTimezoneOffset() })));
  const places = [p.telegram_set && "Telegram", p.webhook_set && "your webhook", data.digest_email && p.email.mode !== "none" && "email"].filter(Boolean);
  return (
    <section className="panel form">
      <h2>Morning message</h2>
      <p className="muted">Your 5 best new leads, replies and follow-ups, once a day. {places.length ? `Goes to ${places.join(" and ")}.` : "Connect Telegram below to get it on your phone."}</p>
      <Toggle label="Send it every morning" on={Boolean(data.digest_on)} set={(v) => save({ digest_on: v })} />
      {data.digest_on && <Field label="At" hint="ClientBean must be running then."><select value={Number(data.digest_hour)} onChange={(e) => save({ digest_hour: +e.target.value })}>{Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{`${h % 12 || 12} ${h < 12 ? "am" : "pm"}`}</option>)}</select></Field>}
      {p.email.mode !== "none" && <Toggle label="Email it to me too" hint={p.email.from_email} on={Boolean(data.digest_email)} set={(v) => save({ digest_email: v })} />}
      <button className="btn" disabled={Boolean(busy) || !places.length} onClick={() => run("test", () => api.post("/providers/morning/test"), "Sent")}>Send me one now</button>
    </section>
  );
}

function Telegram({ p, update }: { p: Providers; update: (p: Providers) => void }) {
  const [key, setKey] = useState("");
  const { busy, run } = useRun();
  const save = (t: string) => run("tg", async () => { update(await api.put<Providers>("/providers/telegram", { token: t.trim() })); setKey(""); }, t ? "Connected" : "Disconnected");
  return (
    <form className="panel form" onSubmit={(e) => { e.preventDefault(); save(key); }}>
      <h2>Telegram</h2>
      {p.telegram_set ? <><p className="notice good"><Check size={15} /> Connected</p><button type="button" className="btn quiet" onClick={() => save("")}>Disconnect</button></> : <>
        <ol className="muted steps"><li>In Telegram, open <a href="https://t.me/BotFather" target="_blank" rel="noreferrer">BotFather</a> and send <code>/newbot</code>.</li><li>Open your new bot and press Start.</li><li>Paste the token BotFather gave you.</li></ol>
        <Field label="Bot token"><input type="password" autoComplete="off" required value={key} onChange={(e) => setKey(e.target.value)} /></Field>
        <button className="btn primary" disabled={Boolean(busy)}>{busy ? "Connecting…" : "Connect"}</button></>}
    </form>
  );
}

function Account() {
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const { busy, run } = useRun();
  return (
    <form className="panel form" onSubmit={(e) => { e.preventDefault(); run("pw", async () => { await api.post("/auth/change-password", { current_password: a, new_password: b }); setA(""); setB(""); }, "Password changed"); }}>
      <p className="muted">Opened ClientBean from your terminal and never set a password? Run <code>clientbean password</code>.</p>
      <Field label="Current password"><input type="password" required autoComplete="current-password" value={a} onChange={(e) => setA(e.target.value)} /></Field>
      <Field label="New password" hint="8 characters or more"><input type="password" required minLength={8} autoComplete="new-password" value={b} onChange={(e) => setB(e.target.value)} /></Field>
      <div className="row"><button className="btn primary" disabled={Boolean(busy)}>Change password</button><button type="button" className="btn quiet" onClick={() => { token.clear(); dispatchEvent(new Event("signed-out")); }}>Sign out</button></div>
    </form>
  );
}
