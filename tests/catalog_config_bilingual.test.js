/* Behavioural contract for the bilingual configure panel and the catalog list
 * card badges (catalog-config-bilingual F9–F10):
 * - in `en` a bilingual row shows and edits `name_en` / `instructions_en`; the
 *   canonical `name` / `instructions` stay untouched;
 * - in `uk` (and for custom rows without translations) the panel edits the
 *   canonical fields, showing the stored text verbatim;
 * - an untouched form sends no fields at all;
 * - catalog list cards render type / equipment / level as the detail's
 *   `.meta-badge` ovals and omit a missing value without a stray separator.
 *
 * Runs static/app.js in a bare vm context with a stub DOM so the real
 * templates and `collectConfigPatch()` are exercised.
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const APP_SOURCE = fs.readFileSync(path.join(ROOT, "static", "app.js"), "utf8");
const STYLES_CSS = fs.readFileSync(path.join(ROOT, "static", "styles.css"), "utf8");
const Draft = require(path.join(ROOT, "static", "draft.js"));
const Timer = require(path.join(ROOT, "static", "timer.js"));
const I18n = require(path.join(ROOT, "static", "i18n.js"));
const LANG_KEY = "gymTracker." + "lang";

function makeEl(id) {
  const attrs = {};
  const classes = new Set();
  return {
    id,
    hidden: true,
    innerHTML: "",
    textContent: "",
    value: "",
    title: "",
    disabled: false,
    checked: false,
    dataset: {},
    style: { width: "" },
    classList: {
      add: (name) => classes.add(name),
      remove: (name) => classes.delete(name),
      toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)),
      contains: (name) => classes.has(name),
    },
    setAttribute: (name, value) => { attrs[name] = String(value); },
    getAttribute: (name) => (name in attrs ? attrs[name] : null),
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
    focus: () => {},
    isConnected: true,
  };
}

function loadApp({ lang = "en", respond = null } = {}) {
  const els = {};
  const calls = [];
  const byId = (id) => {
    if (!els[id]) els[id] = makeEl(id);
    return els[id];
  };
  const storage = {};
  if (lang) storage[LANG_KEY] = lang;
  const document = {
    title: "",
    documentElement: makeEl("html"),
    body: { classList: { add: () => {}, remove: () => {} } },
    addEventListener: () => {},
    querySelector: (selector) => (typeof selector === "string" && selector[0] === "#" ? byId(selector.slice(1)) : null),
    querySelectorAll: () => [],
    getElementById: (id) => byId(id),
    createElement: () => makeEl(""),
  };
  const sandbox = {
    Draft,
    Timer,
    I18n,
    document,
    console,
    window: {
      addEventListener: () => {},
      removeEventListener: () => {},
      scrollY: 0,
      scrollTo: () => {},
      matchMedia: () => ({ matches: false, addEventListener: () => {} }),
      setInterval: () => 1,
      clearInterval: () => {},
    },
    navigator: { onLine: true },
    localStorage: {
      getItem: (key) => (key in storage ? storage[key] : null),
      setItem: (key, value) => { storage[key] = String(value); },
      removeItem: (key) => { delete storage[key]; },
    },
    location: { href: "http://localhost/", origin: "http://localhost", pathname: "/" },
    fetch: async (url, options = {}) => {
      const method = String(options.method || "GET").toUpperCase();
      const body = options.body === undefined ? null : JSON.parse(options.body);
      calls.push({ url, method, body });
      const reply = respond ? await respond({ url, method, body }) : null;
      return { ok: true, status: 200, json: async () => (reply || {}) };
    },
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    URL,
    URLSearchParams,
    Intl,
    AbortController,
    confirm: () => false,
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return { sandbox, els, byId, calls };
}

function exercise(extra = {}) {
  return Object.assign({
    id: 5,
    name: "Жим лежачи",
    name_en: "Bench press",
    notes: "Тримайте лопатки зведеними",
    notes_en: "Keep shoulder blades pinned",
    muscle_group_id: "chest",
    muscle_group_name: "Груди",
    type: "compound",
    equipment: "barbell",
    measure: "reps",
    rep_range: "8-12",
    rest_seconds: 90,
    level: "beginner",
    risk_zones: [],
    secondary_muscles: [],
    instructions: ["Ляжте на лаву", "Опустіть штангу"],
    instructions_en: ["Lie on the bench", "Lower the bar"],
    active: true,
    source_id: "bench_press",
  }, extra);
}

function customExercise(extra = {}) {
  return exercise({
    id: 9,
    name: "Моя вправа",
    name_en: null,
    notes: "моя нотатка",
    notes_en: null,
    instructions: ["Підніми ноги"],
    instructions_en: [],
    active: true,
    source_id: null,
    ...extra,
  });
}

function openPanel(app, ex) {
  vm.runInContext("state.catalog.configureOpen = true;", app.sandbox);
  return app.sandbox.catalogConfigPanel(ex);
}

/* Objects returned from the vm realm have its prototypes; compare plain copies. */
function plain(value) {
  return JSON.parse(JSON.stringify(value));
}

