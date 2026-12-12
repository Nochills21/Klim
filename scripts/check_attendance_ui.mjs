import { readFileSync, existsSync } from "node:fs";
import { execFileSync } from "node:child_process";

const WEB = "klim/ui/web";
const css = readFileSync(`${WEB}/attendance.css`, "utf8");
const js = readFileSync(`${WEB}/attendance.js`, "utf8");
const html = readFileSync(`${WEB}/index.html`, "utf8");

const fail = (msg) => { console.error("FAIL:", msg); process.exit(1); };
const assert = (ok, msg) => { if (!ok) fail(msg); };
const mode = process.argv[2];

if (mode === "fonts") {
  for (const f of ["sniglet-400.woff2", "sniglet-800.woff2", "nunito-var.woff2"]) {
    assert(existsSync(`${WEB}/fonts/${f}`), `missing local font ${f}`);
  }
  const faces = css.match(/@font-face\s*\{[^}]*\}/g) || [];
  assert(faces.length >= 3, "expected three @font-face blocks");
  for (const face of faces) {
    const url = /url\("([^"]+)"\)/.exec(face);
    assert(url, "font-face without a url");
    assert(url[1].startsWith("fonts/"), `font-face not local: ${url[1]}`);
    assert(existsSync(`${WEB}/${url[1]}`), `font-face points at a missing file: ${url[1]}`);
  }
  for (const [name, text] of [["css", css], ["html", html], ["js", js]]) {
    assert(!/fonts\.googleapis|fonts\.gstatic/.test(text), `${name} still asks for a remote font`);
  }
  console.log("fonts self-hosted");
} else if (mode === "styles") {
  for (const token of ["--night-800: #171029", "--signal: #ffae3b", "--cool: #a08cff", "--bad: #ff6b5a"]) {
    assert(css.includes(token), `missing token ${token}`);
  }
  assert(/\.glass\s*\{[^}]*backdrop-filter:\s*blur\(/.test(css), "no blurred glass panel");
  for (const gone of ["#032a39", "#f7ef6e", "#22ecea", "#ff2d78"]) {
    assert(!css.toLowerCase().includes(gone), `stylesheet still carries the portfolio hue ${gone}`);
  }
  assert(/prefers-reduced-motion/.test(css), "reduced motion not honoured");
  assert(/:focus-visible/.test(css), "no visible keyboard focus");
  assert(/\.att-aurora/.test(css) && /@keyframes att-drift/.test(css), "no drifting ground");
  assert(/grid-template-columns:\s*minmax\(0, 1fr\) 392px/.test(css), "stage and rail are not the designed split");
  const scoped = css.split("\n").filter((l) => /\{\s*$/.test(l) && !/^\s*@/.test(l) && !/^\s*[.#]?att|^\s*#att|^\s*body\.|^\s*\.glass|^\s*\.stage|^\s*\.hero|^\s*\.today|^\s*\.roster|^\s*\.card|^\s*\.who|^\s*\.att-/.test(l));
  assert(scoped.length === 0, `unscoped selectors leak into Klim: ${scoped.slice(0, 3).join(" | ")}`);
  console.log("night shift tokens present");
} else if (mode === "wiring") {
  try {
    execFileSync(process.execPath, ["--check", `${WEB}/attendance.js`], { stdio: "pipe" });
    execFileSync(process.execPath, ["--check", `${WEB}/app.js`], { stdio: "pipe" });
  } catch (e) {
    fail("javascript does not parse: " + (e.stderr ? e.stderr.toString() : e.message));
  }
  assert(!/function\s+\$\s*\(/.test(js), "a local $ helper still shadows jQuery");
  const ids = [...js.matchAll(/byId\("([^"]+)"\)/g)].map((m) => m[1]);
  const missing = [...new Set(ids)].filter((id) => !html.includes(`id="${id}"`) && !js.includes(`id="${id}"`));
  assert(missing.length === 0, `script writes to elements that do not exist: ${missing.join(", ")}`);
  for (const hook of ["attendance.css", "attendance.js"]) {
    assert(html.includes(hook), `index.html does not load ${hook}`);
  }
  for (const action of ["enrol", "tab", "role", "remove", "mode", "close", "submit", "pick"]) {
    assert(html.includes(`data-att="${action}"`) || js.includes(`"${action}"`), `action ${action} is not wired`);
  }
  console.log("markup wired");
} else if (mode === "live") {
  const file = process.argv[3];
  assert(file && existsSync(file), `missing DOM dump ${file}`);
  const d = JSON.parse(readFileSync(file, "utf8"));
  assert(d.mode === "attendance", `app is in ${d.mode}, not attendance`);
  assert(d.bg === "rgb(23, 16, 41)", `ground is ${d.bg}, expected aubergine rgb(23, 16, 41)`);
  assert(/blur\(\d/.test(String(d.blur)), `glass panel has no backdrop blur (${d.blur})`);
  assert(d.count === d.rows, `hero says ${d.count} in but ${d.rows} rows are on site`);
  assert(d.roles === 3, `expected three camera roles, found ${d.roles}`);
  assert(d.feeds === 0 || d.feed !== "No camera", `a feed is connected but the stage says ${d.feed}`);
  assert(d.feeds === 0 || !/stage-dot(?!\slive)/.test(String(d.dot)) || d.feedStatus !== "live",
    `live feed ${d.feed} is not marked live`);
  assert(d.heroFont && /Sniglet/.test(d.heroFont), `hero count is not in Sniglet (${d.heroFont})`);
  assert(d.fontsLoaded >= 2, `only ${d.fontsLoaded} local faces loaded`);
  assert(d.errors === 0, `${d.errors} uncaught page errors`);
  assert(Array.isArray(d.contrast) && d.contrast.length >= 8, "text contrast was not measured");
  const low = (d.contrast || []).filter((c) => !c.ok);
  assert(low.length === 0, "text below WCAG AA: " +
    low.map((c) => `${c.label} ${c.fg} on ${c.bg} = ${c.ratio}:1, needs ${c.need}`).join("; "));
  assert(d.overflowX === 0, `page scrolls sideways by ${d.overflowX}px`);
  console.log("console renders as specified");
} else {
  console.error("usage: node scripts/check_attendance_ui.mjs fonts|styles|wiring|live <dump.json>");
  process.exit(2);
}
