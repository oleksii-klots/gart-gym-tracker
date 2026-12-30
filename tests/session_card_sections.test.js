/* Session card sections contract (`2026-12-22-session-card-sections`, F19).
 *
 * Runs the real `static/app.js` renderers and handlers in a bare vm context with
 * a stub DOM + a recorded fetch, so the bordered set block, the leading range
 * badge, the session «Поради» gating matrix and the local steps toggle are
 * exercised as markup and behaviour, not as a snapshot of copy.
 *
 * Run one case:   node tests/session_card_sections.test.js <case> [lang]
 * Run all cases:  node tests/session_card_sections.test.js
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

function loadApp({ lang = "uk" } = {}) {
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
    calls.push({
      url: String(url),
      method: options.method || "GET",
      body: options.body ? JSON.parse(options.body) : null,
    });
    return Promise.resolve({ ok: true, status: 200, statusText: "OK", json: async () => ({}) });
  };
  const document = {
    title: "",
    readyState: "loading",
    activeElement: null,
    documentElement: makeEl("html"),
    body: { classList: { add: noop, remove: noop } },
    addEventListener: noop,
    querySelector: (selector) => (typeof selector === "string" && selector[0] === "#"
      ? byId(selector.slice(1))
      : null),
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
  sandbox.__calls = calls;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return sandbox;
}

const HELPERS = `
  function __row(extra) {
    return Object.assign({
      id: 5,
      exercise_id: 11,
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
      notes: "",
      notes_en: "",
      instructions: ["Крок один", "Крок два"],
      instructions_en: ["Step one", "Step two"],
      completed: false,
      sets: [],
      last_sets: [],
    }, extra || {});
  }
  function __noSteps(extra) {
    return __row(Object.assign({ instructions: [], instructions_en: [] }, extra || {}));
  }
  function __set(extra) {
    return Object.assign({
      id: 1, set_number: 1, weight_kg: 55, reps: 10, duration_seconds: null, completed: false,
    }, extra || {});
  }
  function __last(extra) {
    return Object.assign({ set_number: 1, weight_kg: 55, reps: 10, duration_seconds: null }, extra || {});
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
  function __buttons(html) {
    return Array.from(String(html || "").matchAll(/<button\\b([^>]*)>([\\s\\S]*?)<\\/button>/g))
      .map((m) => ({ attrs: m[1], label: __text(m[2]) }));
  }
  function __chipLabels(html) {
    return __buttons(html).map((b) => b.label);
  }
  function __badges(meta) {
    return Array.from(String(meta || "").matchAll(/<span class="meta-badge[^"]*">([^<]*)<\\/span>/g))
      .map((m) => __text(m[1]));
  }
  function __badgeClasses(meta) {
    return Array.from(String(meta || "").matchAll(/<span class="(meta-badge[^"]*)"/g))
      .map((m) => m[1]);
  }
`;

const CASES = {
  /* Closed set block: text-only header button, hidden panel, no .disclosure. */
  setsBlockClosedLabel: `
    (() => {
      const html = sessionSetsBlock(__row({ sets: [], last_sets: [] }));
      const button = __buttons(html).find((b) => /data-sets-toggle/.test(b.attrs));
      return {
        label: button ? button.label : null,
        attrs: button ? button.attrs : "",
        panelHidden: /<div class="session-sets__panel" id="session-sets-5" hidden>/.test(html),
        hasDisclosureClass: /class="[^"]*disclosure/.test(html),
        borderedBlock: /<div class="session-sets">/.test(html),
        controlsPanel: /aria-controls="session-sets-5"/.test(html),
      };
    })()
  `,

  /* Header with sets: count only, no first-set preview, accent tone class. */
  setsCountOnlyLabel: `
    (() => {
      const row = __row({
        sets: [
          __set({ weight_kg: 57.5, reps: 10, completed: true }),
          __set({ weight_kg: 57.5, reps: 10 }),
          __set({ weight_kg: 57.5, reps: 10 }),
        ],
      });
      const html = sessionSetsBlock(row);
      const button = __buttons(html).find((b) => /data-sets-toggle/.test(b.attrs));
      const headerPart = html.slice(0, html.indexOf("session-sets__panel"));
      return {
        label: button ? button.label : null,
        attrs: button ? button.attrs : "",
        headerHasPreview: /57/.test(headerPart),
      };
    })()
  `,

  /* AI on/off × steps/no steps for the session chip + panel, and the draft
   * chip staying AI-only. */
  chipGatingMatrix: `
    (() => {
      const withSteps = __row({ id: 7 });
      const noSteps = __noSteps({ id: 8 });
      const out = {};
      for (const ai of [true, false]) {
        state.ai.enabled = ai;
        for (const [key, item] of [["steps", withSteps], ["noSteps", noSteps]]) {
          const chip = sessionCoachChip(item);
          const panel = sessionCoachPanel(item);
          out[(ai ? "on" : "off") + "_" + key] = {
            chip: Boolean(chip),
            chipHasToggle: /data-coach-toggle/.test(chip),
            chipHasControls: /aria-controls="coach-session-/.test(chip),
            panel: Boolean(panel),
            panelHasModes: (panel.match(/data-coach-mode=/g) || []).length,
            panelHasAsk: /coach__ask/.test(panel),
            panelHasAnswer: /coach__answer/.test(panel),
            panelHasStepsToggle: /data-session-steps-toggle/.test(panel),
            panelHasStepsList: /id="steps-session-/.test(panel),
            panelHasStepsInsideCoach: /<div class="coach"[\\s\\S]*steps-session-/.test(panel),
          };
        }
      }
      /* Draft follows the same AI-or-steps gate inside its Tips panel. */
      const draftWithSteps = __row({ id: 7, has_steps: true, instructionsLoaded: true });
      const draftNoSteps = __row({ id: 8, has_steps: false, instructions: [] });
      for (const ai of [true, false]) {
        state.ai.enabled = ai;
        for (const [key, item] of [["steps", draftWithSteps], ["noSteps", draftNoSteps]]) {
          const dPanel = draftCoachPanel(item);
          out["draft" + (ai ? "On" : "Off") + "_" + key] = {
            chip: Boolean(draftCoachToggle(item)),
            panel: Boolean(dPanel),
            panelHasStepsChip: /data-draft-steps=/.test(dPanel),
            panelHasModes: (dPanel.match(/data-coach-mode=/g) || []).length,
            panelHasAsk: /coach__ask/.test(dPanel),
            panelHasAnswer: /coach__answer/.test(dPanel),
          };
        }
      }
      return out;
    })()
  `,

  /* Session steps chip leads the chip row; presets + ask follow with AI on. */
  stepsChipLeadsWithAi: `
    (() => {
      state.ai.enabled = true;
      const item = __row({ id: 7 });
      const panel = sessionCoachPanel(item);
      const coach = panel.slice(panel.indexOf('<div class="coach"'));
      const chipsBlock = (coach.match(/<div class="chips coach__chips"[\\s\\S]*?<\\/div>/) || [""])[0];
      const labels = __chipLabels(chipsBlock);
      const stepsChip = __buttons(coach).find((b) => b.attrs.indexOf("data-session-steps-toggle") !== -1);
      const ol = (coach.match(/<ol[^>]*id="steps-session-7"[^>]*>[\\s\\S]*?<\\/ol>/) || [""])[0];
      const steps = __buttons ? Array.from(ol.matchAll(/<li[^>]*>([^<]*)<\\/li>/g)).map((m) => __text(m[1])) : [];
      return {
        labels,
        stepsChipLabel: stepsChip ? stepsChip.label : null,
        stepsChipAttrs: stepsChip ? stepsChip.attrs : "",
        stepsChipIsChip: stepsChip ? /class="chip"/.test(stepsChip.attrs) : false,
        stepsChipFirst: labels[0] === (stepsChip ? stepsChip.label : null),
        stepsListHidden: /<ol[^>]*id="steps-session-7"[^>]*hidden/.test(coach),
        stepsListAfterAnswer: coach.indexOf('<ol id="steps-session-7"') > coach.indexOf("coach__answer"),
        stepsListClass: /class="instructions__steps instructions__steps--compact"/.test(ol),
        steps,
        askPresent: /data-coach-ask/.test(coach),
        askAfterChips: coach.indexOf("coach__ask") > coach.indexOf("coach__chips"),
      };
    })()
  `,

  /* AI disabled keeps only the steps chip and the stored steps list. */
  aiDisabledPanelOnlySteps: `
    (() => {
      state.ai.enabled = false;
      const panel = sessionCoachPanel(__row({ id: 7 }));
      const coach = panel.slice(panel.indexOf('<div class="coach"'));
      const chipsBlock = (coach.match(/<div class="chips coach__chips"[\\s\\S]*?<\\/div>/) || [""])[0];
      const ol = (coach.match(/<ol[^>]*id="steps-session-7"[^>]*>[\\s\\S]*?<\\/ol>/) || [""])[0];
      return {
        panelPresent: Boolean(panel),
        chipLabels: __chipLabels(chipsBlock),
        buttonCount: (coach.match(/<button/g) || []).length,
        hasModes: /data-coach-mode=/.test(coach),
        hasAsk: /coach__ask/.test(coach),
        hasAnswer: /coach__answer/.test(coach),
        hasInput: /<input/.test(coach),
        stepsListHidden: /<ol[^>]*id="steps-session-7"[^>]*hidden/.test(coach),
        steps: Array.from(ol.matchAll(/<li[^>]*>([^<]*)<\\/li>/g)).map((m) => __text(m[1])),
      };
    })()
  `,

  /* Tapping the steps chip toggles list + aria-expanded + chip--on locally and
   * makes no network request. */
  stepsToggleNoRequest: `
    (() => {
      const button = document.getElementById("steps-toggle-7");
      const panel = document.getElementById("steps-session-7");
      button.setAttribute("aria-controls", "steps-session-7");
      button.setAttribute("aria-expanded", "false");
      panel.hidden = true;
      const before = __calls.length;
      toggleSessionSteps(button);
      const open = {
        expanded: button.getAttribute("aria-expanded"),
        hidden: panel.hidden,
        chipOn: button.classList.contains("chip--on"),
      };
      toggleSessionSteps(button);
      const closed = {
        expanded: button.getAttribute("aria-expanded"),
        hidden: panel.hidden,
        chipOn: button.classList.contains("chip--on"),
      };
      return { open, closed, calls: __calls.length - before };
    })()
  `,

  /* Session meta line: type, equipment, neutral range badge and level in the
   * shared order; the draft uses the same order and appends rest. */
  sessionMetaBadgeFirst: `
    (() => {
      const reps = __row({ level: "intermediate" });
      const timed = __row({ id: 6, measure: "seconds", rep_range: "30-45", level: "beginner" });
      const meta = sessionRowMeta(reps);
      const timedMeta = sessionRowMeta(timed);
      const draft = draftRowMeta(reps);
      const rangeMeta = sessionRowMeta(__row({ id: 8, level: null }));
      return {
        badges: __badges(meta),
        badgeClasses: __badgeClasses(meta),
        rangeBadge: __badges(meta)[2],
        rangeBadgeClass: __badgeClasses(meta)[2],
        rangeAfterEquipment: meta.indexOf("meta-badge--type") >= 0
          && meta.indexOf("meta-badge--equipment") >= 0
          && meta.indexOf("meta-badge--type") < meta.indexOf("meta-badge--range")
          && meta.indexOf("meta-badge--equipment") < meta.indexOf("meta-badge--range"),
        rangeBeforeLevel: meta.indexOf("meta-badge--range") >= 0
          && meta.indexOf("meta-badge--range") < meta.indexOf("meta-badge--level"),
        hasGroupBadge: meta.indexOf("meta-badge--group") >= 0,
        timedBadges: __badges(timedMeta),
        timedRangeBadge: __badges(timedMeta)[2],
        timedRangeAfterEquipment: timedMeta.indexOf("meta-badge--type") >= 0
          && timedMeta.indexOf("meta-badge--equipment") < timedMeta.indexOf("meta-badge--range"),
        timedRangeBeforeLevel: timedMeta.indexOf("meta-badge--range") >= 0
          && timedMeta.indexOf("meta-badge--range") < timedMeta.indexOf("meta-badge--level"),
        draft: __text(draft),
        draftBadges: __badges(draft),
        draftHasRangeBadge: /meta-badge--range/.test(draft),
        missingLevelOmitsBadge: __badges(rangeMeta).length === 3,
      };
    })()
  `,

  /* Set grid header has no `№` / `#` while the rows keep numbers 1, 2. */
  setsHeaderNoNumberRowsNumbered: `
    (() => {
      const row = __row({ sets: [__set({ completed: true }), __set({ set_number: 2, reps: 9 })] });
      const html = sessionSetsBlock(row);
      const head = (html.match(/<div class="session-sets__head"[\\s\\S]*?<\\/div>/) || [""])[0];
      const headCells = Array.from(head.matchAll(/<span>([^<]*)<\\/span>/g)).map((m) => __text(m[1]));
      const rowNums = Array.from(html.matchAll(/<span class="session-sets__num">([^<]*)<\\/span>/g))
        .map((m) => m[1]);
      return {
        headCells,
        rowNums,
        hasNumSymbol: /[№#]/.test(head),
        rowCount: (html.match(/class="session-sets__row"/g) || []).length,
      };
    })()
  `,

  /* The last-time line renders once, under the header and outside the panel. */
  singleLastLine: `
    (() => {
      const row = __row({
        sets: [__set({ completed: true })],
        last_sets: [__last({ weight_kg: 55, reps: 10 }), __last({ set_number: 2, weight_kg: 55, reps: 9 })],
      });
      const html = sessionSetsBlock(row);
      const foot = (html.match(/<div class="session-sets__foot"[\\s\\S]*?<\\/div>\\s*<\\/div>/) || [""])[0];
      return {
        count: (html.match(/session-sets__last/g) || []).length,
        lineText: __text((html.match(/<p class="session-sets__last">([\\s\\S]*?)<\\/p>/) || [])[1] || ""),
        beforePanel: html.indexOf("session-sets__last") < html.indexOf("session-sets__panel"),
        inFoot: /session-sets__last/.test(foot),
      };
    })()
  `,

  /* Steps follow the active language and fall back to the other language. */
  stepsLanguageFallback: `
    (() => {
      state.ai.enabled = false;
      const ukOnly = sessionCoachPanel(__row({ id: 7, instructions: ["Крок один"], instructions_en: [] }));
      const enOnly = sessionCoachPanel(__row({ id: 8, instructions: [], instructions_en: ["Step one"] }));
      const listOf = (html, id) => {
        const ol = (html.match(new RegExp('<ol[^>]*id="steps-session-' + id + '"[^>]*>[\\\\s\\\\S]*?<\\\\/ol>')) || [""])[0];
        return Array.from(ol.matchAll(/<li[^>]*>([^<]*)<\\/li>/g)).map((m) => __text(m[1]));
      };
      return { ukOnly: listOf(ukOnly, 7), enOnly: listOf(enOnly, 8) };
    })()
  `,

  /* Session row integration: no «Як виконувати» line, steps in the panel;
   * the note action stays the quiet line. */
  sessionRowHasNoStepsDisclosure: `
    (() => {
      state.ai.enabled = true;
      state.sessionNoteEditor = null;
      const row = __row({ id: 7 });
      const html = sessionExerciseRow(row, 0, 1);
      const controls = (html.match(/<div class="exercise__controls">([\\s\\S]*?)<\\/div>/) || [])[1] || "";
      return {
        hasExerciseSteps: /class="exercise__steps"/.test(html),
        hasDataStepsToggle: /data-steps-toggle/.test(html),
        hasSessionStepsToggle: /data-session-steps-toggle/.test(html),
        hasPanel: /id="steps-session-7"/.test(html),
        controlsChips: __chipLabels(controls),
        noteAction: __chipLabels((html.match(/<div class="note-block note-block--session"[\\s\\S]*?<\\/div>/) || [""])[0]),
        setsBeforeNote: html.indexOf("session-sets-block") < html.indexOf("note-block note-block--session"),
        setsAfterControls: html.indexOf("exercise__controls") < html.indexOf("session-sets-block"),
      };
    })()
  `,

  /* AI disabled + steps: the session row still renders «Поради». */
  sessionChipWithStepsNoAi: `
    (() => {
      state.ai.enabled = false;
      const row = __row({ id: 7 });
      const html = sessionExerciseRow(row, 0, 1);
      const noSteps = sessionExerciseRow(__noSteps({ id: 8 }), 1, 2);
      const controls = (html.match(/<div class="exercise__controls">([\\s\\S]*?)<\\/div>/) || [])[1] || "";
      return {
        chipLabels: __chipLabels(controls),
        hasCoachToggle: /data-coach-toggle="7"/.test(html),
        hasCoachPanel: /id="coach-session-7"/.test(html),
        hasStepsChip: /data-session-steps-toggle="7"/.test(html),
        noStepsHasChip: /data-coach-toggle="8"/.test(noSteps),
        noStepsHasPanel: /id="coach-session-8"/.test(noSteps),
      };
    })()
  `,
};

async function runCase(name, options) {
  return Promise.resolve(vm.runInContext(HELPERS + CASES[name], loadApp(options)));
}

async function runAll() {
  const out = {};
  for (const name of Object.keys(CASES)) {
    out[name] = { en: await runCase(name, { lang: "en" }), uk: await runCase(name, { lang: "uk" }) };
  }
  return out;
}

const name = process.argv[2];
if (name) {
  if (!CASES[name]) {
    console.error(`unknown case: ${name}`);
    process.exit(2);
  }
  runCase(name, { lang: process.argv[3] || "uk" }).then((value) => {
    process.stdout.write(JSON.stringify(value));
  });
} else {
  runAll().then((out) => process.stdout.write(JSON.stringify(out, null, 2)));
}
