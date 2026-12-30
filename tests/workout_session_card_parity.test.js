/* Workout/Session card parity contract (`2026-12-23-workout-session-card-parity`).
 *
 * Runs the real `static/app.js` renderers and handlers in a bare vm context with
 * a stub DOM + a recorded fetch, so the shared meta-badge order, the draft
 * steps chip inside the «Поради» panel, the lazy fetch that keeps the panel
 * open, the draft read-only note block and the session group header are
 * exercised as rendered markup and behaviour.
 *
 * Run one case:   node tests/workout_session_card_parity.test.js <case> [lang]
 * Run all cases:  node tests/workout_session_card_parity.test.js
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
const LANG_KEY = "gymTracker." + "lang";

function loadApp({ lang = "uk", fetchBody = {} } = {}) {
  const noop = () => {};
  const makeEl = (id) => {
    const attrs = {};
    const classes = new Set();
    return {
      id,
      hidden: true,
      innerHTML: "",
      outerHTML: "",
      textContent: "",
      value: "",
      className: "",
      disabled: false,
      checked: false,
      dataset: {},
      style: {},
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
      addEventListener: noop,
      appendChild: noop,
      querySelector: () => null,
      querySelectorAll: () => [],
      focus: noop,
      contains: () => false,
    };
  };
  const els = {};
  const byId = (id) => {
    if (!els[id]) els[id] = makeEl(id);
    return els[id];
  };
  const views = [
    "view-workout",
    "view-session",
    "view-history",
    "view-history-detail",
    "view-catalog",
    "view-catalog-detail",
    "view-templates",
  ].map((id) => {
    const el = byId(id);
    el.hidden = true;
    return el;
  });
  const tabs = ["workout", "session", "history", "catalog", "templates"].map((view) => {
    const el = makeEl("tab-" + view);
    el.dataset.view = view;
    return el;
  });
  const storage = {};
  if (lang) storage[LANG_KEY] = lang;
  const calls = [];
  const fetchStub = (url, options = {}) => {
    const target = String(url);
    calls.push({
      url: target,
      method: options.method || "GET",
      body: options.body ? JSON.parse(options.body) : null,
    });
    let body = {};
    for (const key of Object.keys(fetchBody)) {
      if (target.indexOf(key) !== -1) body = fetchBody[key];
    }
    return Promise.resolve({
      ok: true,
      status: 200,
      statusText: "OK",
      json: async () => body,
    });
  };
  const selectorNodes = {};
  const document = {
    title: "",
    readyState: "loading",
    activeElement: null,
    documentElement: makeEl("html"),
    body: { classList: { add: noop, remove: noop } },
    addEventListener: noop,
    querySelector: (selector) => {
      if (selector in selectorNodes) return selectorNodes[selector];
      return typeof selector === "string" && selector[0] === "#"
        ? byId(selector.slice(1))
        : null;
    },
    querySelectorAll: (selector) => {
      if (selector === ".view") return views;
      if (selector === ".tabbar__btn") return tabs;
      return [];
    },
    getElementById: (id) => byId(id),
    createElement: () => makeEl(""),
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
      setInterval: () => 1,
      clearInterval: noop,
    },
    navigator: { onLine: true },
    localStorage: {
      getItem: (key) => (Object.prototype.hasOwnProperty.call(storage, key) ? storage[key] : null),
      setItem: (key, value) => { storage[key] = String(value); },
      removeItem: (key) => { delete storage[key]; },
    },
    location: { href: "http://localhost/", origin: "http://localhost", pathname: "/" },
    fetch: fetchStub,
    setTimeout,
    clearTimeout,
    setInterval: () => 1,
    clearInterval: noop,
    URL,
    URLSearchParams,
    Intl,
    AbortController,
    confirm: () => true,
  };
  sandbox.globalThis = sandbox;
  sandbox.__els = els;
  sandbox.__byId = byId;
  sandbox.__makeEl = makeEl;
  sandbox.__selectorNodes = selectorNodes;
  sandbox.__calls = calls;
  sandbox.__lang = lang;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return sandbox;
}

const HELPERS = `
  function __exercise(extra) {
    return Object.assign({
      id: 5,
      exercise_id: 5,
      name: "Жим лежачи",
      name_en: "Bench press",
      muscle_group_id: "chest",
      muscle_group_name: "Груди",
      type: "compound",
      equipment: "barbell",
      level: "beginner",
      rep_range: "8-12",
      measure: "reps",
      rest_seconds: 90,
      risk_zones: [],
      shoulder_safe: true,
      active: true,
      source_id: "bench_press",
      notes: "",
      notes_en: "",
      instructions: ["Крок один", "Крок два"],
      instructions_en: ["Step one", "Step two"],
      has_steps: true,
      completed: false,
      sets: [],
      last_sets: [],
    }, extra || {});
  }
  function __text(html) {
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
  function __badges(meta) {
    return Array.from(String(meta || "").matchAll(/<span class="meta-badge[^"]*">([^<]*)<\\/span>/g))
      .map((m) => __text(m[1]));
  }
  function __badgeClasses(meta) {
    return Array.from(String(meta || "").matchAll(/<span class="(meta-badge[^"]*)"[^>]*>/g))
      .map((m) => m[1]);
  }
  function __buttons(html) {
    return Array.from(String(html || "").matchAll(/<button\\b([^>]*)>([\\s\\S]*?)<\\/button>/g))
      .map((m) => ({ attrs: m[1], label: __text(m[2]) }));
  }
`;

/* A single-group draft workout; `state.ai.enabled` is set by each case. */
const DRAFT_PLAN = `
  {
    day: 1,
    total_exercises: 1,
    warnings: [],
    groups: [{ muscle_group_id: "chest", exercises: [ex] }],
  }
`;

