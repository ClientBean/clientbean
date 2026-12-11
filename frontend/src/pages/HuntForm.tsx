import { ArrowRight } from "lucide-react";
import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { api, useApi } from "../lib/api";
import { COUNTRIES } from "../lib/countries";
import { go } from "../lib/router";
import type { Hunt } from "../lib/types";
import { Head, Pill, Tags, Toggle, useRun } from "../ui";
import { PREFILL } from "./Home";

interface F {
  offer: string; audience: string; keywords: string[]; needs: string[]; countries: string[]; locations: string[]; exclude: string[];
  must: string[]; modes: string[]; limit: number; min: number; always: boolean; every: number; name: string;
}
const BLANK: F = { offer: "", audience: "", keywords: [], needs: [], countries: [], locations: [], exclude: [], must: [], modes: ["businesses", "demand"], limit: 100, min: 40, always: false, every: 180, name: "" };

const STARTERS: { name: string; offer: string; keywords: string[]; needs: string[] }[] = [
  { name: "Websites", offer: "Website design and development", keywords: ["restaurants", "dental clinics", "salons"], needs: ["no website or an outdated one"] },
  { name: "Marketing", offer: "Social media and ads management", keywords: ["gyms", "real estate agencies", "clinics"], needs: ["few customers online", "inactive social media"] },
  { name: "Bookkeeping", offer: "Bookkeeping and tax filing", keywords: ["restaurants", "retail shops", "construction companies"], needs: ["no in-house accountant"] },
  { name: "Cleaning", offer: "Commercial cleaning", keywords: ["offices", "gyms", "clinics", "schools"], needs: ["regular cleaning contract"] },
  { name: "Solar", offer: "Rooftop solar installation", keywords: ["factories", "warehouses", "hotels"], needs: ["high electricity bills", "large roof"] },
  { name: "Catering", offer: "Corporate and event catering", keywords: ["event planners", "coworking spaces", "wedding venues"], needs: ["recurring events"] },
  { name: "Photography", offer: "Business photography and video", keywords: ["hotels", "restaurants", "real estate agents"], needs: ["poor photos on their website"] },
  { name: "Packaging", offer: "Custom packaging supply", keywords: ["bakeries", "cosmetics brands", "online stores"], needs: ["branded packaging"] },
  { name: "Recruiting", offer: "Hiring and staffing", keywords: ["IT companies", "hospitals", "logistics companies"], needs: ["hiring now"] },
  { name: "IT support", offer: "Managed IT support", keywords: ["law firms", "accounting firms", "clinics"], needs: ["no IT team"] },
  { name: "SEO", offer: "Search engine optimisation", keywords: ["dentists", "plumbers", "law firms"], needs: ["few reviews", "slow or outdated website"] },
  { name: "Video", offer: "Video editing for YouTube and social media", keywords: ["coaches", "podcasts", "real estate agencies"], needs: ["no recent videos"] },
  { name: "Writing", offer: "Copywriting and blog writing", keywords: ["software companies", "online stores", "clinics"], needs: ["blog not updated"] },
  { name: "Branding", offer: "Logo and brand design", keywords: ["cafes", "startups", "boutiques"], needs: ["opening a new branch", "dated logo"] },
  { name: "Translation", offer: "Translation", keywords: ["exporters", "hotels", "manufacturers"], needs: ["website in one language only"] },
  { name: "Interiors", offer: "Interior design", keywords: ["restaurants", "offices", "hotels"], needs: ["opening a new branch"] },
];
const ZONES: Record<string, string[]> = {
  "North America": ["United States", "Canada", "Mexico"],
  "UK and Ireland": ["United Kingdom", "Ireland"],
  "Western Europe": ["Germany", "France", "Netherlands", "Belgium", "Spain", "Italy", "Portugal", "Switzerland", "Austria"],
  "Nordics": ["Sweden", "Norway", "Denmark", "Finland", "Iceland"],
  "Gulf": ["United Arab Emirates", "Saudi Arabia", "Qatar", "Kuwait", "Bahrain", "Oman"],
  "South Asia": ["India", "Bangladesh", "Sri Lanka", "Nepal", "Pakistan"],
  "Southeast Asia": ["Singapore", "Malaysia", "Indonesia", "Thailand", "Vietnam", "Philippines"],
  "Australia and NZ": ["Australia", "New Zealand"],
  "Africa": ["South Africa", "Nigeria", "Kenya", "Ghana", "Egypt"],
  "Latin America": ["Brazil", "Argentina", "Chile", "Colombia", "Peru"],
};
const WHO = ["restaurants", "hotels", "clinics", "salons", "schools", "real estate agencies", "law firms", "online stores", "factories", "startups", "construction companies"];
const NEEDS = ["no website", "slow or outdated website", "no online booking", "hiring now", "opening a new branch", "few reviews", "weak social media", "recently funded"];
const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

