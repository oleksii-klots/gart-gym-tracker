/* Bilingual UI contract (bilingual-ui §5.2 / §7.2): the catalog card, detail
 * screen, how-to steps and toggle, coach presets, templates and history render
 * from static/i18n.js in the active language — English primary in `en`, the
 * Ukrainian primary layout in `uk`.
 *
 * Run: node --test tests/bilingual_ui.test.js
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const APP_SOURCE = fs.readFileSync(path.join(ROOT, "static", "app.js"), "utf8");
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

function loadApp({ lang = "en", fetchAnswer = null } = {}) {
  const els = {};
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
  const fetchStub = async (url, options = {}) => {
    if (fetchAnswer) {
      const answer = await fetchAnswer(url, options);
      if (answer) return answer;
    }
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
  return { sandbox, els };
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
    risk_zones: ["knee"],
    secondary_muscles: ["triceps", "shoulders"],
    instructions: ["Ляжте на лаву", "Опустіть штангу"],
    instructions_en: ["Lie on the bench", "Lower the bar"],
    active: true,
    source_id: "bench_press",
  }, extra);
}

test("catalog card renders English primary without a duplicate subtitle in en and the muted subtitle in uk", () => {
  const en = loadApp({ lang: "en" });
  const htmlEn = en.sandbox.catalogCard(exercise());
  assert.match(htmlEn, /Bench press/);
  assert.doesNotMatch(htmlEn, /exercise__name-en/);
  assert.match(htmlEn, /⚠ Knee/);
  assert.match(htmlEn, /Compound/);
  assert.match(htmlEn, /Barbell/);
  assert.match(htmlEn, /Beginner/);
  assert.match(htmlEn, /class="meta-badge meta-badge--type meta-badge--type-compound">Compound</);
  assert.match(htmlEn, /class="meta-badge meta-badge--equipment meta-badge--equipment-barbell">Barbell</);
  assert.match(htmlEn, /class="meta-badge meta-badge--level meta-badge--level-beginner">Beginner</);
  assert.match(htmlEn, /aria-label="Open exercise: Bench press"/);

  const uk = loadApp({ lang: "uk" });
  const htmlUk = uk.sandbox.catalogCard(exercise());
  assert.match(htmlUk, /Жим лежачи/);
  assert.match(htmlUk, /exercise__name-en[^>]*>Bench press/);
  assert.match(htmlUk, /⚠ Коліно/);
  assert.match(htmlUk, /Базова/);
  assert.match(htmlUk, /Штанга/);
  assert.match(htmlUk, /Початківець/);
  assert.match(htmlUk, /class="meta-badge meta-badge--type meta-badge--type-compound">Базова</);
  assert.match(htmlUk, /class="meta-badge meta-badge--equipment meta-badge--equipment-barbell">Штанга</);
  assert.match(htmlUk, /class="meta-badge meta-badge--level meta-badge--level-beginner">Початківець</);

  // Custom exercise without name_en shows no subtitle in either language.
  const custom = exercise({ name: "Моя вправа", name_en: null, notes: null, notes_en: null, risk_zones: [], secondary_muscles: [] });
  assert.doesNotMatch(en.sandbox.catalogCard(custom), /exercise__name-en/);
  assert.doesNotMatch(uk.sandbox.catalogCard(custom), /exercise__name-en/);
});

test("detail screen localizes name, note, metadata, heading, steps and the secondary toggle", () => {
  const en = loadApp({ lang: "en" });
  const detailEn = en.sandbox.catalogDetailHtml(exercise());
  assert.match(detailEn, /Bench press/);
  assert.doesNotMatch(detailEn, /exercise__name-en/);
  assert.match(detailEn, /Keep shoulder blades pinned/);
  assert.doesNotMatch(detailEn, /Тримайте лопатки/);
  assert.match(detailEn, /How to perform/);
  assert.match(detailEn, /data-catalog-steps-toggle/);
  assert.match(detailEn, /aria-expanded="false"/);
  assert.match(detailEn, /id="instructions-steps"[^>]*hidden/);
  assert.match(detailEn, /Lie on the bench/);
  assert.match(detailEn, /Lower the bar/);
  assert.match(detailEn, /role="group"/);
  assert.match(detailEn, /class="instructions__lang-btn is-active"[^>]*data-instructions-lang="en"[^>]*aria-pressed="true">Original</);
  assert.match(detailEn, /class="instructions__lang-btn"[^>]*data-instructions-lang="uk"[^>]*aria-pressed="false">Українською</);
  assert.match(detailEn, /data-lang="en"/);
  assert.match(detailEn, />Group<\/span>/);
  assert.match(detailEn, />Chest<\/span>/);
  assert.match(detailEn, /Secondary muscles/);
  assert.match(detailEn, /Triceps/);
  assert.match(detailEn, /Shoulders/);
  assert.match(detailEn, /📥 Add to workout/);

  const uk = loadApp({ lang: "uk" });
  const detailUk = uk.sandbox.catalogDetailHtml(exercise());
  assert.match(detailUk, /Жим лежачи/);
  assert.match(detailUk, /exercise__name-en[^>]*>Bench press/);
  assert.match(detailUk, /Тримайте лопатки зведеними/);
  assert.match(detailUk, /Як виконувати/);
  assert.match(detailUk, /data-catalog-steps-toggle/);
  assert.match(detailUk, /aria-expanded="false"/);
  assert.match(detailUk, /id="instructions-steps"[^>]*hidden/);
  assert.match(detailUk, /Ляжте на лаву/);
  assert.match(detailUk, /class="instructions__lang-btn"[^>]*data-instructions-lang="en"[^>]*aria-pressed="false">Оригінал</);
  assert.match(detailUk, /class="instructions__lang-btn is-active"[^>]*data-instructions-lang="uk"[^>]*aria-pressed="true">Українською</);
  assert.match(detailUk, /data-lang="uk"/);
  assert.match(detailUk, /Груди/);
  assert.match(detailUk, /Трицепс/);
  assert.match(detailUk, /📥 Додати в тренування/);
});

test("the two-option switch swaps to the other step list and back", () => {
  const en = loadApp({ lang: "en" });
  const ex = exercise();
  vm.runInContext("state.catalog.original = true;", en.sandbox);
  const swapped = en.sandbox.instructionsSection(ex);
  assert.match(swapped, /Ляжте на лаву/);
  assert.doesNotMatch(swapped, /Lie on the bench/);
  assert.match(swapped, /data-lang="uk"/);
  assert.match(swapped, /class="instructions__lang-btn is-active"[^>]*data-instructions-lang="uk"[^>]*aria-pressed="true">Українською</);
  assert.match(swapped, /class="instructions__lang-btn"[^>]*data-instructions-lang="en"[^>]*aria-pressed="false">Original</);
  vm.runInContext("state.catalog.original = false;", en.sandbox);
  const primary = en.sandbox.instructionsSection(ex);
  assert.match(primary, /Lie on the bench/);
  assert.match(primary, /class="instructions__lang-btn is-active"[^>]*data-instructions-lang="en"[^>]*aria-pressed="true">Original</);

  const uk = loadApp({ lang: "uk" });
  vm.runInContext("state.catalog.original = true;", uk.sandbox);
  const swappedUk = uk.sandbox.instructionsSection(ex);
  assert.match(swappedUk, /Lie on the bench/);
  assert.match(swappedUk, /data-lang="en"/);
  assert.match(swappedUk, /class="instructions__lang-btn is-active"[^>]*data-instructions-lang="en"[^>]*aria-pressed="true">Оригінал</);
});

test("custom steps with only Ukrainian instructions render verbatim in both modes with no switch", () => {
  const custom = exercise({ name: "Моя вправа", name_en: null, instructions: ["Підніми ноги"], instructions_en: [] });
  for (const lang of ["en", "uk"]) {
    const app = loadApp({ lang });
    const detail = app.sandbox.catalogDetailHtml(custom);
    assert.match(detail, /Підніми ноги/);
    assert.doesNotMatch(detail, /data-instructions-lang/);
    assert.doesNotMatch(detail, /role="group"/);
    assert.match(detail, /data-catalog-steps-toggle/);
    assert.match(detail, /data-lang="uk"/);
  }
});

test("coach safety preset names active zones in the active language and stays neutral when none are active", () => {
  const en = loadApp({ lang: "en" });
  vm.runInContext('state.restrictions = ["knee", "lower_back"];', en.sandbox);
  const enChip = en.sandbox.coachPanel(5, "catalog");
  assert.match(enChip, /🛡️ Safety: Knee, Lower back/);
  assert.match(enChip, /data-coach-mode="safety"/);
  assert.match(enChip, /🎯 Technique tips/);
  assert.match(enChip, /🔀 Alternatives/);
  assert.match(enChip, /💬 Ask/);
  vm.runInContext("state.restrictions = [];", en.sandbox);
  assert.match(en.sandbox.coachPanel(5, "catalog"), /🛡️ Safety/);

  const uk = loadApp({ lang: "uk" });
  vm.runInContext('state.restrictions = ["knee", "lower_back"];', uk.sandbox);
  const ukChip = uk.sandbox.coachPanel(5, "catalog");
  assert.match(ukChip, /🛡️ Безпека: Коліно, Поперек/);
  assert.match(ukChip, /🎯 Підказки з техніки/);
  vm.runInContext("state.restrictions = [];", uk.sandbox);
  assert.match(uk.sandbox.coachPanel(5, "catalog"), /🛡️ Безпека/);
});

test("templates screen localizes starter names, group names and actions while keeping user names verbatim", () => {
  const starterUk = "🏋️ День 1 · Спина / Груди / Руки";
  const seeded = {
    templates: [
      { id: 1, name: starterUk, groups: [{ muscle_group_id: "back", muscle_group_name: "Спина", exercise_count: 2 }] },
      { id: 2, name: "My split", groups: [{ muscle_group_id: "chest", muscle_group_name: "Груди", exercise_count: null }] },
    ],
    muscleGroups: [
      { id: "back", name: "Спина", name_en: "Back" },
      { id: "chest", name: "Груди", name_en: "Chest" },
    ],
  };
  const en = loadApp({ lang: "en" });
  en.sandbox.__seed = seeded;
  vm.runInContext("state.templates = __seed.templates; state.muscleGroups = __seed.muscleGroups; renderTemplatesScreen();", en.sandbox);
  const htmlEn = en.els["templates-list"].innerHTML;
  assert.match(htmlEn, /🏋️ Day 1 · Back \/ Chest \/ Arms/);
  assert.match(htmlEn, /Back · 2/);
  assert.match(htmlEn, /My split/);
  assert.match(htmlEn, /Chest · Auto/);
  assert.match(htmlEn, /✏️ Edit/);
  assert.match(htmlEn, /🗑️ Delete/);
  assert.match(htmlEn, /groups: 1/);

  const uk = loadApp({ lang: "uk" });
  uk.sandbox.__seed = seeded;
  vm.runInContext("state.templates = __seed.templates; state.muscleGroups = __seed.muscleGroups; renderTemplatesScreen();", uk.sandbox);
  const htmlUk = uk.els["templates-list"].innerHTML;
  assert.match(htmlUk, /🏋️ День 1 · Спина \/ Груди \/ Руки/);
  assert.match(htmlUk, /Спина · 2/);
  assert.match(htmlUk, /Груди · Авто/);
  assert.match(htmlUk, /✏️ Редагувати/);
  assert.match(htmlUk, /груп: 1/);
  // The empty state is localized too.
  vm.runInContext("state.templates = []; renderTemplatesScreen();", uk.sandbox);
  assert.match(uk.els["templates-list"].innerHTML, /Шаблонів ще немає/);
});

test("session notes show notes_en in en and the stored Ukrainian note in uk", () => {
  const item = { id: 7, notes: "нотатка", notes_en: "note" };
  const en = loadApp({ lang: "en" });
  const enHtml = en.sandbox.sessionNoteBlock(item);
  assert.match(enHtml, /My note/);
  assert.match(enHtml, />note</);
  assert.doesNotMatch(enHtml, /нотатка/);
  assert.match(enHtml, /📝 Edit/);
  const uk = loadApp({ lang: "uk" });
  const ukHtml = uk.sandbox.sessionNoteBlock(item);
  assert.match(ukHtml, /Моя нотатка/);
  assert.match(ukHtml, />нотатка</);
  assert.match(ukHtml, /📝 Змінити/);
  // Custom note with no notes_en renders verbatim in both languages.
  assert.match(en.sandbox.sessionNoteBlock({ id: 7, notes: "моя нотатка" }), />моя нотатка</);
});

test("catalog group chips localize in en and uk", () => {
  const groups = [
    { id: "back", name: "Спина", name_en: "Back" },
    { id: "chest", name: "Груди", name_en: "Chest" },
  ];
  const en = loadApp({ lang: "en" });
  en.sandbox.__groups = groups;
  vm.runInContext("state.catalog.groups = __groups; renderCatalogFilters();", en.sandbox);
  const enLabels = Array.from(en.els["catalog-groups"].innerHTML.matchAll(/aria-pressed="[^"]*">([^<]+)</g)).map(m => m[1]);
  assert.deepEqual(enLabels, ["All", "Back", "Chest"]);
  const uk = loadApp({ lang: "uk" });
  uk.sandbox.__groups = groups;
  vm.runInContext("state.catalog.groups = __groups; renderCatalogFilters();", uk.sandbox);
  const ukLabels = Array.from(uk.els["catalog-groups"].innerHTML.matchAll(/aria-pressed="[^"]*">([^<]+)</g)).map(m => m[1]);
  assert.deepEqual(ukLabels, ["Усі", "Спина", "Груди"]);
});

test("the last-workout hint renders relative days in the active language", () => {
  const pad = (n) => String(n).padStart(2, "0");
  const iso = (daysAgo) => {
    const d = new Date();
    d.setUTCDate(d.getUTCDate() - daysAgo);
    return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
  };
  const check = (lang, daysAgo, expected) => {
    const app = loadApp({ lang });
    app.sandbox.__session = { date: iso(daysAgo), day_name: "🏋️ День 1 · Спина / Груди / Руки" };
    vm.runInContext("state.lastSession = __session; renderLastSessionHint();", app.sandbox);
    const text = app.els["last-session-hint"].textContent;
    assert.ok(text.includes(expected), `${lang} ${daysAgo}: ${text}`);
  };
  check("en", 0, "today");
  check("en", 1, "yesterday");
  check("en", 2, "2 days ago");
  check("en", 5, "5 days ago");
  check("uk", 0, "сьогодні");
  check("uk", 1, "вчора");
  check("uk", 2, "2 дні тому");
  check("uk", 5, "5 днів тому");
  check("uk", 21, "21 день тому");
  const en = loadApp({ lang: "en" });
  en.sandbox.__session = { date: iso(0), day_name: "🏋️ День 1 · Спина / Груди / Руки" };
  vm.runInContext("state.lastSession = __session; renderLastSessionHint();", en.sandbox);
  assert.match(en.els["last-session-hint"].textContent, /🏋️ Day 1 · Back \/ Chest \/ Arms · today/);
});

test("history renders localized day names, metrics and English exercise titles in en", async () => {
  const session = {
    id: 9,
    date: "2026-12-14",
    day_name: "🏋️ День 1 · Спина / Груди / Руки",
    complete: true,
    completed_count: 1,
    exercise_count: 1,
    duration_minutes: 45,
    calories: 300,
    body_weight: 80.5,
    feel_rating: 2,
    discomfort: true,
    user_notes: null,
    exercises: [exercise()],
  };
  const en = loadApp({
    lang: "en",
    fetchAnswer: (url) => (url.startsWith("/api/sessions?limit=50")
      ? { ok: true, status: 200, json: async () => [session] }
      : null),
  });
  await vm.runInContext("loadHistory()", en.sandbox);
  const htmlEn = en.els["history-output"].innerHTML;
  assert.match(htmlEn, /🏋️ Day 1 · Back \/ Chest \/ Arms/);
  assert.match(htmlEn, /45 min/);
  assert.match(htmlEn, /300 kcal/);
  assert.match(htmlEn, /exercises: 1/);
  assert.match(htmlEn, /Weight: 80.5 kg/);
  assert.match(htmlEn, /Feel: OK/);
  assert.match(htmlEn, /⚠ Discomfort/);
  assert.match(htmlEn, /Bench press/);
  assert.match(htmlEn, /🔁 Repeat/);
  assert.match(htmlEn, /🗑 Delete/);
});

test("history renders Ukrainian labels in uk", async () => {
  const session = {
    id: 9,
    date: "2026-12-14",
    day_name: "🏋️ День 1 · Спина / Груди / Руки",
    complete: false,
    completed_count: 0,
    exercise_count: 1,
    duration_minutes: 45,
    calories: 300,
    body_weight: 80.5,
    feel_rating: 3,
    discomfort: false,
    exercises: [exercise()],
  };
  const uk = loadApp({
    lang: "uk",
    fetchAnswer: (url) => (url.startsWith("/api/sessions?limit=50")
      ? { ok: true, status: 200, json: async () => [session] }
      : null),
  });
  await vm.runInContext("loadHistory()", uk.sandbox);
  const htmlUk = uk.els["history-output"].innerHTML;
  assert.match(htmlUk, /🏋️ День 1 · Спина \/ Груди \/ Руки/);
  assert.match(htmlUk, /45 хв/);
  assert.match(htmlUk, /вправ: 1/);
  assert.match(htmlUk, /Вага: 80.5 кг/);
  assert.match(htmlUk, /Самопочуття: Важко/);
  assert.match(htmlUk, /Жим лежачи/);
  assert.match(htmlUk, /exercise__name-en[^>]*>Bench press/);
});
