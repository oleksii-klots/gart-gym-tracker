/* Behavioural contract for the catalog detail polish (catalog-detail-polish
 * F6–F8): colour-coded metadata badges, one typography for both step lists,
 * and the two-option «Оригінал» / «Українською» step switch whose active
 * option is visible and whose taps never refetch.
 *
 * Runs static/app.js in a bare vm context with a stub DOM + recorded event
 * listeners, so the real template functions and click handler are exercised.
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
  const listeners = {};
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
    listeners,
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
    addEventListener: (name, fn) => {
      if (!listeners[name]) listeners[name] = [];
      listeners[name].push(fn);
    },
    focus: () => {},
    isConnected: true,
  };
}

function loadApp({ lang = "uk" } = {}) {
  const els = {};
  const byId = (id) => {
    if (!els[id]) els[id] = makeEl(id);
    return els[id];
  };
  const storage = {};
  if (lang) storage[LANG_KEY] = lang;
  const calls = [];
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
  const fetchStub = async (url, options = {}) => {
    calls.push({ url, method: options.method || "GET", body: options.body || null });
    return { ok: true, status: 200, json: async () => ({}) };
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
    fetch: fetchStub,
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
  sandbox.wireEvents();
  return { sandbox, els, storage, calls };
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
    rep_range: "8-12",
    measure: "reps",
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

function openDetail(app, ex = exercise()) {
  app.sandbox.__ex = ex;
  vm.runInContext(`
    state.catalog.detail = __ex;
    state.view = "catalog-detail";
    state.muscleGroups = [{ id: "chest", name: "Груди", name_en: "Chest" }];
    state.catalog.groups = [{ id: "chest", name: "Груди" }];
    renderCatalogDetail();
  `, app.sandbox);
  return app.els["catalog-detail"].innerHTML;
}

function dispatchClick(app, selector, clickSelector, dataset = {}) {
  const el = app.els[selector];
  const handlers = (el.listeners && el.listeners.click) || [];
  assert.ok(handlers.length > 0, `no click handler wired on #${selector}`);
  const event = {
    target: { closest: (sel) => (sel === clickSelector ? { setAttribute: () => {}, dataset } : null) },
  };
  handlers.forEach((handler) => handler(event));
}

const LEVEL_CASES = [
  { value: "beginner", en: "Beginner", uk: "Початківець" },
  { value: "intermediate", en: "Intermediate", uk: "Середній" },
  { value: "expert", en: "Expert", uk: "Досвідчений" },
];

const TYPE_CASES = [
  { value: "compound", en: "Compound", uk: "Базова" },
  { value: "isolation", en: "Isolation", uk: "Ізолююча" },
];

/* ------------------------------------------------------------------ F6 */
test("every level and type renders a rounded badge with its value class and localized text", () => {
  for (const lang of ["uk", "en"]) {
    const app = loadApp({ lang });
    for (const item of LEVEL_CASES) {
      const html = openDetail(app, exercise({ level: item.value }));
      const badge = `<span class="meta-badge meta-badge--level meta-badge--level-${item.value}">${item[lang]}</span>`;
      assert.ok(html.includes(badge), `${lang} level ${item.value}: ${badge}`);
    }
    for (const item of TYPE_CASES) {
      const html = openDetail(app, exercise({ type: item.value }));
      const badge = `<span class="meta-badge meta-badge--type meta-badge--type-${item.value}">${item[lang]}</span>`;
      assert.ok(html.includes(badge), `${lang} type ${item.value}: ${badge}`);
    }
    const html = openDetail(app, exercise());
    assert.match(html, /class="meta-badge meta-badge--group meta-badge--group-chest">(Chest|Груди)/);
    assert.match(html, /class="meta-badge meta-badge--equipment meta-badge--equipment-barbell">(Barbell|Штанга)/);
    assert.match(html, /class="catalog-meta__label">(Group|Група)</);
  }
});

function cssBlock(marker) {
  const start = STYLES_CSS.indexOf(marker);
  assert.ok(start >= 0, marker);
  return STYLES_CSS.slice(start + marker.length, STYLES_CSS.indexOf("}", start));
}

