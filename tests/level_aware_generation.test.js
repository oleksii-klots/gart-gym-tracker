/* DOM-free checks for the difficulty ceiling in the shell
 * (`2026-12-12-level-aware-generation` §4).
 *
 * The contract:
 *
 * * the «Налаштувати» select loads the stored ceiling and saves it with the
 *   other fields — a payload without it states the default instead of failing;
 * * the editor's add list (the picker) hides rows above the ceiling, and a
 *   one-off steering override decides that ceiling, not the stored setting;
 * * the plan's summary line names the ceiling only when it is not the default,
 *   so a default plan's text is unchanged.
 *
 * Run one case:   node tests/level_aware_generation.test.js <case>
 * Run all cases:  node tests/level_aware_generation.test.js
 *
 * tests/test_level_aware_generation.py runs each case from a pytest test named
 * after the contract, so a failure names the rule that broke.
 */
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const APP_SOURCE = fs.readFileSync(path.join(ROOT, "static", "app.js"), "utf8");
const Draft = require(path.join(ROOT, "static", "draft.js"));
const I18n = require(path.join(ROOT, "static", "i18n.js"));

/* `static/app.js` is a classic script whose only top-level side effect is the
 * DOMContentLoaded listener, so a registry-backed document lets the render
 * functions really run and their output be read back by id. */
function loadApp() {
  const noop = () => {};
  const makeEl = (id) => ({
    id,
    hidden: true,
    innerHTML: "",
    textContent: "",
    value: "",
    dataset: {},
    style: {},
    disabled: false,
    checked: false,
    classList: { add: noop, remove: noop, toggle: noop, contains: () => false },
    setAttribute: noop,
    getAttribute: () => null,
    addEventListener: noop,
    appendChild: noop,
    querySelector: () => null,
    querySelectorAll: () => [],
    focus: noop,
  });
  const els = {};
  const byId = (id) => {
    if (!els[id]) els[id] = makeEl(id);
    return els[id];
  };
  const document = {
    addEventListener: noop,
    querySelector: (selector) => {
      if (typeof selector !== "string" || selector[0] !== "#") return null;
      return byId(selector.slice(1));
    },
    querySelectorAll: () => [],
    getElementById: (id) => byId(id),
    createElement: () => makeEl(""),
    documentElement: makeEl("html"),
    body: makeEl("body"),
    readyState: "loading",
  };
  const calls = [];
  let answer = {};
  const fetchStub = async (url, options) => {
    const opts = options || {};
    calls.push({ url: String(url), method: opts.method || "GET", body: opts.body || null });
    return {
      ok: true,
      status: 200,
      statusText: "",
      json: async () => answer,
    };
  };
  const sandbox = {
    Draft,
    I18n,
    document,
    console,
    window: {
      addEventListener: noop,
      removeEventListener: noop,
      scrollY: 0,
      scrollTo: noop,
      matchMedia: () => ({ matches: false, addEventListener: noop }),
    },
    navigator: { onLine: true, serviceWorker: { register: () => Promise.resolve() } },
    localStorage: { getItem: () => null, setItem: noop, removeItem: noop },
    location: { href: "http://localhost/", origin: "http://localhost", pathname: "/" },
    fetch: fetchStub,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    alert: noop,
    confirm: () => false,
    URL,
    URLSearchParams,
    Intl,
    AbortController,
  };
  sandbox.globalThis = sandbox;
  sandbox.__els = els;
  sandbox.__calls = calls;
  sandbox.__answer = (value) => {
    answer = value;
  };
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return sandbox;
}

/* One picker row, shaped like the API payload. */
function row(id, name, level) {
  return {
    id,
    name,
    name_en: null,
    source_id: null,
    muscle_group_id: "chest",
    type: "compound",
    equipment: "dumbbell",
    rep_range: "8-12",
    rest_seconds: 90,
    shoulder_safe: true,
    risk_zones: [],
    active: true,
    level,
    secondary_muscles: null,
    notes: null,
    has_steps: false,
  };
}

const POOL = [
  row(1, "Жим гантелей лежачи", "beginner"),
  row(2, "Жим штанги лежачи", "intermediate"),
  row(3, "Жим штанги стоячи", "expert"),
  row(4, "Без рівня", null),
];

/* A draft payload holding two rows, for the summary cases. */
const draft = () => ({
  template_id: 1,
  template_name: "День 1",
  total_exercises: 2,
  warnings: [],
  groups: [
    {
      muscle_group_id: "chest",
      muscle_group_name: "Груди",
      exercise_ids: [1, 2],
      exercises: [row(1, "Жим гантелей лежачи", "beginner"), row(2, "Жим штанги лежачи", "intermediate")],
    },
  ],
});

