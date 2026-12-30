/* Language plumbing contract (bilingual-ui §5.1): the language switch updates
 * the shell, persists through PUT /api/settings, re-renders the open screen in
 * place and never touches the draft, pins, session, rest or workout timer.
 *
 * Runs `static/app.js` in a bare vm context with a stub DOM, exactly like the
 * other DOM-level tests.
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
  };
}

function loadApp({ hint = null, settings = null, fetchAnswer = null } = {}) {
  const els = {};
  const byId = (id) => {
    if (!els[id]) els[id] = makeEl(id);
    return els[id];
  };
  const storage = {};
  if (hint) storage["gymTracker." + "lang"] = hint;
  const calls = [];
  const html = makeEl("");
  const document = {
    title: "",
    documentElement: html,
    body: { classList: { add: () => {}, remove: () => {} } },
    addEventListener: () => {},
    querySelector: (selector) => {
      if (typeof selector !== "string" || selector[0] !== "#") return null;
      return byId(selector.slice(1));
    },
    querySelectorAll: () => [],
    getElementById: (id) => byId(id),
    createElement: () => makeEl(""),
  };
  const fetchStub = async (url, options = {}) => {
    calls.push({ url, method: options.method || "GET", body: options.body || null });
    if (url === "/api/settings" && (options.method || "GET") === "PUT") {
      const payload = JSON.parse(options.body);
      const saved = Object.assign({}, settings || {}, payload);
      return { ok: true, status: 200, json: async () => saved };
    }
    if (url === "/api/settings") {
      return { ok: true, status: 200, json: async () => settings };
    }
    if (fetchAnswer) return fetchAnswer(url, options);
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
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return { sandbox, els, html, storage, calls };
}

function exercise(extra = {}) {
  return Object.assign({
    id: 5,
    name: "Тяга",
    name_en: "Barbell Deadlift",
    notes: "нотатка",
    notes_en: "note",
    muscle_group_id: "back",
    muscle_group_name: "Спина",
    type: "compound",
    equipment: "barbell",
    rep_range: "8-12",
    measure: "reps",
    rest_seconds: 90,
    level: "beginner",
    risk_zones: [],
    instructions: ["Крок 1"],
    instructions_en: ["Step 1"],
  }, extra);
}

function seedDraft(sandbox) {
  const rows = [exercise()];
  const workout = {
    groups: [{
      muscle_group_id: "back",
      muscle_group_name: "Спина",
      exercise_ids: [5],
      exercises: rows,
    }],
    warnings: [],
  };
  const session = {
    id: 9,
    day_name: "Тренування",
    date: "2026-12-14",
    complete: false,
    completed_count: 0,
    exercise_count: 1,
    exercises: [Object.assign({ id: 21, exercise_id: 5, completed: false }, exercise())],
  };
  sandbox.__seed = { workout, session };
  vm.runInContext(`
    state.muscleGroups = [{ id: "back", name: "Спина", name_en: "Back" }];
    state.settings = {
      language: "uk", per_group_count: 3, compound_min: 1,
      rotation_window: 3, allowed_repeats: 2, max_level: "intermediate",
    };
    state.workout = __seed.workout;
    state.pinned.set(5, { groupId: "back", exercise: __seed.workout.groups[0].exercises[0] });
    state.session = __seed.session;
    state.rest = { itemId: 21, name: "Тяга", restSeconds: 90, endsAtMs: Date.now() + 60000, finished: false };
    state.workoutTimer = { startedAtMs: Date.now() - 5000, accumulatedMs: 0, paused: false };
    renderWorkout();
  `, sandbox);
  return vm.runInContext(`({ workout: state.workout, pinned: state.pinned, session: state.session,
    rest: state.rest, workoutTimer: state.workoutTimer })`, sandbox);
}

test("a stored localStorage hint is applied as the first-paint language", () => {
  const app = loadApp({ hint: "en" });
  assert.equal(app.html.getAttribute("lang"), "en");
  assert.equal(vm.runInContext("document.title", app.sandbox), "GART: Gym Tracker & Coach");
  assert.equal(vm.runInContext("LANG", app.sandbox), "en");
});

test("switching language persists through PUT /api/settings and updates the shell", async () => {
  const app = loadApp({
    hint: "uk",
    settings: {
      language: "uk", per_group_count: 3, compound_min: 1,
      rotation_window: 3, allowed_repeats: 2, max_level: "intermediate",
    },
  });
  seedDraft(app.sandbox);
  vm.runInContext('applyLanguage("en")', app.sandbox);
  await new Promise((resolve) => setImmediate(resolve));
  const puts = app.calls.filter((call) => call.method === "PUT" && call.url === "/api/settings");
  assert.equal(puts.length, 1);
  assert.deepEqual(JSON.parse(puts[0].body), {
    per_group_count: 3,
    compound_min: 1,
    rotation_window: 3,
    allowed_repeats: 2,
    max_level: "intermediate",
    language: "en",
  });
  assert.equal(vm.runInContext("LANG", app.sandbox), "en");
  assert.equal(app.html.getAttribute("lang"), "en");
  assert.equal(vm.runInContext("document.title", app.sandbox), "GART: Gym Tracker & Coach");
  assert.equal(app.storage["gymTracker." + "lang"], "en");
  assert.match(app.els["menu-training-hint"].textContent, /Intermediate · 3 exercises/);
});

test("switching language re-renders Workout and Session copy in place and keeps live state", async () => {
  const app = loadApp({
    hint: "uk",
    settings: {
      language: "uk", per_group_count: 3, compound_min: 1,
      rotation_window: 3, allowed_repeats: 2, max_level: "intermediate",
    },
  });
  const before = seedDraft(app.sandbox);
  assert.match(app.els["workout-output"].innerHTML, /Тяга/);
  assert.match(app.els["workout-output"].innerHTML, /exercise__name-en/);

  vm.runInContext('applyLanguage("en")', app.sandbox);
  await new Promise((resolve) => setImmediate(resolve));
  const english = app.els["workout-output"].innerHTML;
  assert.match(english, /Barbell Deadlift/);
  assert.doesNotMatch(english, /exercise__name-en/);
  assert.match(english, /Compound/);
  assert.match(english, /8-12 reps/);
  assert.match(english, /Rest 90 s/);
  assert.match(english, /Beginner/);

  vm.runInContext('state.view = "session"; applyLanguage("en")', app.sandbox);
  await new Promise((resolve) => setImmediate(resolve));
  assert.match(app.els["session-output"].innerHTML, /Barbell Deadlift/);
  assert.match(app.els["session-output"].innerHTML, /⏱ 90 s/);

  const after = vm.runInContext(`({ workout: state.workout, pinned: state.pinned, session: state.session,
    rest: state.rest, workoutTimer: state.workoutTimer })`, app.sandbox);
  assert.equal(after.workout, before.workout);
  assert.equal(after.pinned, before.pinned);
  assert.equal(after.session, before.session);
  assert.equal(after.rest, before.rest);
  assert.equal(after.rest.endsAtMs, before.rest.endsAtMs);
  assert.equal(after.workoutTimer, before.workoutTimer);
  assert.equal(after.workoutTimer.startedAtMs, before.workoutTimer.startedAtMs);
  assert.equal(after.pinned.size, 1);

  vm.runInContext('applyLanguage("uk")', app.sandbox);
  await new Promise((resolve) => setImmediate(resolve));
  const ukrainian = app.els["workout-output"].innerHTML;
  assert.match(ukrainian, /Тяга/);
  assert.match(ukrainian, /exercise__name-en/);
  assert.match(ukrainian, /Базова/);
  assert.match(ukrainian, /8-12 повт\./);
  assert.match(ukrainian, /Відпочинок 90 с/);
  assert.match(ukrainian, /Початківець/);
});

test("loadSettings reconciles the server language over the localStorage hint without a PUT", async () => {
  const app = loadApp({
    hint: "en",
    settings: {
      language: "uk", per_group_count: 3, compound_min: 1,
      rotation_window: 3, allowed_repeats: 2, active_restrictions: [],
      max_level: "beginner",
    },
  });
  await vm.runInContext("loadSettings()", app.sandbox);
  assert.equal(vm.runInContext("LANG", app.sandbox), "uk");
  assert.equal(app.html.getAttribute("lang"), "uk");
  assert.equal(app.storage["gymTracker." + "lang"], "uk");
  assert.equal(app.els["set-max-level"].value, "beginner");
  assert.equal(app.calls.filter((call) => call.method === "PUT").length, 0);
});
