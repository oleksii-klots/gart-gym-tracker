/* DOM-free rendering checks for the «Обмеження сьогодні» bar and the
 * context-aware risk markers (2026-12-11-restriction-zones §5).
 *
 * The contract: a chip is pressed exactly when the stored set holds its zone
 * and the bar carries no glyph; every tap writes the whole set with one PUT and
 * the bar paints the server's answer; an empty set is stated explicitly; a
 * draft marker names only today's active zones (#66) while the picker names
 * every zone the row is risky for; a session row names every zone too, whatever
 * snapshot it was saved under.
 *
 * Run one case:   node tests/restriction_zones_ui.test.js <case>
 * Run all cases:  node tests/restriction_zones_ui.test.js
 *
 * tests/test_restriction_zones_ui.py runs each case from a pytest test named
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
 * DOMContentLoaded listener. The sandbox gives it a registry-backed document, so
 * render functions really run and their innerHTML can be read back by id. */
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
  const fetchStub = (url, options) => {
    const opts = options || {};
    calls.push({ url: String(url), method: opts.method || "GET", body: opts.body || null });
    return Promise.resolve({
      ok: true,
      status: 200,
      json: async () => fetchStub.answer,
    });
  };
  fetchStub.answer = { restrictions: [] };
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
  sandbox.__answer = (value) => { fetchStub.answer = value; };
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return sandbox;
}

/* One draft/session row, shaped exactly like the API payload. Only the fields
 * the row renderers read are set. */
const row = (zones) => `{
  id: 5,
  exercise_id: 5,
  name: "Жим ногами",
  name_en: "Leg press",
  source_id: null,
  muscle_group_id: "quads",
  muscle_group_name: "Квадрицепс",
  type: "compound",
  equipment: "machine",
  rep_range: "8-12",
  rest_seconds: 90,
  shoulder_safe: true,
  risk_zones: ${JSON.stringify(zones)},
  active: true,
  level: null,
  secondary_muscles: null,
  notes: null,
  instructions: [],
  completed: false
}`;

/* Reads the button tag that carries `data-restriction="<zone>"`. */
const chipAt = `
  const chipTag = (html, zone) => {
    const at = html.indexOf('data-restriction="' + zone + '"');
    if (at < 0) return "";
    return html.slice(html.lastIndexOf("<button", at), html.indexOf(">", at) + 1);
  };
`;

