/* Behavioural checks for the «Тренування» draft guidance controls (#23, #125).
 *
 * Run one case:   node tests/workout_guidance.test.js <case>
 * Run all cases:  node tests/workout_guidance.test.js
 *
 * The controls live in static/app.js, which needs a DOM to boot. This harness
 * therefore lifts the guidance functions out of the real source and runs them
 * with injected stubs for api/toast/renderWorkout/coachPanel and a small DOM
 * registry — so the lazy fetch, its cache, the stale-id guard, the failure
 * path and the open-panel repaint are executed for real, not grepped.
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const APP_JS = fs.readFileSync(path.join(__dirname, "..", "static", "app.js"), "utf8");
const I18n = require(path.join(__dirname, "..", "static", "i18n.js"));

function grab(name) {
  const match = APP_JS.match(
    new RegExp(`(?:async )?function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n\\}`)
  );
  assert.ok(match, `missing function ${name}() in static/app.js`);
  return match[0];
}

function esc(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function makeNode(id) {
  const attrs = {};
  const classes = new Set();
  return {
    id,
    hidden: true,
    innerHTML: "",
    dataset: {},
    classList: {
      add: (name) => classes.add(name),
      remove: (name) => classes.delete(name),
      toggle: (name, on) => {
        if (on === undefined) {
          if (classes.has(name)) classes.delete(name);
          else classes.add(name);
          return;
        }
        if (on) classes.add(name);
        else classes.delete(name);
      },
      contains: (name) => classes.has(name),
    },
    setAttribute: (name, value) => { attrs[name] = String(value); },
    getAttribute: (name) => (name in attrs ? attrs[name] : null),
  };
}

/* One fresh sandbox per case: real functions, stubbed collaborators. */
function sandbox(options) {
  const opts = options || {};
  const calls = { api: [], toast: [], render: 0, coachPanel: [], togglePanel: [] };
  const state = {
    ai: { enabled: opts.aiEnabled !== false },
    workout: opts.workout || null,
  };
  const chip = makeNode("chip");
  const list = makeNode("list");
  const document = {
    getElementById: (id) => (String(id).startsWith("steps-draft-") ? list : null),
    querySelector: (selector) =>
      (String(selector).includes("data-draft-steps") ? chip : null),
  };
  const source = [
    grab("draftExerciseById"),
    grab("draftHasSteps"),
    grab("draftStepsItems"),
    grab("draftStepsChip"),
    grab("draftStepsList"),
    grab("repaintDraftSteps"),
    grab("loadDraftSteps"),
    grab("toggleDraftSteps"),
    grab("draftCoachToggle"),
    grab("draftCoachPanel"),
  ].join("\n");
  const factory = new Function(
    "state",
    "document",
    "api",
    "toast",
    "esc",
    "renderWorkout",
    "togglePanel",
    "coachPanel",
    "I18n",
    "LANG",
    "T",
    `${source}\nreturn { draftHasSteps, draftStepsChip, draftStepsList, draftCoachToggle, draftCoachPanel, toggleDraftSteps, loadDraftSteps };`
  );
  const api = (url) => {
    calls.api.push(url);
    return opts.api ? opts.api(url) : Promise.resolve({});
  };
  const toast = (message, isError) => calls.toast.push({ message, isError: Boolean(isError) });
  const renderWorkout = () => {
    calls.render += 1;
  };
  const togglePanel = (button) => calls.togglePanel.push(button);
  const coachPanel = (exerciseId, scope, coachOpts) => {
    const o = coachOpts || {};
    calls.coachPanel.push({ exerciseId, scope, opts: o });
    return `<div class="coach" data-stub-scope="${scope}">${o.stepsChip || ""}${o.withAi === false ? "" : '<button data-coach-mode="cues"></button>'}${o.stepsList || ""}</div>`;
  };
  const apiFns = factory(
    state,
    document,
    api,
    toast,
    esc,
    renderWorkout,
    togglePanel,
    coachPanel,
    I18n,
    "uk",
    (key, vars) => I18n.t("uk", key, vars)
  );
  return { state, calls, dom: { chip, list }, ...apiFns };
}

