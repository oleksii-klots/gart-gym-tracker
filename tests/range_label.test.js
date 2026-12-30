/* DOM-level checks for the duration range (`2026-12-13-exercise-library-expansion`
 * §4): the workout draft, the session row, the exercise picker and the
 * catalogue config panel all read a row's range through one helper.
 *
 * The contract:
 *
 * * a `seconds` row reads «30-45 с» on the draft and the session — never
 *   «повторень: 30-45»;
 * * the picker shows the same duration as a bare range inside its ` · ` line;
 * * a `reps` row renders exactly as it did before the helper existed;
 * * the config panel's range field is labelled «Діапазон, с» for a timed row and
 *   «Повторення» otherwise — the same single input, no new control;
 * * a row cached before `measure` existed still reads as repetitions.
 *
 * Run one case:   node tests/range_label.test.js <case>
 * Run all cases:  node tests/range_label.test.js
 *
 * tests/test_range_label.py runs each case from a pytest test named after the
 * contract, so a failure names the rule that broke.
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
 * DOMContentLoaded listener, so a registry-backed document lets every render
 * function really run and its markup be read back by id. */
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
    fetch: () => Promise.reject(new Error("offline")),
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
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return sandbox;
}

/* One draft/catalog exercise, shaped like the API payload. `measure` defaults to
 * repetitions on purpose: that is the column default and the pre-change shape. */
function exercise(extra) {
  return Object.assign(
    {
      id: 5,
      name: "Підйом ніг у висі",
      name_en: "Hanging leg raise",
      muscle_group_id: "warmup",
      muscle_group_name: "Розминка",
      type: "isolation",
      equipment: "bodyweight",
      rep_range: "30-45",
      measure: "seconds",
      rest_seconds: 45,
      shoulder_safe: true,
      knee_safe: true,
      lower_back_safe: true,
      elbow_wrist_safe: true,
      risk_zones: [],
      active: true,
      level: "beginner",
      source_id: null,
      notes: null,
      instructions: ["Повисни на перекладині", "Підніми ноги до прямих"],
      instructions_en: [],
      instructionsLoaded: true,
      has_steps: true,
    },
    extra || {}
  );
}

/* The same row as a logged session item: the session payload carries its own
 * keys, and `measure` arrives on it too (§1). */
function sessionItem(extra) {
  return Object.assign(
    {
      id: 11,
      exercise_id: 5,
      name: "Підйом ніг у висі",
      name_en: "Hanging leg raise",
      muscle_group_id: "warmup",
      muscle_group_name: "Розминка",
      type: "isolation",
      equipment: "bodyweight",
      rep_range: "30-45",
      measure: "seconds",
      rest_seconds: 45,
      completed: false,
      source_id: null,
      risk_zones: [],
      level: "beginner",
      notes: null,
      instructions: ["Повисни на перекладині", "Підніми ноги до прямих"],
      instructions_en: [],
      has_steps: true,
    },
    extra || {}
  );
}

/* Helpers available to every case, defined inside the sandbox so the same
 * expressions can call the app's render functions. */
