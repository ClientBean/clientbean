// Copy buttons
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-copy], [data-copy-from]");
  if (!b) return;
  const text = b.dataset.copy || document.getElementById(b.dataset.copyFrom).textContent;
  try {
    await navigator.clipboard.writeText(text);
    b.textContent = "Copied";
  } catch {
    // Clipboard blocked: select the command so Ctrl+C works.
    getSelection().selectAllChildren(b.parentElement.querySelector("code"));
    b.textContent = "Ctrl+C";
  }
  setTimeout(() => (b.textContent = "Copy"), 1800);
});

// Install tabs, starting on the visitor's own system
const NEED = {
  win: "winget install OpenJS.NodeJS.LTS Python.Python.3.12",
  mac: "brew install node python@3.12",
  linux: "sudo apt install nodejs npm python3 python3-venv",
};
const tabs = [...document.querySelectorAll('[role="tab"]')];
function choose(tab, focus) {
  for (const t of tabs) {
    t.setAttribute("aria-selected", t === tab);
    t.tabIndex = t === tab ? 0 : -1;
  }
  document.getElementById("need").textContent = NEED[tab.dataset.os];
  document.getElementById("panel").setAttribute("aria-labelledby", tab.id);
  if (focus) tab.focus();
}
tabs.forEach((t, i) => {
  t.addEventListener("click", () => choose(t));
  t.addEventListener("keydown", (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (step) choose(tabs[(i + step + tabs.length) % tabs.length], true);
  });
});
const ua = navigator.userAgent;
choose(tabs.find((t) => t.dataset.os === (/Mac|iPhone|iPad/.test(ua) ? "mac" : /Linux|Android/.test(ua) ? "linux" : "win")));

// Growth rings behind the first screen, in the shape of a bean
const rings = document.createElementNS("http://www.w3.org/2000/svg", "g");
document.getElementById("contours").append(rings);
for (let i = 0; i < 26; i++) {
  const r = 30 + i * 44;
  const pts = Array.from({ length: 90 }, (_, k) => {
    const a = (k / 90) * Math.PI * 2;
    const dent = Math.atan2(Math.sin(a - 1.1), Math.cos(a - 1.1));
    const w = 1.06 - 0.36 * Math.exp((-dent * dent) / 0.42) + 0.04 * Math.sin(a * 2 + i * 0.09) + 0.025 * Math.sin(a * 3 - 2.8 + i * 0.16);
    return `${(860 + Math.cos(a) * r * w * 1.4).toFixed(1)},${(400 + Math.sin(a) * r * w).toFixed(1)}`;
  });
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p.setAttribute("d", `M${pts.join("L")}Z`);
  p.setAttribute("stroke-width", i % 4 ? 1 : 1.8);
  rings.append(p);
}

// Vines: a wavy stem with leaves that unfold on the way up
for (const vine of document.querySelectorAll("[data-vine]")) {
  const leaves = Number(vine.dataset.vine);
  const H = 620;
  const x = (y) => 60 + 24 * Math.sin(y / 50);
  vine.setAttribute("viewBox", `0 0 120 ${H}`);
  vine.setAttribute("preserveAspectRatio", "xMidYMax meet");
  let d = "";
  for (let y = H; y >= 24; y -= 6) d += `${d ? "L" : "M"}${x(y).toFixed(1)} ${y}`;
  let s = `<path pathLength="1" d="${d}"/>`;
  for (let i = 0; i < leaves; i++) {
    const t = i / (leaves - 1);
    const y = H - 60 - t * (H - 90);
    const side = i % 2 ? -1 : 1;
    const size = (1.15 - t * 0.45) * (i === leaves - 1 ? 0.9 : 1);
    s += `<g style="--t:${t.toFixed(2)};transform-origin:${side > 0 ? "0%" : "100%"} 100%"><g transform="translate(${x(y).toFixed(1)} ${y.toFixed(1)}) scale(${side * size} ${size})"><path class="blade" d="M0 0C-2 -22 14 -36 42 -34C42 -10 24 2 0 0Z"/><path class="rib" d="M2 -2Q18 -10 34 -28"/></g></g>`;
  }
  vine.innerHTML = s;
}

