/* Behavioural checks for the default exercise count of a muscle group
 * (`2026-12-13-exercise-library-expansion`, spec «Optional groups default to
 * one exercise»).
 *
 * The contract:
 *
 * * adding `forearms` or `warmup` in «Свій день» stores `exercise_count` 1 and
 *   the count select reads «1», not «Авто»;
 * * the template editor's group toggle stores the same 1 for both;
 * * the four training groups that already started at one (`abs`, `calves`) are
 *   unchanged, and a plain training group (`chest`) still stores `null`
 *   («Авто»);
 * * the request the UI really sends carries that count, so a warmup selection
 *   at 1 asks the generator for exactly one row.
 *
 * Run one case:   node tests/default_count.test.js <case>
 * Run all cases:  node tests/default_count.test.js
 *
 * tests/test_default_count.py runs each case from a pytest test named after the
 * contract and replays the recorded request body against the real generator.
 * Nothing here greps source text.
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
 * DOMContentLoaded listener, so a registry-backed document lets the real render
 * functions run and their markup be read back by id. Every request is recorded
 * with its parsed body so a case can assert the exact wire shape. */
function loadApp(options) {
  const opts = options || {};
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
  const respond = opts.respond || (() => ({ status: 200, body: {} }));
  const fetchStub = (url, init) => {
    const settings = init || {};
    const call = {
      method: String(settings.method || "GET").toUpperCase(),
      url: String(url),
      body: settings.body === undefined ? null : JSON.parse(settings.body),
    };
    calls.push(call);
    const reply = respond(call) || { status: 200, body: {} };
    return Promise.resolve({
      ok: reply.status >= 200 && reply.status < 300,
      status: reply.status,
      statusText: reply.statusText || "",
      json: () => Promise.resolve(reply.body),
    });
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
    __calls: () => calls,
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return { sandbox, els, calls };
}

/* One draft row shaped like the generator's payload. */
function exercise(group) {
  return {
    id: 51,
    name: "Колові обертання руками",
    name_en: "Arm circles",
    muscle_group_id: group,
    muscle_group_name: group === "warmup" ? "Розминка" : "Груди",
    type: "isolation",
    equipment: "bodyweight",
    rep_range: "30-45",
    measure: "seconds",
    rest_seconds: 30,
    shoulder_safe: true,
    risk_zones: [],
    active: true,
    level: "beginner",
    notes: null,
  };
}

/* The responder answers «Згенерувати» with one row per requested group. It is
 * deliberately count-blind: the row COUNT contract is asserted against the real
 * backend in tests/test_default_count.py, from the body recorded here. */
function proposalResponder() {
  return (call) => {
    if (call.url.startsWith("/api/workouts/editor-context")) {
      /* No rotation history in this case: the draft still renders and the two
       * soft warnings stay empty, which is the app's own "history unavailable"
       * shape. */
      return {
        status: 200,
        body: {
          rotation_window: 3,
          allowed_repeats: 1,
          groups: {},
          window_exercise_ids: {},
          previous_exercise_ids: {},
          previous_session: null,
        },
      };
    }
    if (call.url === "/api/workouts/generate") {
      const groups = (call.body.groups || []).map((group) => {
        const rows = [exercise(group.muscle_group_id)];
        return {
          muscle_group_id: group.muscle_group_id,
          muscle_group_name: group.muscle_group_id,
          exercise_count: group.exercise_count,
          exercise_ids: rows.map((row) => row.id),
          exercises: rows,
        };
      });
      return { status: 200, body: { day_name: "Свій день", warnings: [], groups } };
    }
    return { status: 200, body: {} };
  };
}

/* In-sandbox helpers: read the option the count select rendered as selected, so
 * the case proves the control's face, not only the stored number. */
const HELPERS = `
function _selectedOption(html, attribute, groupId) {
  const marker = attribute + '="' + groupId + '"';
  const start = html.indexOf(marker);
  if (start < 0) return null;
  const select = html.slice(start, html.indexOf("</select>", start));
  const match = /<option value="([^"]*)" selected>/.exec(select);
  return match ? match[1] : null;
}
`;

const CASES = {
  /* «Свій день»: the real chip tap for every group the contract names. */
  ownDayCounts: `
    for (const id of ["warmup", "forearms", "chest", "abs", "calves"]) toggleAdHocGroup(id);
    const counts = document.querySelector("#own-day-counts").innerHTML;
    return {
      stored: state.adHocGroups.map((group) => ({
        group: group.muscle_group_id,
        count: group.exercise_count,
      })),
      selected: Object.fromEntries(state.adHocGroups.map((group) => [
        group.muscle_group_id,
        _selectedOption(counts, "data-own-count", group.muscle_group_id),
      ])),
    };`,

  /* The template editor's group toggle: the second add path. */
  editorCounts: `
    openTemplateEditor(null);
    for (const id of ["warmup", "forearms", "chest", "abs", "calves"]) toggleEditorGroup(id);
    const rows = document.querySelector("#template-editor").innerHTML;
    return {
      stored: state.templateEditor.groups.map((group) => ({
        group: group.muscle_group_id,
        count: group.exercise_count,
      })),
      selected: Object.fromEntries(state.templateEditor.groups.map((group) => [
        group.muscle_group_id,
        _selectedOption(rows, "data-editor-count", group.muscle_group_id),
      ])),
    };`,

  /* The wire: «Згенерувати» from the real builder, for an optional group and a
   * plain training group at «Авто». */
  wireBodies: `
    toggleAdHocGroup("warmup");
    await generateWorkout();
    const warmup = __calls().filter((call) => call.url === "/api/workouts/generate").pop();
    toggleAdHocGroup("warmup");
    toggleAdHocGroup("chest");
    await generateWorkout();
    const chest = __calls().filter((call) => call.url === "/api/workouts/generate").pop();
    return {
      warmup: warmup ? warmup.body : null,
      chest: chest ? chest.body : null,
      lastDraftGroups: state.workout ? state.workout.groups.map((group) => group.muscle_group_id) : null,
    };`,
};

async function runCase(name) {
  if (!CASES[name]) {
    console.error(`unknown case: ${name}`);
    process.exit(2);
  }
  const harness = loadApp({ respond: proposalResponder() });
  const value = await vm.runInContext(
    `(async () => { ${HELPERS}\n${CASES[name]}\n})()`,
    harness.sandbox
  );
  return { value, calls: harness.calls };
}

async function runAll() {
  const out = {};
  for (const name of Object.keys(CASES)) out[name] = await runCase(name);
  return out;
}

const name = process.argv[2];
if (name) {
  runCase(name).then((result) => process.stdout.write(JSON.stringify(result)));
} else {
  runAll().then((results) => process.stdout.write(JSON.stringify(results, null, 2)));
}
