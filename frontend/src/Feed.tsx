import { useEffect, useRef, useState } from "react";
import { api, when } from "./lib/api";
import type { FeedEvent } from "./lib/types";

const AGENT: Record<string, string> = { strategist: "Strategist", scout: "Scout", analyst: "Analyst", listener: "Listener" };

/** The agents' live log. Pass a hunt id to follow just that one. */
export function Feed({ hunt, rows = 80 }: { hunt?: number; rows?: number }) {
  const [events, setEvents] = useState<FeedEvent[]>([]);
  const last = useRef(0);
  const box = useRef<HTMLOListElement>(null);
  const atEnd = useRef(true);
  useEffect(() => {
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    last.current = 0;
    setEvents([]);
    const tick = async () => {
      try {
        if (!document.hidden) {
          const fresh = await api.get<FeedEvent[]>(`${hunt ? `/campaigns/${hunt}` : "/campaigns"}/events?after=${last.current}`);
          if (!stop && fresh.length) {
            last.current = fresh[fresh.length - 1].id;
            setEvents((old) => [...old, ...fresh].slice(-rows));
          }
        }
      } catch { /* the status light shows this */ }
      if (!stop) timer = setTimeout(tick, 2000);
    };
    tick();
    return () => { stop = true; clearTimeout(timer); };
  }, [hunt, rows]);
  useEffect(() => { if (atEnd.current && box.current) box.current.scrollTop = box.current.scrollHeight; }, [events]);
  if (!events.length) return <p className="muted pad">When a hunt starts, you can watch the agents work here.</p>;
  return (
    <ol className="feed" ref={box} onScroll={(e) => { const b = e.currentTarget; atEnd.current = b.scrollHeight - b.scrollTop - b.clientHeight < 40; }}>
      {events.map((e) => (
        <li key={e.id} className={e.level}>
          <time>{when(e.created_at)?.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</time>
          <b>{AGENT[e.agent || ""] || e.agent}</b><span>{e.message}</span>
        </li>
      ))}
    </ol>
  );
}