export function HuntForm({ id }: { id?: number }) {
  const [f, setF] = useState<F>(BLANK);
  const set = (p: Partial<F>) => setF((x) => ({ ...x, ...p }));
  const { busy, run } = useRun();
  const { data: old } = useApi<Hunt>(id ? `/campaigns/${id}` : null);

  useEffect(() => {
    if (id) return;
    const saved = sessionStorage.getItem(PREFILL);
    if (!saved) return;
    const p = JSON.parse(saved);
    set({ name: p.name, offer: p.offer, audience: p.audience, keywords: p.keywords, needs: p.needs, countries: p.countries, locations: p.locations, exclude: p.exclude, must: p.must_have });
    return () => sessionStorage.removeItem(PREFILL);
  }, [id]);
  useEffect(() => {
    if (old) setF({
      name: old.campaign_name, offer: old.offer || "", audience: old.audience || "", keywords: [...(old.custom_keywords || []), ...(old.target_industries || [])],
      needs: old.client_needs || [], countries: old.target_countries || [], locations: old.target_locations || [], exclude: old.exclude_keywords || [],
      must: old.must_have || [], modes: old.hunt_modes?.length ? old.hunt_modes : BLANK.modes, limit: old.prospect_limit, min: old.minimum_score,
      always: Boolean(old.continuous), every: old.interval_minutes || 180,
    });
  }, [old]);

  const where = [...f.locations, ...f.countries];
  const ready = f.keywords.length > 0 || f.offer.trim() || f.audience.trim();
  const auto = `${f.keywords.slice(0, 2).join(", ") || f.offer || "Clients"}${where.length ? ` in ${where.slice(0, 2).join(", ")}` : ""}`.slice(0, 80);

  const save = (startNow: boolean) => run("save", async () => {
    const body = {
      campaign_name: (f.name.trim() || auto).padEnd(3, "."), offer: f.offer, audience: f.audience, custom_keywords: f.keywords, target_industries: [],
      client_needs: f.needs, target_countries: f.countries, target_locations: f.locations, exclude_keywords: f.exclude, must_have: f.must, hunt_modes: f.modes,
      prospect_limit: f.limit, minimum_score: f.min, continuous: f.always, interval_minutes: f.every,
    };
    let hunt = id;
    if (id) {
      await api.patch(`/campaigns/${id}`, body);
      if (startNow) await api.post(`/campaigns/${id}/run`);
    } else hunt = (await api.post<Hunt>("/campaigns", { ...body, start: startNow })).id;
    go(`/hunts/${hunt}`);
  });

  return (
    <div className="page">
      <Head title={id ? "Edit hunt" : "New hunt"} sub="Only the first two matter. Leave the rest empty to search wide." />
      <div className="builder">
        <div>
          <Section n={1} title="What do you sell?" >
            <textarea aria-label="What you sell" rows={2} value={f.offer} onChange={(e) => set({ offer: e.target.value })} placeholder="Anything: websites, catering, machine parts, legal advice…" maxLength={1000} />
            <div className="pills">{STARTERS.map((s) => <Pill key={s.name} on={f.offer === s.offer} set={() => set({ offer: s.offer, keywords: s.keywords, needs: s.needs })}>{s.name}</Pill>)}</div>
          </Section>
          <Section n={2} title="Who should it find?" hint="Type any kind of business or person, then press Enter. These are the words it searches.">
            <Tags label="Who to find" value={f.keywords} set={(keywords) => set({ keywords })} placeholder="wedding venues, organic farms, yacht clubs…" suggest={WHO} />
            <textarea aria-label="Ideal client" rows={2} value={f.audience} onChange={(e) => set({ audience: e.target.value })} placeholder="Optional: describe the ideal one. Family-run, 5 to 50 people, more than one branch…" maxLength={1000} />
          </Section>
          <Section n={3} title="Where?" hint="Cities and areas are searched first. Leave empty for the whole world.">
            <Tags label="Cities or areas" value={f.locations} set={(locations) => set({ locations })} placeholder="City, district or region: Pune, Brooklyn, Bavaria…" />
            <Tags label="Countries" value={f.countries} set={(countries) => set({ countries })} placeholder="Countries" options={COUNTRIES} />
            <div className="pills">{Object.entries(ZONES).map(([zone, list]) => {
              const on = list.every((c) => f.countries.includes(c));
              return <Pill key={zone} on={on} set={() => set({ countries: on ? f.countries.filter((c) => !list.includes(c)) : [...new Set([...f.countries, ...list])].slice(0, 60) })}>{zone}</Pill>;
            })}</div>
          </Section>
          <Section n={4} title="What should they need?" hint="Leads that show these signs score higher.">
            <Tags label="Client needs" value={f.needs} set={(needs) => set({ needs })} placeholder="Anything: still uses paper menus, hiring drivers…" suggest={NEEDS} />
          </Section>
          <Section n={5} title="Keep only">
            <div className="pills">
              {([["email", "Has email"], ["phone", "Has phone"], ["website", "Has a website"], ["no_website", "Has no website"]] as const).map(([k, name]) => (
                <Pill key={k} on={f.must.includes(k)} set={() => set({ must: toggle(f.must.filter((m) => !(k === "website" && m === "no_website") && !(k === "no_website" && m === "website")), k) })}>{name}</Pill>
              ))}
            </div>
            <Tags label="Words to avoid" value={f.exclude} set={(exclude) => set({ exclude })} placeholder="Skip anything that mentions…" />
          </Section>
        </div>

        <aside className="brief panel">
          <h2>{f.name || auto}</h2>
          <p className="brief-text">Find up to <b>{f.limit}</b> {f.keywords.length ? <b>{f.keywords.join(", ")}</b> : "clients"} {where.length ? <>in <b>{where.length > 5 ? `${where.slice(0, 4).join(", ")} and ${where.length - 4} more` : where.join(", ")}</b></> : "anywhere"}{f.needs.length > 0 && <> that need <b>{f.needs.join(", ")}</b></>}.</p>
          <label className="slider"><span>How many leads<b>{f.limit}</b></span><input type="range" min={10} max={500} step={10} value={Math.min(500, f.limit)} onChange={(e) => set({ limit: +e.target.value })} /></label>
          <label className="slider"><span>Good match from<b>{f.min}</b></span><input type="range" min={0} max={90} step={5} value={f.min} onChange={(e) => set({ min: +e.target.value })} /></label>
          <Toggle label="Find businesses" hint="Web search and maps" on={f.modes.includes("businesses")} set={() => f.modes.length > 1 || !f.modes.includes("businesses") ? set({ modes: toggle(f.modes, "businesses") }) : undefined} />
          <Toggle label="Find live requests" hint="Posts from people asking for help now" on={f.modes.includes("demand")} set={() => f.modes.length > 1 || !f.modes.includes("demand") ? set({ modes: toggle(f.modes, "demand") }) : undefined} />
          <Toggle label="Keep hunting 24/7" hint="Looks for new ones again and again" on={f.always} set={(always) => set({ always })} />
          {f.always && <label className="field"><span>Look again</span><select value={f.every} onChange={(e) => set({ every: +e.target.value })}>
            {[...new Set([30, 60, 180, 360, 720, 1440, f.every])].sort((a, b) => a - b).map((m) => <option key={m} value={m}>{m < 60 ? `every ${m} minutes` : m === 60 ? "every hour" : m === 1440 ? "once a day" : `every ${+(m / 60).toFixed(1)} hours`}</option>)}</select></label>}
          <label className="field"><span>Name</span><input value={f.name} placeholder={auto} maxLength={200} onChange={(e) => set({ name: e.target.value })} /></label>
          <button className="btn primary wide" disabled={!ready || Boolean(busy)} onClick={() => save(true)}>{busy ? "Starting…" : "Start hunting"}<ArrowRight size={17} /></button>
          <button className="btn quiet wide" disabled={!ready || Boolean(busy)} onClick={() => save(false)}>Save for later</button>
          {!ready && <small className="muted">Fill in 1 or 2 to start.</small>}
        </aside>
      </div>
    </div>
  );
}

function Section({ n, title, hint, children }: { n: number; title: string; hint?: string; children: ReactNode }) {
  return <section className="step"><i>{n}</i><div><h2>{title}</h2>{hint && <p>{hint}</p>}<div className="stack">{children}</div></div></section>;
}