// The terminal plays a short example hunt. [class, text, pause after]
const LINES = [
  ["type", 'clientbean hunt "bakeries in Lisbon that need packaging"', 500],
  ["d", "strategist  Looking for 3 kinds of client in Lisbon", 450],
  ["d", "scout       Searching the web (6 searches)", 450],
  ["d", "scout       Found 112 bakeries on the map", 400],
  ["d", "scout       Found 23 bakeries running Facebook ads", 400],
  ["d", "listener    4 people are asking for this right now", 500],
  ["d", "analyst     Reading websites…", 900],
  ["", "", 100],
  ["g", "  87  Padaria do Cais", 60],
  ["", "      Marta Vieira, owner", 60],
  ["", "      Ships gift boxes in plain cartons", 350],
  ["g", "  81  Forno da Graça", 60],
  ["", "      Rui Matos, founder", 60],
  ["", "      Opening a second shop", 350],
  ["", "", 100],
  ["k", "✓ 50 clients and 4 live requests found", 0],
];
const term = document.getElementById("term");
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
async function play() {
  const cursor = document.createElement("span");
  cursor.className = "cur";
  term.append(cursor);
  for (const [kind, text, pause] of LINES) {
    const span = document.createElement("span");
    if (kind === "type") {
      cursor.before("$ ", span);
      if (still) span.textContent = text;
      else for (const ch of text) { span.textContent += ch; await wait(28); }
    } else {
      span.className = kind;
      span.textContent = text;
      cursor.before(span);
    }
    cursor.before("\n");
    if (!still) await wait(pause);
  }
}
// The install command types itself once, then the terminal starts.
async function typeCommand() {
  const el = document.getElementById("typed");
  const text = el.textContent;
  const cursor = document.createElement("i");
  cursor.className = "cur";
  el.textContent = "";
  el.after(cursor);
  await wait(500);
  for (const ch of text) {
    el.textContent += ch;
    await wait(55 + Math.random() * 65);
  }
  // A bean falls out of the box, and the vine starts to grow.
  const box = document.querySelector(".pitch .command");
  box.insertAdjacentHTML("beforeend", '<svg class="drop" aria-hidden="true"><use href="#bean"/></svg>');
  setTimeout(() => box.querySelector(".drop").remove(), 1600);
  setTimeout(() => document.getElementById("vine").classList.remove("seedling"), 900);
  const copy = box.querySelector("button");
  copy.classList.add("ready");
  setTimeout(() => cursor.remove(), 3000);
  await wait(500);
}

// Below the first screen, things rise into place as you reach them.
function reveal() {
  const seen = new IntersectionObserver((entries) => {
    let n = 0;
    for (const e of entries) {
      if (!e.isIntersecting) continue;
      seen.unobserve(e.target);
      const el = e.target;
      const delay = n++ * 90;
      el.animate([{ opacity: 0, transform: "translateY(26px)" }, { opacity: 1, transform: "none" }],
        { duration: 650, delay, easing: "cubic-bezier(.2,.7,.2,1)", fill: "backwards" })
        .onfinish = () => el.classList.remove("wait");
      el.classList.remove("wait");
      el.classList.add("in");
      if (el.classList.contains("card")) count(el.querySelector(".score"));
    }
  }, { rootMargin: "0px 0px -8% 0px" });
  for (const el of document.querySelectorAll(".how li, .card, .sources li, .two > div, .maker")) {
    if (el.getBoundingClientRect().top < innerHeight) continue;
    el.classList.add("wait");
    seen.observe(el);
  }
}
function count(el) {
  const end = Number(el.textContent);
  const from = performance.now();
  el.style.width = `${el.offsetWidth}px`;
  (function tick(now) {
    const t = Math.min(1, Math.max(0, (now - from) / 1100));
    el.textContent = Math.round(end * (1 - (1 - t) ** 3));
    if (t < 1) requestAnimationFrame(tick);
  })(from);
}

// The closing scene: the sun comes up behind the name when you reach it, and sets again when you leave.
function closing() {
  const scene = document.getElementById("scene");
  scene.classList.add("before");
  new IntersectionObserver(([e]) => {
    if (e.intersectionRatio > 0.4) scene.classList.remove("before");
    else if (!e.isIntersecting) scene.classList.add("before");
  }, { threshold: [0, 0.41] }).observe(scene);
}

