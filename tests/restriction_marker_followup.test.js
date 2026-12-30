/* DOM-free checks for the restriction marker follow-up (#66,
 * `2026-12-12-restriction-marker-followup`).
 *
 * The contract:
 *
 * * a draft row names only the zones that are active today, so no zone active
 *   means no marker on any draft row; an unknown set is not "all zones";
 * * «Заняття» and «Історія» name every risky zone of the exercise whatever
 *   snapshot the session was saved with — `[]` and `null` included;
 * * the stale banner can be acknowledged: «✕ Закрити» hides it for the current
 *   draft and «🏋️ Почати тренування» then posts the unchanged draft without a
 *   second question, while a stale *unacknowledged* plan still asks;
 * * the acknowledgement is in memory only, is cleared by generate, repeat,
 *   reset, pick, swap and a zone toggle (and by a reload, because nothing is
 *   stored), and never changes the plan's ids, order or pins;
 * * the `⚠` chip is informational on every screen: no dismiss control on the
 *   draft, the session, the picker or the history.
 *
 * Run one case:   node tests/restriction_marker_followup.test.js <case>
 * Run all cases:  node tests/restriction_marker_followup.test.js
 *
 * tests/test_restriction_marker_followup.py runs each case from a pytest test
 * named after the contract, so a failure names the rule that broke.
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

/* `static/app.js` is a classic script whose only top-level side effect is the
 * DOMContentLoaded listener, so a registry-backed document lets the render
 * functions really run and their output be read back by id. `fetch` answers are
 * queued per case; an unqueued call gets an empty 200 so the tolerant helpers
 * stay quiet. */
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
    Timer,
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
  sandbox.__queue = queue;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  /* What a rendered list says about risk: the zone labels after each `⚠`, in
   * order. The chip is a span on every screen, so a rendered list names its
   * zones and never exposes a control. */
  vm.runInContext(`
    function __markers(html) {
      return (html.match(/⚠ [^<]*/g) || []).map((hit) => hit.replace(/^⚠\\s*/, ""));
    }
    function __dismissControls(html) {
      /* Assembled so this guard is not a hit of the literal it forbids. */
      return (html.match(new RegExp("data-" + "dismiss-risk", "g")) || []).length;
    }
    /* The element registry, created on demand, so a control that was never
     * touched still answers with a hidden flag instead of undefined. */
    function __el(id) {
      return document.getElementById(id);
    }
    function __planShape() {
      return {
        ids: Draft.ids(state.workout).join(","),
        order: state.workout.groups.map((group) => group.exercise_ids.join(".")).join("|"),
        pins: Array.from(state.pinned.keys()).join(","),
      };
    }
    function __banner() {
      return {
        hidden: __els["stale-banner"].hidden,
        text: __els["stale-banner-text"].textContent,
        acknowledged: state.staleAcknowledged,
        stale: state.draftStale.length,
      };
    }
  `, sandbox);
  return sandbox;
}

/* --------------------------------------------------------------- fixtures */
const GROUP_NAMES = {
  quads: "Квадрицепс",
  back: "Спина",
  hamstrings_glutes: "Задня поверхня стегна / сідниці",
};

function exercise(id, name, groupId, zones) {
  return {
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
  };
}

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

/* Three rows: two risky for «Коліно» in different groups, one clean. */
const kneePlan = () => draftOf([
  exercise(5, "Присідання зі штангою", "quads", ["knee"]),
  exercise(6, "Жим ногами", "quads", []),
  exercise(7, "Румунська тяга", "hamstrings_glutes", ["knee"]),
]);

const sessionPayload = (rows, restrictions) => ({
  id: 77,
  date: "2026-12-12",
  day: 1,
  template_id: 1,
  template_name: "День 1",
  restrictions,
  complete: false,
  exercises: rows,
});

/* Two rows for the session cases: one knee-risky, one shoulder-risky. */
const snapshotRows = () => [
  exercise(5, "Присідання зі штангою", "quads", ["knee"]),
  exercise(6, "Жим ногами", "quads", ["shoulder"]),
];

