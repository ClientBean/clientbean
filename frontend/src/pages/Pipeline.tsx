import { useState } from "react";
import { api, query, useApi } from "../lib/api";
import { STAGE_NAME, STAGES } from "../lib/types";
import type { Lead, Stage } from "../lib/types";
import { Head, Link, Score, useRun } from "../ui";
import { LeadDrawer } from "./Leads";

export function Pipeline() {
  const [drag, setDrag] = useState<Lead | null>(null);
  const [turn, setTurn] = useState(0);
  const [open, setOpen] = useState<number | null>(null);
  const { run } = useRun();
  const move = (l: Lead, stage: Stage) => run("move", async () => { await api.patch(`/companies/${l.id}`, { pipeline_stage: stage }); setTurn((t) => t + 1); });
  return (
    <div className="page full">
      <Head title="Pipeline" sub="Drag a lead as the conversation moves on." />
      <div className="board">{STAGES.map((s) => <Column key={s} stage={s} turn={turn} drag={drag} setDrag={setDrag} drop={(l) => move(l, s)} open={setOpen} />)}</div>
      {open && <LeadDrawer key={open} id={open} close={() => setOpen(null)} changed={() => setTurn((t) => t + 1)} />}
    </div>
  );
}

function Column({ stage, turn, drag, setDrag, drop, open }: { stage: Stage; turn: number; drag: Lead | null; setDrag: (l: Lead | null) => void; drop: (l: Lead) => void; open: (id: number) => void }) {
  // The turn changes the address, which reloads every column after a move.
  const { data } = useApi<{ total: number; prospects: Lead[] }>(`/companies/prospects${query({ stage, limit: 40, t: turn })}`);
  const [over, setOver] = useState(false);
  return (
    <section className={`column ${over && drag ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={() => { setOver(false); if (drag && drag.pipeline_stage !== stage) drop(drag); setDrag(null); }}>
      <h2>{STAGE_NAME[stage]}<em>{data?.total ?? ""}</em></h2>
      {data?.prospects.map((l) => (
        <button key={l.id} className="card" draggable onDragStart={() => setDrag(l)} onDragEnd={() => setDrag(null)} onClick={() => open(l.id)}>
          <b>{l.starred && "★ "}{l.name}</b><small>{l.contact_email || l.contact_phone || l.location}</small><Score value={l.lead_score} />
        </button>
      ))}
      {data && data.total > 40 && <Link className="muted small" to={`/leads?stage=${stage}`}>See all {data.total}</Link>}
      {data && !data.total && <p className="muted small">Drop leads here</p>}
    </section>
  );
}
