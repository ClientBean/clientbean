import { Check, X } from "lucide-react";
import { createContext, useContext, useEffect, useId, useMemo, useRef, useState } from "react";
import type { AnchorHTMLAttributes, ReactNode } from "react";
import { go } from "./lib/router";

export function Link({ to, ...rest }: { to: string } & AnchorHTMLAttributes<HTMLAnchorElement>) {
  return <a href={to} {...rest} onClick={(e) => {
    rest.onClick?.(e);
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.defaultPrevented) return;
    e.preventDefault();
    go(to);
  }} />;
}

/** Growth rings in the shape of a bean. Deterministic, so they never jump between renders. */
export function Contours({ seed = 1, rings = 11, className = "" }: { seed?: number; rings?: number; className?: string }) {
  const paths = useMemo(() => Array.from({ length: rings }, (_, i) => {
    const r = 26 + i * 30;
    const pts = Array.from({ length: 72 }, (_, k) => {
      const a = (k / 72) * Math.PI * 2;
      const dent = Math.atan2(Math.sin(a - 1.2 - seed * 0.3), Math.cos(a - 1.2 - seed * 0.3));
      const w = 1.06 - 0.36 * Math.exp(-dent * dent / 0.42) + 0.05 * Math.sin(a * 2 + seed + i * 0.09) + 0.03 * Math.sin(a * 3 - seed * 2);
      return `${(400 + Math.cos(a) * r * w * 1.5).toFixed(1)},${(220 + Math.sin(a) * r * w).toFixed(1)}`;
    });
    return `M${pts.join("L")}Z`;
  }), [seed, rings]);
  return (
    <svg className={`contours ${className}`} viewBox="0 0 800 440" preserveAspectRatio="xMidYMid slice" aria-hidden>
      {paths.map((d, i) => <path key={i} d={d} opacity={1 - i / (rings + 3)} strokeWidth={i % 4 === 0 ? 1.5 : 0.8} />)}
    </svg>
  );
}

export function Mark() {
  return <svg className="mark" viewBox="0 0 32 32" aria-hidden><g transform="rotate(-38 14.5 19.5)"><ellipse cx="14.5" cy="19.5" rx="7" ry="10.2" fill="#F2B21B"/><path d="M14.5 10c-3.2 3.6 3.2 6 0 9.5s-2.6 6 0 9.5" fill="none" stroke="#10231C" strokeWidth="1.9" strokeLinecap="round"/></g><path d="M20.6 12.6c.3-1.6.8-2.8 1.6-4" fill="none" stroke="#6FD39D" strokeWidth="1.8" strokeLinecap="round"/><path d="M22 9.2c-.3-4 2.4-6.4 6.6-6.4.2 4.2-2.4 6.7-6.6 6.4ZM21.4 9.4c-3.4.2-5.8-1.8-6-5.4 3.6 0 6 2 6 5.4Z" fill="#6FD39D"/></svg>;
}

export function Score({ value }: { value: number }) {
  const tone = value >= 65 ? "high" : value >= 45 ? "mid" : "low";
  return <span className={`score ${tone}`} title={`Match score ${value} of 100`}><b>{value}</b><i><u style={{ width: `${value}%` }} /></i></span>;
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="empty"><Contours seed={4} rings={6} /><Mark /><h3>{title}</h3>{children && <p>{children}</p>}{action}</div>;
}

export function Head({ title, sub, children }: { title: string; sub?: ReactNode; children?: ReactNode }) {
  return <header className="head"><div><h1>{title}</h1>{sub && <p>{sub}</p>}</div><div className="row">{children}</div></header>;
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>;
}

export function Toggle({ on, set, label, hint }: { on: boolean; set: (v: boolean) => void; label: string; hint?: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} className="toggle" onClick={() => set(!on)}>
      <i /><span><b>{label}</b>{hint && <small>{hint}</small>}</span>
    </button>
  );
}

export function Pill({ on, set, children }: { on: boolean; set: () => void; children: ReactNode }) {
  return <button type="button" className={`pill ${on ? "on" : ""}`} aria-pressed={on} onClick={set}>{on && <Check size={13} />}{children}</button>;
}

