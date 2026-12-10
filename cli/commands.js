import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { parseArgs } from "node:util";
import { adoptOldData, willAdopt } from "./adopt.js";
import * as autostart from "./autostart.js";
import * as cloud from "./cloud.js";
import {
  api, engineReady, HOME, installEngine, localServer, LOG, openDashboard, PKG, serve, startServer,
  stopServer, UserError, VERSION, venvPython, WIN,
} from "./core.js";
import { setupOllama } from "./ollama.js";
import { trial } from "./trial.js";
import {
  amber, ask, bold, confirm, cut, dim, fail, gold, green, heading, interactive, link, logo, note, ok, pad, say, select, spin, warn,
} from "./ui.js";

const HELP = `
  ${bold("clientbean")}                        Open the app
  ${bold("clientbean test")}                   Try it for free, step by step
  ${bold("clientbean hunt")} "<who to find>"   Find clients from the terminal
  ${bold("clientbean leads")}                  List your best leads   ${dim("--csv file.csv to export")}

  ${bold("clientbean providers")}              Connect AI and web-search keys
  ${bold("clientbean cloud")}                  Run 24/7 on your own server   ${dim("deploy, status, logs, restart, stop, disconnect")}
  ${bold("clientbean autostart")} on|off       Start with this computer

  ${bold("clientbean status")}                 See what is running
  ${bold("clientbean start")} / ${bold("stop")}           Start or stop in the background
  ${bold("clientbean logs")}                   Show the latest log lines
  ${bold("clientbean password")}               Set a password for the dashboard
  ${bold("clientbean doctor")}                 Check that everything works
  ${bold("clientbean update")}                 Get the newest version

  ${dim("Examples")}
    clientbean hunt "dental clinics in Pune that need a website"
    clientbean hunt "bakeries in Lyon" --sell "oven repair" --limit 100
    clientbean hunt "trucking companies in Texas" --247
`;

const OPTIONS = {
  help: { type: "boolean", short: "h" }, version: { type: "boolean", short: "v" }, quiet: { type: "boolean", short: "q" },
  local: { type: "boolean" }, "no-open": { type: "boolean" }, "no-animation": { type: "boolean" },
  limit: { type: "string" }, sell: { type: "string" }, 247: { type: "boolean" }, csv: { type: "string" },
  min: { type: "string" }, port: { type: "string" }, yes: { type: "boolean", short: "y" },
};

// ------------------------------------------------------------- getting ready

async function prepare() {
  if (!engineReady()) {
    await spin("Preparing", (step) => installEngine(step));
    ok("Engine ready");
  }
  await adoptOldData();
}

/** Where to work: the connected cloud server if there is one, otherwise this computer. */
async function connect(opts) {
  const p = cloud.profile();
  if (p && !opts.local) {
    try {
      const t = await cloud.tunnel(p);
      return { ...t, cloud: p };
    } catch (e) {
      if (!interactive) throw e;
      fail(e.message);
      if (!(await confirm("Use this computer instead?"))) process.exit(1);
    }
  }
  await prepare();
  return spin("Starting ClientBean", () => startServer());
}

async function addKey(base, kind, item, { main = false } = {}) {
  if (item.id === "ollama") {
    try {
      return await setupOllama(base);
    } catch (e) {
      if (!(e instanceof UserError)) throw e;
      fail(e.message);
      return (await confirm("Try again?")) ? addKey(base, kind, item, { main }) : false;
    }
  }
  const body = { use: main };
  if (item.needs_base_url) {
    body.base_url = await ask("API address (ends in /v1):");
    if (!body.base_url) return false;
    body.model = await ask("Model name:");
  }
  if (item.local) {
    if (!item.needs_base_url) note(`Make sure ${item.name.split(" (")[0]} is running. Get it at ${link(item.key_url)}`);
    else body.key = await ask("Key (leave empty if none):", { secret: true });
  } else {
    note(`Get a key at ${link(item.key_url)}`);
    body.key = await ask(item.is_url ? "Server URL:" : "Paste your key:", { secret: !item.is_url });
    if (!body.key) return false;
  }
  await api(base, "PUT", `/providers/${kind}/${item.id}`, body);
  try {
    const r = await spin(`Testing ${item.name}`, () => api(base, "POST", `/providers/${kind}/${item.id}/test`));
    ok(`${item.name} works${r.model ? dim(`  ${r.model}`) : ""}`);
    return true;
  } catch (e) {
    fail(`${item.name}: ${e.message}`);
    if (await confirm("Try again?")) return addKey(base, kind, item, { main });
    return false;
  }
}