test("group and equipment stay neutral while level and type carry distinct tones in CSS", () => {
  const badge = cssBlock(".meta-badge {");
  assert.match(badge, /border-radius:\s*999px;/);
  assert.match(badge, /font-size:\s*0\.75rem;/);
  assert.match(badge, /background:\s*var\(--surface\);/);
  assert.match(badge, /border:\s*1px solid var\(--border\);/);
  assert.match(badge, /color:\s*var\(--muted\);/);

  const tone = (suffix) => cssBlock(`.meta-badge--${suffix} {`);
  assert.match(tone("level-beginner"), /var\(--good\)/);
  assert.match(tone("level-intermediate"), /var\(--accent\)/);
  assert.match(tone("level-expert"), /var\(--warn\)/);
  assert.match(tone("type-compound"), /var\(--accent\)/);
  assert.match(tone("type-isolation"), /#a78bfa/);
  // Unknown enums have no rule and inherit the neutral base.
  assert.ok(!STYLES_CSS.includes(".meta-badge--level-legendary"));
});

test("unknown enum values still render a neutral badge instead of blank or plain text", () => {
  const app = loadApp({ lang: "uk" });
  const html = openDetail(app, exercise({ level: "legendary", type: "weird" }));
  assert.match(html, /class="meta-badge meta-badge--level meta-badge--level-legendary">legendary</);
  assert.match(html, /class="meta-badge meta-badge--type meta-badge--type-weird">weird</);
});

test("catalog list card reuses the detail badge tones and drops its plain meta join", () => {
  const en = loadApp({ lang: "en" });
  const cardEn = en.sandbox.catalogCard(exercise());
  assert.match(cardEn, /class="catalog-card__meta"><span class="meta-badge meta-badge--type meta-badge--type-compound">Compound<\/span>/);
  assert.match(cardEn, /class="meta-badge meta-badge--equipment meta-badge--equipment-barbell">Barbell</);
  assert.match(cardEn, /class="meta-badge meta-badge--level meta-badge--level-beginner">Beginner</);
  assert.ok(!cardEn.includes("Compound · Barbell"), "no plain text meta line remains");

  const uk = loadApp({ lang: "uk" });
  const cardUk = uk.sandbox.catalogCard(exercise());
  assert.match(cardUk, /class="meta-badge meta-badge--type meta-badge--type-compound">Базова</);
  assert.match(cardUk, /class="meta-badge meta-badge--equipment meta-badge--equipment-barbell">Штанга</);
  assert.match(cardUk, /class="meta-badge meta-badge--level meta-badge--level-beginner">Початківець</);

  const noLevel = en.sandbox.catalogCard(exercise({ level: null }));
  assert.doesNotMatch(noLevel, /meta-badge--level/);
  assert.equal((noLevel.match(/class="meta-badge /g) || []).length, 2);
});

test("missing metadata values still omit their rows", () => {
  const app = loadApp({ lang: "en" });
  const html = openDetail(app, exercise({ level: null, equipment: null }));
  assert.doesNotMatch(html, /meta-badge--level/);
  assert.doesNotMatch(html, /meta-badge--equipment/);
  assert.doesNotMatch(html, />Level</);
  // Group and type rows remain.
  assert.match(html, /meta-badge--group/);
  assert.match(html, /meta-badge--type/);
  assert.equal((html.match(/class="catalog-meta__row"/g) || []).length, 2);
});

/* ------------------------------------------------------------------ F7 */
test("both language step lists have no secondary typography rule", () => {
  assert.ok(!STYLES_CSS.includes(".instructions__steps--original"));
  assert.ok(!APP_SOURCE.includes(".instructions__steps--original"));
  const steps = cssBlock(".instructions__steps {");
  assert.match(steps, /font-size:\s*0\.85rem;/);
  assert.match(steps, /line-height:\s*1\.45;/);
  assert.ok(!/color:/.test(steps));

  for (const lang of ["uk", "en"]) {
    const app = loadApp({ lang });
    openDetail(app);
    vm.runInContext("state.catalog.stepsOpen = true; renderCatalogDetail();", app.sandbox);
    for (const original of [false, true]) {
      vm.runInContext(`state.catalog.original = ${original}; renderCatalogDetail();`, app.sandbox);
      const html = app.els["catalog-detail"].innerHTML;
      assert.match(html, /<ol id="instructions-steps" class="instructions__steps"/);
      assert.ok(!html.includes("instructions__steps--original"));
      assert.match(html, new RegExp(`data-lang="${original ? (lang === "en" ? "uk" : "en") : lang}"`));
    }
  }
});

/* ------------------------------------------------------------------ F8 */
test("the switch shows both options with exactly one active option in each language", () => {
  const en = loadApp({ lang: "en" });
  const htmlEn = openDetail(en);
  assert.match(htmlEn, /class="instructions__lang" role="group"/);
  assert.equal((htmlEn.match(/data-instructions-lang=/g) || []).length, 2);
  assert.match(htmlEn, /class="instructions__lang-btn is-active"[^>]*data-instructions-lang="en"[^>]*aria-pressed="true">Original</);
  assert.match(htmlEn, /class="instructions__lang-btn"[^>]*data-instructions-lang="uk"[^>]*aria-pressed="false">Українською</);
  assert.equal((htmlEn.match(/is-active/g) || []).length, 1);

  const uk = loadApp({ lang: "uk" });
  const htmlUk = openDetail(uk);
  assert.match(htmlUk, /class="instructions__lang-btn"[^>]*data-instructions-lang="en"[^>]*aria-pressed="false">Оригінал</);
  assert.match(htmlUk, /class="instructions__lang-btn is-active"[^>]*data-instructions-lang="uk"[^>]*aria-pressed="true">Українською</);
  assert.equal((htmlUk.match(/is-active/g) || []).length, 1);
});

test("tapping the other option flips the active option and data-lang with zero API calls", () => {
  const app = loadApp({ lang: "uk" });
  openDetail(app);
  const before = app.calls.length;

  dispatchClick(app, "view-catalog-detail", "[data-instructions-lang]", { instructionsLang: "en" });
  assert.equal(vm.runInContext("state.catalog.original", app.sandbox), true);
  assert.equal(app.els["instructions-steps"].dataset.lang, "en");
  assert.match(app.els["instructions-steps"].innerHTML, /Lie on the bench/);
  assert.doesNotMatch(app.els["instructions-steps"].innerHTML, /Ляжте на лаву/);
  assert.equal(app.calls.length, before);

  vm.runInContext("renderCatalogDetail();", app.sandbox);
  const after = app.els["catalog-detail"].innerHTML;
  assert.match(after, /class="instructions__lang-btn is-active"[^>]*data-instructions-lang="en"[^>]*aria-pressed="true">Оригінал</);
  assert.match(after, /class="instructions__lang-btn"[^>]*data-instructions-lang="uk"[^>]*aria-pressed="false">Українською</);

  dispatchClick(app, "view-catalog-detail", "[data-instructions-lang]", { instructionsLang: "uk" });
  assert.equal(vm.runInContext("state.catalog.original", app.sandbox), false);
  assert.equal(app.els["instructions-steps"].dataset.lang, "uk");
  assert.match(app.els["instructions-steps"].innerHTML, /Ляжте на лаву/);
  assert.equal(app.calls.length, before);
});

test("tapping the already-active option is a no-op", () => {
  const app = loadApp({ lang: "uk" });
  openDetail(app);
  const before = app.calls.length;
  const htmlBefore = app.els["catalog-detail"].innerHTML;

  dispatchClick(app, "view-catalog-detail", "[data-instructions-lang]", { instructionsLang: "uk" });
  vm.runInContext("renderCatalogDetail();", app.sandbox);
  assert.equal(vm.runInContext("state.catalog.original", app.sandbox), false);
  assert.equal(app.els["catalog-detail"].innerHTML, htmlBefore);
  assert.equal(app.calls.length, before);
});

test("single-language steps render no switch in either interface language", () => {
  const custom = exercise({ instructions: ["Підніми ноги"], instructions_en: [] });
  for (const lang of ["en", "uk"]) {
    const app = loadApp({ lang });
    const html = openDetail(app, custom);
    assert.match(html, /Підніми ноги/);
    assert.ok(!html.includes("data-instructions-lang"));
    assert.ok(!html.includes('role="group"'));
    assert.match(html, /data-catalog-steps-toggle/);
  }
});

test("a language switch resets the steps to the new primary list", async () => {
  const uk = loadApp({ lang: "uk" });
  openDetail(uk);
  dispatchClick(uk, "view-catalog-detail", "[data-instructions-lang]", { instructionsLang: "en" });
  assert.equal(vm.runInContext("state.catalog.original", uk.sandbox), true);
  vm.runInContext('applyLanguage("en")', uk.sandbox);
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(vm.runInContext("state.catalog.original", uk.sandbox), false);
  assert.match(uk.els["catalog-detail"].innerHTML, /data-lang="en"/);
  assert.match(uk.els["catalog-detail"].innerHTML, /Lie on the bench/);
  assert.match(uk.els["catalog-detail"].innerHTML, /class="instructions__lang-btn is-active"[^>]*data-instructions-lang="en"[^>]*aria-pressed="true">Original</);

  const en = loadApp({ lang: "en" });
  openDetail(en);
  dispatchClick(en, "view-catalog-detail", "[data-instructions-lang]", { instructionsLang: "uk" });
  assert.equal(vm.runInContext("state.catalog.original", en.sandbox), true);
  vm.runInContext('applyLanguage("uk")', en.sandbox);
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(vm.runInContext("state.catalog.original", en.sandbox), false);
  assert.match(en.els["catalog-detail"].innerHTML, /data-lang="uk"/);
  assert.match(en.els["catalog-detail"].innerHTML, /Ляжте на лаву/);
});
