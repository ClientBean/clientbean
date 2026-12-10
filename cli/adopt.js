// ClientBean used to be called Prospect. The first time it runs, it brings the old keys and leads along.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import * as autostart from "./autostart.js";
import { copyDatabase, HOME, readEnv, readJson, WIN, writePrivate } from "./core.js";
import { note, ok, spin, warn } from "./ui.js";

const OLD = process.env.CLIENTBEAN_OLD_HOME || (process.env.CLIENTBEAN_HOME ? null : path.join(os.homedir(), ".prospect"));
const OLD_START = WIN
  ? path.join(process.env.APPDATA || os.homedir(), "Microsoft", "Windows", "Start Menu", "Programs", "Startup", "Prospect AI.cmd")
  : process.platform === "darwin"
    ? path.join(os.homedir(), "Library", "LaunchAgents", "ai.prospect.app.plist")
    : path.join(os.homedir(), ".config", "systemd", "user", "prospect-ai.service");

/** There are no leads here yet, and there are some to bring along. */
export const willAdopt = () =>
  OLD && path.resolve(OLD) !== HOME && fs.existsSync(path.join(OLD, "prospect.db")) &&
  !fs.existsSync(path.join(HOME, "clientbean.db"));

async function stopOld() {
  const s = readJson(path.join(OLD, "server.json"));
  const token = readEnv(path.join(OLD, ".env")).OPENCLAW_BRIDGE_TOKEN;
  if (!s || !token) return;
  const answers = async () => {
    try {
      const res = await fetch(`http://127.0.0.1:${s.port}/api/system/status`, { headers: { "X-OpenClaw-Token": token }, signal: AbortSignal.timeout(3000) });
      return res.ok;
    } catch {
      return false;
    }
  };
  if (!(await answers())) return; // only a server that accepts the old token is ours to stop
  if (WIN) spawnSync("taskkill", ["/PID", String(s.pid), "/T", "/F"], { windowsHide: true });
  else process.kill(s.pid, "SIGTERM");
  for (let i = 0; i < 30 && (await answers()); i++) await new Promise((r) => setTimeout(r, 200));
  // Read again by the old version, if it is ever opened.
  fs.rmSync(path.join(OLD, "server.json"), { force: true });
}

function moveAutostart() {
  if (!fs.existsSync(OLD_START)) return;
  try {
    autostart.on();
  } catch {
    warn("Starting with this computer is off now. Turn it on again with:  clientbean autostart on");
  }
  if (!WIN && process.platform !== "darwin") spawnSync("systemctl", ["--user", "disable", "prospect-ai.service"]);
  fs.rmSync(OLD_START, { force: true });
}

export async function adoptOldData() {
  if (!willAdopt()) return;
  await spin("Bringing your leads and keys over from Prospect", async () => {
    await stopOld();
    const part = path.join(HOME, "clientbean.db.part");
    fs.rmSync(part, { force: true });
    await copyDatabase(path.join(OLD, "prospect.db"), part);
    const env = path.join(OLD, ".env");
    // A database address in there would point back at the old folder.
    if (fs.existsSync(env) && !fs.existsSync(path.join(HOME, ".env"))) {
      writePrivate(path.join(HOME, ".env"), fs.readFileSync(env, "utf8").replace(/^DATABASE_URL=.*prospect\.db.*\r?\n?/gm, "").replace(/^PROSPECT_/gm, "CLIENTBEAN_"));
    }
    if (fs.existsSync(path.join(OLD, "welcomed"))) fs.copyFileSync(path.join(OLD, "welcomed"), path.join(HOME, "welcomed"));
    // Last, so that a run that is cut short starts over.
    fs.renameSync(part, path.join(HOME, "clientbean.db"));
  });
  if (!process.env.CLIENTBEAN_OLD_HOME) moveAutostart();
  ok("Prospect is now ClientBean. Your leads and keys came along.");
  note(`The old copy is still in ${OLD}. You can delete it later.`);
  if (fs.existsSync(path.join(OLD, "cloud.json"))) warn("Your cloud server still runs the old version. Set it up again with:  clientbean cloud deploy");
}