const providerItem = (kind) => (p) => ({
  value: p, group: p.group, label: p.name,
  hint: [p.connected ? green("connected") : "", p.active && kind === "llm" ? "main" : "", p.tag].filter(Boolean).join("  "),
});

async function chooseProvider(base, kind, question, { main = false, skip } = {}) {
  const state = await api(base, "GET", "/providers");
  const items = state[kind].map(providerItem(kind));
  if (skip) items.push({ label: skip, value: null, group: kind === "llm" ? "Not now" : undefined });
  const p = await select(question, items, { filter: kind === "llm" });
  return p ? addKey(base, kind, p, { main }) : false;
}

async function offerInstall() {
  const viaNpx = /[\\/]_npx[\\/]/.test(PKG);
  if (!viaNpx || !interactive) return;
  if (!(await confirm(`Install the ${bold("clientbean")} command so you can run it any time?`))) return;
  const done = await spin("Installing", async () => {
    const r = spawnSync(WIN ? "npm.cmd" : "npm", ["install", "-g", `clientbean@${VERSION}`], { encoding: "utf8", shell: WIN, windowsHide: true });
    return r.status === 0;
  });
  if (done) ok(`Installed. From now on just type ${bold(gold("clientbean"))}`);
  else warn(`That did not work. Try it yourself:  npm install -g clientbean`);
}

async function welcome(opts) {
  say(`  ${bold("Welcome.")} Three quick steps and you are hunting.\n`);
  say(`  ${gold("1")} ${bold("Getting things ready")}`);
  const conn = await connect(opts);
  say(`\n  ${gold("2")} ${bold("Connect an AI")}  ${dim("it reads each company's website and judges the fit")}`);
  const ai = await chooseProvider(conn.base, "llm", "Which AI do you want to use?", { main: true, skip: "Skip, I will do it later" });
  say(`\n  ${gold("3")} ${bold("Connect web search")}  ${dim("this is where most leads come from")}`);
  await chooseProvider(conn.base, "search", "Which search do you want to use?", { skip: "Skip, use free sources only" });
  fs.writeFileSync(path.join(HOME, "welcomed"), VERSION);
  say();
  await offerInstall();
  return { ...conn, openNow: ai };
}

// ------------------------------------------------------------------ commands

async function panel(conn) {
  const [sys, o] = await Promise.all([api(conn.base, "GET", "/system/status"), api(conn.base, "GET", "/dashboard/overview")]);
  const where = conn.cloud ? `${green("●")} Cloud, running 24/7 on ${cloud.label(conn.cloud)}` : `${green("●")} This computer`;
  const row = (k, v) => say(`  ${dim(pad(k, 11))}${v}`);
  row("Running on", where);
  row("Dashboard", link(conn.base));
  row("Leads", `${bold(o.total_companies)}  ${dim(`${o.new_today} new today, ${o.with_contact} with contact details`)}`);
  row("Requests", `${bold(o.demand_posts)}  ${dim("people asking for help right now")}`);
  row("Hunts", sys.running ? gold(`${sys.running} running now`) : dim(`none running${sys.always_on_hunts ? `, ${sys.always_on_hunts} on 24/7` : ""}`));
  if (!sys.ai_ready) warn(`No AI connected, so leads get basic scoring only. Run ${bold("clientbean providers")}`);
  if (!sys.search_ready) warn(`No web search connected, so only free sources are used. Run ${bold("clientbean providers")}`);
  say();
}