function draftWith(exerciseOverrides) {
  const exercise = Object.assign(
    { id: 7, name: "Тяга верхнього блока", has_steps: true },
    exerciseOverrides || {}
  );
  return {
    workout: {
      day: 1,
      total_exercises: 1,
      warnings: [],
      groups: [
        {
          muscle_group_id: "back",
          muscle_group_name: "Спина",
          optional: false,
          exercise_ids: [exercise.id],
          exercises: [exercise],
        },
      ],
    },
    exercise,
  };
}

const cases = {
  /* The gate mirrors the session payload flag and the empty-answer guard. */
  hasStepsGate() {
    const box = sandbox();
    return {
      missing: box.draftHasSteps(null),
      unflagged: box.draftHasSteps({ id: 1 }),
      flagged: box.draftHasSteps({ id: 1, has_steps: true }),
      falseFlag: box.draftHasSteps({ id: 1, has_steps: false }),
      missingSteps: box.draftHasSteps({ id: 1, has_steps: true, stepsMissing: true }),
    };
  },

  /* The step list starts hidden and the control advertises a collapsed panel. */
  stepsStartCollapsed() {
    const { exercise, workout } = draftWith();
    const box = sandbox({ workout });
    const panel = box.draftCoachPanel(exercise);
    const chip = box.draftStepsChip(exercise);
    const list = box.draftStepsList(exercise);
    assert.match(chip, /class="chip"/);
    assert.match(chip, /data-draft-steps="7"/);
    assert.match(chip, /aria-controls="steps-draft-7"/);
    assert.match(chip, /aria-expanded="false"/);
    assert.match(list, /<ol id="steps-draft-7" class="instructions__steps instructions__steps--compact" hidden>/);
    assert.equal(list.includes('class="instructions__step"'), false);
    assert.ok(panel.indexOf("data-draft-steps") >= 0);
    assert.ok(panel.indexOf("data-draft-steps") < panel.indexOf("data-coach-mode"));
    return { panel: "steps-draft-7" };
  },

  /* Cached steps render as the numbered Ukrainian list, expanded. */
  cachedStepsRenderExpanded() {
    const { exercise, workout } = draftWith({
      instructions: ["Візьміть рукоятку хватом зверху.", "Тягніть до грудей."],
      instructions_en: ["Grip the handle."],
      instructionsLoaded: true,
      stepsOpen: true,
    });
    const box = sandbox({ workout });
    const panel = box.draftCoachPanel(exercise);
    assert.match(panel, /aria-expanded="true"/);
    assert.match(panel, /class="chip chip--on"/);
    assert.equal(panel.includes('class="instructions__steps instructions__steps--compact" hidden>'), false);
    assert.match(panel, /<li class="instructions__step">Візьміть рукоятку хватом зверху\.<\/li>/);
    assert.match(panel, /<li class="instructions__step">Тягніть до грудей\.<\/li>/);
    return { steps: 2 };
  },

  /* A detail answer without steps drops the chip: the panel degrades silently. */
  noControlWithoutStoredSteps() {
    const { exercise, workout } = draftWith({
      has_steps: true,
      instructions: [],
      instructionsLoaded: true,
      stepsMissing: true,
    });
    const on = sandbox({ workout, aiEnabled: true });
    const panel = on.draftCoachPanel(exercise);
    assert.equal(panel.includes("data-draft-steps"), false);
    assert.equal(panel.includes("steps-draft-"), false);
    const off = sandbox({ workout, aiEnabled: false });
    assert.equal(off.draftCoachPanel(exercise), "");
    assert.equal(off.draftCoachToggle(exercise), "");
    return { control: null };
  },

  /* A payload row with has_steps:false renders no chip and makes no detail request. */
  async noControlWhenPayloadSaysNoSteps() {
    const { exercise, workout } = draftWith({ has_steps: false });
    const box = sandbox({ workout, aiEnabled: false, api: async () => assert.fail("no detail request for has_steps:false") });
    assert.equal(box.draftCoachPanel(exercise), "");
    await box.toggleDraftSteps({ dataset: { draftSteps: "7" } });
    assert.deepEqual(box.calls.api, []);
    assert.equal(exercise.stepsOpen, undefined);
    assert.equal(box.calls.render, 0);
    return { control: null, requests: 0 };
  },

  /* First expansion fetches the detail endpoint once, caches on the object and
   * leaves the open Tips panel open with the chip pressed and steps visible. */
  async firstExpansionFetchesDetail() {
    const { exercise, workout } = draftWith();
    const box = sandbox({
      workout,
      api: async () => ({ id: 7, instructions: ["Крок 1", "Крок 2"], instructions_en: ["Step 1"] }),
    });
    box.dom.chip.dataset.draftSteps = "7";
    box.dom.chip.setAttribute("aria-expanded", "false");
    box.dom.list.hidden = true;
    await box.toggleDraftSteps(box.dom.chip);
    await Promise.resolve();
    assert.deepEqual(box.calls.api, ["/api/exercises/7"]);
    assert.deepEqual(exercise.instructions, ["Крок 1", "Крок 2"]);
    assert.deepEqual(exercise.instructions_en, ["Step 1"]);
    assert.equal(exercise.instructionsLoaded, true);
    assert.equal(exercise.stepsOpen, true);
    // In-place repaint: no renderWorkout(), so the «Поради» panel stays open.
    assert.equal(box.calls.render, 0);
    assert.equal(box.calls.togglePanel.length, 0);
    assert.equal(box.dom.chip.getAttribute("aria-expanded"), "true");
    assert.equal(box.dom.chip.classList.contains("chip--on"), true);
    assert.equal(box.dom.list.hidden, false);
    assert.match(box.dom.list.innerHTML, /<li class="instructions__step">Крок 1<\/li>/);
    assert.match(box.dom.list.innerHTML, /<li class="instructions__step">Крок 2<\/li>/);
    return { requests: box.calls.api.length, open: true };
  },

  /* A second tap collapses the list and clears the pressed state; no refetch. */
  async secondTapCollapses() {
    const { exercise, workout } = draftWith({ instructions: ["Крок 1"], instructionsLoaded: true });
    const box = sandbox({ workout, api: async () => assert.fail("detail must not be refetched") });
    box.dom.chip.dataset.draftSteps = "7";
    await box.toggleDraftSteps(box.dom.chip);
    assert.equal(exercise.stepsOpen, true);
    assert.equal(box.dom.chip.classList.contains("chip--on"), true);
    await box.toggleDraftSteps(box.dom.chip);
    assert.deepEqual(box.calls.api, []);
    assert.equal(exercise.stepsOpen, false);
    assert.equal(box.dom.chip.getAttribute("aria-expanded"), "false");
    assert.equal(box.dom.chip.classList.contains("chip--on"), false);
    assert.equal(box.dom.list.hidden, true);
    return { requests: 0, collapsed: true };
  },

  /* A swapped/removed row must not be painted by a stale detail answer. */
  async staleDetailResultIsDropped() {
    const { exercise, workout } = draftWith();
    let resolveDetail;
    const detail = new Promise((resolve) => {
      resolveDetail = resolve;
    });
    const box = sandbox({ workout, api: () => detail });
    box.dom.chip.dataset.draftSteps = "7";
    const pending = box.toggleDraftSteps(box.dom.chip);
    const replacement = { id: 7, name: "Інша вправа" };
    workout.groups[0].exercises = [replacement];
    workout.groups[0].exercise_ids = [7];
    resolveDetail({ id: 7, instructions: ["Пізній крок"] });
    await pending;
    await Promise.resolve();
    assert.equal(exercise.instructions, undefined);
    assert.equal(replacement.instructions, undefined);
    assert.equal(box.calls.render, 0);
    assert.equal(box.dom.list.innerHTML, "");
    return { dropped: true };
  },

  /* A failed detail fetch toasts, stays collapsed and leaves the editor alone. */
  async failedDetailFetchKeepsEditor() {
    const { exercise, workout } = draftWith();
    const before = JSON.stringify(workout);
    const box = sandbox({
      workout,
      api: async () => {
        throw new Error("404 Not Found");
      },
    });
    box.dom.chip.dataset.draftSteps = "7";
    box.dom.chip.classList.add("chip--on");
    await box.toggleDraftSteps(box.dom.chip);
    assert.equal(exercise.stepsOpen, false);
    assert.equal(exercise.instructions, undefined);
    assert.equal(box.calls.toast.length, 1);
    assert.match(box.calls.toast[0].message, /Не вдалося завантажити кроки: 404 Not Found/);
    assert.equal(box.calls.toast[0].isError, true);
    assert.equal(box.calls.render, 0);
    assert.equal(box.dom.chip.getAttribute("aria-expanded"), "false");
    assert.equal(box.dom.chip.classList.contains("chip--on"), false);
    const after = JSON.parse(before);
    after.groups[0].exercises = workout.groups[0].exercises;
    assert.deepEqual(after.groups[0].exercise_ids, ["7"].map(Number));
    assert.equal(workout.groups[0].exercises.length, 1);
    return { toasted: true };
  },

  /* «Поради» renders with AI on or with stored steps, and uses the draft scope. */
  coachIsAiGatedWithOwnScope() {
    const withSteps = draftWith().exercise;
    const noSteps = Object.assign(draftWith().exercise, { has_steps: false });
    const { workout } = draftWith();
    const off = sandbox({ workout, aiEnabled: false });
    assert.equal(off.draftCoachToggle(noSteps), "");
    assert.equal(off.draftCoachPanel(noSteps), "");
    assert.equal(off.calls.coachPanel.length, 0);
    // AI off + steps: the chip and a steps-only panel still render.
    assert.match(off.draftCoachToggle(withSteps), /data-coach-toggle/);
    const offPanel = off.draftCoachPanel(withSteps);
    assert.match(offPanel, /data-draft-steps="7"/);
    assert.deepEqual(off.calls.coachPanel[0].opts.withAi, false);
    assert.equal(offPanel.includes("data-coach-mode"), false);

    const on = sandbox({ workout, aiEnabled: true });
    const toggle = on.draftCoachToggle(withSteps);
    assert.match(toggle, /data-coach-toggle/);
    assert.match(toggle, /aria-controls="coach-workout-7"/);
    assert.match(toggle, /aria-expanded="false"/);
    const panel = on.draftCoachPanel(withSteps);
    assert.match(panel, /id="coach-workout-7" hidden/);
    assert.deepEqual(
      on.calls.coachPanel.map((call) => ({ exerciseId: call.exerciseId, scope: call.scope })),
      [{ exerciseId: 7, scope: "workout-7" }]
    );
    const opts = on.calls.coachPanel[0].opts;
    assert.equal(opts.withAi, true);
    assert.match(opts.stepsChip, /data-draft-steps="7"/);
    assert.match(opts.stepsList, /steps-draft-7/);
    return { scope: "workout-7" };
  },
};

const name = process.argv[2];

async function main() {
  const selected = name ? [name] : Object.keys(cases);
  const out = {};
  for (const caseName of selected) {
    if (!cases[caseName]) {
      console.error(`unknown case: ${caseName}`);
      process.exit(2);
    }
    out[caseName] = await cases[caseName]();
    if (!name) console.log(`ok ${caseName}`);
  }
  if (name) process.stdout.write(JSON.stringify(out[name]));
}

main().catch((err) => {
  console.error(err && err.stack ? err.stack : String(err));
  process.exit(1);
});
