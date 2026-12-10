// `clientbean test`: check that everything works, one step at a time, without paying for anything.
import { api, openDashboard, UserError } from "./core.js";
import { setupOllama } from "./ollama.js";
import { ask, bold, dim, fail, gold, interactive, link, note, ok, say, select, warn } from "./ui.js";

const EXAMPLE = "dental clinics in Pune that need a website";
const step = (n, title, why) => say(`\n  ${gold(`Step ${n} of 4`)}  ${bold(title)}\n  ${dim(why)}\n`);

async function connectAI(base, addKey) {
  const state = await api(base, "GET", "/providers");
  const current = state.llm.find((p) => p.active);
  if (current) {
    try {
      const r = await api(base, "POST", `/providers/llm/${current.id}/test`, null, { timeout: 600000 });
      ok(`${current.name} works  ${dim(r.model)}`);
      return true;
    } catch (e) {
      fail(`${current.name}: ${e.message}`);
    }
  }
  for (;;) {
    const choice = await select("Which free AI?", [
      { label: "On this computer", value: "ollama", hint: "free and private, no account, 3 to 4 GB download" },
      { label: "Google Gemini", value: "gemini", hint: "free key from Google, quickest to set up" },
      { label: "Groq", value: "groq", hint: "free key, very fast" },
      { label: "Skip", value: null, hint: "test without AI, with basic scoring" },
    ]);
    if (!choice) return false;
    try {
      const done = choice === "ollama" ? await setupOllama(base)
        : await addKey(base, "llm", state.llm.find((p) => p.id === choice), { main: true });
      if (done) return true;
    } catch (e) {
      if (!(e instanceof UserError)) throw e;
      fail(e.message);
    }
    say();
  }
}

export async function trial({ connect, addKey, hunt, leads, opts, finished = () => {} }) {
  say(`  ${bold("Free test.")} Four steps. Nothing is bought, and no message is sent to anyone.`);

  step(1, "Start ClientBean", "Sets up the engine on this computer. The first time takes about a minute.");
  const conn = await connect({ ...opts, local: true });
  ok("ClientBean is running");

  step(2, "Connect a free AI", "It reads each company's website and judges whether they need you.");
  let ai = await connectAI(conn.base, addKey);
  if (!ai) warn("Carrying on without AI");

  step(3, "Run a small hunt", "Looks for 5 real businesses. This can take a few minutes.");
  const text = opts.text || (await ask("Who should it find?", { fallback: EXAMPLE })) || EXAMPLE;
  const h = await hunt(conn, text, { ...opts, sell: opts.sell || (text === EXAMPLE ? "websites" : undefined), limit: opts.limit || 5 });
  const worked = h.status !== "failed";

  step(4, "Your result", "What worked and what did not.");
  ok("ClientBean runs on this computer");
  const main = (await api(conn.base, "GET", "/providers")).llm.find((p) => p.active);
  if (ai && main?.error) {
    ai = false;
    fail(`The AI stopped answering: ${main.error}`);
  } else if (ai) ok(`AI works  ${dim(main.name)}`);
  else warn("AI is not connected yet");
  if (!worked) fail("The hunt did not finish");
  else if (h.companies_discovered) ok(`It found ${bold(h.companies_discovered)} businesses`);
  else warn("No new businesses this time. The free map may be busy, so try a bigger city or run this again.");
  if (worked && h.companies_discovered) await leads(conn, { limit: 5 });
  say();
  if (ai && worked && h.companies_discovered) say(`  ${bold(gold("Everything works."))}`);
  finished();

  if (!interactive) {
    note(`Dashboard: ${conn.base}`);
    return conn;
  }
  const next = await select("What next?", [
    { label: "Open the dashboard", value: "open", hint: "see the leads in your browser" },
    { label: "Exit", value: "exit", hint: "keeps running in the background" },
  ]);
  if (next === "open") {
    await openDashboard(conn.base);
    note(`Opened ${link(conn.base)}`);
  }
  return conn;
}