async function openApp(opts) {
  const first = !fs.existsSync(path.join(HOME, "welcomed")) && !cloud.profile() && !willAdopt();
  await logo({ quick: !first && opts.quiet });
  const conn = first && interactive ? await welcome(opts) : await connect(opts);
  // The browser only opens once an AI has just been set up, or when asked to.
  if (conn.openNow && !opts["no-open"]) await openDashboard(conn.base);
  await panel(conn);
  if (!interactive) return;

  for (;;) {
    const tunnelDown = conn.child && conn.child.exitCode !== null;
    if (tunnelDown) throw new UserError("The connection to your server was lost. Run clientbean again.");
    const choice = await select("What next?", [
      { label: "Open the dashboard", value: "open" },
      { label: "Test it for free", value: "test", hint: "step by step" },
      { label: "Start a hunt", value: "hunt", hint: "describe who to find" },
      { label: "See my best leads", value: "leads" },
      { label: "Connect AI or search", value: "providers" },
      conn.cloud
        ? { label: "Cloud server", value: "cloud", hint: cloud.label(conn.cloud) }
        : { label: "Run 24/7 in the cloud", value: "cloud", hint: "use your own server" },
      ...(conn.cloud ? [] : [{ label: autostart.isOn() ? "Do not start with this computer" : "Start with this computer", value: "auto" }]),
      { label: "Exit", value: "exit", hint: conn.cloud ? "keeps running in the cloud" : "keeps running in the background" },
      ...(conn.cloud ? [] : [{ label: "Exit and stop ClientBean", value: "stop" }]),
    ]);
    try {
      if (choice === "open") await openDashboard(conn.base);
      else if (choice === "hunt") {
        const text = await ask("Who do you want to find?", { fallback: "" });
        if (text) await hunt(conn, text, opts);
      } else if (choice === "leads") await leads(conn, opts);
      else if (choice === "test") {
        await test(opts);
        return;
      } else if (choice === "providers") await providers(conn, opts);
      else if (choice === "auto") toggleAutostart(!autostart.isOn());
      else if (choice === "cloud") {
        await cloudMenu();
        if (Boolean(cloud.profile()) !== Boolean(conn.cloud)) return note("Run clientbean again to continue there.");
      } else if (choice === "stop") {
        await stopServer();
        ok("Stopped");
        return;
      } else {
        if (!conn.cloud) note(`ClientBean keeps working in the background. Type ${bold("clientbean stop")} to stop it.`);
        return;
      }
    } catch (e) {
      if (!(e instanceof UserError)) throw e;
      fail(e.message);
    }
    say();
  }
}

const COLOURS = { success: green, warn: amber, error: amber, skip: dim };

async function hunt(conn, text, opts) {
  const f = await spin("Reading your request", () => api(conn.base, "POST", "/campaigns/parse", { text }));
  if (opts.sell) f.offer = opts.sell;
  if (!f.offer && interactive) f.offer = await ask("What do you sell? (helps it judge who needs you)");
  const show = (k, v) => v && v.length && say(`  ${dim(pad(k, 10))}${Array.isArray(v) ? v.join(", ") : v}`);
  say();
  show("Find", f.keywords);
  show("Where", [...f.locations, ...f.countries]);
  show("Needing", f.needs);
  show("You sell", f.offer);
  say();
  const limit = Math.max(1, Math.min(1000, Number(opts.limit) || 50));
  const h = await api(conn.base, "POST", "/campaigns", {
    campaign_name: (f.name || text).slice(0, 80).padEnd(3), offer: f.offer || "", audience: f.audience || "",
    custom_keywords: f.keywords, target_countries: f.countries, target_locations: f.locations, client_needs: f.needs,
    exclude_keywords: f.exclude, must_have: f.must_have, prospect_limit: limit, continuous: Boolean(opts["247"]), start: true,
  });
  note("Ctrl+C leaves the hunt running in the background.");
  let last = 0;
  for (;;) {
    for (const e of await api(conn.base, "GET", `/campaigns/${h.id}/events?after=${last}`)) {
      last = e.id;
      say(`  ${dim(pad(e.agent || "", 11))}${(COLOURS[e.level] || ((s) => s))(cut(e.message, Math.max(40, (process.stdout.columns || 100) - 16)))}`);
    }
    const s = await api(conn.base, "GET", `/campaigns/${h.id}`);
    if (s.status !== "running") {
      say();
      if (s.status === "failed") fail(s.error_message);
      else ok(`${bold(s.companies_discovered)} clients and ${bold(s.posts_found)} live requests found`);
      if (s.status !== "failed" && s.error_message) note(s.error_message);
      if (s.continuous) note("This hunt repeats around the clock while ClientBean is running.");
      return s;
    }
    await new Promise((r) => setTimeout(r, 1500));
  }
}