/* Every picker name the list rendered, in order. */
const renderedNames = `
  const rendered = (POOL) => {
    state.picker = {
      target: "session",
      muscle_group_id: "chest",
      exerciseId: null,
      mode: "add",
      groupId: "chest",
      pool: POOL,
      query: "",
      loading: false,
    };
    renderPicker();
    return __els["picker-list"].innerHTML;
  };
`;

const CASES = {
  /* The stored ceiling narrows the editor's add list; a row with no level is
   * unknown, not hard, and the expert ceiling hides nothing. */
  pickerHidesRowsAboveTheStoredCeiling: `
    (() => {
      ${renderedNames}
      state.steering.overrides = null;
      state.settings = { max_level: "beginner" };
      const beginner = rendered(${JSON.stringify(POOL)});
      state.settings = { max_level: "intermediate" };
      const intermediate = rendered(${JSON.stringify(POOL)});
      state.settings = { max_level: "expert" };
      const expert = rendered(${JSON.stringify(POOL)});
      state.settings = {};
      const missing = rendered(${JSON.stringify(POOL)});
      return {
        beginner: [beginner.includes("Жим гантелей лежачи"), beginner.includes("Жим штанги лежачи"), beginner.includes("Без рівня")],
        intermediate: [intermediate.includes("Жим штанги лежачи"), intermediate.includes("Без рівня"), intermediate.includes("Жим штанги стоячи")],
        expert: [expert.includes("Жим штанги лежачи"), expert.includes("Жим штанги стоячи")],
        missingTier: [missing.includes("Жим штанги лежачи"), missing.includes("Жим штанги стоячи")],
      };
    })()
  `,

  /* A one-off steering override is what built the draft, so the picker obeys
   * it rather than the wider stored setting. */
  pickerFollowsTheAppliedOverride: `
    (() => {
      ${renderedNames}
      state.settings = { max_level: "expert" };
      state.steering.overrides = { max_level: "beginner" };
      const html = rendered(${JSON.stringify(POOL)});
      state.steering.overrides = null;
      return {
        hidesIntermediate: !html.includes("Жим штанги лежачи"),
        keepsBeginner: html.includes("Жим гантелей лежачи"),
        keepsUnknown: html.includes("Без рівня"),
      };
    })()
  `,

  /* The summary line states a non-default ceiling and leaves the default one
   * exactly as the pre-ceiling release wrote it. */
  summaryNamesOnlyANonDefaultCeiling: `
    (() => {
      state.workout = ${JSON.stringify(draft())};
      state.steering.overrides = null;
      const meta = (settings) => {
        state.settings = settings;
        renderWorkout();
        return __els["header-meta"].textContent;
      };
      const defaulted = meta({ max_level: "intermediate" });
      const missingTier = meta({});
      const beginner = meta({ max_level: "beginner" });
      state.steering.overrides = { max_level: "beginner" };
      state.settings = { max_level: "intermediate" };
      renderWorkout();
      const overridden = __els["header-meta"].textContent;
      state.steering.overrides = null;
      return {
        defaulted,
        missingTier,
        beginner,
        overridden,
        beginnerMeta: __els["header-meta"].textContent,
      };
    })()
  `,

  /* Loading states the stored ceiling, falls back to the default when the
   * payload has none, and saving posts it with the other four fields. */
  settingsRoundTripTheCeiling: `
    (async () => {
      __answer({
        per_group_count: 3,
        compound_min: 1,
        rotation_window: 3,
        allowed_repeats: 2,
        active_restrictions: [],
        max_level: "beginner",
        language: "uk",
      });
      await loadSettings();
      const loaded = __els["set-max-level"].value;
      __answer({
        per_group_count: 3,
        compound_min: 1,
        rotation_window: 3,
        allowed_repeats: 2,
        active_restrictions: [],
        language: "uk",
      });
      await loadSettings();
      const missing = __els["set-max-level"].value;
      __els["set-count"].value = "3";
      __els["set-compound-min"].value = "1";
      __els["set-rotation"].value = "3";
      __els["set-repeats"].value = "2";
      __els["set-max-level"].value = "expert";
      __answer({});
      await saveSettings();
      const put = __calls.filter((call) => call.method === "PUT");
      return {
        loaded,
        missing,
        sent: put.length ? JSON.parse(put[put.length - 1].body) : null,
        stored: state.settings,
      };
    })()
  `,
};

async function runAll() {
  const out = {};
  for (const [name, body] of Object.entries(CASES)) {
    out[name] = await vm.runInContext(body, loadApp());
  }
  return out;
}

const name = process.argv[2];
if (name) {
  if (!CASES[name]) {
    console.error(`unknown case: ${name}`);
    process.exit(2);
  }
  Promise.resolve(vm.runInContext(CASES[name], loadApp())).then((value) => {
    process.stdout.write(JSON.stringify(value));
  });
} else {
  runAll().then((out) => process.stdout.write(JSON.stringify(out, null, 2)));
}
