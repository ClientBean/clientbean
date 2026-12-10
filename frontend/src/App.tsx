import { Compass, Home as HomeIcon, KanbanSquare, Mail, Moon, Radio, Search, Settings as Cog, Sun, Users } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, token, useApi } from "./lib/api";
import { go, useLocation } from "./lib/router";
import type { Lead, Overview, Sys } from "./lib/types";
import { HuntForm } from "./pages/HuntForm";
import { Home } from "./pages/Home";
import { HuntPage, Hunts } from "./pages/Hunts";
import { Leads } from "./pages/Leads";
import { Outreach } from "./pages/Outreach";
import { Pipeline } from "./pages/Pipeline";
import { Requests } from "./pages/Requests";
import { Settings } from "./pages/Settings";
import { SignIn } from "./pages/SignIn";
import { Empty, Link, Mark, Toasts } from "./ui";

const NAV = [
  { to: "/", name: "Home", icon: HomeIcon },
  { to: "/hunts", name: "Hunts", icon: Compass },
  { to: "/leads", name: "Leads", icon: Users },
  { to: "/requests", name: "Requests", icon: Radio },
  { to: "/pipeline", name: "Pipeline", icon: KanbanSquare },
  { to: "/outreach", name: "Emails", icon: Mail },
  { to: "/settings", name: "Settings", icon: Cog },
];

function useTheme() {
  const [theme, set] = useState(() => localStorage.getItem("clientbean_theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
  useEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);
  return [theme, () => { const t = theme === "dark" ? "light" : "dark"; localStorage.setItem("clientbean_theme", t); set(t); }] as const;
}

export function App() {
  const [state, setState] = useState<"loading" | "in" | "out">("loading");
  useEffect(() => {
    const out = () => setState("out");
    addEventListener("signed-out", out);
    (async () => {
      const code = location.hash.match(/^#code=([\w-]+)/)?.[1];
      if (code) {
        history.replaceState(null, "", location.pathname + location.search);
        try { token.set((await api.post<{ access_token: string }>("/auth/exchange", { code })).access_token); } catch { /* fall through to the sign-in form */ }
      }
      if (!token.get()) return out();
      try { await api.get("/auth/me"); setState("in"); } catch { out(); }
    })();
    return () => removeEventListener("signed-out", out);
  }, []);
  useTheme();
  return <Toasts>{state === "in" ? <Shell /> : state === "out" ? <SignIn done={() => setState("in")} /> : null}</Toasts>;
}

function Shell() {
  const { path, params } = useLocation();
  const [theme, flip] = useTheme();
  const [finder, setFinder] = useState(false);
  const { data: sys, error } = useApi<Sys>("/system/status", 8000);
  const { data: o } = useApi<Overview>("/dashboard/overview", 20000);
  const counts: Record<string, number | undefined> = { "/leads": o?.total_companies, "/requests": o?.demand_posts, "/outreach": o?.pending_drafts || undefined };

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setFinder(true); }
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, []);

  const hunt = path.match(/^\/hunts\/(\d+)(\/edit)?$/);
  let page;
  if (path === "/") page = <Home sys={sys} />;
  else if (path === "/hunts") page = <Hunts />;
  else if (path === "/hunts/new") page = <HuntForm key="new" />;
  else if (hunt) page = hunt[2] ? <HuntForm key={hunt[1]} id={+hunt[1]} /> : <HuntPage key={hunt[1]} id={+hunt[1]} />;
  else if (path === "/leads") page = <Leads params={params} />;
  else if (path === "/requests") page = <Requests />;
  else if (path === "/pipeline") page = <Pipeline />;
  else if (path === "/outreach") page = <Outreach params={params} />;
  else if (path === "/settings") page = <Settings tab={params.get("tab") || "ai"} />;
  else page = <Empty title="Nothing here" action={<Link className="btn" to="/">Go home</Link>} />;

  return (
    <div className="shell">
      <aside>
        <Link to="/" className="brand"><Mark /><span>ClientBean</span></Link>
        <button className="finder-open" onClick={() => setFinder(true)} aria-label="Search"><Search size={16} /><span>Search</span><kbd>Ctrl K</kbd></button>
        <nav>
          {NAV.map(({ to, name, icon: Icon }) => {
            const on = to === "/" ? path === "/" : path.startsWith(to);
            return <Link key={to} to={to} className={on ? "on" : ""} aria-current={on ? "page" : undefined}><Icon size={18} /><span>{name}</span>{counts[to] ? <em>{counts[to]! > 9999 ? "9999+" : counts[to]}</em> : null}</Link>;
          })}
        </nav>
        <div className="side-foot">
          <div className="where"><i className={error ? "dot bad" : sys?.running ? "dot busy" : "dot"} />
            <span>{error ? "Not connected" : sys?.running ? `Hunting (${sys.running})` : "Ready"}<small>{sys ? (sys.runs_on === "cloud" ? "in the cloud, 24/7" : "on this computer") : ""}</small></span></div>
          <button className="icon" onClick={flip} aria-label={theme === "dark" ? "Use light colours" : "Use dark colours"}>{theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}</button>
        </div>
      </aside>
      <main key={path}>{page}</main>
      {finder && <Finder close={() => setFinder(false)} />}
    </div>
  );
}

function Finder({ close }: { close: () => void }) {
  const [q, setQ] = useState("");
  const [at, setAt] = useState(0);
  const [leads, setLeads] = useState<Lead[]>([]);
  const turn = useRef(0);
  useEffect(() => {
    const mine = ++turn.current;
    if (q.trim().length < 2) return setLeads([]);
    const t = setTimeout(async () => {
      try {
        const r = await api.get<{ prospects: Lead[] }>(`/companies/prospects?limit=6&search=${encodeURIComponent(q)}`);
        if (mine === turn.current) setLeads(r.prospects);
      } catch { /* shown elsewhere */ }
    }, 150);
    return () => clearTimeout(t);
  }, [q]);
  const pages = [...NAV.map((n) => ({ key: n.to, name: n.name, hint: "Page", to: n.to })), { key: "new", name: "New hunt", hint: "Action", to: "/hunts/new" }]
    .filter((p) => p.name.toLowerCase().includes(q.toLowerCase()));
  const items = [...leads.map((l) => ({ key: `l${l.id}`, name: l.name, hint: l.location || "Lead", to: `/leads?open=${l.id}` })), ...pages];
  const pick = (to: string) => { close(); go(to); };
  return (
    <div className="veil top" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div className="finder" role="dialog" aria-label="Search">
        <div className="row"><Search size={18} /><input autoFocus placeholder="Find a lead or a page" value={q} onChange={(e) => { setQ(e.target.value); setAt(0); }} onKeyDown={(e) => {
          if (e.key === "Escape") close();
          else if (e.key === "ArrowDown") { e.preventDefault(); setAt((a) => Math.min(a + 1, items.length - 1)); }
          else if (e.key === "ArrowUp") { e.preventDefault(); setAt((a) => Math.max(a - 1, 0)); }
          else if (e.key === "Enter" && items[at]) pick(items[at].to);
        }} /></div>
        <ul>{items.map((i, n) => <li key={i.key}><button className={n === at ? "on" : ""} onMouseEnter={() => setAt(n)} onClick={() => pick(i.to)}>{i.name}<small>{i.hint}</small></button></li>)}</ul>
        {!items.length && <p className="muted">Nothing found</p>}
      </div>
    </div>
  );
}