/** Type words, press Enter or comma. Pasting a list works too. */
export function Tags({ value, set, placeholder, options = [], suggest = [], label }: {
  value: string[]; set: (v: string[]) => void; placeholder?: string; options?: string[]; suggest?: string[]; label: string;
}) {
  const [text, setText] = useState("");
  const id = useId();
  const add = (raw: string) => {
    const next = [...value];
    for (const part of raw.split(/[,;\n]/).map((s) => s.trim().slice(0, 160)).filter(Boolean)) {
      const name = options.find((o) => o.toLowerCase() === part.toLowerCase()) || part;
      if (!next.some((v) => v.toLowerCase() === name.toLowerCase())) next.push(name);
    }
    set(next.slice(0, 60));
    setText("");
  };
  const left = suggest.filter((s) => !value.some((v) => v.toLowerCase() === s.toLowerCase()));
  return (
    <div>
      <div className="tags" onClick={(e) => (e.currentTarget.querySelector("input") as HTMLInputElement).focus()}>
        {value.map((v) => <span key={v} className="tag">{v}<button type="button" aria-label={`Remove ${v}`} onClick={() => set(value.filter((x) => x !== v))}><X size={12} /></button></span>)}
        <input aria-label={label} value={text} placeholder={value.length ? "" : placeholder} list={options.length ? id : undefined}
          onChange={(e) => {
            const v = e.target.value;
            if (/[,;]/.test(v) || (options.includes(v) && !(e.nativeEvent as InputEvent).inputType?.startsWith("insertText"))) add(v);
            else setText(v);
          }}
          onPaste={(e) => {
            const t = e.clipboardData.getData("text");
            if (/[,;\n]/.test(t)) { e.preventDefault(); add(t); }
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") { e.preventDefault(); if (text.trim()) add(text); }
            else if (e.key === "Backspace" && !text && value.length) set(value.slice(0, -1));
          }}
          onBlur={() => text.trim() && add(text)} />
        {options.length > 0 && <datalist id={id}>{options.map((o) => <option key={o} value={o} />)}</datalist>}
      </div>
      {left.length > 0 && <div className="suggest">{left.slice(0, 10).map((s) => <button type="button" key={s} onClick={() => add(s)}>+ {s}</button>)}</div>}
    </div>
  );
}

export function Drawer({ close, children, label }: { close: () => void; children: ReactNode; label: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const closing = useRef(close);
  closing.current = close;
  useEffect(() => {
    const back = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && closing.current();
    addEventListener("keydown", onKey);
    return () => { removeEventListener("keydown", onKey); back?.focus?.(); };
  }, []);
  return (
    <div className="veil" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div className="drawer" role="dialog" aria-modal="true" aria-label={label} tabIndex={-1} ref={ref}>
        <button className="icon drawer-x" onClick={close} aria-label="Close"><X size={18} /></button>
        {children}
      </div>
    </div>
  );
}

// Messages at the bottom of the screen, and a button helper that reports errors there.
type Say = (text: string, bad?: boolean) => void;
const ToastContext = createContext<Say>(() => {});
export const useToast = () => useContext(ToastContext);
export function Toasts({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<{ id: number; text: string; bad?: boolean }[]>([]);
  const say = useMemo<Say>(() => (text, bad) => {
    const id = Math.random();
    setItems((x) => [...x.slice(-2), { id, text, bad }]);
    setTimeout(() => setItems((x) => x.filter((i) => i.id !== id)), bad ? 8000 : 3500);
  }, []);
  return <ToastContext.Provider value={say}>{children}<div className="toasts" role="status">{items.map((t) => <div key={t.id} className={t.bad ? "bad" : ""}>{t.text}</div>)}</div></ToastContext.Provider>;
}

export function useRun() {
  const say = useToast();
  const [busy, setBusy] = useState("");
  const run = async (name: string, work: () => Promise<unknown>, done?: string) => {
    if (busy) return false;
    setBusy(name);
    try {
      await work();
      if (done) say(done);
      return true;
    } catch (e) {
      say((e as Error).message, true);
      return false;
    } finally {
      setBusy("");
    }
  };
  return { busy, run };
}

/** A button that asks once more before doing something that cannot be undone. */
export function Danger({ label, confirm, act, icon }: { label: string; confirm: string; act: () => void; icon?: ReactNode }) {
  const [sure, setSure] = useState(false);
  useEffect(() => {
    if (!sure) return;
    const t = setTimeout(() => setSure(false), 4000);
    return () => clearTimeout(t);
  }, [sure]);
  return <button className={sure ? "btn danger" : "btn quiet"} onClick={() => { if (sure) { setSure(false); act(); } else setSure(true); }}>{icon}{sure ? confirm : label}</button>;
}