const HELPERS = `
/* The markup of the block opened at the marker, found by walking to its
 * matching </div> — a substring search would stop at the first nested close. */
function _block(html, marker) {
  const start = html.indexOf(marker);
  if (start < 0) return null;
  let depth = 0;
  let i = start;
  while (i < html.length) {
    const open = html.indexOf("<div", i);
    const close = html.indexOf("</div>", i);
    if (close < 0) return null;
    if (open >= 0 && open < close) {
      depth += 1;
      i = open + 4;
      continue;
    }
    depth -= 1;
    i = close + 6;
    if (depth === 0) return html.slice(start, i);
  }
  return null;
}

/* Text of a fragment with the tags removed and the entities put back, so an
 * assertion reads the line a user reads. */
function _text(html) {
  return String(html || "")
    .replace(/<[^>]*>/g, " ")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&amp;/g, "&")
    .replace(/\\s+/g, " ")
    .trim();
}

/* The single span a meta line devotes to the range, text only (the draft and
 * picker keep the plain span shape). */
function _rangeSpan(meta) {
  const spans = String(meta || "").match(/<span>[^<]*<\\/span>/g) || [];
  const ranges = spans.filter((span) => /\\d/.test(span) && !/відпочинок/.test(span));
  return ranges.map(_text);
}

/* Every metadata badge on a meta line, in document order. */
function _badges(meta) {
  const badges = String(meta || "").match(/<span class="meta-badge[^"]*">[^<]*<\\/span>/g) || [];
  return badges.map(_text);
}

/* The class list of every metadata badge on a meta line. */
function _badgeClasses(meta) {
  const classes = String(meta || "").match(/<span class="(meta-badge[^"]*)"/g) || [];
  return classes.map((span) => span.slice('<span class="'.length, -1));
}

/* The neutral target-range badge that leads the session meta line. */
function _rangeBadge(meta) {
  const badges = String(meta || "").match(/<span class="meta-badge meta-badge--range[^"]*">[^<]*<\\/span>/g) || [];
  return badges.map(_text);
}

function _renderDraft(row) {
  state.ai.enabled = false;
  state.workout = {
    day: 1,
    total_exercises: 1,
    warnings: [],
    groups: [{ muscle_group_id: row.muscle_group_id, exercises: [row] }],
  };
  return exerciseRow(row, 0);
}

function _renderSession(row) {
  state.ai.enabled = false;
  state.sessionNoteEditor = null;
  return sessionExerciseRow(row, 0, 1);
}

function _renderPicker(pool) {
  state.picker = {
    target: "session",
    muscle_group_id: "warmup",
    exerciseId: null,
    mode: "add",
    groupId: "warmup",
    pool,
    query: "",
    loading: false,
  };
  state.settings = { max_level: "expert" };
  state.steering.overrides = null;
  renderPicker();
  return __els["picker-list"].innerHTML;
}

/* The picker's meta line per rendered row: the joined string, text only. */
function _pickerMetas(html) {
  return (String(html).match(/<span class="picker__meta">([^<]*)<\\/span>/g) || [])
    .map((span) => _text(span));
}

/* The label that wraps the range input of the catalogue config panel. */
function _configLabel(row) {
  state.catalog.configureOpen = true;
  const html = catalogConfigPanel(row);
  const found = /<label>([^<]*)<input id="config-reps"/.exec(html);
  return found ? found[1].trim() : null;
}
`;

const TIMED = exercise();
const REPS = exercise({ id: 6, name: "Віджимання", name_en: "Push-up", rep_range: "8-12", measure: "reps" });

