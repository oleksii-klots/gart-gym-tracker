/* DOM-level checks for the exercise touchups: the card order and the catalog
 * detail screen's action chips are rendered by the real template functions, so
 * every case asserts on markup, never on source text.
 *
 * Run one case:   node tests/exercise_touchups.test.js <case>
 * Run all cases:  node tests/exercise_touchups.test.js
 *
 * tests/test_exercise_touchups.py runs each case from a pytest test named after
 * the contract, so a failure names the rule that broke.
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
 * DOMContentLoaded listener, so it loads in a bare context as soon as the
 * browser globals exist. Every render function then runs for real. */
function loadApp() {
  const noop = () => {};
  const stubNode = () => ({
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
  const document = {
    addEventListener: noop,
    querySelector: () => null,
    querySelectorAll: () => [],
    getElementById: () => null,
    createElement: stubNode,
    documentElement: stubNode(),
    body: stubNode(),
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
      AudioContext: function AudioContextStub() {
        return {
          currentTime: 0,
          destination: {},
          createOscillator: () => ({
            type: "",
            frequency: { value: 0, setValueAtTime: noop },
            connect: noop,
            start: noop,
            stop: noop,
          }),
          createGain: () => ({
            connect: noop,
            gain: { value: 0, setValueAtTime: noop, exponentialRampToValueAtTime: noop },
          }),
          suspend: () => Promise.resolve(),
          resume: () => Promise.resolve(),
          close: noop,
        };
      },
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
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return sandbox;
}

/* Helpers available to every case, defined inside the sandbox so they can be
 * used by the same expressions that call the app's render functions. */
const HELPERS = `
/* The markup that follows the block opened at \`marker\`: the block is walked to
 * its matching </div>, so a caller can prove a block is the last child. */
function _afterBlock(html, marker) {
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
    if (depth === 0) return html.slice(i);
  }
  return null;
}

/* The block's own markup, opening tag included. */
function _block(html, marker) {
  const after = _afterBlock(html, marker);
  if (after === null) return null;
  const start = html.indexOf(marker);
  return html.slice(start, html.length - after.length);
}

/* Every .chip button in a fragment, in document order, with the ARIA state the
 * contract requires. */
function _chipButtons(html) {
  const out = [];
  const re = /<button([^>]*class="chip[^"]*"[^>]*)>([^<]*)<\\/button>/g;
  let match = re.exec(html || "");
  while (match) {
    const attrs = match[1];
    const read = (name) => {
      const found = new RegExp(name + '="([^"]*)"').exec(attrs);
      return found ? found[1] : null;
    };
    out.push({
      label: match[2].trim(),
      ariaExpanded: read("aria-expanded"),
      ariaControls: read("aria-controls"),
      ariaPressed: read("aria-pressed"),
      fixedLabel: /data-fixed-label="true"/.test(attrs),
      selected: /chip--on/.test(attrs),
    });
    match = re.exec(html);
  }
  return out;
}

function _exercise(extra) {
  return Object.assign(
    {
      id: 5,
      name: "Тяга блока",
      name_en: "Lat pulldown",
      muscle_group_id: "back",
      muscle_group_name: "Спина",
      type: "compound",
      equipment: "cable",
      rep_range: "8-12",
      rest_seconds: 90,
      shoulder_safe: true,
      active: true,
      level: "beginner",
      source_id: "Lat_Pulldown",
      notes: "Сидіння 4, блок 6",
      instructions: ["Сядь рівно", "Тягни до грудей"],
      instructions_en: [],
      stepsLoaded: true,
      has_steps: true,
    },
    extra || {}
  );
}

function _sessionItem(extra) {
  return Object.assign(
    {
      id: 11,
      exercise_id: 5,
      name: "Тяга блока",
      muscle_group_id: "back",
      muscle_group_name: "Спина",
      type: "compound",
      equipment: "cable",
      rep_range: "8-12",
      rest_seconds: 90,
      completed: false,
      source_id: null,
      instructions: ["Сядь рівно", "Тягни до грудей"],
      notes: "Сидіння 4, блок 6",
    },
    extra || {}
  );
}

function _resetCatalogFlags() {
  state.catalog.noteEdit = false;
  state.catalog.configureOpen = false;
  state.catalog.coachOpen = false;
  state.catalog.addOpen = false;
}
`;

const CASES = {
  /* Both workout screens share one card, so one renderer proves both orders. */
  sessionRowEndsWithTheNote: `
    (() => {
      state.ai.enabled = false;
      state.sessionNoteEditor = null;
      const item = _sessionItem();
      const html = sessionExerciseRow(item, 0, 1);
      return {
        name: html.indexOf('<p class="exercise__name">'),
        meta: html.indexOf('class="exercise__meta"'),
        controls: html.indexOf('class="exercise__controls"'),
        sets: html.indexOf('class="session-sets-block"'),
        steps: html.indexOf('class="exercise__steps"'),
        note: html.indexOf('class="note-block note-block--session"'),
        afterNote: _afterBlock(html, '<div class="note-block note-block--session"'),
        chips: _chipButtons(_block(html, '<div class="exercise__controls"')),
      };
    })()
  `,

  draftRowEndsWithTheNote: `
    (() => {
      state.ai.enabled = false;
      const exercise = _exercise({ source_id: null, stepsOpen: false, instructionsLoaded: true });
      state.workout = {
        day: 1,
        total_exercises: 1,
        warnings: [],
        groups: [{ muscle_group_id: "back", exercises: [exercise] }],
      };
      const html = exerciseRow(exercise, 0);
      return {
        meta: html.indexOf('class="exercise__meta"'),
        controls: html.indexOf('class="exercise__controls"'),
        steps: html.indexOf('data-draft-steps'),
        note: html.indexOf('<div class="note-block">'),
        afterNote: _afterBlock(html, '<div class="note-block">'),
      };
    })()
  `,

  emptySessionRowEndsWithTheAddLine: `
    (() => {
      state.ai.enabled = false;
      state.sessionNoteEditor = null;
      const html = sessionExerciseRow(_sessionItem({ notes: null }), 0, 1);
      return {
        sets: html.indexOf('class="session-sets-block"'),
        steps: html.indexOf('class="exercise__steps"'),
        addLine: html.indexOf(">📝 Додати нотатку<"),
        noteText: html.indexOf('class="note-block__text"'),
        afterNote: _afterBlock(html, '<div class="note-block note-block--session"'),
      };
    })()
  `,

  detailActionsRow: `
    (() => {
      state.ai.enabled = true;
      _resetCatalogFlags();
      const exercise = _exercise();
      const html = catalogDetailHtml(exercise);
      const row = _block(html, '<div class="exercise__controls detail-actions"');
      return {
        chips: _chipButtons(row),
        row: html.indexOf("detail-actions"),
        name: html.indexOf('class="exercise__name"'),
        meta: html.indexOf('class="catalog-meta"'),
        noteSlot: html.indexOf('id="catalog-note-slot"'),
        instructions: html.indexOf('class="instructions"'),
        configSlot: html.indexOf('id="catalog-config-slot"'),
        add: html.indexOf('data-add-to-workout'),
        coach: html.indexOf('id="catalog-coach"'),
        configToggle: html.includes("data-config-toggle"),
        configToggleLabel: html.includes("Налаштувати вправу</button>"),
      };
    })()
  `,

  detailActionsDropOptionalChips: `
    (() => {
      state.ai.enabled = false;
      _resetCatalogFlags();
      const exercise = _exercise({ source_id: null });
      const html = catalogDetailHtml(exercise);
      const row = _block(html, '<div class="exercise__controls detail-actions"');
      return {
        chips: _chipButtons(row),
        photoPanels: html.split('id="photos-detail"').length - 1,
        coachSection: html.includes('id="catalog-coach"'),
      };
    })()
  `,

  panelsAreMutuallyExclusive: `
    (() => {
      state.ai.enabled = true;
      _resetCatalogFlags();
      const flags = () => [state.catalog.noteEdit, state.catalog.configureOpen, state.catalog.coachOpen];
      const sequence = [];
      setCatalogPanel("note");
      sequence.push(flags());
      setCatalogPanel("config");
      sequence.push(flags());
      setCatalogPanel("coach");
      sequence.push(flags());
      setCatalogPanel(null);
      sequence.push(flags());
      return { sequence };
    })()
  `,

  coachAnswerSurvivesTheToggle: `
    (async () => {
      state.ai.enabled = true;
      _resetCatalogFlags();
      const exercise = _exercise();
      state.catalog.detail = exercise;
      state.coach.set(coachKey("catalog", exercise.id), {
        loading: false,
        answer: "Тримай лікті ближче до корпусу",
        suggested: [],
      });
      const closed = catalogDetailHtml(exercise);
      await toggleCatalogPanel("coach");
      const opened = catalogDetailHtml(exercise);
      const openedFlags = [state.catalog.noteEdit, state.catalog.configureOpen, state.catalog.coachOpen];
      const openedChips = _chipButtons(_block(opened, '<div class="exercise__controls detail-actions"'));
      await toggleCatalogPanel("coach");
      const reclosed = catalogDetailHtml(exercise);
      return {
        answerInClosed: closed.includes("Тримай лікті ближче до корпусу"),
        answerInOpened: opened.includes("Тримай лікті ближче до корпусу"),
        answerInReclosed: reclosed.includes("Тримай лікті ближче до корпусу"),
        closedHidden: /id="catalog-coach"[^>]*hidden/.test(closed),
        openedHidden: /id="catalog-coach"[^>]*hidden/.test(opened),
        reclosedHidden: /id="catalog-coach"[^>]*hidden/.test(reclosed),
        openedFlags,
        openedChips,
        coachChipReopenedState: (state.catalog.coachOpen),
      };
    })()
  `,

  noteIsVisibleContent: `
    (() => {
      _resetCatalogFlags();
      const stored = detailNoteBlock(_exercise({ notes: "Сидіння 4, блок 6" }));
      const empty = detailNoteBlock(_exercise({ notes: null }));
      state.catalog.noteEdit = true;
      const editing = detailNoteBlock(_exercise({ notes: null }));
      _resetCatalogFlags();
      return { stored, empty, editing };
    })()
  `,

  openChipIsMarkedSelected: `
    (() => {
      state.ai.enabled = true;
      _resetCatalogFlags();
      const rows = {};
      ["note", "config", "coach"].forEach((panel) => {
        setCatalogPanel(panel);
        const html = detailActions(_exercise());
        rows[panel] = _chipButtons(html);
      });
      _resetCatalogFlags();
      return { rows };
    })()
  `,

  /* Four chips fit one 390 px line only while each chip keeps a short label, so
   * the detail's Фото chip is pinned and the rows keep their toggling label. */
  photoChipLabel: `
    (() => {
      state.ai.enabled = true;
      _resetCatalogFlags();
      const exercise = _exercise();
      const detailChips = _chipButtons(_block(detailActions(exercise), '<div class="exercise__controls detail-actions"'));
      state.workout = {
        day: 1,
        total_exercises: 1,
        warnings: [],
        groups: [{ muscle_group_id: "back", exercises: [exercise] }],
      };
      const rowChips = _chipButtons(_block(exerciseRow(exercise, 0), '<div class="exercise__controls"'));
      return {
        detailPhotoChip: detailChips.filter((chip) => chip.label === "🖼️ Фото")[0],
        rowPhotoChip: rowChips.filter((chip) => chip.label === "🖼️ Фото")[0],
        rowLabels: rowChips.map((chip) => chip.label),
      };
    })()
  `,
};

function runAll() {
  const ctx = loadApp();
  const out = {};
  return (async () => {
    for (const [name, body] of Object.entries(CASES)) {
      out[name] = await vm.runInContext(HELPERS + body, ctx);
    }
    return out;
  })();
}

const name = process.argv[2];
if (name) {
  if (!CASES[name]) {
    console.error(`unknown case: ${name}`);
    process.exit(2);
  }
  const ctx = loadApp();
  Promise.resolve(vm.runInContext(HELPERS + CASES[name], ctx)).then((value) => {
    process.stdout.write(JSON.stringify(value));
  });
} else {
  runAll().then((results) => {
    process.stdout.write(JSON.stringify(results, null, 2));
  });
}
