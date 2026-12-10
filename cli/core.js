// The user's home folder, the Python engine, and talking to the local server.
import { spawn, spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const PKG = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const VERSION = JSON.parse(fs.readFileSync(path.join(PKG, "package.json"), "utf8")).version;
export const HOME = path.resolve(process.env.CLIENTBEAN_HOME || path.join(os.homedir(), ".clientbean"));
export const WIN = process.platform === "win32";
const ENV_FILE = path.join(HOME, ".env");
const STATE = path.join(HOME, "server.json");
const VENV = path.join(HOME, "venv");
export const LOG = path.join(HOME, "clientbean.log");
const FIRST_PORT = 4747;

export class UserError extends Error {}

// -------------------------------------------------------------- settings

export function readJson(file, fallback = null) {
  try {
    return JSON.parse(fs.readFileSync(file, "utf8"));
  } catch {
    return fallback;
  }
}

export function writePrivate(file, text) {
  fs.mkdirSync(HOME, { recursive: true, mode: 0o700 });
  fs.writeFileSync(file, text, { mode: 0o600 });
}

export function readEnv(file = ENV_FILE) {
  const env = {};
  if (!fs.existsSync(file)) return env;
  for (const line of fs.readFileSync(file, "utf8").split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Z][A-Z0-9_]*)\s*=(.*)$/);
    if (!m) continue;
    let v = m[2].trim();
    if (v.length > 1 && v.startsWith("'") && v.endsWith("'")) v = v.slice(1, -1).replace(/\\(['\\])/g, "$1");
    else if (v.length > 1 && v.startsWith('"') && v.endsWith('"')) v = v.slice(1, -1);
    env[m[1]] = v;
  }
  return env;
}

/** Create the secrets this install needs. Returns the token the command uses to talk to the server. */
export function ensureSecrets() {
  const env = readEnv();
  const add = ["JWT_SECRET_KEY", "OPENCLAW_BRIDGE_TOKEN"].filter((k) => !env[k]);
  if (add.length) {
    const before = fs.existsSync(ENV_FILE) ? fs.readFileSync(ENV_FILE, "utf8").replace(/\n*$/, "\n") : "# ClientBean settings and API keys. Keep this file private.\n";
    const lines = add.map((k) => `${k}=${(env[k] = crypto.randomBytes(32).toString("hex"))}`);
    writePrivate(ENV_FILE, before + lines.join("\n") + "\n");
  }
  return env.OPENCLAW_BRIDGE_TOKEN;
}

export const envFile = () => fs.readFileSync(ENV_FILE, "utf8");

// ---------------------------------------------------------------- python

export const venvPython = () => path.join(VENV, WIN ? "Scripts/python.exe" : "bin/python");

function findPython() {
  const tries = [["python3.13"], ["python3.12"], ["python3.11"], ["python3"], ["python"], ["py", "-3"]];
  for (const [cmd, ...args] of tries) {
    const r = spawnSync(cmd, [...args, "-c", "import sys; print(sys.executable if sys.version_info >= (3, 11) else '')"], {
      encoding: "utf8", windowsHide: true, timeout: 15000,
    });
    if (r.status === 0 && r.stdout.trim()) return r.stdout.trim();
  }
  return null;
}

const hasCommand = (cmd) => spawnSync(cmd, ["--version"], { windowsHide: true, timeout: 15000 }).status === 0;

function run(cmd, args, options = {}) {
  return new Promise((resolve, reject) => {
    const p = spawn(cmd, args, { windowsHide: true, ...options, stdio: ["ignore", "pipe", "pipe"] });
    let text = "";
    p.stdout.on("data", (d) => (text += d));
    p.stderr.on("data", (d) => (text += d));
    p.on("error", reject);
    p.on("close", (code) => (code === 0 ? resolve(text) : reject(new Error(text.trim().split("\n").slice(-6).join("\n") || `${cmd} exited with ${code}`))));
  });
}

const requirementsHash = () =>
  crypto.createHash("sha256").update(fs.readFileSync(path.join(PKG, "requirements.txt"))).digest("hex");
const MARKER = path.join(VENV, "clientbean-ready");

export const engineReady = () =>
  fs.existsSync(venvPython()) && fs.existsSync(MARKER) && fs.readFileSync(MARKER, "utf8") === requirementsHash();

/** Set up the private Python environment in ~/.clientbean/venv. */
export async function installEngine(progress = () => {}) {
  if (engineReady()) return;
  fs.mkdirSync(HOME, { recursive: true });
  const uv = hasCommand("uv");
  if (!fs.existsSync(venvPython()) || spawnSync(venvPython(), ["-V"], { windowsHide: true }).status !== 0) {
    progress("Preparing a private workspace");
    fs.rmSync(VENV, { recursive: true, force: true });
    const python = findPython();
    if (python) {
      try {
        if (uv) await run("uv", ["venv", "--quiet", "--python", python, VENV]);
        else await run(python, ["-m", "venv", VENV]);
      } catch (e) {
        fs.rmSync(VENV, { recursive: true, force: true });
        if (/ensurepip|python3-venv/.test(e.message)) throw new UserError("Python needs one more piece. Run:  sudo apt install python3-venv   and try again.");
        throw e;
      }
    } else if (uv) {
      progress("Downloading Python");
      await run("uv", ["venv", "--quiet", "--python", "3.12", VENV]);
    } else {
      const how = WIN ? "winget install Python.Python.3.12" : process.platform === "darwin" ? "brew install python@3.12" : "sudo apt install python3 python3-venv";
      throw new UserError(`ClientBean needs Python 3.11 or newer. Install it with:\n\n      ${how}\n\n  then open a new terminal and run  clientbean  again.`);
    }
  }
  progress("Installing the engine");
  const req = path.join(PKG, "requirements.txt");
  if (uv) await run("uv", ["pip", "install", "--quiet", "--python", venvPython(), "-r", req]);
  else await run(venvPython(), ["-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", req]);
  fs.writeFileSync(MARKER, requirementsHash());
}

// ---------------------------------------------------------------- server

/** Tokens for servers other than this computer's own, by address. */
export const tokens = new Map();

export async function api(base, method, route, body, { timeout = 120000, token = tokens.get(base) } = {}) {
  token ||= ensureSecrets();
  let res;
  try {
    res = await fetch(`${base}/api${route}`, {
      method,
      headers: { "X-OpenClaw-Token": token, ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(timeout),
    });
  } catch {
    throw new UserError("ClientBean did not answer. Check it with:  clientbean logs");
  }
  const text = await res.text();
  if (!res.ok) {
    let detail = text;
    try {
      const d = JSON.parse(text).detail;
      detail = Array.isArray(d) ? d.map((x) => x.msg).join(", ") : d;
    } catch {}
    const err = new UserError(detail || `HTTP ${res.status}`);
    err.status = res.status;
    throw err;
  }
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/** The health report if a ClientBean server that accepts our token is at this address. */
export async function health(base, token) {
  try {
    const res = await fetch(`${base}/api/health`, { signal: AbortSignal.timeout(2500) });
    const h = await res.json();
    if (h.app !== "clientbean") return null;
    await api(base, "GET", "/system/status", null, { timeout: 5000, token });
    return h;
  } catch {
    return null;
  }
}

const freePort = (port) =>
  new Promise((resolve) => {
    const s = net.createServer();
    s.once("error", () => resolve(false));
    s.listen(port, "127.0.0.1", () => s.close(() => resolve(true)));
  });

export async function pickPort(from) {
  for (let p = from; p < from + 40; p++) if (await freePort(p)) return p;
  throw new UserError("Could not find a free port.");
}

export async function localServer() {
  const s = readJson(STATE);
  if (!s) return null;
  const base = `http://127.0.0.1:${s.port}`;
  const h = await health(base);
  return h ? { base, ...s, version: h.version } : null;
}

const serverEnv = () => ({
  ...process.env, CLIENTBEAN_HOME: HOME, PYTHONPATH: PKG, PYTHONDONTWRITEBYTECODE: "1", PYTHONUTF8: "1",
});

export async function startServer() {
  const running = await localServer();
  if (running && running.version === VERSION) return running;
  if (running) await stopServer(); // updated since it was started

  ensureSecrets();
  const port = await pickPort(Number(process.env.CLIENTBEAN_PORT) || FIRST_PORT);
  if (fs.existsSync(LOG) && fs.statSync(LOG).size > 5e6) fs.renameSync(LOG, LOG + ".old");
  const log = fs.openSync(LOG, "a", 0o600);
  const child = spawn(venvPython(), ["-m", "app.server", "--port", String(port)], {
    cwd: HOME, env: serverEnv(), detached: true, windowsHide: true, stdio: ["ignore", log, log],
  });
  fs.closeSync(log);
  let died = false;
  child.on("exit", () => (died = true));
  child.on("error", () => (died = true));
  child.unref();
  writePrivate(STATE, JSON.stringify({ pid: child.pid, port }));

  const base = `http://127.0.0.1:${port}`;
  for (let i = 0; i < 150 && !died; i++) {
    if (await health(base)) return { base, port, pid: child.pid, version: VERSION };
    await new Promise((r) => setTimeout(r, 300));
  }
  const tail = fs.readFileSync(LOG, "utf8").trim().split("\n").slice(-8).join("\n  ");
  throw new UserError(`ClientBean could not start. The log says:\n\n  ${tail}\n`);
}

/** Run in the foreground, for service managers. */
export function serve(port) {
  ensureSecrets();
  writePrivate(STATE, JSON.stringify({ pid: process.pid, port }));
  const child = spawn(venvPython(), ["-m", "app.server", "--port", String(port)], { cwd: HOME, env: serverEnv(), stdio: "inherit" });
  for (const sig of ["SIGINT", "SIGTERM"]) process.on(sig, () => child.kill(sig));
  child.on("exit", (code) => process.exit(code ?? 0));
}

export async function stopServer() {
  const s = await localServer();
  if (!s) {
    fs.rmSync(STATE, { force: true });
    return false;
  }
  // localServer() has just confirmed this is our own server, so its pid is safe to stop.
  if (WIN) spawnSync("taskkill", ["/PID", String(s.pid), "/T", "/F"], { windowsHide: true });
  else {
    try {
      process.kill(s.pid, "SIGTERM");
    } catch {}
  }
  for (let i = 0; i < 40 && (await health(s.base)); i++) await new Promise((r) => setTimeout(r, 200));
  fs.rmSync(STATE, { force: true });
  return true;
}

// --------------------------------------------------------------- browser

export function openUrl(url) {
  if (process.env.CLIENTBEAN_NO_BROWSER) return;
  const [cmd, args] = WIN
    ? ["rundll32", ["url.dll,FileProtocolHandler", url]]
    : process.platform === "darwin" ? ["open", [url]] : ["xdg-open", [url]];
  try {
    spawn(cmd, args, { detached: true, stdio: "ignore", windowsHide: true }).on("error", () => {}).unref();
  } catch {}
}

/** Open the dashboard already signed in, using a code that works once. */
export async function openDashboard(base) {
  const { code } = await api(base, "POST", "/auth/cli-code");
  openUrl(`${base}/#code=${code}`);
}

/** A consistent copy of the leads database, safe to take while the server is running. */
export const copyDatabase = (from, to) =>
  run(venvPython(), ["-c", "import sqlite3,sys; a=sqlite3.connect(sys.argv[1]); b=sqlite3.connect(sys.argv[2]); a.backup(b); b.close(); a.close()", from, to]);

export async function backupDatabase(to) {
  const from = path.join(HOME, "clientbean.db");
  if (!fs.existsSync(from)) return false;
  await copyDatabase(from, to);
  return true;
}