const CASES = {
  draftMetaOrder: `
    (() => {
      const ex = __exercise();
      state.ai.enabled = false;
      state.workout = { day: 1, total_exercises: 1, warnings: [], groups: [{ muscle_group_id: "chest", exercises: [ex] }] };
      const row = exerciseRow(ex, 0);
      const meta = (row.match(/<div class="exercise__meta">([\\s\\S]*?)<\\/div>/) || ["", ""])[1];
      return {
        badges: __badges(meta),
        classes: __badgeClasses(meta),
        text: __text(row),
        hasStepsDisclosure: /class="exercise__steps"/.test(row),
        hasDraftStepsChip: /data-draft-steps="5"/.test(row),
      };
    })()
  `,

  sessionMetaOrder: `
    (() => {
      const item = __exercise({ id: 11 });
      state.ai.enabled = false;
      state.sessionNoteEditor = null;
      const row = sessionExerciseRow(item, 0, 1);
      const meta = (row.match(/<div class="exercise__meta">([\\s\\S]*?)<\\/div>/) || ["", ""])[1];
      return {
        badges: __badges(meta),
        classes: __badgeClasses(meta),
        hasGroup: /meta-badge--group/.test(meta),
        hasRest: /meta-badge--rest/.test(meta),
        hasEquipment: /meta-badge--equipment/.test(meta),
        restTrigger: /⏱/.test(row),
      };
    })()
  `,

  stepsPanelMatrix: `
    (() => {
      const out = {};
      const withSteps = __exercise();
      const noSteps = __exercise({ id: 6, has_steps: false, instructions: [] });
      for (const ai of [true, false]) {
        state.ai.enabled = ai;
        for (const [key, item] of [["steps", withSteps], ["noSteps", noSteps]]) {
          const chip = draftCoachToggle(item);
          const panel = draftCoachPanel(item);
          const chipLabels = __buttons(panel).map((b) => b.label);
          const chipsBlock = (panel.match(/<div class="chips coach__chips"[\\s\\S]*?<\\/div>/) || [""])[0];
          out[(ai ? "on" : "off") + "_" + key] = {
            chip: Boolean(chip),
            panel: Boolean(panel),
            chipBlockLabels: __buttons(chipsBlock).map((b) => b.label),
            chipLabels,
            hasDraftStepsChip: /data-draft-steps="5"/.test(panel),
            stepsChipFirst: /data-draft-steps="5"[\\s\\S]*data-coach-mode=/.test(panel)
              || (/data-draft-steps="5"/.test(panel) && !/data-coach-mode=/.test(panel)),
            ariaControls: /aria-controls="steps-draft-5"/.test(panel),
            ariaExpandedFalse: /aria-expanded="false"/.test(panel),
            listHidden: /<ol id="steps-draft-5" class="instructions__steps instructions__steps--compact" hidden>/.test(panel),
            hasCoachMode: /data-coach-mode=/.test(panel),
            hasAsk: /coach__ask/.test(panel),
            hasAnswer: /coach__answer/.test(panel),
          };
        }
      }
      return out;
    })()
  `,

  lazyFetchKeepsPanelOpen: `
    (async () => {
      const app = __app;
      const lang = __langName;
      const ex = __exercise();
      ex.stepsOpen = false;
      ex.instructionsLoaded = false;
      state.ai.enabled = false;
      state.workout = { day: 1, total_exercises: 1, warnings: [], groups: [{ muscle_group_id: "chest", exercises: [ex] }] };
      // The panel stays open only if renderWorkout() is not called again: mark
      // the output and check the sentinel survives the fetch.
      const output = __byId("workout-output");
      output.innerHTML = "SENTINEL";
      const chip = __makeEl("chip");
      chip.dataset.draftSteps = "5";
      chip.setAttribute("aria-expanded", "false");
      __selectorNodes['[data-draft-steps="5"]'] = chip;
      const list = __byId("steps-draft-5");
      list.hidden = true;
      list.innerHTML = "";
      const before = __calls.length;
      await toggleDraftSteps(chip);
      await Promise.resolve();
      const afterOpen = {
        requests: __calls.slice(before).map((c) => c.url),
        sentinel: output.innerHTML === "SENTINEL",
        chipExpanded: chip.getAttribute("aria-expanded"),
        chipOn: chip.classList.contains("chip--on"),
        listHidden: list.hidden,
        listHtml: list.innerHTML,
        stepsOpen: ex.stepsOpen,
        instructionsLoaded: ex.instructionsLoaded,
        instructions: ex.instructions,
        instructionsEn: ex.instructions_en,
      };
      await toggleDraftSteps(chip);
      const afterClose = {
        requests: __calls.slice(before).map((c) => c.url),
        chipExpanded: chip.getAttribute("aria-expanded"),
        chipOn: chip.classList.contains("chip--on"),
        listHidden: list.hidden,
        stepsOpen: ex.stepsOpen,
      };
      return { afterOpen, afterClose };
    })()
  `,

  draftNoteBlock: `
    (() => {
      const noted = __exercise({
        notes: "Тримай лікті ближче до корпусу",
        notes_en: "Keep elbows tucked to the torso",
      });
      state.ai.enabled = false;
      state.workout = { day: 1, total_exercises: 1, warnings: [], groups: [{ muscle_group_id: "chest", exercises: [noted] }] };
      const withNote = exerciseRow(noted, 0);
      const block = (withNote.match(/<div class="note-block">[\\s\\S]*?<\\/div>/) || [""])[0];
      const plain = __exercise({ notes: "", notes_en: "" });
      state.workout = { day: 1, total_exercises: 1, warnings: [], groups: [{ muscle_group_id: "chest", exercises: [plain] }] };
      const withoutNote = exerciseRow(plain, 0);
      return {
        block,
        blockText: __text(block),
        title: (block.match(/class="note-block__title">([^<]*)</) || [])[1] || null,
        text: (block.match(/class="note-block__text">([^<]*)</) || [])[1] || null,
        hasEditControl: /data-session-note-edit|data-note|data-session-note-input/.test(withNote),
        hasInlineStyledMeta: /style="color:var\\(--muted\\)"/.test(withNote),
        withoutBlock: /class="note-block"/.test(withoutNote),
        withoutAddControl: /📝/.test(withoutNote),
      };
    })()
  `,

  sessionGroupHeader: `
    (() => {
      const rows = [__exercise({ id: 11 }), __exercise({ id: 12 }), __exercise({ id: 13 })];
      state.session = {
        id: 77,
        date: "2026-12-23",
        day: 1,
        template_id: 1,
        template_name: "День 1",
        restrictions: [],
        complete: false,
        exercises: rows,
      };
      renderSession();
      const html = __els["session-output"].innerHTML;
      const head = (html.match(/<div class="group__head">[\\s\\S]*?<\\/div>\\s*<\\/div>/) || [""])[0];
      const tools = (html.match(/<div class="group__tools">[\\s\\S]*?<\\/div>/) || [""])[0];
      const add = __buttons(tools).find((b) => /data-session-add/.test(b.attrs));
      return {
        head,
        hasTools: /<div class="group__tools">/.test(html),
        pill: (tools.match(/<span class="pill pill--muted">([^<]*)<\\/span>/) || [])[1] || null,
        addButton: add || null,
        groupSections: (html.match(/<section class="group">/g) || []).length,
      };
    })()
  `,
};