/* Fill the panel the way the browser would: values read back from the HTML. */
function fillFormFromPanel(app, ex) {
  const html = openPanel(app, ex);
  const nameMatch = html.match(/id="config-name"[^>]*value="([^"]*)"/);
  const stepsMatch = html.match(/id="config-steps"[^>]*>([\s\S]*?)<\/textarea>/);
  const notesMatch = html.match(/id="config-notes"[^>]*>([\s\S]*?)<\/textarea>/);
  assert.ok(nameMatch, "panel renders the name input");
  assert.ok(stepsMatch, "panel renders the steps textarea");
  const unescape = (s) => s.replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
  app.byId("config-name").value = unescape(nameMatch[1]);
  app.byId("config-steps").value = unescape(stepsMatch[1]);
  app.byId("config-notes").value = unescape(notesMatch ? notesMatch[1] : "");
  app.byId("config-reps").value = ex.rep_range;
  app.byId("config-rest").value = String(ex.rest_seconds);
  app.byId("config-type").value = ex.type;
  app.byId("config-equipment").value = ex.equipment;
  return app;
}

/* ------------------------------------------------------- F9 configure panel */
test("EN configure panel shows the English name and English steps of a bilingual row", () => {
  const app = loadApp({ lang: "en" });
  const html = openPanel(app, exercise());
  assert.match(html, /id="config-name"[^>]*value="Bench press"/);
  assert.match(html, /id="config-steps"[^>]*>Lie on the bench\nLower the bar<\/textarea>/);
  assert.doesNotMatch(html, /Жим лежачи/);
  assert.doesNotMatch(html, /Ляжте на лаву/);
  // Labels follow the active language too.
  assert.match(html, /How to perform/);
});

test("UK configure panel shows the canonical Ukrainian name and steps", () => {
  const app = loadApp({ lang: "uk" });
  const html = openPanel(app, exercise());
  assert.match(html, /id="config-name"[^>]*value="Жим лежачи"/);
  assert.match(html, /id="config-steps"[^>]*>Ляжте на лаву\nОпустіть штангу<\/textarea>/);
  assert.doesNotMatch(html, /Bench press/);
});

test("custom row without a translation shows its verbatim canonical text in EN", () => {
  const app = loadApp({ lang: "en" });
  const html = openPanel(app, customExercise());
  assert.match(html, /id="config-name"[^>]*value="Моя вправа"/);
  assert.match(html, /id="config-steps"[^>]*>Підніми ноги<\/textarea>/);
});

test("panel values are escaped, not injected as markup", () => {
  const app = loadApp({ lang: "en" });
  const html = openPanel(app, exercise({ name_en: 'Press <b>"x"</b>' }));
  assert.ok(!html.includes("<b>"));
  assert.match(html, /Press &lt;b&gt;&quot;x&quot;&lt;\/b&gt;/);
});

test("EN collectConfigPatch sends only instructions_en when steps change on a bilingual row", () => {
  const app = loadApp({ lang: "en" });
  const ex = exercise();
  fillFormFromPanel(app, ex);
  app.byId("config-steps").value = "Lie on the bench\nLower the bar slowly";
  const fields = app.sandbox.collectConfigPatch(ex);
  assert.deepEqual(plain(fields), { instructions_en: ["Lie on the bench", "Lower the bar slowly"] });
  assert.equal("instructions" in fields, false);
  assert.equal("name" in fields, false);
  assert.equal("notes" in fields, false);
});

test("EN collectConfigPatch sends only name_en when the name changes on a bilingual row", () => {
  const app = loadApp({ lang: "en" });
  const ex = exercise();
  fillFormFromPanel(app, ex);
  app.byId("config-name").value = "Flat bench press";
  const fields = app.sandbox.collectConfigPatch(ex);
  assert.deepEqual(plain(fields), { name_en: "Flat bench press" });
});

test("UK collectConfigPatch sends the canonical name and instructions", () => {
  const app = loadApp({ lang: "uk" });
  const ex = exercise();
  fillFormFromPanel(app, ex);
  app.byId("config-name").value = "Жим штанги лежачи";
  app.byId("config-steps").value = "Ляжте на лаву\nОпустіть повільно";
  const fields = app.sandbox.collectConfigPatch(ex);
  assert.deepEqual(plain(fields), {
    name: "Жим штанги лежачи",
    instructions: ["Ляжте на лаву", "Опустіть повільно"],
  });
  assert.equal("name_en" in fields, false);
  assert.equal("instructions_en" in fields, false);
});