/* The session the API answers «Почати тренування» with. */
const createdSession = (rows) => ({
  id: 88,
  date: "2026-12-12",
  day: 1,
  template_id: 1,
  template_name: "День 1",
  restrictions: ["knee"],
  complete: false,
  exercises: rows,
});

const CASES = {
  /* #66: the draft names exactly the zones that are active — a row risky for an
   * inactive zone reads as clean there, and the fixed order is kept. */
  draftNamesOnlyActiveZonesInTheFixedOrder: `
    (() => {
      state.workout = ${J(draftOf([exercise(5, "Жим ногами", "quads", ["knee", "lower_back", "elbow_wrist"])]))};
      const render = (zones) => {
        state.restrictions = zones;
        renderWorkout();
        return __els["workout-output"].innerHTML;
      };
      const off = render([]);
      const knee = render(["knee"]);
      const kneeAndBack = render(["lower_back", "knee"]);
      const otherZone = render(["shoulder"]);
      return {
        offMarkers: __markers(off),
        kneeMarkers: __markers(knee),
        kneeText: (knee.match(/⚠ [^<]*/g) || [])[0],
        kneeAndBackText: (kneeAndBack.match(/⚠ [^<]*/g) || [])[0],
        otherZoneMarkers: __markers(otherZone),
        order: kneeAndBack.indexOf("Коліно") < kneeAndBack.indexOf("Поперек"),
        dismissControls: __dismissControls(knee),
      };
    })()
  `,

  /* Before the bar's answer arrives the set is unknown, which is not "all
   * zones": the same row carries no marker. */
  draftHasNoMarkerWhileTheSetIsUnknown: `
    (() => {
      state.workout = ${J(kneePlan())};
      state.restrictions = null;
      renderWorkout();
      const unknown = __markers(__els["workout-output"].innerHTML);
      state.restrictions = [];
      renderWorkout();
      return { unknown, empty: __markers(__els["workout-output"].innerHTML) };
    })()
  `,

  /* A session row names every risky zone whatever the snapshot says, and the
   * snapshot itself is never rewritten. */
  sessionRowMarksEveryZoneRegardlessOfTheSnapshot: `
    (() => {
      const render = (session) => {
        state.session = session;
        renderSession();
        return __els["session-output"].innerHTML;
      };
      state.restrictions = ["knee"];
      const empty = render(${J(sessionPayload(snapshotRows(), []))});
      const nullSnapshot = render(${J(sessionPayload(snapshotRows(), null))});
      const stored = render(${J(sessionPayload(snapshotRows(), ["shoulder"]))});
      return {
        emptyMarkers: __markers(empty),
        emptyNamesKnee: empty.indexOf("Коліно") >= 0,
        emptyNamesShoulder: empty.indexOf("Плече") >= 0,
        nullNamesKnee: nullSnapshot.indexOf("Коліно") >= 0,
        nullNamesShoulder: nullSnapshot.indexOf("Плече") >= 0,
        storedNamesKnee: stored.indexOf("Коліно") >= 0,
        storedRestrictions: state.session.restrictions,
        dismissControls: __dismissControls(empty),
      };
    })()
  `,

  /* «Історія» names every zone too, as plain text: a history line is not a row
   * of the plan. */
  historyMarkerNamesEveryZoneAndStaysInert: `
    (async () => {
      __queue.push({ contains: "/api/sessions?limit=50", method: "GET", status: 200, body: [${J({
        id: 77,
        date: "2026-12-12",
        day_name: "День 1",
        complete: true,
        completed_count: 2,
        exercise_count: 2,
        duration_minutes: 50,
        calories: 400,
        body_weight: null,
        feel_rating: null,
        discomfort: null,
        user_notes: null,
        restrictions: [],
        exercises: [
          exercise(5, "Присідання зі штангою", "quads", ["knee"]),
          exercise(6, "Жим ногами", "quads", ["shoulder"]),
        ],
      })}] });
      await loadHistory();
      const html = __els["history-output"].innerHTML;
      return {
        namesKnee: html.indexOf("Коліно") >= 0,
        namesShoulder: html.indexOf("Плече") >= 0,
        dismissControls: __dismissControls(html),
        rows: (html.match(/<li>/g) || []).length,
      };
    })()
  `,

  /* The picker is the choice surface: every zone is named, independent of the
   * active set, and there is nothing to dismiss. */
  pickerMarkerStaysInert: `
    (() => {
      const row = ${J(exercise(11, "Випади з ходьбою", "quads", ["knee", "lower_back"]))};
      state.workout = ${J(draftOf([exercise(5, "Присідання зі штангою", "quads", [])]))};
      state.restrictions = [];
      state.picker = { target: "workout", groupId: "quads", exerciseId: 5, mode: "replace", pool: [row], query: "", loading: false };
      renderPicker();
      const html = __els["picker-list"].innerHTML;
      return {
        namesKnee: html.indexOf("Коліно") >= 0,
        namesLowerBack: html.indexOf("Поперек") >= 0,
        dismissControls: __dismissControls(html),
        isSpan: html.indexOf('<span class="picker__risk"') >= 0,
        riskyRow: html.indexOf("picker__item--risky") >= 0,
      };
    })()
  `,

  /* The stale banner is up, then acknowledged: it goes, and nothing else moves —
   * the plan's ids, order and pins are exactly what they were. */
  acknowledgingTheBannerHidesItAndKeepsThePlan: `
    (() => {
      state.restrictions = ["knee"];
      state.workout = ${J(kneePlan())};
      state.pinned.set(6, { groupId: "quads", exercise: state.workout.groups[0].exercises[1] });
      renderWorkout();
      const before = { banner: __banner(), plan: __planShape(), rows: __els["workout-output"].innerHTML };
      acknowledgeStale();
      const after = { banner: __banner(), plan: __planShape(), rows: __els["workout-output"].innerHTML };
      return {
        hiddenBefore: before.banner.hidden,
        textBefore: before.banner.text,
        staleBefore: before.banner.stale,
        acknowledgedBefore: before.banner.acknowledged,
        hiddenAfter: after.banner.hidden,
        textAfter: after.banner.text,
        acknowledgedAfter: after.banner.acknowledged,
        planBefore: before.plan,
        planAfter: after.plan,
        rowsIdentical: before.rows === after.rows,
      };
    })()
  `,

  /* An acknowledged plan starts at once: the session is created with the draft's
   * ids and the confirmation never opens. */
  startAfterAcknowledgementPostsTheDraftWithoutConfirmation: `
    (async () => {
      state.restrictions = ["knee"];
      state.selection = { templateId: 1, name: "День 1" };
      state.workout = ${J(kneePlan())};
      renderWorkout();
      acknowledgeStale();
      __queue.push({ contains: "/api/sessions", method: "POST", status: 201, body: ${J(createdSession(kneePlan().groups.flatMap((group) => group.exercises)))} });
      await startSession();
      const post = __calls.find((call) => call.method === "POST" && call.url.endsWith("/api/sessions"));
      return {
        confirmHidden: __el("start-confirm").hidden,
        confirmText: __el("start-confirm-text").textContent,
        posts: __calls.filter((call) => call.method === "POST").length,
        postedIds: post ? JSON.parse(post.body).exercises.map((item) => item.exercise_id) : null,
        sessionId: state.session && state.session.id,
        draftConsumed: state.workout === null,
      };
    })()
  `,

  /* A stale plan nobody acknowledged still asks first: no session, one dialog. */
  startOnAStaleUnacknowledgedPlanAsksFirst: `
    (async () => {
      state.restrictions = ["knee"];
      state.selection = { templateId: 1, name: "День 1" };
      state.workout = ${J(kneePlan())};
      renderWorkout();
      await startSession();
      return {
        acknowledged: state.staleAcknowledged,
        confirmHidden: __el("start-confirm").hidden,
        confirmText: __el("start-confirm-text").textContent,
        posts: __calls.filter((call) => call.method === "POST").length,
        planIds: Draft.ids(state.workout).join(","),
      };
    })()
  `,

  /* A fresh page acknowledges nothing: the banner is up on a stale plan without
   * any stored hint. */
  aFreshPageHasNothingAcknowledged: `
    (() => {
      state.restrictions = ["knee"];
      state.workout = ${J(kneePlan())};
      renderWorkout();
      return {
        acknowledged: state.staleAcknowledged,
        bannerHidden: __els["stale-banner"].hidden,
        bannerText: __els["stale-banner-text"].textContent,
      };
    })()
  `,

  /* A clean plan has no banner, so there is nothing to close and starting needs
   * one tap. */
  aCleanPlanShowsNoBanner: `
    (() => {
      state.restrictions = [];
      state.workout = ${J(kneePlan())};
      renderWorkout();
      return {
        bannerHidden: __els["stale-banner"].hidden,
        bannerText: __els["stale-banner-text"].textContent,
        stale: state.draftStale.length,
        markers: __markers(__els["workout-output"].innerHTML),
      };
    })()
  `,

  /* «🔄 Перегенерувати» measures the plan again: a still-violating lineup brings
   * the banner back. */
  regenerateBringsTheBannerBack: `
    (async () => {
      state.restrictions = ["knee"];
      state.workout = ${J(draftOf([
        exercise(5, "Присідання зі штангою", "quads", ["knee"]),
        exercise(6, "Жим ногами", "quads", []),
      ]))};
      renderWorkout();
      acknowledgeStale();
      const whileAcknowledged = __banner();
      __queue.push({ contains: "/api/workouts/swap", method: "POST", status: 200, body: { exercise: ${J(exercise(12, "Гак-присідання", "quads", ["knee"]))} } });
      await regenerateStale();
      return {
        whileAcknowledgedHidden: whileAcknowledged.hidden,
        ids: Draft.ids(state.workout).join(","),
        acknowledged: state.staleAcknowledged,
        banner: __banner(),
      };
    })()
  `,

  /* «Скинути зміни» drops the plan the acknowledgement belonged to, and the next
   * plan is measured from scratch. */
  resetBringsTheBannerBack: `
    (async () => {
      state.restrictions = ["knee"];
      state.selection = { templateId: 1, name: "День 1" };
      state.workout = ${J(kneePlan())};
      renderWorkout();
      acknowledgeStale();
      const whileAcknowledged = __banner();
      resetDraft();
      const afterReset = __banner();
      const workoutAfterReset = state.workout;
      __queue.push({ contains: "/api/workouts/generate", method: "POST", status: 200, body: ${J(kneePlan())} });
      await generateWorkout();
      return {
        whileAcknowledgedHidden: whileAcknowledged.hidden,
        afterResetAcknowledged: afterReset.acknowledged,
        afterResetWorkout: workoutAfterReset,
        resetBannerHidden: afterReset.hidden,
        regeneratedBanner: __banner(),
      };
    })()
  `,

  /* A pick is a plan change: the acknowledgement does not survive it. */
  aPickBringsTheBannerBack: `
    (() => {
      state.restrictions = ["knee"];
      state.workout = ${J(draftOf([
        exercise(5, "Присідання зі штангою", "quads", ["knee"]),
        exercise(6, "Жим ногами", "quads", []),
      ]))};
      renderWorkout();
      acknowledgeStale();
      const whileAcknowledged = __banner();
      state.picker = {
        target: "workout",
        groupId: "quads",
        exerciseId: 5,
        mode: "replace",
        pool: [${J(exercise(11, "Випади з ходьбою", "quads", ["knee"]))}],
        query: "",
        loading: false,
      };
      applyPick(11);
      return {
        whileAcknowledgedHidden: whileAcknowledged.hidden,
        ids: Draft.ids(state.workout).join(","),
        acknowledged: state.staleAcknowledged,
        banner: __banner(),
        markers: __markers(__els["workout-output"].innerHTML),
      };
    })()
  `,

  /* «Замінити автоматично» is a plan change too. */
  aSwapBringsTheBannerBack: `
    (async () => {
      state.restrictions = ["knee"];
      state.workout = ${J(draftOf([
        exercise(5, "Присідання зі штангою", "quads", ["knee"]),
        exercise(6, "Жим ногами", "quads", []),
      ]))};
      state.manualIds = new Set();
      renderWorkout();
      acknowledgeStale();
      const whileAcknowledged = __banner();
      __queue.push({ contains: "/api/workouts/swap", method: "POST", status: 200, body: { exercise: ${J(exercise(12, "Гак-присідання", "quads", ["knee"]))} } });
      await swapExercise("quads", 5);
      return {
        whileAcknowledgedHidden: whileAcknowledged.hidden,
        ids: Draft.ids(state.workout).join(","),
        acknowledged: state.staleAcknowledged,
        banner: __banner(),
      };
    })()
  `,

  /* Repeating a session rebuilds the draft: the acknowledgement does not carry
   * over. */
  repeatBringsTheBannerBack: `
    (async () => {
      state.restrictions = ["knee"];
      state.templates = [];
      state.workout = ${J(kneePlan())};
      renderWorkout();
      acknowledgeStale();
      const whileAcknowledged = __banner();
      __queue.push({ contains: "/api/sessions/1", method: "GET", status: 200, body: ${J(sessionPayload([
        exercise(5, "Присідання зі штангою", "quads", ["knee"]),
        exercise(6, "Жим ногами", "quads", []),
      ], ["knee"]))} });
      await repeatSession(1);
      return {
        whileAcknowledgedHidden: whileAcknowledged.hidden,
        ids: Draft.ids(state.workout).join(","),
        acknowledged: state.staleAcknowledged,
        banner: __banner(),
      };
    })()
  `,

  /* A zone toggle changes the set the plan is measured against, so the banner
   * asks again — and the set the server stored is what decides. */
  zoneToggleBringsTheBannerBack: `
    (async () => {
      state.restrictions = ["knee"];
      state.workout = ${J(kneePlan())};
      renderWorkout();
      acknowledgeStale();
      const whileAcknowledged = __banner();
      __queue.push({ contains: "/api/restrictions", method: "PUT", status: 200, body: { restrictions: ["knee", "shoulder"] } });
      await toggleRestriction("shoulder");
      return {
        whileAcknowledgedHidden: whileAcknowledged.hidden,
        stored: state.restrictions,
        sent: JSON.parse(__calls[__calls.length - 1].body).restrictions,
        acknowledged: state.staleAcknowledged,
        banner: __banner(),
      };
    })()
  `,

  /* «Згенерувати» produces a new plan: the banner is back for it. */
  aNewGenerateIsNotAcknowledged: `
    (async () => {
      state.restrictions = ["knee"];
      state.selection = { templateId: 1, name: "День 1" };
      state.workout = ${J(kneePlan())};
      renderWorkout();
      acknowledgeStale();
      const whileAcknowledged = __banner();
      __queue.push({ contains: "/api/workouts/generate", method: "POST", status: 200, body: ${J(kneePlan())} });
      await generateWorkout();
      return {
        whileAcknowledgedHidden: whileAcknowledged.hidden,
        acknowledged: state.staleAcknowledged,
        posts: __calls.filter((call) => call.method === "POST").length,
        banner: __banner(),
      };
    })()
  `,

  /* The acknowledgement never leaves the page: one POST carries the plan and its
   * body has no field for it. */
  theAcknowledgementIsNeverSentToTheServer: `
    (async () => {
      state.restrictions = ["knee"];
      state.selection = { templateId: 1, name: "День 1" };
      state.workout = ${J(kneePlan())};
      renderWorkout();
      acknowledgeStale();
      __queue.push({ contains: "/api/sessions", method: "POST", status: 201, body: ${J(createdSession(kneePlan().groups.flatMap((group) => group.exercises)))} });
      await startSession();
      const post = __calls.find((call) => call.method === "POST");
      return {
        posts: __calls.filter((call) => call.method === "POST").length,
        bodyKeys: post ? Object.keys(JSON.parse(post.body)).sort() : [],
        mentionsAcknowledgement: post ? /acknowledg|stale/i.test(post.body) : null,
      };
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