// A hunt visitors can try. Every business here is invented.
const HUNTS = [
  { q: "bakeries in Lisbon that need packaging", found: ["Found 112 bakeries on the map", "Found 23 running Facebook ads"], leads: [
    [87, "Padaria do Cais", "Marta Vieira, owner", "Sells gift boxes online, but ships them in plain cartons.", "Hi Marta, your Christmas box looks great in the ad, so I was surprised it ships in a plain carton. I make printed boxes in small runs. Shall I send you a sample?"],
    [81, "Forno da Graça", "Rui Matos, founder", "Opening a second shop this spring.", "Hi Rui, I saw a second Forno da Graça is on the way. Would it help to have one box design that fits both shops from day one?"],
    [74, "Doce Alvorada", "Tomas Leal, manager", "Hampers on sale with no custom packaging.", "Hi Tomas, your hampers are on sale already. I can have branded sleeves ready in ten days. Want to see a mock-up?"]] },
  { q: "dental clinics in Pune that need a website", found: ["Found 381 clinics on the map", "Found 46 with no website"], leads: [
    [91, "Smile Lane Dental", "Dr. Asha Rao, owner", "212 reviews, and no website at all.", "Hi Dr. Rao, 212 people reviewed Smile Lane, but there is no site to book from. Shall I show you a one-page version?"],
    [84, "Bright Molar Clinic", "Dr. Nikhil Deo, partner", "The site does not work on phones.", "Hi Dr. Deo, I opened your site on my phone and the booking button is off the screen. It is a quick fix. Want a screenshot?"],
    [72, "Deccan Tooth Care", "Front desk", "Bookings by phone only.", "Hello, I noticed bookings at Deccan Tooth Care are by phone. Would online booking for evenings be useful to you?"]] },
  { q: "wedding venues in Goa with weak photos", found: ["Found 64 venues on the web", "Found 9 running Instagram ads"], leads: [
    [88, "Villa Maré Goa", "Dev Kamat, director", "Only four phone photos in the gallery.", "Hi Dev, Villa Maré deserves more than four photos. I shoot venues in Goa every December. Could I show you two examples?"],
    [79, "Coconut Grove Estate", "Lina Dias, owner", "A new venue, opening this season.", "Hi Lina, congratulations on the opening. Do you have photos ready for the first couples asking?"],
    [66, "The Old Salt House", "Bookings team", "Pictures are from 2017.", "Hello, the pictures on your site are from 2017. Would a half-day shoot before the season help?"]] },
];
const demoTerm = document.getElementById("demo-term");
const demoLeads = document.getElementById("demo-leads");
let demoTurn = 0;
async function hunt(h, quick) {
  const mine = ++demoTurn;
  const pause = async (ms) => { if (!still && !quick) await wait(ms); return mine === demoTurn; };
  demoTerm.textContent = "$ ";
  demoLeads.replaceChildren();
  for (const ch of `clientbean hunt "${h.q}"`) { demoTerm.textContent += ch; if (!(await pause(16))) return; }
  for (const line of ["", "strategist  Planning the search", `scout       ${h.found[0]}`, `scout       ${h.found[1]}`, "analyst     Reading websites…", `✓ ${h.leads.length} good matches`]) {
    demoTerm.textContent += `\n${line}`;
    if (!(await pause(line ? 420 : 80))) return;
  }
  for (const [score, name, who, why, mail] of h.leads) {
    const d = document.createElement("details");
    d.className = "demo-lead";
    d.innerHTML = '<summary><b class="score"></b><span><strong></strong><small></small><em></em></span><i>Read the email</i></summary><p></p>';
    d.querySelector(".score").textContent = score;
    d.querySelector("strong").textContent = name;
    d.querySelector("small").textContent = who;
    d.querySelector("em").textContent = why;
    d.querySelector("p").textContent = mail;
    demoLeads.append(d);
    if (!still && !quick) d.animate([{ opacity: 0, transform: "translateY(16px)" }, { opacity: 1, transform: "none" }], { duration: 450, easing: "cubic-bezier(.2,.7,.2,1)" });
    if (!(await pause(180))) return;
  }
}
const picks = document.getElementById("picks");
HUNTS.forEach((h, i) => {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = h.q;
  b.setAttribute("aria-pressed", i === 0);
  b.addEventListener("click", () => {
    for (const x of picks.children) x.setAttribute("aria-pressed", x === b);
    hunt(h);
  });
  picks.append(b);
});
hunt(HUNTS[0], true);

if (still) play();
else {
  document.getElementById("vine").classList.add("seedling");
  reveal();
  closing();
  typeCommand().then(play);
}
