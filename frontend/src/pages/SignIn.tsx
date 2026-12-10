import { useState } from "react";
import { api, token, useApi } from "../lib/api";
import { Contours, Field, Mark, useRun } from "../ui";

export function SignIn({ done }: { done: () => void }) {
  const { data, error } = useApi<{ needs_setup: boolean }>("/auth/status");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const { busy, run } = useRun();
  if (!data && !error) return null;
  const setup = Boolean(data?.needs_setup);
  return (
    <div className="signin">
      <Contours seed={2} rings={16} />
      <form className="panel" onSubmit={(e) => { e.preventDefault(); run("in", async () => {
        const r = await api.post<{ access_token: string }>(setup ? "/auth/setup" : "/auth/login", { username, password });
        token.set(r.access_token);
        done();
      }); }}>
        <div className="brand"><Mark /><span>ClientBean</span></div>
        <h1>{setup ? "Create your sign-in" : "Sign in"}</h1>
        <p className="muted">{setup ? "This protects your leads. It stays on this machine." : <>The quick way: type <code>clientbean</code> in your terminal and you are signed in.</>}</p>
        {error && <p className="warn">{error}</p>}
        <Field label="Username"><input required minLength={3} autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} /></Field>
        <Field label="Password" hint={setup ? "8 characters or more" : <>Forgot it? Run <code>clientbean password</code></>}><input required type="password" minLength={setup ? 8 : 1} autoComplete={setup ? "new-password" : "current-password"} value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        <button className="btn primary wide" disabled={Boolean(busy)}>{setup ? "Create and open" : "Sign in"}</button>
      </form>
    </div>
  );
}
