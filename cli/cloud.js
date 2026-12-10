// Run ClientBean 24/7 on your own server, reached through an encrypted SSH tunnel.
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { backupDatabase, engineReady, envFile, ensureSecrets, health, HOME, PKG, pickPort, readJson, stopServer, tokens, UserError, writePrivate } from "./core.js";
import { amber, ask, bold, confirm, dim, fail, gold, heading, note, ok, say, spin, warn } from "./ui.js";

const PROFILE = path.join(HOME, "cloud.json");
const REMOTE_PORT = 4747;

export const profile = () => readJson(PROFILE);
export const forget = () => fs.rmSync(PROFILE, { force: true });
export const label = (p) => `${p.user}@${p.host}`;

function sshArgs(p, extra = []) {
  return [
    "-p", String(p.port), ...(p.key ? ["-i", p.key] : []),
    "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=30", ...extra, "--", label(p),
  ];
}

/** Run something on the server. `input` is a string or a readable stream. SSH may still ask for a password itself. */
function ssh(p, command, { input, show = false } = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn("ssh", [...sshArgs(p), command], {
      stdio: [input === undefined ? "inherit" : "pipe", show ? "inherit" : "pipe", "inherit"],
    });
    let text = "";
    child.stdout?.on("data", (d) => (text += d));
    child.on("error", (e) => reject(e.code === "ENOENT" ? new UserError("The ssh command is not installed on this computer.") : e));
    child.on("close", (code) => (code === 0 ? resolve(text) : reject(new UserError(code === 255 ? `Could not connect to ${label(p)}.` : `The server reported a problem (code ${code}).`))));
    if (input !== undefined) {
      child.stdin.on("error", () => {});
      if (typeof input === "string") child.stdin.end(input);
      else input.pipe(child.stdin);
    }
  });
}

/** Remember the server, and the token its copy of ClientBean expects if it already has one. */
async function save(p) {
  p.token = (await ssh(p, "sed -n 's/^OPENCLAW_BRIDGE_TOKEN=//p' ~/.clientbean/.env 2>/dev/null || true")).trim();
  writePrivate(PROFILE, JSON.stringify(p, null, 2));
}