const CASES = {
  /* The draft names a duration as a neutral range badge instead of a repetition count. */
  draftRowNamesTheDuration: `
    (() => {
      const html = _renderDraft(${JSON.stringify(TIMED)});
      const meta = _block(html, '<div class="exercise__meta"');
      return {
        text: _text(meta),
        ranges: _rangeSpan(meta),
        badges: _badges(meta),
        badgeClasses: _badgeClasses(meta),
        repetitionPrefix: meta.includes("повторень:"),
      };
    })()
  `,

  /* The session row renders the shared badge order: type, equipment, neutral
   * range badge, level — with no group badge. */
  sessionRowNamesTheDuration: `
    (() => {
      const html = _renderSession(${JSON.stringify(sessionItem())});
      const meta = _block(html, '<div class="exercise__meta"');
      return {
        text: _text(meta),
        ranges: _rangeSpan(meta),
        badges: _badges(meta),
        badgeClasses: _badgeClasses(meta),
        rangeBadge: _rangeBadge(meta)[0] || null,
        rangeThird: meta.indexOf("meta-badge--type") >= 0
          && meta.indexOf("meta-badge--equipment") >= 0
          && meta.indexOf("meta-badge--type") < meta.indexOf("meta-badge--range")
          && meta.indexOf("meta-badge--equipment") < meta.indexOf("meta-badge--range")
          && meta.indexOf("meta-badge--range") < meta.indexOf("meta-badge--level"),
        hasGroupBadge: meta.indexOf("meta-badge--group") >= 0,
        repetitionPrefix: meta.includes("повторень:"),
      };
    })()
  `,

  /* The picker carries the bare range inside its ` · ` meta line. */
  pickerNamesTheDuration: `
    (() => {
      const html = _renderPicker([${JSON.stringify(TIMED)}, ${JSON.stringify(REPS)}]);
      return { metas: _pickerMetas(html) };
    })()
  `,

  /* The draft and session rows share the badge order; the range badge is the
   * neutral short form on both; the picker and rangeLabel helper are unchanged. */
  repetitionRowsKeepTheirStrings: `
    (() => {
      const draftMeta = _block(_renderDraft(${JSON.stringify(REPS)}), '<div class="exercise__meta"');
      const sessionMeta = _block(
        _renderSession(${JSON.stringify(sessionItem({
          id: 12,
          exercise_id: 6,
          name: "Віджимання",
          muscle_group_name: "Груди",
          muscle_group_id: "chest",
          type: "compound",
          equipment: "bodyweight",
          rep_range: "8-12",
          measure: "reps",
          rest_seconds: 90,
          level: "intermediate",
        }))}),
        '<div class="exercise__meta"'
      );
      const picker = _renderPicker([${JSON.stringify(REPS)}]);
      return {
        draft: _text(draftMeta),
        session: _text(sessionMeta),
        draftBadges: _badges(draftMeta),
        draftHasRangeBadge: /meta-badge--range/.test(draftMeta),
        sessionHasPrefix: sessionMeta.includes("<span>повторень: 8-12</span>"),
        sessionBadges: _badges(sessionMeta),
        sessionRangeBadge: _rangeBadge(sessionMeta)[0] || null,
        sessionRangeThird: sessionMeta.indexOf("meta-badge--type") >= 0
          && sessionMeta.indexOf("meta-badge--equipment") >= 0
          && sessionMeta.indexOf("meta-badge--type") < sessionMeta.indexOf("meta-badge--range")
          && sessionMeta.indexOf("meta-badge--equipment") < sessionMeta.indexOf("meta-badge--range")
          && sessionMeta.indexOf("meta-badge--range") < sessionMeta.indexOf("meta-badge--level"),
        pickerMetas: _pickerMetas(picker),
        helperBare: rangeLabel(${JSON.stringify(REPS)}, { bare: true }),
        helperFull: rangeLabel(${JSON.stringify(REPS)}),
        badgeFull: rangeBadgeLabel(${JSON.stringify(REPS)}),
        badgeTimed: rangeBadgeLabel(${JSON.stringify(TIMED)}),
      };
    })()
  `,

  /* A draft cached before `measure` existed keeps the repetition wording in
   * both the badge and the rangeLabel helper. */
  aCachedRowWithoutMeasureReadsAsRepetitions: `
    (() => {
      const legacy = ${JSON.stringify({ ...REPS, measure: undefined })};
      const meta = _block(_renderDraft(legacy), '<div class="exercise__meta"');
      return {
        text: _text(meta),
        badges: _badges(meta),
        hasRangeBadge: meta.includes('class="meta-badge meta-badge--range">8-12 повт.<'),
        helper: rangeLabel(legacy),
      };
    })()
  `,

  /* The config panel renames the one range field; nothing else moves. */
  configPanelRenamesTheRangeField: `
    (() => {
      state.catalog.configureOpen = true;
      const timed = catalogConfigPanel(${JSON.stringify(TIMED)});
      const reps = catalogConfigPanel(${JSON.stringify(REPS)});
      const coreButtons = (html) => (html.match(/<button(?![^>]*data-photo-)/g) || []).length;
      return {
        timed: _configLabel(${JSON.stringify(TIMED)}),
        reps: _configLabel(${JSON.stringify(REPS)}),
        timedInput: /<input id="config-reps" type="text" maxlength="40" value="30-45">/.test(timed),
        repsInput: /<input id="config-reps" type="text" maxlength="40" value="8-12">/.test(reps),
        timedRangeInputs: (timed.match(/id="config-reps"/g) || []).length,
        timedButtons: (timed.match(/<button/g) || []).length,
        repsButtons: (reps.match(/<button/g) || []).length,
        timedCoreButtons: coreButtons(timed),
        repsCoreButtons: coreButtons(reps),
        timedOtherLabels: (timed.match(/<label>/g) || []).length,
        repsOtherLabels: (reps.match(/<label>/g) || []).length,
      };
    })()
  `,
};

async function runAll() {
  const out = {};
  for (const [name, body] of Object.entries(CASES)) {
    out[name] = await vm.runInContext(HELPERS + body, loadApp());
  }
  return out;
}

const name = process.argv[2];
if (name) {
  if (!CASES[name]) {
    console.error(`unknown case: ${name}`);
    process.exit(2);
  }
  Promise.resolve(vm.runInContext(HELPERS + CASES[name], loadApp())).then((value) => {
    process.stdout.write(JSON.stringify(value));
  });
} else {
  runAll().then((out) => process.stdout.write(JSON.stringify(out, null, 2)));
}
