/* DOM-free checks for the stale-plan guard (#63, `2026-12-12-restrictions-plan-guard`).
 *
 * The contract:
 *
 * * a zone switched on (or a repeated session) leaves the draft untouched and
 *   raises a banner naming the zone and the offending rows;
 * * «Почати тренування» on a stale plan opens ONE confirmation naming the rows
 *   and zones — confirm posts the unchanged ids, cancel writes and mutates
 *   nothing, and a clean plan still starts on the first tap;
 * * «Перегенерувати» swaps only the offending rows (same group, not risky for an
 *   active zone) and keeps every other id, position and pin; a 409 keeps its row
 *   and leaves the banner up;
 * * the picker states the scope of its list and still shows the empty state for
 *   a name that lives in another muscle group;
 * * the catalog marker output is byte-identical to the pre-change builder.
 *
 * Run one case:   node tests/restrictions_plan_guard.test.js <case>
 * Run all cases:  node tests/restrictions_plan_guard.test.js
 *
 * tests/test_restrictions_plan_guard.py runs each case from a pytest test named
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
const Timer = require(path.join(ROOT, "static", "timer.js"));

/* `static/app.js` is a classic script whose only top-level side effect is the
 * DOMContentLoaded listener, so a registry-backed document lets the render
 * functions really run and their output be read back by id. `fetch` answers are
 * queued per case: {method, contains, status, body}; an unqueued call gets an
 * empty 200 so the tolerant helpers (settings, history, weight) stay quiet. */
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
  const queue = [];
  const fetchStub = async (url, options) => {
    const opts = options || {};
    const call = { url: String(url), method: opts.method || "GET", body: opts.body || null };
    calls.push(call);
    const index = queue.findIndex(
      (entry) => call.url.includes(entry.contains)
        && (!entry.method || entry.method === call.method)
    );
    const answer = index >= 0 ? queue.splice(index, 1)[0] : { status: 200, body: {} };
    return {
      ok: answer.status >= 200 && answer.status < 300,
      status: answer.status,
      statusText: "",
      json: async () => answer.body,
    };
  };
  const sandbox = {
    Draft,
    I18n,
    Timer,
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
  sandbox.__queue = queue;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return sandbox;
}

/* --------------------------------------------------------------- fixtures */
const GROUP_NAMES = {
  quads: "Квадрицепс",
  back: "Спина",
  hamstrings_glutes: "Задня поверхня стегна / сідниці",
};

function exercise(id, name, groupId, zones, extra) {
  return Object.assign(
    {
      id,
      exercise_id: id,
      name,
      name_en: null,
      source_id: null,
      muscle_group_id: groupId,
      muscle_group_name: GROUP_NAMES[groupId] || groupId,
      type: "compound",
      equipment: "barbell",
      rep_range: "8-12",
      rest_seconds: 90,
      shoulder_safe: true,
      risk_zones: zones || [],
      active: true,
      level: null,
      secondary_muscles: null,
      notes: null,
      instructions: [],
      completed: false,
    },
    extra || {}
  );
}

/* A draft in the API's shape: groups in order, `exercise_ids` mirroring rows. */
function draftOf(rows) {
  const groups = [];
  const byId = new Map();
  rows.forEach((row) => {
    let group = byId.get(row.muscle_group_id);
    if (!group) {
      group = {
        muscle_group_id: row.muscle_group_id,
        muscle_group_name: row.muscle_group_name,
        exercise_ids: [],
        exercises: [],
      };
      byId.set(row.muscle_group_id, group);
      groups.push(group);
    }
    group.exercises.push(row);
    group.exercise_ids.push(row.id);
  });
  return { template_id: 1, template_name: "День 1", total_exercises: rows.length, warnings: [], groups };
}

const J = (value) => JSON.stringify(value);

/* Two groups, two rows risky for «Коліно» and two clean ones: enough to prove a
 * swap touches only what it must. */