export async function connect() {
  heading("Connect a cloud server");
  note("Any Linux server you can reach with SSH works: AWS, Google Cloud, Azure, DigitalOcean, Hetzner, Oracle free tier...");
  say();
  const old = profile() || {};
  const raw = await ask("Server address (IP or hostname):", { fallback: old.host });
  if (!raw) return null;
  const [maybeUser, maybeHost] = raw.includes("@") ? raw.split("@") : [null, raw];
  const host = maybeHost.trim();
  const user = maybeUser || (await ask("Username:", { fallback: old.user || "ubuntu" }));
  const port = Number(await ask("SSH port:", { fallback: String(old.port || 22) }));
  let key = (await ask("Private key file (leave empty for your default key):", { fallback: old.key || "" })).replace(/^["']|["']$/g, "");
  if (key.startsWith("~")) key = path.join(os.homedir(), key.slice(1));

  if (!/^[a-zA-Z0-9][a-zA-Z0-9.:_-]*$/.test(host) || !/^[a-zA-Z_][a-zA-Z0-9._-]*$/.test(user) || !(port > 0 && port < 65536))
    throw new UserError("That address does not look right. It should be like 203.0.113.10 or my-server.com");
  if (key && !fs.existsSync(key)) throw new UserError(`There is no key file at ${key}`);

  const p = { host, user, port, key };
  say();
  note(`Connecting to ${label(p)}. If this is the first time, SSH may ask you to confirm the server.`);
  const system = (await ssh(p, "uname -s")).trim();
  if (system !== "Linux") throw new UserError(`The server runs ${system || "an unknown system"}. ClientBean needs Linux there.`);
  ok("Connected");
  await save(p);
  return p;
}

export async function deploy() {
  const p = profile() || (await connect());
  if (!p) return false;
  heading(`Set up ClientBean on ${label(p)}`);
  say(`  This will:`);
  say(`   ${gold("•")} copy the ClientBean app to ~/.clientbean on the server`);
  say(`   ${gold("•")} copy your API keys there, readable only by ${bold(p.user)}`);
  say(`   ${gold("•")} add a system service so it runs around the clock and restarts after a reboot`);
  note("Nothing is opened to the internet. You reach it through SSH only.");
  say();
  if (!(await confirm("Go ahead?"))) return false;
  let moveData = false;
  if (fs.existsSync(path.join(HOME, "clientbean.db")) && engineReady()) {
    const there = (await ssh(p, "test -f ~/.clientbean/clientbean.db && echo yes || echo no")).trim();
    if (there === "no") moveData = await confirm("Copy the leads you have on this computer to the server too?");
    else note("The server already has leads, so those are kept.");
  }

  ensureSecrets();
  note("Copying the app");
  const tar = spawn("tar", ["--exclude=__pycache__", "-czf", "-", "app", "dashboard", "requirements.txt"], { cwd: PKG, stdio: ["ignore", "pipe", "inherit"], windowsHide: true });
  tar.on("error", () => fail("The tar command is missing on this computer."));
  await ssh(p, "umask 077 && mkdir -p ~/.clientbean && rm -rf ~/.clientbean/package.new && mkdir ~/.clientbean/package.new && tar -xzf - -C ~/.clientbean/package.new && test -f ~/.clientbean/package.new/dashboard/index.html && rm -rf ~/.clientbean/package && mv ~/.clientbean/package.new ~/.clientbean/package", { input: tar.stdout });
  ok("App copied");

  // Keys added on the server's own dashboard live in its file, so an update must not wipe them.
  const hasKeys = (await ssh(p, "test -s ~/.clientbean/.env && echo yes || echo no")).trim() === "yes";
  if (!hasKeys || (await confirm("Replace the API keys on the server with the ones on this computer?", false))) {
    // Paths and addresses on this computer mean nothing on the server.
    const env = envFile().split(/\r?\n/).filter((l) => l && !/^(DATABASE_URL|CLIENTBEAN_RUNS_ON|CLIENTBEAN_HOME)=/.test(l));
    await ssh(p, "umask 077 && cat > ~/.clientbean/.env", { input: [...env, "CLIENTBEAN_RUNS_ON=cloud", ""].join("\n") });
    ok("Keys copied");
    if (env.some((l) => /^(LLM_PROVIDER|LLM_FALLBACKS)=.*(ollama|lmstudio)/.test(l)))
      warn("Your AI runs on this computer, so the server cannot use it. Add a hosted AI in Settings after this.");
  }
  await save(p);

  if (moveData) {
    const copy = path.join(HOME, "upload.db");
    fs.rmSync(copy, { force: true });
    if (await backupDatabase(copy)) {
      await ssh(p, "umask 077 && cat > ~/.clientbean/clientbean.db", { input: fs.createReadStream(copy) });
      ok("Leads copied");
    }
    fs.rmSync(copy, { force: true });
  }

  note("Installing on the server. The first time takes a minute or two.");
  const script = fs.readFileSync(path.join(PKG, "cli", "cloud-install.sh"), "utf8").replace(/\r\n/g, "\n");
  await ssh(p, "bash -s", { input: script, show: true });
  ok(bold("ClientBean is now running 24/7 in the cloud"));
  if (await stopServer()) note("Stopped the copy on this computer so the two do not hunt twice.");
  return true;
}

/** Open a tunnel to the server's copy. Resolves once the dashboard answers. */
export async function tunnel(p) {
  const port = await pickPort(REMOTE_PORT + 100);
  const child = spawn("ssh", ["-N", "-L", `127.0.0.1:${port}:127.0.0.1:${REMOTE_PORT}`, ...sshArgs(p, ["-o", "ExitOnForwardFailure=yes"])], { stdio: ["inherit", "ignore", "inherit"] });
  process.on("exit", () => child.kill());
  let gone = false;
  child.on("exit", () => (gone = true));
  child.on("error", () => (gone = true));
  // The remote end sees a localhost Host header, so its address checks still pass.
  const base = `http://127.0.0.1:${port}`;
  const up = await spin(`Connecting to ${label(p)}`, async () => {
    for (let i = 0; i < 60 && !gone; i++) {
      if (await health(base, p.token)) return true;
      await new Promise((r) => setTimeout(r, 700));
    }
    return false;
  });
  if (!up) {
    child.kill();
    throw new UserError(gone ? `Could not connect to ${label(p)}.` : `Connected to ${label(p)}, but ClientBean is not running there. Run:  clientbean cloud deploy`);
  }
  if (p.token) tokens.set(base, p.token);
  return { base, child };
}

export async function remote(what) {
  const p = profile();
  if (!p) throw new UserError("No server is connected yet. Run:  clientbean cloud");
  // Installed either as a system service or, without admin rights, as a user service.
  const svc = (cmd) => `if [ -f /etc/systemd/system/clientbean.service ]; then sudo systemctl ${cmd} clientbean; else systemctl --user ${cmd} clientbean; fi`;
  const commands = {
    status: svc("--no-pager --lines=3 status"),
    logs: "if [ -f /etc/systemd/system/clientbean.service ]; then sudo journalctl -u clientbean -n 60 --no-pager; else journalctl --user -u clientbean -n 60 --no-pager; fi",
    stop: svc("disable --now"),
    restart: svc("restart"),
  };
  await ssh(p, commands[what], { show: true });
}

export async function disconnect() {
  const p = profile();
  if (!p) return note("No server is connected.");
  say(`  ${amber("!")} This only disconnects this computer. ClientBean keeps running on ${bold(label(p))}.`);
  note("To stop it there first, run:  clientbean cloud stop");
  if (await confirm("Disconnect?", false)) {
    forget();
    ok(`Disconnected. ${dim("clientbean will now run on this computer.")}`);
  }
}