const CASES = {
  /* The bar is a pure function of the stored set: pressed chips are exactly the
   * zones the server holds, and no chip carries a glyph. */
  barFollowsTheStoredSet: `
    (() => {
      ${chipAt}
      state.restrictions = ["shoulder", "knee"];
      renderRestrictions();
      const html = __els["restriction-chips"].innerHTML;
      return {
        pressed: ["shoulder", "knee", "lower_back", "elbow_wrist"].map((zone) =>
          chipTag(html, zone).indexOf('aria-pressed="true"') >= 0),
        labels: ["Плече", "Коліно", "Поперек", "Лікоть / зап&#39;ястя"].map((label) =>
          html.indexOf(label) >= 0),
        glyph: /[\\u2190-\\u2BFF\\u{1F300}-\\u{1FAFF}]/u.test(html),
        noneHidden: __els["restrictions-none"].hidden,
        order: ["shoulder", "knee", "lower_back", "elbow_wrist"].map((zone) =>
          html.indexOf('data-restriction="' + zone + '"')),
      };
    })()
  `,

  /* All four off is a legal state, and it is stated instead of looking unloaded. */
  emptySetIsStated: `
    (() => {
      ${chipAt}
      state.restrictions = [];
      renderRestrictions();
      const html = __els["restriction-chips"].innerHTML;
      return {
        noneHidden: __els["restrictions-none"].hidden,
        anyPressed: html.indexOf('aria-pressed="true"') >= 0,
        chips: (html.match(/data-restriction=/g) || []).length,
      };
    })()
  `,

  /* An unknown set presses nothing, says nothing, and refuses taps: the bar must
   * never invent a selection it cannot back with the stored value. */
  unknownSetIsNotAnEmptySet: `
    (() => {
      state.restrictions = null;
      renderRestrictions();
      const html = __els["restriction-chips"].innerHTML;
      return {
        noneHidden: __els["restrictions-none"].hidden,
        anyPressed: html.indexOf('aria-pressed="true"') >= 0,
        allDisabled: (html.match(/disabled/g) || []).length === 4,
      };
    })()
  `,

  /* One tap = one PUT for the WHOLE set, and the bar paints the server answer. */
  tapWritesTheWholeSet: `
    (async () => {
      ${chipAt}
      state.restrictions = ["shoulder"];
      __answer({ restrictions: ["shoulder", "knee"] });
      renderRestrictions();
      await toggleRestriction("knee");
      const html = __els["restriction-chips"].innerHTML;
      return {
        calls: __calls.map((call) => ({ url: call.url, method: call.method, body: call.body })),
        stored: state.restrictions,
        pressedKnee: chipTag(html, "knee").indexOf('aria-pressed="true"') >= 0,
        pressedShoulder: chipTag(html, "shoulder").indexOf('aria-pressed="true"') >= 0,
        noneHidden: __els["restrictions-none"].hidden,
      };
    })()
  `,

  /* Turning a pressed zone off sends the set without it. */
  tapRemovesAPressedZone: `
    (async () => {
      state.restrictions = ["shoulder", "knee"];
      __answer({ restrictions: ["shoulder"] });
      await toggleRestriction("knee");
      return { sent: JSON.parse(__calls[__calls.length - 1].body).restrictions, stored: state.restrictions };
    })()
  `,

  /* The answer beats the request: a pressed chip can never name a zone the
   * stored set does not hold, even if the server deduplicated or refused part. */
  barPaintsTheStoredAnswerNotTheRequest: `
    (async () => {
      ${chipAt}
      state.restrictions = ["shoulder"];
      __answer({ restrictions: [] });
      await toggleRestriction("knee");
      const html = __els["restriction-chips"].innerHTML;
      return {
        stored: state.restrictions,
        anyPressed: html.indexOf('aria-pressed="true"') >= 0,
        noneHidden: __els["restrictions-none"].hidden,
      };
    })()
  `,

  /* #66 reverses #63 for the draft: the row names only the zones that are active
   * today, so an inactive zone is not warning paint and an empty set is silent. */
  draftMarkerNamesOnlyActiveZones: `
    (() => {
      const exercise = ${row(["knee", "lower_back"])};
      state.workout = {
        groups: [{ muscle_group_id: "quads", muscle_group_name: "Квадрицепс", exercise_ids: [5], exercises: [exercise] }],
      };
      state.restrictions = [];
      const off = exerciseRow(exercise, 0);
      state.restrictions = ["knee"];
      const on = exerciseRow(exercise, 0);
      state.restrictions = ["shoulder"];
      const otherZone = exerciseRow(exercise, 0);
      return {
        offHasMarker: off.indexOf("⚠") >= 0,
        offNamesKnee: off.indexOf("Коліно") >= 0,
        offNamesLowerBack: off.indexOf("Поперек") >= 0,
        onHasMarker: on.indexOf("⚠") >= 0,
        onNamesKnee: on.indexOf("Коліно") >= 0,
        onNamesLowerBack: on.indexOf("Поперек") >= 0,
        otherZoneHasMarker: otherZone.indexOf("⚠") >= 0,
      };
    })()
  `,

  /* The picker keeps the #63 rule: it is the choice surface, so every risky zone
   * is named whatever the active set is. */
  pickerMarkerNamesEveryZone: `
    (() => {
      const exercise = ${row(["knee"])};
      state.workout = {
        groups: [{ muscle_group_id: "quads", muscle_group_name: "Квадрицепс", exercise_ids: [5], exercises: [exercise] }],
      };
      state.picker = { target: "workout", groupId: "quads", exerciseId: 999, mode: "replace", pool: [exercise], query: "", loading: false };
      state.restrictions = [];
      renderPicker();
      const off = __els["picker-list"].innerHTML;
      state.restrictions = ["shoulder"];
      renderPicker();
      const on = __els["picker-list"].innerHTML;
      return {
        offHasMarker: off.indexOf("⚠") >= 0,
        onHasMarker: on.indexOf("⚠") >= 0,
        onNamesKnee: on.indexOf("Коліно") >= 0,
        offRiskyClass: off.indexOf("picker__item--risky") >= 0,
        onRiskyClass: on.indexOf("picker__item--risky") >= 0,
      };
    })()
  `,

  /* #66: a session names every risky zone it holds, whatever snapshot it was
   * generated under — `[]` and `null` included. */
  sessionMarkerNamesEveryZone: `
    (() => {
      const exercise = ${row(["shoulder", "knee"])};
      state.restrictions = ["knee"];
      const render = (restrictions) => {
        state.session = { id: 1, restrictions, exercises: [exercise] };
        return sessionExerciseRow(exercise, 0, 1);
      };
      const empty = render([]);
      const nullSnapshot = render(null);
      const stored = render(["shoulder"]);
      return {
        emptyHasMarker: empty.indexOf("⚠") >= 0,
        emptyNamesKnee: empty.indexOf("Коліно") >= 0,
        nullHasMarker: nullSnapshot.indexOf("⚠") >= 0,
        nullNamesShoulder: nullSnapshot.indexOf("Плече") >= 0,
        storedNamesKnee: stored.indexOf("Коліно") >= 0,
        snapshotKept: state.session.restrictions,
      };
    })()
  `,
};

async function runAll() {
  const ctx = loadApp();
  const out = {};
  for (const [name, body] of Object.entries(CASES)) {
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
