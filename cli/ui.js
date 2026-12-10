// Terminal look and feel: colour, the animated logo, spinners and prompts. No dependencies.
import readline from "node:readline";

const out = process.stdout;
export const interactive = Boolean(out.isTTY && process.stdin.isTTY);
const colour = out.isTTY && !("NO_COLOR" in process.env) && process.env.TERM !== "dumb";
const truecolour =
  process.platform === "win32" ||
  /truecolor|24bit/i.test(process.env.COLORTERM || "") ||
  ["iTerm.app", "vscode", "WezTerm", "ghostty"].includes(process.env.TERM_PROGRAM);
const animate = colour && !process.env.CI && !process.argv.includes("--no-animation");

const ESC = "\x1b[";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function fg([r, g, b]) {
  if (truecolour) return `${ESC}38;2;${r | 0};${g | 0};${b | 0}m`;
  const c = (v) => Math.round((v / 255) * 5);
  return `${ESC}38;5;${16 + 36 * c(r) + 6 * c(g) + c(b)}m`;
}
const paint = (rgb) => (s) => (colour ? `${fg(rgb)}${s}${ESC}39m` : String(s));
const style = (on, off) => (s) => (colour ? `${ESC}${on}m${s}${ESC}${off}m` : String(s));

export const gold = paint([244, 180, 26]);
export const green = paint([74, 190, 130]);
export const red = paint([239, 98, 84]);
export const amber = paint([230, 150, 60]);
export const dim = paint([128, 138, 132]);
export const bold = style(1, 22);
const inverse = style(7, 27);

export const say = (s = "") => out.write(`${s}\n`);
export const ok = (s) => say(`  ${green("✓")} ${s}`);
export const warn = (s) => say(`  ${amber("!")} ${s}`);
export const fail = (s) => say(`  ${red("✗")} ${s}`);
export const note = (s) => say(`  ${dim(s)}`);
export const heading = (s) => say(`\n  ${bold(s)}`);

const strip = (s) => s.replace(/\x1b\[[0-9;?]*[a-zA-Z]/g, "");
export const width = (s) => [...strip(s)].length;
export const pad = (s, n) => s + " ".repeat(Math.max(0, n - width(s)));
export const cut = (s, n) => ([...s].length > n ? [...s].slice(0, Math.max(0, n - 1)).join("") + "…" : s);

const hideCursor = () => out.isTTY && out.write(`${ESC}?25l`);
const showCursor = () => out.isTTY && out.write(`${ESC}?25h`);
process.on("exit", showCursor);

// ---------------------------------------------------------------- logo

const LOGO = [
  " ██████╗██╗     ██╗███████╗███╗   ██╗████████╗██████╗ ███████╗ █████╗ ███╗   ██╗",
  "██╔════╝██║     ██║██╔════╝████╗  ██║╚══██╔══╝██╔══██╗██╔════╝██╔══██╗████╗  ██║",
  "██║     ██║     ██║█████╗  ██╔██╗ ██║   ██║   ██████╔╝█████╗  ███████║██╔██╗ ██║",
  "██║     ██║     ██║██╔══╝  ██║╚██╗██║   ██║   ██╔══██╗██╔══╝  ██╔══██║██║╚██╗██║",
  "╚██████╗███████╗██║███████╗██║ ╚████║   ██║   ██████╔╝███████╗██║  ██║██║ ╚████║",
  " ╚═════╝╚══════╝╚═╝╚══════╝╚═╝  ╚═══╝   ╚═╝   ╚═════╝ ╚══════╝╚═╝  ╚═╝╚═╝  ╚═══╝",
];
const TAGLINE = "Plant one line. Grow clients.";
const W = LOGO[0].length;
const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * Math.max(0, Math.min(1, t)));
const LIGHT = [255, 246, 214];
const GOLD = [244, 180, 26];
const DEEP = [176, 108, 18];
const DUST = [74, 84, 78];

function resting(x, y) {
  return mix(GOLD, DEEP, y / 5 + (x / W) * 0.15);
}

