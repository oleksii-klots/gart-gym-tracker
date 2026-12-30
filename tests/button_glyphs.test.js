/* Rendered-label checks for the button-glyph convention.
 *
 * Run one case:   node tests/button_glyphs.test.js <case>
 * Run all cases:  node tests/button_glyphs.test.js
 *
 * `static/app.js` boots in a bare vm context with a stub DOM, so every label
 * below comes from the real template or the real paint function — no source
 * grep. The static shell is asserted from the Python side.
 */
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const APP_SOURCE = fs.readFileSync(path.join(ROOT, "static", "app.js"), "utf8");
const Draft = require(path.join(ROOT, "static", "draft.js"));
const Timer = require(path.join(ROOT, "static", "timer.js"));
const I18n = require(path.join(ROOT, "static", "i18n.js"));

function stubNode(overrides) {
  const noop = () => {};
  const attributes = {};
  return Object.assign(
    {
      hidden: true,
      innerHTML: "",
      textContent: "",
      value: "",
      dataset: {},
      style: {},
      disabled: false,
      checked: false,
      classList: { add: noop, remove: noop, toggle: noop, contains: () => false },
      setAttribute: (name, value) => { attributes[name] = String(value); },
      getAttribute: (name) => (name in attributes ? attributes[name] : null),
      addEventListener: noop,
      appendChild: noop,
      querySelector: () => null,
      querySelectorAll: () => [],
      focus: noop,
    },
    overrides || {}
  );
}

function loadApp(nodes) {
  const noop = () => {};
  const registry = Object.assign({}, nodes || {});
  const document = {
    addEventListener: noop,
    querySelector: (selector) => (selector in registry ? registry[selector] : null),
    querySelectorAll: () => [],
    getElementById: (id) => (("#" + id) in registry ? registry["#" + id] : null),
    createElement: stubNode,
    documentElement: stubNode(),
    body: stubNode(),
    readyState: "loading",
  };
  const sandbox = {
    Draft,
    Timer,
    I18n,
    document,
    console,
    window: {
      addEventListener: noop, removeEventListener: noop, scrollY: 0, scrollTo: noop,
      matchMedia: () => ({ matches: false, addEventListener: noop }),
      setInterval, clearInterval,
    },
    navigator: { onLine: true, serviceWorker: { register: () => Promise.resolve() } },
    localStorage: { getItem: () => null, setItem: noop, removeItem: noop },
    location: { href: "http://localhost/", origin: "http://localhost", pathname: "/" },
    fetch: () => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}) }),
    setTimeout, clearTimeout, setInterval, clearInterval,
    alert: noop, confirm: () => false, URL, URLSearchParams, Intl, AbortController,
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return sandbox;
}

const EXERCISE = {
  id: 1, name: "Жим лежачи", muscle_group_id: "chest", muscle_group_name: "Груди",
  type: "compound", equipment: "barbell", rep_range: "8-10", rest_seconds: 90,
  source_id: "bench_press", active: true, level: "beginner", shoulder_safe: true,
  pinned_core: false, secondary_muscles: [],
  instructions: ["Крок один"], instructions_en: ["Step one"], notes: "",
};

function labels(html) {
  const out = [];
  const re = /<button\b[^>]*>([\s\S]*?)<\/button>/g;
  let match = re.exec(html);
  while (match) {
    out.push(match[1].replace(/<[^>]+>/g, "").trim());
    match = re.exec(html);
  }
  return out;
}

function buttonLabel(html, attr) {
  const re = new RegExp("<button\\b[^>]*" + attr + "[^>]*>([\\s\\S]*?)<\\/button>");
  const match = re.exec(html);
  return match ? match[1].replace(/<[^>]+>/g, "").trim() : null;
}

function ariaLabels(html) {
  const out = [];
  const re = /aria-label="([^"]*)"/g;
  let match = re.exec(html);
  while (match) {
    out.push(match[1]);
    match = re.exec(html);
  }
  return out;
}

