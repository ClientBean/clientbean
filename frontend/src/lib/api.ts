import { useCallback, useEffect, useRef, useState } from "react";

const KEY = "clientbean_token";
export const token = {
  get: () => localStorage.getItem(KEY),
  set: (t: string) => localStorage.setItem(KEY, t),
  clear: () => localStorage.removeItem(KEY),
};

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const t = token.get();
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: { ...(t ? { Authorization: `Bearer ${t}` } : {}), ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("ClientBean is not answering. Run clientbean in your terminal.", 0);
  }
  if (!res.ok) {
    let detail = `Something went wrong (${res.status})`;
    try {
      const d = (await res.json()).detail;
      detail = Array.isArray(d) ? d.map((x) => x.msg).join(", ") : d || detail;
    } catch { /* not JSON */ }
    if (res.status === 401 && t) {
      token.clear();
      window.dispatchEvent(new Event("signed-out"));
    }
    throw new ApiError(detail, res.status);
  }
  return res;
}

async function json<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await send(method, path, body);
  const text = await res.text();
  return (text ? JSON.parse(text) : null) as T;
}

export const api = {
  get: <T>(p: string) => json<T>("GET", p),
  post: <T>(p: string, b: unknown = {}) => json<T>("POST", p, b),
  put: <T>(p: string, b: unknown) => json<T>("PUT", p, b),
  patch: <T>(p: string, b: unknown) => json<T>("PATCH", p, b),
  del: <T>(p: string) => json<T>("DELETE", p),
  async download(path: string, name: string) {
    const blob = await (await send("GET", path)).blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  },
};

/** Load something, and keep it fresh when `every` is set. Keeps old data on screen while reloading. */
export function useApi<T>(path: string | null, every = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const current = useRef(path);
  current.current = path;
  const reload = useCallback(async () => {
    if (!path) return;
    try {
      const d = await api.get<T>(path);
      if (current.current === path) { setData(d); setError(""); }
    } catch (e) {
      if (current.current === path) setError((e as Error).message);
    }
  }, [path]);
  useEffect(() => {
    reload();
    if (!every) return;
    const t = setInterval(() => { if (!document.hidden) reload(); }, every);
    return () => clearInterval(t);
  }, [reload, every]);
  return { data, error, reload, setData };
}

export function query(params: Record<string, unknown>) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "" && v !== false) q.set(k, String(v));
  const s = q.toString();
  return s ? `?${s}` : "";
}

// Times arrive as UTC without a zone.
export const when = (s?: string | null) => (s ? new Date(/Z|[+-]\d\d:\d\d$/.test(s) ? s : s + "Z") : null);
export function ago(s?: string | null) {
  const d = when(s);
  if (!d) return "";
  const m = Math.round((Date.now() - d.getTime()) / 60000);
  if (m < 0) return m > -60 ? `in ${-m} min` : `in ${Math.round(-m / 60)} h`;
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  if (m < 1440) return `${Math.round(m / 60)} h ago`;
  if (m < 43200) return `${Math.round(m / 1440)} d ago`;
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

/** Addresses come from public web pages, so only ever link to real web addresses. */
export const safeUrl = (u?: string | null) => (u && /^https?:\/\//i.test(u) ? u : undefined);
export const host = (u?: string | null) => (u || "").replace(/^https?:\/\/(www\.)?/i, "").replace(/\/.*$/, "");