// A seam of light travels across dark ground. Seeds bloom ahead of it, gold is left behind.
function frame(seam, dust, sparks) {
  let s = "";
  for (let y = 0; y < LOGO.length; y++) {
    s += "  ";
    let last = "";
    for (let x = 0; x < W; x++) {
      const ahead = x - seam - (y - 2.5) * 0.8;
      let ch = " ";
      let rgb = null;
      if (ahead < 0) {
        ch = LOGO[y][x];
        const glow = 1 + ahead / 9;
        rgb = glow > 0 ? mix(resting(x, y), LIGHT, glow) : resting(x, y);
        if (ch === "█" && sparks.has(y * W + x)) rgb = LIGHT;
      } else if (dust.has(y * W + x)) {
        ch = ahead < 7 ? "✿" : "·";
        rgb = ahead < 7 ? mix(GOLD, DUST, ahead / 7) : DUST;
      }
      const code = rgb && ch !== " " ? fg(rgb) : "";
      if (code && code !== last) {
        s += code;
        last = code;
      }
      s += ch;
    }
    s += `${ESC}39m${ESC}K\n`;
  }
  return s;
}

export async function logo({ quick = false } = {}) {
  say();
  if ((out.columns || 80) < W + 4) {
    say(`  ${green("✿")} ${bold(gold("CLIENTBEAN"))}  ${dim(TAGLINE)}\n`);
    return;
  }
  if (!animate || quick) {
    LOGO.forEach((line, y) => say("  " + (colour ? [...line].map((c, x) => (c === " " ? c : fg(resting(x, y)) + c)).join("") + `${ESC}39m` : line)));
    say(`\n  ${dim(TAGLINE)}\n`);
    return;
  }
  hideCursor();
  const dust = new Set(Array.from({ length: 46 }, () => Math.floor(Math.random() * W * LOGO.length)));
  const none = new Set();
  const draw = (seam, sparks) => out.write(frame(seam, dust, sparks));
  const up = () => out.write(`${ESC}${LOGO.length}A`);
  const FRAMES = 34;
  for (let i = 0; i <= FRAMES; i++) {
    const t = i / FRAMES;
    const eased = t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2;
    if (i) up();
    draw(-6 + eased * (W + 18), none);
    await sleep(26);
  }
  for (let i = 0; i < 5; i++) {
    up();
    draw(W + 20, new Set(Array.from({ length: i < 4 ? 9 : 0 }, () => Math.floor(Math.random() * W * LOGO.length))));
    await sleep(70);
  }
  out.write("\n  ");
  for (const ch of TAGLINE) {
    out.write(dim(ch));
    await sleep(11);
  }
  out.write("\n\n");
  showCursor();
}

// ------------------------------------------------------------- spinner

export async function spin(label, work) {
  if (!animate) {
    note(`${label}...`);
    return work(() => {});
  }
  const frames = ["·", "•", "●", "✿", "❀", "✿", "●", "•"];
  const started = Date.now();
  let text = label;
  let i = 0;
  hideCursor();
  const timer = setInterval(() => {
    const secs = Math.floor((Date.now() - started) / 1000);
    const line = cut(`${text}${secs > 4 ? `  ${secs}s` : ""}`, (out.columns || 80) - 6);
    out.write(`\r  ${gold(frames[i++ % frames.length])} ${line}${ESC}K`);
  }, 90);
  try {
    return await work((t) => (text = t));
  } finally {
    clearInterval(timer);
    out.write(`\r${ESC}K`);
    showCursor();
  }
}

// ------------------------------------------------------------- prompts

function quit() {
  showCursor();
  say("\n");
  process.exit(130);
}

function keys(onKey) {
  const { stdin } = process;
  readline.emitKeypressEvents(stdin);
  stdin.setRawMode(true);
  stdin.resume();
  const handler = (str, key = {}) => {
    if (key.ctrl && key.name === "c") return quit();
    onKey(str, key);
  };
  stdin.on("keypress", handler);
  return () => {
    stdin.off("keypress", handler);
    stdin.setRawMode(false);
    stdin.pause();
  };
}