const CASES = {
  /* One representative control per screen group, rendered by the real code. */
  screenLabels() {
    const app = loadApp();
    vm.runInContext("state.ai.enabled = true;", app);
    const detail = JSON.parse(JSON.stringify(EXERCISE));
    const detailHtml = app.catalogDetailHtml(detail);
    const chips = app.detailActions(detail);
    const sessionNote = app.sessionNoteBlock({ id: 7, notes: "" });
    const sessionNoteFilled = app.sessionNoteBlock({ id: 7, notes: "вага 40 кг" });
    const sessionPanel = app.sessionCoachPanel({ id: 7, exercise_id: 3, instructions: ["Крок"] });
    const steps = buttonLabel(sessionPanel, "data-session-steps-toggle");
    const draft = Object.assign({}, detail, { has_steps: true, instructionsLoaded: true });
    const draftPanel = app.draftCoachPanel(draft);
    const draftStepsLabel = buttonLabel(draftPanel, "data-draft-steps");
    return {
      detailChips: labels(chips),
      detailHtml: labels(detailHtml),
      instructionLabels: labels(app.instructionsSection(detail)),
      sessionNote: labels(sessionNote),
      sessionNoteFilled: labels(sessionNoteFilled),
      sessionSteps: steps ? [steps] : [],
      draftSteps: draftStepsLabel ? [draftStepsLabel] : [],
      coach: labels(app.coachPanel(3, "session-9")),
      pin: labels(app.draftPinChip(detail)),
      hideActive: labels(app.detailActiveChip(detail)),
      hideRestore: labels(app.detailActiveChip(Object.assign({}, detail, { active: false }))),
      aria: ariaLabels(chips + detailHtml + sessionNote + sessionPanel + app.coachPanel(3, "s-9")),
    };
  },

  /* A toggle shows exactly one glyph in each state, and a second paint does not
   * double it (the paint assigns textContent, it never prefixes). */
  toggleStates() {
    const pause = stubNode();
    const record = stubNode();
    const app = loadApp({
      "#workout-timer": stubNode(),
      "#btn-workout-pause": pause,
      "#btn-workout-record": record,
      "#workout-timer-elapsed": stubNode(),
      "#workout-timer-saved": stubNode(),
    });
    vm.runInContext(
      "state.session = { id: 1 };" +
      "state.workoutTimer = { startedAtMs: Date.now() - 60000, accumulatedMs: 0, paused: false };",
      app
    );
    app.renderWorkoutTimer();
    const pausedLabel = pause.textContent;
    app.renderWorkoutTimer();
    const repaintLabel = pause.textContent;
    const recordLabel = record.textContent;
    vm.runInContext("state.workoutTimer.paused = true;", app);
    app.renderWorkoutTimer();
    const runningLabel = pause.textContent;
    return { pausedLabel, repaintLabel, runningLabel, recordLabel };
  },

  /* The out-of-scope set: filter chips and a catalog card row carry no glyph. */
  outOfScope() {
    const groups = stubNode();
    const app = loadApp({ "#catalog-groups": groups });
    vm.runInContext(
      "state.catalog.groups = [{ id: 'chest', name: 'Груди' }];" +
      "state.catalog.filters = { group: '', q: '', equipment: '', level: '', only_inactive: false };",
      app
    );
    app.renderCatalogFilters();
    const filterLabels = labels(groups.innerHTML);
    const noPhoto = Object.assign(JSON.parse(JSON.stringify(EXERCISE)), { source_id: "" });
    return {
      filterLabels,
      cardLabels: labels(app.catalogCard(noPhoto)),
      pickerLabels: labels(`<button class="picker__item" type="button"><span>Жим лежачи</span></button>`),
    };
  },
};

if (process.argv[2]) {
  const run = CASES[process.argv[2]];
  if (!run) throw new Error("unknown case " + process.argv[2]);
  process.stdout.write(JSON.stringify(run()));
} else {
  const all = {};
  for (const name of Object.keys(CASES)) all[name] = CASES[name]();
  process.stdout.write(JSON.stringify(all, null, 2));
}
