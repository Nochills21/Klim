// Gate checks for the shipped attendance console: evergreen/ivory, Bricolage, one token set.
//
// These assertions describe the stylesheet that is actually in klim/ui/web, not an
// older design. The live check needs a DOM dump from a running app; until one is
// produced from the current build, that gate stays unchecked in GATES.md.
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
  const files = ["bricolage-grotesque-var.woff2"];
  for (const f of files) {
    assert(existsSync(`${WEB}/fonts/${f}`), `missing local font ${f}`);
  }
  const faces = css.match(/@font-face\s*\{[^}]*\}/g) || [];
  assert(faces.length >= 1, "expected at least one @font-face block");
  for (const face of faces) {
    const urls = [...face.matchAll(/url\("([^"]+)"\)/g)].map((m) => m[1]);
    assert(urls.length > 0, "font-face without a url");
    for (const url of urls) {
      assert(url.startsWith("fonts/"), `font-face not local: ${url}`);
      assert(existsSync(`${WEB}/${url}`), `font-face points at a missing file: ${url}`);
    }
  }
  for (const [name, text] of [["css", css], ["html", html], ["js", js]]) {
    assert(!/fonts\.googleapis|fonts\.gstatic/.test(text), `${name} still asks for a remote font`);
  }
  console.log("fonts self-hosted");
} else if (mode === "styles") {
  for (const token of ["--board: var(--k-ink)", "--paper: var(--k-ivory)", "--pine: var(--k-sage-ink)", "--stamp: var(--k-rust)"]) {
    assert(css.includes(token), `missing token ${token}`);
  }
  const tokens = readFileSync(`${WEB}/tokens.css`, "utf8");
  for (const token of ["--k-ink: #0c1713", "--k-ivory: #f2ebdd", "--k-sage-ink: #38614d", "--k-amber: #c08329", "--k-rust: #9c3f28"]) {
    assert(tokens.includes(token), `tokens.css is missing ${token}`);
  }
  assert(/"Bricolage"/.test(css), "the stylesheet does not use the Bricolage face");
  for (const gone of ["#171029", "--night-800", "Sniglet", "Nunito"]) {
    assert(!css.includes(gone), `stylesheet still carries the superseded Night Shift asset ${gone}`);
  }
  assert(/prefers-reduced-motion/.test(css), "reduced motion not honoured");
  assert(/:focus-visible/.test(css), "no visible keyboard focus");
  assert(/body\.mode-attendance #att \{ display: flex; \}/.test(css), "attendance mode does not show the console");
  const scoped = css.split("\n").filter((l) => /\{\s*$/.test(l) && !/^\s*@/.test(l)
    && !/^#att/.test(l) && !/^body\./.test(l) && !/^\s*\.(glass|stage|hero|card|who|att-)/.test(l));
  assert(scoped.length === 0, `unscoped selectors leak into Klim: ${scoped.slice(0, 3).join(" | ")}`);
  console.log("attendance tokens present");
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
  assert(d.bg === "rgb(14, 27, 22)", `ground is ${d.bg}, expected evergreen rgb(14, 27, 22)`);
  assert(d.count === d.rows, `hero says ${d.count} in but ${d.rows} rows are on site`);
  assert(d.roles === 3, `expected three camera roles, found ${d.roles}`);
  assert(d.feeds === 0 || d.feed !== "No camera", `a feed is connected but the stage says ${d.feed}`);
  assert(d.feeds === 0 || !/stage-dot(?!\slive)/.test(String(d.dot)) || d.feedStatus !== "live",
    `live feed ${d.feed} is not marked live`);
  assert(d.heroFont && /Bricolage/.test(d.heroFont), `hero count is not in Bricolage (${d.heroFont})`);
  assert(d.fontsLoaded >= 1, `only ${d.fontsLoaded} local faces loaded`);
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