/** Pick one. items: [{label, hint, value, group}]. Type to filter, arrows to move. Esc returns null. */
export function select(question, items, { filter = items.length > 9 } = {}) {
  if (!interactive) return Promise.resolve(null);
  return new Promise((resolve) => {
    let query = "";
    let at = 0;
    let drawn = 0;
    const rows = Math.max(6, Math.min(14, (out.rows || 24) - 8));
    const matches = () =>
      query ? items.filter((i) => `${i.label} ${i.hint || ""} ${i.group || ""}`.toLowerCase().includes(query.toLowerCase())) : items;

    function draw() {
      const list = matches();
      at = Math.max(0, Math.min(at, list.length - 1));
      const top = Math.max(0, Math.min(at - Math.floor(rows / 2), list.length - rows));
      const cols = (out.columns || 80) - 2;
      const lines = [`  ${bold(question)}${filter ? dim(query ? `  ${query}` : "  type to search") : ""}`];
      if (top > 0) lines.push(dim("    ↑ more"));
      let group;
      list.slice(top, top + rows).forEach((item, n) => {
        if (item.group && item.group !== group && !query) lines.push(`  ${dim(item.group)}`);
        group = item.group;
        const on = top + n === at;
        const label = cut(item.label, cols - 8);
        const room = cols - 8 - [...label].length;
        const hint = item.hint && room > 8 ? "  " + dim(cut(item.hint, room - 2)) : "";
        lines.push(`  ${on ? gold("❯") : " "} ${on ? bold(gold(label)) : label}${hint}`);
      });
      if (!list.length) lines.push(dim("    Nothing matches"));
      if (top + rows < list.length) lines.push(dim("    ↓ more"));
      out.write((drawn ? `${ESC}${drawn}A` : "") + `\r${ESC}J` + lines.join("\n") + "\n");
      drawn = lines.length;
    }

    hideCursor();
    const stop = keys((str, key) => {
      const list = matches();
      if (key.name === "up" || (!filter && key.name === "k")) at = at > 0 ? at - 1 : list.length - 1;
      else if (key.name === "down" || (!filter && key.name === "j")) at = at < list.length - 1 ? at + 1 : 0;
      else if (key.name === "return") {
        if (list.length) return finish(list[at]);
      } else if (key.name === "escape") {
        if (!query) return finish(null);
        query = "";
      } else if (filter && key.name === "backspace") query = query.slice(0, -1);
      else if (filter && str && str >= " " && !key.ctrl && !key.meta) {
        query += str;
        at = 0;
      }
      draw();
    });
    function finish(item) {
      stop();
      out.write(`${ESC}${drawn}A\r${ESC}J`);
      if (item) say(`  ${green("✓")} ${question} ${dim(item.label)}`);
      showCursor();
      resolve(item ? item.value : null);
    }
    draw();
  });
}

/** Ask for text. `secret` hides it. Esc or an empty answer returns the default. */
export function ask(question, { fallback = "", secret = false } = {}) {
  if (!interactive) return Promise.resolve(fallback);
  return new Promise((resolve) => {
    let value = "";
    const draw = () => {
      const room = Math.max(10, (out.columns || 80) - width(question) - 8);
      const shown = secret ? "•".repeat(Math.min([...value].length, room)) : [...value].slice(-room).join("");
      out.write(`\r  ${bold(question)} ${shown || (fallback && !secret ? dim(cut(fallback, room)) : "")}${ESC}K`);
    };
    const stop = keys((str, key) => {
      if (key.name === "return" || key.name === "enter") return finish();
      if (key.name === "escape") {
        value = "";
        return finish();
      }
      if (key.name === "backspace") value = [...value].slice(0, -1).join("");
      else if (key.ctrl && key.name === "u") value = "";
      else if (str && !key.ctrl && !key.meta) value += str.replace(/[\x00-\x1f\x7f]/g, "");
      draw();
    });
    function finish() {
      stop();
      const answer = value.trim() || fallback;
      const shown = secret ? (value ? "•".repeat(Math.min(12, value.length)) : dim("skipped")) : answer || dim("skipped");
      out.write(`\r  ${bold(question)} ${shown}${ESC}K\n`);
      resolve(answer);
    }
    draw();
  });
}

export async function confirm(question, yes = true) {
  if (!interactive) return false;
  const a = (await ask(`${question} ${dim(yes ? "[Y/n]" : "[y/N]")}`)).toLowerCase();
  return a ? a.startsWith("y") : yes;
}

export function link(url) {
  return colour ? `${ESC}4m${url}${ESC}24m` : url;
}

export { inverse };