function prepare(sandbox, body) {
  const wrapped = `
    const __app = globalThis;
    const __langName = __lang;
    const __els = globalThis.__els;
    const __byId = globalThis.__byId;
    const __makeEl = globalThis.__makeEl;
    const __selectorNodes = globalThis.__selectorNodes;
    const __calls = globalThis.__calls;
    ${body}
  `;
  return wrapped;
}

async function runCase(name, { lang = "uk", fetchBody = {} } = {}) {
  if (!CASES[name]) throw new Error("unknown case " + name);
  const app = loadApp({ lang, fetchBody });
  const script = prepare(app, CASES[name]);
  return await vm.runInContext(HELPERS + script, app, { filename: `parity:${name}` });
}

const DEFAULT_FETCH = {
  "/api/exercises/5": {
    id: 5,
    instructions: ["Крок один", "Крок два"],
    instructions_en: ["Step one", "Step two"],
  },
};

const name = process.argv[2];

async function main() {
  if (name) {
    const result = await runCase(name, { lang: process.argv[3] || "uk", fetchBody: DEFAULT_FETCH });
    process.stdout.write(JSON.stringify(result));
    return;
  }
  const out = {};
  for (const caseName of Object.keys(CASES)) {
    out[caseName] = {
      uk: await runCase(caseName, { lang: "uk", fetchBody: DEFAULT_FETCH }),
      en: await runCase(caseName, { lang: "en", fetchBody: DEFAULT_FETCH }),
    };
  }
  process.stdout.write(JSON.stringify(out, null, 2));
}

main().catch((err) => {
  console.error(err && err.stack ? err.stack : String(err));
  process.exit(1);
});