test("EN custom row without a translation edits the canonical columns", () => {
  const app = loadApp({ lang: "en" });
  const ex = customExercise();
  fillFormFromPanel(app, ex);
  app.byId("config-name").value = "Моя нова вправа";
  app.byId("config-steps").value = "Підніми ноги вище";
  const fields = app.sandbox.collectConfigPatch(ex);
  assert.deepEqual(plain(fields), {
    name: "Моя нова вправа",
    instructions: ["Підніми ноги вище"],
  });
});

test("an untouched panel sends nothing in either language", () => {
  for (const lang of ["en", "uk"]) {
    const app = loadApp({ lang });
    const ex = exercise();
    fillFormFromPanel(app, ex);
    const fields = app.sandbox.collectConfigPatch(ex);
    assert.deepEqual(plain(fields), {}, `${lang}: untouched form must send no fields`);
  }
});

test("saving English steps mirrors instructions_en onto the detail so EN repaints the new list", async () => {
  const ex = exercise();
  const app = loadApp({
    lang: "en",
    respond: ({ method }) => (method === "PATCH" ? { ...ex } : null),
  });
  app.sandbox.__ex = ex;
  vm.runInContext("state.catalog.detail = __ex;", app.sandbox);
  const updated = await app.sandbox.patchExercise(ex.id, {
    instructions_en: ["Lie on the bench", "Press up"],
  });
  assert.equal(app.calls[0].method, "PATCH");
  assert.deepEqual(plain(app.calls[0].body), { instructions_en: ["Lie on the bench", "Press up"] });
  assert.deepEqual(plain(updated.instructions_en), ["Lie on the bench", "Press up"]);
  const detail = vm.runInContext("state.catalog.detail", app.sandbox);
  assert.deepEqual(plain(detail.instructions_en), ["Lie on the bench", "Press up"]);
  assert.deepEqual(plain(detail.instructions), ["Ляжте на лаву", "Опустіть штангу"]);
  const html = app.sandbox.catalogDetailHtml(detail);
  assert.match(html, /Press up/);
  assert.doesNotMatch(html, /Lower the bar/);
});

/* -------------------------------------------------------- F10 list card badges */
test("list card renders type, equipment and level as detail badges in both languages", () => {
  for (const lang of ["en", "uk"]) {
    const app = loadApp({ lang });
    const html = app.sandbox.catalogCard(exercise());
    const typeLabel = lang === "en" ? "Compound" : "Базова";
    const equipmentLabel = lang === "en" ? "Barbell" : "Штанга";
    const levelLabel = lang === "en" ? "Beginner" : "Початківець";
    assert.ok(
      html.includes(`<span class="meta-badge meta-badge--type meta-badge--type-compound">${typeLabel}</span>`),
      `${lang} type badge`
    );
    assert.ok(
      html.includes(`<span class="meta-badge meta-badge--equipment meta-badge--equipment-barbell">${equipmentLabel}</span>`),
      `${lang} equipment badge`
    );
    assert.ok(
      html.includes(`<span class="meta-badge meta-badge--level meta-badge--level-beginner">${levelLabel}</span>`),
      `${lang} level badge`
    );
    // The old plain joined meta string is gone.
    assert.ok(!html.includes(`${typeLabel} · ${equipmentLabel}`), `${lang}: no plain meta join`);
  }
});

test("list card omits a missing level badge without a stray separator", () => {
  const app = loadApp({ lang: "en" });
  const html = app.sandbox.catalogCard(exercise({ level: null }));
  assert.match(html, /meta-badge--type-compound/);
  assert.match(html, /meta-badge--equipment-barbell/);
  assert.doesNotMatch(html, /meta-badge--level/);
  assert.ok(!html.includes(" · "), "no separator text between badges");
  assert.equal((html.match(/class="meta-badge /g) || []).length, 2, "exactly the two remaining badges");
});

test("the card and detail badges share one helper and the meta row wraps", () => {
  const app = loadApp({ lang: "en" });
  const ex = exercise();
  const cardBadge = app.sandbox.catalogCard(ex).match(/<span class="meta-badge[^"]*">[^<]*<\/span>/)[0];
  const detail = app.sandbox.catalogDetailHtml(ex);
  assert.ok(detail.includes(cardBadge), "detail renders the same badge markup");
  assert.ok(APP_SOURCE.includes('function metaBadge(field, value, raw)'));

  const start = STYLES_CSS.indexOf(".catalog-card__meta {");
  assert.ok(start >= 0, "missing .catalog-card__meta rule");
  const block = STYLES_CSS.slice(start, STYLES_CSS.indexOf("}", start));
  assert.match(block, /display:\s*flex;/);
  assert.match(block, /flex-wrap:\s*wrap;/);
  assert.match(block, /gap:\s*4px 6px;/);
  assert.match(block, /margin-top:\s*4px;/);
  assert.ok(!/font-size:/.test(block), "no plain text font-size on the badge row");
  assert.ok(!/color:/.test(block), "no plain text color on the badge row");
});