async function leads(conn, opts) {
  const min = Math.max(0, Math.min(100, Number(opts.min) || 0));
  if (opts.csv) {
    const csv = await api(conn.base, "GET", `/companies/export.csv?min_score=${min}`);
    const file = path.resolve(opts.csv);
    fs.writeFileSync(file, csv.startsWith("﻿") ? csv : "﻿" + csv);
    return ok(`Saved to ${file}`);
  }
  const { total, prospects } = await api(conn.base, "GET", `/companies/prospects?limit=${Math.min(200, Number(opts.limit) || 15)}&min_score=${min}`);
  if (!total) return note('No leads yet. Try:  clientbean hunt "cafes in Melbourne"');
  say();
  for (const p of prospects) {
    const s = p.lead_score;
    const tone = s >= 65 ? green : s >= 45 ? gold : dim;
    say(`  ${tone(String(s).padStart(3))}  ${bold(cut(p.name, 40))}  ${dim(p.location || "")}`);
    say(`       ${[p.contact_email, p.contact_phone, p.website].filter(Boolean).join("  ") || dim("no contact details found")}`);
  }
  if (total > prospects.length) note(`\n  and ${total - prospects.length} more in the dashboard`);
}

const test = (opts, text) => trial({
  connect, addKey, hunt, leads, opts: { ...opts, text },
  finished: () => fs.writeFileSync(path.join(HOME, "welcomed"), VERSION),
});

async function providers(conn, opts = {}) {
  const kind = await select("What do you want to connect?", [
    { label: "AI provider", value: "llm", hint: "reads websites, scores leads, writes emails" },
    { label: "Lead sources", value: "search", hint: "web search, Facebook ads, owner emails" },
  ]);
  if (!kind) return;
  const before = (await api(conn.base, "GET", "/system/status")).ai_ready;
  const added = await chooseProvider(conn.base, kind, kind === "llm" ? "Which AI?" : "Which source?", { main: kind === "llm" });
  if (kind === "llm" && added && !before && !opts["no-open"]) await openDashboard(conn.base);
}

function toggleAutostart(on) {
  if (on) autostart.on();
  else autostart.off();
  ok(on ? "ClientBean will start with this computer" : "ClientBean will no longer start with this computer");
}

async function cloudMenu(action) {
  const p = cloud.profile();
  action ||= await select(p ? `Cloud server ${cloud.label(p)}` : "Run ClientBean 24/7 on your own server", p
    ? [
        { label: "Update or reinstall it there", value: "deploy" }, { label: "Check status", value: "status" },
        { label: "Show logs", value: "logs" }, { label: "Restart", value: "restart" },
        { label: "Stop it", value: "stop" }, { label: "Use a different server", value: "connect" },
        { label: "Disconnect this computer", value: "disconnect" },
      ]
    : [{ label: "Connect a server and set it up", value: "deploy" }, { label: "Connect to one I already set up", value: "connect" }]);
  if (!action) return;
  if (action === "deploy") {
    if (await cloud.deploy()) say(`\n  Type ${bold(gold("clientbean"))} to open it.`);
  } else if (action === "connect") {
    if (await cloud.connect()) say(`\n  Type ${bold(gold("clientbean"))} to open it, or ${bold("clientbean cloud deploy")} to install it there.`);
  } else if (action === "disconnect") await cloud.disconnect();
  else if (["status", "logs", "restart", "stop"].includes(action)) await cloud.remote(action);
  else throw new UserError(`Unknown: clientbean cloud ${action}`);
}

async function doctor() {
  heading("Checking ClientBean");
  ok(`Node.js ${process.versions.node}`);
  if (engineReady()) ok(`Engine ready ${dim(spawnSync(venvPython(), ["-V"], { encoding: "utf8", windowsHide: true }).stdout.trim())}`);
  else warn("Engine not set up yet. Run  clientbean  to set it up.");
  if (fs.existsSync(path.join(PKG, "dashboard", "index.html"))) ok("Dashboard found");
  else fail("The dashboard is missing. Reinstall with:  npm install -g clientbean");
  const s = await localServer();
  if (s) ok(`Running at ${link(s.base)}`);
  else note("Not running right now");
  if (s) {
    const state = await api(s.base, "GET", "/providers");
    for (const [kind, title] of [["llm", "AI"], ["search", "Search"]]) {
      const on = state[kind].filter((p) => p.connected);
      if (!on.length) warn(`${title}: nothing connected`);
      for (const p of on) {
        try {
          await spin(`Testing ${p.name}`, () => api(s.base, "POST", `/providers/${kind}/${p.id}/test`));
          ok(`${title}: ${p.name} works`);
        } catch (e) {
          fail(`${title}: ${p.name}: ${e.message}`);
        }
      }
    }
  }
  const p = cloud.profile();
  note(p ? `Cloud server: ${cloud.label(p)}` : "Cloud server: none");
  note(`Your data: ${HOME}`);
}

