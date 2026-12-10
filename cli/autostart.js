// Start ClientBean quietly whenever this computer starts.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { PKG, UserError, WIN } from "./core.js";

const BIN = path.join(PKG, "bin", "clientbean.js");
const MAC = process.platform === "darwin";
const FILE = WIN
  ? path.join(process.env.APPDATA || os.homedir(), "Microsoft", "Windows", "Start Menu", "Programs", "Startup", "ClientBean.cmd")
  : MAC
    ? path.join(os.homedir(), "Library", "LaunchAgents", "ai.clientbean.app.plist")
    : path.join(os.homedir(), ".config", "systemd", "user", "clientbean.service");

export const isOn = () => fs.existsSync(FILE);

export function on() {
  if (/[\\/]_npx[\\/]/.test(BIN)) throw new UserError("Install ClientBean first:  npm install -g clientbean");
  fs.mkdirSync(path.dirname(FILE), { recursive: true });
  const xml = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  if (WIN) {
    // In a .cmd file a literal % has to be doubled.
    const q = (s) => `"${s.replace(/%/g, "%%")}"`;
    fs.writeFileSync(FILE, `@echo off\r\nchcp 65001 >nul\r\nstart "ClientBean" /min ${q(process.execPath)} ${q(BIN)} start --quiet\r\n`);
  } else if (MAC) {
    fs.writeFileSync(FILE, `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>ai.clientbean.app</string>
<key>ProgramArguments</key><array><string>${xml(process.execPath)}</string><string>${xml(BIN)}</string><string>start</string><string>--quiet</string></array>
<key>RunAtLoad</key><true/>
<key>AbandonProcessGroup</key><true/>
</dict></plist>
`);
  } else {
    fs.writeFileSync(FILE, `[Unit]
Description=ClientBean

[Service]
Type=oneshot
RemainAfterExit=yes
KillMode=process
ExecStart="${process.execPath}" "${BIN}" start --quiet

[Install]
WantedBy=default.target
`);
    spawnSync("systemctl", ["--user", "daemon-reload"]);
    spawnSync("systemctl", ["--user", "enable", "clientbean.service"]);
  }
}

export function off() {
  if (!WIN && !MAC) spawnSync("systemctl", ["--user", "disable", "clientbean.service"]);
  fs.rmSync(FILE, { force: true });
}
