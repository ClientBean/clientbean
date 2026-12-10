// Free AI that runs on this computer, through Ollama.
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { api, UserError, WIN } from "./core.js";
import { bold, confirm, dim, link, note, ok, say, spin } from "./ui.js";

const HOST = (process.env.CLIENTBEAN_OLLAMA || "http://127.0.0.1:11434").replace(/\/$/, "");
const TUNED = "clientbean-local"; // the chosen model, with room to read a whole website
const SMALL = "qwen2.5:1.5b", NORMAL = "qwen2.5:3b";
const USABLE = /qwen|llama|gemma|mistral|phi/i, UNUSABLE = /embed|vision|coder|cloud/i;

async function call(route, body) {
  let res;
  try {
    res = await fetch(HOST + route, body ? { method: "POST", body: JSON.stringify(body) } : { signal: AbortSignal.timeout(2500) });
  } catch {
    throw new UserError("Ollama is not answering. Open the Ollama app and try again.");
  }
  if (!res.ok) throw new UserError(`Ollama: ${(await res.json().catch(() => ({}))).error || `error ${res.status}`}`);
  return res;
}

const running = () => call("/api/version").then(() => true, () => false);

function findOllama() {
  const places = WIN
    ? [path.join(process.env.LOCALAPPDATA || "", "Programs", "Ollama", "ollama.exe")]
    : ["/usr/local/bin/ollama", "/opt/homebrew/bin/ollama", "/usr/bin/ollama"];
  if (spawnSync("ollama", ["--version"], { windowsHide: true, timeout: 15000 }).status === 0) return "ollama";
  return places.find((p) => fs.existsSync(p));
}

async function waitUntilRunning(seconds) {
  for (let i = 0; i < seconds * 2; i++) {
    if (await running()) return true;
    await new Promise((r) => setTimeout(r, 500));
  }
  return false;
}

async function install() {
  const how = WIN ? ["winget", "install", "--id", "Ollama.Ollama", "-e"]
    : process.platform === "darwin" ? ["brew", "install", "ollama"] : null;
  if (!how || spawnSync(how[0], ["--version"], { windowsHide: true, timeout: 15000 }).status !== 0) {
    note(`Install Ollama from ${link("https://ollama.com/download")}, then run this again.`);
    return false;
  }
  say(`  Ollama is a free app that runs AI on your own computer. Download: over 1 GB.`);
  if (!(await confirm(`Install it now?  ${dim(how.join(" "))}`))) return false;
  say();
  if (spawnSync(how[0], how.slice(1), { stdio: "inherit" }).status !== 0 && !findOllama()) {
    throw new UserError("Ollama was not installed. Get it at https://ollama.com/download and try again.");
  }
  return true;
}

async function pull(model) {
  await spin(`Downloading ${model}`, async (step) => {
    const res = await call("/api/pull", { model, stream: true });
    let rest = "", done = false;
    const read = (line) => {
      if (!line.trim()) return;
      const m = JSON.parse(line);
      if (m.error) throw new UserError(`Ollama: ${m.error}`);
      if (m.status === "success") done = true;
      step(m.total && m.completed ? `Downloading ${model}  ${Math.floor((m.completed / m.total) * 100)}% of ${(m.total / 1e9).toFixed(1)} GB` : `Downloading ${model}`);
    };
    const decoder = new TextDecoder();
    for await (const chunk of res.body) {
      const lines = (rest + decoder.decode(chunk, { stream: true })).split("\n");
      rest = lines.pop();
      lines.forEach(read);
    }
    read(rest);
    if (!done) throw new UserError("The download stopped early. Run this again and it will carry on from there.");
  });
  ok(`${model} downloaded`);
}

/** Get Ollama ready and make it the main AI. Returns true once it has answered a test question. */
export async function setupOllama(base) {
  if (!(await running())) {
    let exe = findOllama();
    if (!exe) {
      if (!(await install())) return false;
      exe = findOllama();
    }
    await spin("Starting Ollama", async () => {
      if (await waitUntilRunning(5)) return;
      if (exe) spawn(exe, ["serve"], { detached: true, stdio: "ignore", windowsHide: true }).on("error", () => {}).unref();
      if (!(await waitUntilRunning(30))) throw new UserError("Ollama did not start. Open the Ollama app and try again.");
    });
  }
  ok("Ollama is running");

  const names = (await (await call("/api/tags")).json()).models.map((m) => m.name);
  let model = names.find((n) => USABLE.test(n) && !UNUSABLE.test(n) && !/^(clientbean|prospect)-local/.test(n));
  if (model) ok(`Using ${bold(model)}, which you already have`);
  else {
    model = os.totalmem() > 7e9 ? NORMAL : SMALL;
    if (!(await confirm(`Download the AI model ${bold(model)}? It is about ${model === NORMAL ? 2 : 1} GB.`))) return false;
    await pull(model);
  }
  await spin("Preparing the model", () => call("/api/create", { model: TUNED, from: model, parameters: { num_ctx: 8192 }, stream: false }));

  await api(base, "PUT", "/providers/llm/ollama", { use: true, model: TUNED, base_url: `${HOST}/v1` });
  const r = await spin("Asking the AI a test question", () => api(base, "POST", "/providers/llm/ollama/test", null, { timeout: 600000 }));
  ok(`The AI answered in ${(r.ms / 1000).toFixed(1)} seconds`);
  return true;
}