async function password(conn) {
  const username = await ask("Username:", { fallback: "owner" });
  const pass = await ask("New password (8 or more characters):", { secret: true });
  if (pass.length < 8) throw new UserError("The password needs at least 8 characters.");
  await api(conn.base, "POST", "/auth/cli-password", { username, password: pass });
  ok(`Saved. Sign in as ${bold(username)}`);
}

export async function main(argv) {
  let values, positionals;
  try {
    ({ values, positionals } = parseArgs({ args: argv, options: OPTIONS, allowPositionals: true }));
  } catch (e) {
    fail(e.message.split(". ")[0]);
    say(HELP);
    process.exitCode = 1;
    return;
  }
  const [cmd, ...rest] = positionals;
  if (values.version) return say(VERSION);
  if (values.help || cmd === "help") {
    await logo({ quick: true });
    note("Short on time? Type  bean  instead of  clientbean.");
    return say(HELP);
  }

  let conn;
  const open = async () => (conn = await connect(values));
  try {
    switch (cmd) {
      case undefined:
      case "setup":
        if (cmd === "setup") fs.rmSync(path.join(HOME, "welcomed"), { force: true });
        await openApp(values);
        break;
      case "open":
      case "dashboard":
        await open();
        await openDashboard(conn.base);
        ok(`Opened ${link(conn.base)}`);
        break;
      case "test":
        await logo({ quick: true });
        conn = await test(values, rest.join(" "));
        break;
      case "hunt":
        if (!rest.length) throw new UserError('Say who to find, like:  clientbean hunt "dental clinics in Pune"');
        await hunt(await open(), rest.join(" "), values);
        break;
      case "leads":
        await leads(await open(), values);
        break;
      case "providers":
      case "keys":
        await providers(await open(), values);
        break;
      case "status":
        if (!cloud.profile() && !(await localServer())) note("ClientBean is not running. Type  clientbean  to start it.");
        else await panel(await open());
        break;
      case "start":
        await prepare();
        await startServer();
        if (!values.quiet) ok("ClientBean is running in the background");
        break;
      case "serve":
        await prepare();
        serve(Number(values.port) || 4747);
        return;
      case "stop":
        if (await stopServer()) ok("Stopped");
        else note("ClientBean was not running on this computer.");
        break;
      case "restart":
        await stopServer();
        await prepare();
        await startServer();
        ok("Restarted");
        break;
      case "logs":
        say(fs.existsSync(LOG) ? fs.readFileSync(LOG, "utf8").split("\n").slice(-60).join("\n") : dim("  No log yet"));
        break;
      case "cloud":
        await cloudMenu(rest[0]);
        break;
      case "autostart":
        if (rest[0] === "on" || rest[0] === "off") toggleAutostart(rest[0] === "on");
        else note(`Start with this computer: ${autostart.isOn() ? "on" : "off"}`);
        break;
      case "password":
        await password(await open());
        break;
      case "doctor":
        await doctor();
        break;
      case "update": {
        const r = spawnSync(WIN ? "npm.cmd" : "npm", ["install", "-g", "clientbean@latest"], { stdio: "inherit", shell: WIN });
        if (r.status) process.exitCode = 1;
        else ok("Updated");
        break;
      }
      default:
        fail(`Unknown command: ${cmd}`);
        say(HELP);
        process.exitCode = 1;
    }
  } catch (e) {
    say();
    fail(e instanceof UserError ? e.message : e.stack || String(e));
    process.exitCode = 1;
  } finally {
    conn?.child?.kill();
  }
  // Undici keeps idle sockets open, which would hold the process for a few seconds.
  setTimeout(() => process.exit(), 50);
}