const kneePlan = () => draftOf([
  exercise(5, "Присідання зі штангою", "quads", ["knee"]),
  exercise(6, "Жим ногами", "quads", []),
  exercise(7, "Румунська тяга", "hamstrings_glutes", ["knee"]),
  exercise(8, "Згинання ніг лежачи", "hamstrings_glutes", []),
]);

const kneePlanLiteral = () => J(kneePlan());

const cleanPlan = () => draftOf([
  exercise(5, "Присідання зі штангою", "quads", []),
  exercise(6, "Жим ногами", "quads", []),
]);

const sessionPayload = (rows) => ({
  id: 77,
  date: "2026-12-12",
  day: 1,
  template_id: 1,
  template_name: "День 1",
  restrictions: ["knee"],
  complete: false,
  exercises: rows,
});

const CASES = {
  /* A zone switched on with a risky row in the plan raises the banner; the name
   * and the zone are stated, and the draft is untouched. */
  bannerNamesTheZoneAndTheOffendingRows: `
    (async () => {
      state.restrictions = ["knee"];
      state.workout = ${kneePlanLiteral()};
      const before = JSON.stringify(Draft.ids(state.workout));
      renderWorkout();
      return {
        hidden: __els["stale-banner"].hidden,
        text: __els["stale-banner-text"].textContent,
        draftUnchanged: JSON.stringify(Draft.ids(state.workout)) === before,
        staleCount: state.draftStale.length,
      };
    })()
  `,

  /* Nothing active, or a plan whose risky zones are not active: no banner. */
  cleanPlanHasNoBanner: `
    (() => {
      state.workout = ${kneePlanLiteral()};
      state.restrictions = [];
      renderWorkout();
      const empty = { hidden: __els["stale-banner"].hidden, text: __els["stale-banner-text"].textContent };
      state.restrictions = ["shoulder"];
      renderWorkout();
      const otherZone = { hidden: __els["stale-banner"].hidden };
      state.workout = ${J(cleanPlan())};
      state.restrictions = ["knee"];
      renderWorkout();
      const clean = { hidden: __els["stale-banner"].hidden };
      return { empty, otherZone, clean };
    })()
  `,

  /* Clearing the zones clears the warning: it is derived, never stored. */
  clearingTheZonesClearsTheBanner: `
    (() => {
      state.restrictions = ["knee"];
      state.workout = ${kneePlanLiteral()};
      renderWorkout();
      const shown = !__els["stale-banner"].hidden;
      state.restrictions = [];
      renderWorkout();
      return { shown, cleared: __els["stale-banner"].hidden, staleCount: state.draftStale.length };
    })()
  `,

  /* The first tap on a stale plan opens one confirmation with the rows, the zone
   * and the explicit question — and posts nothing yet. */
  startOnAStalePlanAsksOnce: `
    (async () => {
      state.restrictions = ["knee"];
      state.workout = ${kneePlanLiteral()};
      renderWorkout();
      await startSession();
      return {
        dialogHidden: __els["start-confirm"].hidden,
        text: __els["start-confirm-text"].textContent,
        posts: __calls.filter((call) => call.method === "POST" && call.url === "/api/sessions").length,
      };
    })()
  `,

  /* Confirming posts the unchanged draft: same ids, same order. */
  confirmingPostsTheUnchangedDraft: `
    (async () => {
      state.restrictions = ["knee"];
      state.workout = ${kneePlanLiteral()};
      renderWorkout();
      const before = Draft.ids(state.workout).slice();
      const order = state.workout.groups.map((group) => group.exercise_ids.slice());
      __queue.push({ contains: "/api/sessions", method: "POST", status: 201, body: ${J(sessionPayload([
        exercise(5, "Присідання зі штангою", "quads", ["knee"]),
        exercise(6, "Жим ногами", "quads", []),
      ]))} });
      await startSession();
      const dialogShown = __els["start-confirm"].hidden === false;
      closeStartConfirm();
      await createSession();
      const post = __calls.filter((call) => call.method === "POST" && call.url === "/api/sessions")[0];
      return {
        dialogShown,
        before,
        posted: post ? JSON.parse(post.body).exercises.map((item) => item.exercise_id) : [],
        orderBefore: order,
        sameIds: post ? JSON.stringify(JSON.parse(post.body).exercises.map((item) => item.exercise_id)) === JSON.stringify(before) : false,
      };
    })()
  `,

  /* Cancelling closes the sheet, writes nothing and mutates nothing. */
  cancellingChangesNothing: `
    (async () => {
      state.restrictions = ["knee"];
      state.workout = ${kneePlanLiteral()};
      renderWorkout();
      const before = JSON.stringify(state.workout);
      const pinnedBefore = state.pinned.size;
      await startSession();
      closeStartConfirm();
      return {
        dialogHidden: __els["start-confirm"].hidden,
        posts: __calls.filter((call) => call.method === "POST").length,
        draftUnchanged: JSON.stringify(state.workout) === before,
        pinnedUnchanged: state.pinned.size === pinnedBefore,
        bannerStillVisible: __els["stale-banner"].hidden === false,
      };
    })()
  `,

  /* A clean plan still starts on the first tap: no extra step, no sheet. */
  cleanPlanStartsOnTheFirstTap: `
    (async () => {
      state.restrictions = ["knee"];
      state.workout = ${J(cleanPlan())};
      renderWorkout();
      __queue.push({ contains: "/api/sessions", method: "POST", status: 201, body: ${J({
        id: 91, date: "2026-12-12", day: 1, template_id: 1, template_name: "День 1",
        restrictions: ["knee"], complete: false,
        exercises: [exercise(5, "Присідання зі штангою", "quads", [])],
      })} });
      await startSession();
      const dialog = __els["start-confirm"];
      return {
        dialogTouched: Boolean(dialog) && dialog.hidden === false,
        posts: __calls.filter((call) => call.method === "POST" && call.url === "/api/sessions").length,
      };
    })()
  `,

  /* «Перегенерувати» swaps only the offending rows: every other id keeps its
   * slot and its pin, the row count does not move, and the banner goes away
   * because the plan is compliant again. */
  regenerateSwapsOnlyTheOffendingRows: `
    (async () => {
      state.restrictions = ["knee"];
      state.workout = ${kneePlanLiteral()};
      const pinnedExercise = state.workout.groups[0].exercises[1];
      state.pinned.set(6, { groupId: "quads", exercise: pinnedExercise });
      renderWorkout();
      const countBefore = Draft.count(state.workout);
      __queue.push({ contains: "/api/workouts/swap", method: "POST", status: 200, body: { exercise: ${J(exercise(9, "Випади з гантелями", "quads", []))} } });
      __queue.push({ contains: "/api/workouts/swap", method: "POST", status: 200, body: { exercise: ${J(exercise(10, "Згинання ніг сидячи", "hamstrings_glutes", []))} } });
      await regenerateStale();
      const swaps = __calls.filter((call) => call.url === "/api/workouts/swap");
      return {
        groups: state.workout.groups.map((group) => group.exercise_ids.slice()),
        untouchedAtSameIndex: state.workout.groups[0].exercise_ids[1] === 6
          && state.workout.groups[1].exercise_ids[1] === 8,
        pinnedKept: state.pinned.has(6),
        countBefore,
        countAfter: Draft.count(state.workout),
        swaps: swaps.length,
        firstKeep: swaps[0] ? JSON.parse(swaps[0].body).keep_exercise_ids : [],
        secondKeep: swaps[1] ? JSON.parse(swaps[1].body).keep_exercise_ids : [],
        groupsSent: swaps.map((call) => JSON.parse(call.body).muscle_group_id),
        bannerHidden: __els["stale-banner"].hidden,
      };
    })()
  `,

  /* A 409 keeps the row, names the group in the toast and leaves the banner up. */
  noFreeAlternativeKeepsTheRow: `
    (async () => {
      state.restrictions = ["knee"];
      state.workout = ${J(draftOf([exercise(7, "Румунська тяга", "hamstrings_glutes", ["knee"])]))};
      renderWorkout();
      __queue.push({ contains: "/api/workouts/swap", method: "POST", status: 409, body: { detail: "No alternative exercise available for this muscle group" } });
      await regenerateStale();
      return {
        ids: Draft.ids(state.workout),
        bannerVisible: __els["stale-banner"].hidden === false,
        toast: __els["toast"].textContent,
        toastIsError: __els["toast"].style.borderColor === "var(--danger)",
      };
    })()
  `,

  /* Repeating a session computes staleness after the load and removes nothing. */
  repeatComputesStalenessAndRemovesNothing: `
    (async () => {
      state.restrictions = ["knee"];
      state.templates = [];
      __queue.push({ contains: "/api/sessions/1", method: "GET", status: 200, body: ${J(sessionPayload([
        exercise(5, "Присідання зі штангою", "quads", ["knee"]),
        exercise(6, "Жим ногами", "quads", []),
      ]))} });
      await repeatSession(1);
      return {
        bannerVisible: __els["stale-banner"].hidden === false,
        text: __els["stale-banner-text"].textContent,
        ids: Draft.ids(state.workout),
        staleCount: state.draftStale.length,
      };
    })()
  `,

  /* The picker states the scope of its list, in words and without a glyph. */
  pickerNamesItsScope: `
    (async () => {
      state.workout = ${J(draftOf([exercise(5, "Присідання зі штангою", "quads", [])]))};
      state.restrictions = ["knee"];
      __queue.push({ contains: "/api/exercises?group=quads", method: "GET", status: 200, body: ${J([
        exercise(5, "Присідання зі штангою", "quads", []),
        exercise(11, "Випади з ходьбою", "quads", ["knee"]),
      ])} });
      await openPicker("quads", 5);
      const scope = __els["picker-scope"].textContent;
      const list = __els["picker-list"].innerHTML;
      state.picker.query = "Підтягування";
      renderPicker();
      return {
        scope,
        hasGlyph: /[\\u{1F300}-\\u{1FAFF}\\u2190-\\u2BFF]/u.test(scope),
        namesTheGroup: scope.indexOf("Квадрицепс") >= 0,
        listMarked: list.indexOf("⚠ Коліно") >= 0,
        crossGroupEmpty: __els["picker-empty"].hidden === false,
      };
    })()
  `,

  /* The catalog output has not moved: the same row renders the same bytes as the
   * pre-change builder, whatever today's active set is. */
  catalogMarkerIsByteIdentical: `
    (() => {
      const row = ${J(exercise(5, "Жим ногами", "quads", ["knee", "lower_back"]))};
      state.restrictions = ["knee"];
      const html = catalogRiskMarker(row);
      const expected = '<span class="exercise__risk" title="Ризик для зон: Коліно, Поперек"'
        + ' aria-label="Ризик для зон: Коліно, Поперек">⚠ Коліно, Поперек</span>';
      return { html, identical: html === expected };
    })()
  `,
};

async function runAll() {
  const out = {};
  for (const [name, body] of Object.entries(CASES)) {
    const ctx = loadApp();
    out[name] = await vm.runInContext(body, ctx);
  }
  return out;
}

const name = process.argv[2];
if (name) {
  if (!CASES[name]) {
    console.error(`unknown case: ${name}`);
    process.exit(2);
  }
  const ctx = loadApp();
  Promise.resolve(vm.runInContext(CASES[name], ctx)).then((value) => {
    process.stdout.write(JSON.stringify(value));
  });
} else {
  runAll().then((out) => process.stdout.write(JSON.stringify(out, null, 2)));
}
