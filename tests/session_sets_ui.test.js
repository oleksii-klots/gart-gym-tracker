/* Per-set tracking UI contract (`2026-12-22-session-set-tracking`, issue #120).
 *
 * Runs the real `static/app.js` renderers and handlers in a bare vm context with
 * a stub DOM + a recorded fetch, so the disclosure block, the five-column set
 * grid, the footer chips, the last-time line, the save/revert path and the
 * read-only History line are exercised as markup and requests, not as a
 * snapshot of copy.
 *
 * Run one case:   node tests/session_sets_ui.test.js <case>
 * Run all cases:  node tests/session_sets_ui.test.js
 *
 * tests/test_session_sets_ui.py runs each case from a pytest test named after
 * the contract, so a failure names the rule that broke.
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
  let handler = null;
  const fetchStub = (url, options = {}) => {
    calls.push({
      url: String(url),
      method: options.method || "GET",
      body: options.body ? JSON.parse(options.body) : null,
    });
    if (handler) return Promise.resolve(handler(String(url), options));
    return Promise.resolve({
      ok: true,
      status: 200,
      statusText: "OK",
      json: async () => ({}),
    });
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
  sandbox.__setHandler = (fn) => { handler = fn; };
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
      instructions: [],
      instructions_en: [],
      completed: false,
      completed_at: null,
      position: 0,
      sets: [],
      last_sets: [],
    }, extra || {});
  }
  function __set(extra) {
    return Object.assign({
      id: 1, set_number: 1, weight_kg: 55, reps: 10, duration_seconds: null, completed: false,
    }, extra || {});
  }
  function __last(extra) {
    return Object.assign({ set_number: 1, weight_kg: 55, reps: 10, duration_seconds: null }, extra || {});
  }
  function __session(rows) {
    const exercises = rows || [__row({})];
    return {
      id: 58,
      day: 1,
      day_name: "День 1",
      date: "2026-12-10",
      duration_minutes: null,
      calories: null,
      body_weight: null,
      feel_rating: null,
      discomfort: false,
      user_notes: "",
      exercise_count: exercises.length,
      completed_count: exercises.filter((r) => r.completed).length,
      complete: exercises.every((r) => r.completed),
      exercises,
    };
  }
  /* The backend contract this client renders: replace the row's sets, apply
   * the completion transition, return the full session payload. */
  function __apply(rowId, sets) {
    const session = state.session;
    const row = session.exercises.find((r) => r.id === rowId);
    const oldAll = row.sets.length > 0 && row.sets.every((s) => s.completed);
    row.sets = sets.map((s, i) => ({
      id: i + 1,
      set_number: i + 1,
      weight_kg: s.weight_kg,
      reps: s.reps,
      duration_seconds: s.duration_seconds,
      completed: Boolean(s.completed),
    }));
    const newAll = row.sets.length > 0 && row.sets.every((s) => s.completed);
    const newUnchecked = row.sets.some((s) => !s.completed);
    if (newAll && !oldAll && !row.completed) {
      row.completed = true;
      row.completed_at = "2026-12-10T10:00:00";
    }
    if (oldAll && newUnchecked && row.completed) {
      row.completed = false;
      row.completed_at = null;
    }
    session.completed_count = session.exercises.filter((r) => r.completed).length;
    session.complete = session.completed_count === session.exercise_count;
    return JSON.parse(JSON.stringify(session));
  }
  function __ok(rowId) {
    __setHandler((url, options) => ({
      ok: true,
      status: 200,
      statusText: "OK",
      json: async () => __apply(rowId, JSON.parse(options.body).sets),
    }));
  }
  function __flush() {
    return new Promise((resolve) => setTimeout(resolve, 0));
  }
  function __block(rowId) {
    return document.getElementById("session-sets-block-" + rowId).outerHTML;
  }
  function __trigger(html, rowId) {
    const match = html.match(
      new RegExp('<button class="([^"]*)" type="button" data-sets-toggle="' + rowId
        + '"[^>]*aria-expanded="(true|false)">([^<]*)</button>')
    );
    return match ? { cls: match[1], expanded: match[2], label: match[3] } : null;
  }
  function __ticks(html) {
    return Array.from(html.matchAll(/data-set-tick="(\\d+)" data-set-index="(\\d+)"[^>]*>/g))
      .map((m) => m[0]);
  }
  function __pressed(html) {
    return Array.from(html.matchAll(/aria-pressed="(true|false)"/g)).map((m) => m[1]);
  }
`;

const CASES = {
  /* §1 collapsed label: text-only header button, aria-expanded false, panel
   * starts hidden, accent class absent. */
  collapsedLabel: `
    (() => {
      const row = __row({ sets: [], last_sets: [] });
      const html = sessionSetsBlock(row);
      const trigger = __trigger(html, 5);
      return {
        label: trigger.label,
        cls: trigger.cls,
        expanded: trigger.expanded,
        controls: /aria-controls="session-sets-5"/.test(html),
        panelHidden: /<div class="session-sets__panel" id="session-sets-5" hidden>/.test(html),
        inBorderedBlock: /<div class="session-sets">/.test(html),
        lastLine: /session-sets__last/.test(html),
      };
    })()
  `,

  /* §1 label with sets: count only (no first-set preview), accent tone. */
  labelCountsWithoutPreview: `
    (() => {
      const row = __row({
        sets: [
          __set({ weight_kg: 57.5, reps: 10, completed: true }),
          __set({ weight_kg: 57.5, reps: 10 }),
          __set({ weight_kg: 57.5, reps: 10 }),
        ],
      });
      const trigger = __trigger(sessionSetsBlock(row), 5);
      return { label: trigger.label, cls: trigger.cls };
    })()
  `,

  /* §1 timed and bodyweight counts carry no unit suffix. */
  timedAndBodyweightCounts: `
    (() => {
      const timed = __row({
        id: 6, measure: "seconds", equipment: "bodyweight",
        sets: [__set({ weight_kg: null, reps: null, duration_seconds: 45, completed: true })],
      });
      const bodyweight = __row({
        id: 7, equipment: "bodyweight",
        sets: [__set({ weight_kg: null, reps: 8, completed: true })],
      });
      return {
        timed: __trigger(sessionSetsBlock(timed), 6).label,
        bodyweight: __trigger(sessionSetsBlock(bodyweight), 7).label,
      };
    })()
  `,

  /* §1 the header button opens and closes with a visible state. */
  disclosureToggles: `
    (() => {
      const row = __row({ sets: [__set({ completed: true })] });
      state.session = __session([row]);
      document.getElementById("session-sets-block-5").outerHTML = sessionSetsBlock(row);
      toggleSessionSets(5);
      const open = __block(5);
      const opened = __trigger(open, 5);
      const panelOpen = /<div class="session-sets__panel" id="session-sets-5">/.test(open);
      toggleSessionSets(5);
      const closed = __block(5);
      return {
        openedExpanded: opened.expanded,
        panelOpen,
        closedExpanded: __trigger(closed, 5).expanded,
        panelClosed: /<div class="session-sets__panel" id="session-sets-5" hidden>/.test(closed),
      };
    })()
  `,

  /* §1 expansion survives a re-render of the same session, a different
   * session starts collapsed. */
  expansionSurvivesRenderAndResetsOnOtherSession: `
    (() => {
      state.session = __session([__row({ sets: [__set({ completed: true })] })]);
      renderSession();
      const before = document.getElementById("session-output").innerHTML;
      state.sessionSetsOpen.add(5);
      renderSession();
      const openHtml = document.getElementById("session-output").innerHTML;
      const openTrigger = __trigger(openHtml, 5);
      state.session = Object.assign(__session([__row({ id: 9, sets: [] })]), { id: 59 });
      renderSession();
      const otherHtml = document.getElementById("session-output").innerHTML;
      return {
        collapsedBefore: __trigger(before, 5).expanded,
        openAfter: openTrigger.expanded,
        panelOpenAfter: /<div class="session-sets__panel" id="session-sets-5">/.test(openHtml),
        otherCollapsed: __trigger(otherHtml, 9).expanded,
        openSetCleared: state.sessionSetsOpen.size,
      };
    })()
  `,

  /* §2 the five-column grid per measure and equipment. */
  rowGrid: `
    (() => {
      const weighted = __row({ sets: [__set({ weight_kg: 55, reps: 10 })] });
      const timed = __row({
        id: 6, measure: "seconds",
        sets: [__set({ weight_kg: null, reps: null, duration_seconds: 45 })],
      });
      const bodyweight = __row({
        id: 7, equipment: "bodyweight",
        sets: [__set({ weight_kg: null, reps: 8 })],
      });
      const wHtml = sessionSetRowsHtml(weighted, weighted.sets);
      const tHtml = sessionSetRowsHtml(timed, timed.sets);
      const bHtml = sessionSetRowsHtml(bodyweight, bodyweight.sets);
      return {
        weightedHead: Array.from(wHtml.match(/<span>([^<]*)<\\/span>/g) || []).map((s) => s.replace(/<\\/?span>/g, "")),
        weightedAria: Array.from(wHtml.matchAll(/aria-label="([^"]*)"/g)).map((m) => m[1]),
        weightedFields: Array.from(wHtml.matchAll(/data-set-field="([^"]*)"/g)).map((m) => m[1]),
        timedHead: Array.from(tHtml.match(/<span>([^<]*)<\\/span>/g) || []).map((s) => s.replace(/<\\/?span>/g, "")),
        timedFields: Array.from(tHtml.matchAll(/data-set-field="([^"]*)"/g)).map((m) => m[1]),
        timedAria: Array.from(tHtml.matchAll(/aria-label="([^"]*)"/g)).map((m) => m[1]),
        bodyweightHead: Array.from(bHtml.match(/<span>([^<]*)<\\/span>/g) || []).map((s) => s.replace(/<\\/?span>/g, "")),
        bodyweightPlaceholder: (bHtml.match(/placeholder="([^"]*)"/) || [])[1],
        bodyweightAria: Array.from(bHtml.matchAll(/aria-label="([^"]*)"/g)).map((m) => m[1]),
        hasSetNumber: /<span class="session-sets__num">1<\\/span>/.test(wHtml),
        removeButton: /data-set-remove="5" data-set-index="0">×<\\/button>/.test(wHtml),
      };
    })()
  `,

  /* §2 the per-set check expresses its state twice. */
  tickPressedState: `
    (() => {
      const row = __row({ sets: [__set({ completed: true }), __set({ completed: false })] });
      const html = sessionSetRowsHtml(row, row.sets);
      const tickButtons = Array.from(html.matchAll(/<button class="session-sets__tick"[^>]*>/g)).map((m) => m[0]);
      return {
        pressed: __pressed(html),
        tickButtons,
        glyph: (html.match(/data-set-tick="5" data-set-index="0">([^<]*)</) || [])[1],
      };
    })()
  `,

  /* §2 Add set pre-fills from the previous set and saves in one PUT. */
  addPrefillsFromPreviousSet: `
    (async () => {
      const row = __row({ sets: [__set({ weight_kg: 57.5, reps: 9, completed: true })] });
      state.session = __session([row]);
      __ok(5);
      addSessionSet(5);
      await __flush();
      return {
        calls: __calls.filter((c) => c.method === "PUT").map((c) => c.body.sets),
        rows: (__block(5).match(/class="session-sets__row"/g) || []).length,
        trigger: __trigger(__block(5), 5).label,
      };
    })()
  `,

  /* §2 Add set with no sets but a last-time history pre-fills from it. */
  addPrefillsFromFirstLastSet: `
    (async () => {
      const row = __row({ sets: [], last_sets: [__last({ weight_kg: 60, reps: 8 }), __last({ weight_kg: 60, reps: 7 })] });
      state.session = __session([row]);
      __ok(5);
      addSessionSet(5);
      await __flush();
      return { calls: __calls.filter((c) => c.method === "PUT").map((c) => c.body.sets) };
    })()
  `,

  /* §2 Add set with no history appends a blank unticked set. */
  addBlankWithNoHistory: `
    (async () => {
      const row = __row({ sets: [], last_sets: [] });
      state.session = __session([row]);
      __ok(5);
      addSessionSet(5);
      await __flush();
      return { calls: __calls.filter((c) => c.method === "PUT").map((c) => c.body.sets) };
    })()
  `,

  /* §2 Copy last copies every last-time entry unchecked in one request, and
   * the chip disappears once the row has sets. */
  copyLastCopiesWholeHistoryUnchecked: `
    (async () => {
      const row = __row({
        sets: [],
        last_sets: [
          __last({ set_number: 1, weight_kg: 55, reps: 10 }),
          __last({ set_number: 2, weight_kg: 57.5, reps: 10 }),
          __last({ set_number: 3, weight_kg: 57.5, reps: 9 }),
        ],
      });
      state.session = __session([row]);
      const before = sessionSetsBlock(row);
      __ok(5);
      copyLastSessionSets(5);
      await __flush();
      const after = sessionSetsBlock(state.session.exercises[0]);
      return {
        chipBefore: /data-sets-copy="5"/.test(before),
        chipText: (before.match(/data-sets-copy="5">([^<]*)</) || [])[1],
        chipAfter: /data-sets-copy="5"/.test(after),
        calls: __calls.filter((c) => c.method === "PUT").map((c) => c.body.sets),
      };
    })()
  `,

  /* §2 footer chips carry one leading glyph and no aria-label gains one. */
  footerChipsAndAriaLabels: `
    (() => {
      const row = __row({ sets: [], last_sets: [__last({})] });
      const html = sessionSetsBlock(row);
      const add = (html.match(/data-sets-add="5">([^<]*)</) || [])[1];
      const copy = (html.match(/data-sets-copy="5">([^<]*)</) || [])[1];
      const aria = Array.from(sessionSetRowsHtml(__row({ sets: [__set({})] }), [__set({})]).matchAll(/aria-label="([^"]*)"/g)).map((m) => m[1]);
      return { add, copy, aria };
    })()
  `,

  /* §2 the last-time benchmark line: formats and grouping. */
  lastTimeLineFormats: `
    (() => {
      const weighted = __row({});
      const grouped = __row({});
      const timed = __row({ id: 6, measure: "seconds" });
      const bodyweight = __row({ id: 7, equipment: "bodyweight" });
      const weightedSets = [__last({ weight_kg: 55, reps: 10 }), __last({ weight_kg: 55, reps: 10 }), __last({ weight_kg: 55, reps: 9 })];
      const groupedSets = [__last({ weight_kg: 55, reps: 10 }), __last({ weight_kg: 55, reps: 10 }), __last({ weight_kg: 57.5, reps: 9 })];
      const timedSets = [__last({ weight_kg: null, reps: null, duration_seconds: 45 }), __last({ weight_kg: null, reps: null, duration_seconds: 45 }), __last({ weight_kg: null, reps: null, duration_seconds: 40 })];
      const bwSets = [__last({ weight_kg: null, reps: 8 }), __last({ weight_kg: null, reps: 8 }), __last({ weight_kg: null, reps: 7 })];
      const block = sessionSetsBlock(__row({ sets: [__set({})], last_sets: weightedSets }));
      const noHistory = sessionSetsBlock(__row({ sets: [], last_sets: [] }));
      return {
        weighted: formatLastSets(weightedSets, weighted),
        grouped: formatLastSets(groupedSets, grouped),
        timed: formatLastSets(timedSets, timed),
        bodyweight: formatLastSets(bwSets, bodyweight),
        line: (() => {
          const start = block.indexOf('<p class="session-sets__last">');
          if (start < 0) return null;
          const from = start + '<p class="session-sets__last">'.length;
          return block.slice(from, block.indexOf("</p>", from));
        })(),
        lineCount: (block.match(/session-sets__last/g) || []).length,
        noHistoryLine: /session-sets__last/.test(noHistory),
        lastOutsidePanel: block.indexOf("session-sets__last") < block.indexOf("session-sets__panel"),
      };
    })()
  `,

  /* §3 a tick sends the full list in one PUT and repaints only that row. */
  tickSendsPutAndNeverRebuildsTheList: `
    (async () => {
      const row = __row({ sets: [__set({ weight_kg: 55, reps: 10, completed: false })] });
      state.session = __session([row]);
      state.rest = { itemId: 5, name: "Жим", restSeconds: 90, endsAtMs: 12345, finished: false };
      state.workoutTimer = { startedAtMs: 1000, accumulatedMs: 0, paused: false };
      renderSession();
      const outputBefore = document.getElementById("session-output").innerHTML;
      __ok(5);
      tickSessionSet(5, 0);
      await __flush();
      return {
        calls: __calls.filter((c) => c.method === "PUT").map((c) => ({ url: c.url, body: c.body.sets })),
        outputUnchanged: document.getElementById("session-output").innerHTML === outputBefore,
        restUntouched: JSON.stringify(state.rest),
        timerUntouched: JSON.stringify(state.workoutTimer),
        rowDone: state.session.exercises[0].completed,
        completedCount: state.session.completed_count,
        pressed: __pressed(__block(5)),
        trigger: __trigger(__block(5), 5).label,
      };
    })()
  `,

  /* §3 numeric edits commit on change/blur and skip an unchanged value. */
  editCommitsAndSkipsUnchangedValue: `
    (async () => {
      const row = __row({ sets: [__set({ weight_kg: 55, reps: 10 })] });
      state.session = __session([row]);
      __ok(5);
      editSessionSetField(5, 0, "weight", "60");
      await __flush();
      const first = __calls.filter((c) => c.method === "PUT").map((c) => c.body.sets);
      editSessionSetField(5, 0, "weight", "60");
      await __flush();
      editSessionSetField(5, 0, "weight", "62,5");
      await __flush();
      const second = __calls.filter((c) => c.method === "PUT").map((c) => c.body.sets);
      return { first, second, weight: state.session.exercises[0].sets[0].weight_kg };
    })()
  `,

  /* §3 a timed row edits duration_seconds and never writes reps. */
  timedEditWritesDurationOnly: `
    (async () => {
      const row = __row({
        measure: "seconds",
        sets: [__set({ weight_kg: null, reps: null, duration_seconds: 45 })],
      });
      state.session = __session([row]);
      __ok(5);
      editSessionSetField(5, 0, "duration", "50");
      await __flush();
      return { calls: __calls.filter((c) => c.method === "PUT").map((c) => c.body.sets) };
    })()
  `,

  /* §3 a failed save shows a localized toast and reverts to the server list. */
  failedSaveToastsAndReverts: `
    (async () => {
      const row = __row({ sets: [__set({ weight_kg: 55, reps: 10, completed: false })] });
      state.session = __session([row]);
      __setHandler(() => ({
        ok: false,
        status: 422,
        statusText: "Unprocessable Entity",
        json: async () => ({ detail: "reps must be 1..999" }),
      }));
      tickSessionSet(5, 0);
      await __flush();
      const block = __block(5);
      const toast = document.getElementById("toast");
      return {
        toast: toast.textContent,
        toastHidden: toast.hidden,
        pressed: __pressed(block),
        trigger: __trigger(block, 5).label,
        draftSize: state.sessionSetsDraft.size,
        serverSets: state.session.exercises[0].sets,
        completed: state.session.exercises[0].completed,
      };
    })()
  `,

  /* §4 History detail lists logged sets read-only, zero write controls. */
  historyDetailReadOnlySets: `
    (() => {
      const row = __row({
        completed: true,
        sets: [
          __set({ set_number: 1, weight_kg: 55, reps: 10, completed: true }),
          __set({ set_number: 2, weight_kg: 57.5, reps: 10, completed: true }),
          __set({ set_number: 3, weight_kg: 57.5, reps: 9, completed: true }),
        ],
      });
      state.historyDetail = __session([row]);
      renderHistoryDetail();
      const html = document.getElementById("history-detail").innerHTML;
      const timed = __row({
        id: 6, measure: "seconds",
        sets: [__set({ weight_kg: null, reps: null, duration_seconds: 45, completed: true })],
      });
      const bw = __row({
        id: 7, equipment: "bodyweight",
        sets: [__set({ weight_kg: null, reps: 8, completed: true })],
      });
      const plain = __row({ id: 8, sets: [] });
      return {
        line: (html.match(/<p class="history-detail__sets">([^<]*)<\\/p>/) || [])[1],
        inputs: (html.match(/<input/g) || []).length,
        checkboxes: (html.match(/type="checkbox"/g) || []).length,
        setAttrs: (html.match(/data-set-/g) || []).length,
        ariaPressed: (html.match(/aria-pressed/g) || []).length,
        timedLine: historyExerciseHtml(timed).includes("history-detail__sets"),
        timedEntry: (historyExerciseHtml(timed).match(/<p class="history-detail__sets">([^<]*)<\\/p>/) || [])[1],
        bwEntry: (historyExerciseHtml(bw).match(/<p class="history-detail__sets">([^<]*)<\\/p>/) || [])[1],
        plainHasLine: historyExerciseHtml(plain).includes("history-detail__sets"),
      };
    })()
  `,

  /* §5 draft rows render without the set block and keep the chip row intact. */
  draftRowRendersWithoutSetBlock: `
    (() => {
      const exercise = __row({ id: 21, has_steps: false, notes: "", instructions: [] });
      const html = exerciseRow(exercise, 0);
      const controls = (html.match(/<div class="exercise__controls">([\\s\\S]*?)<\\/div>/) || [])[1] || "";
      return {
        hasSetBlock: /session-sets/.test(html),
        hasSetAttrs: /data-sets-|data-set-/.test(html),
        chips: (controls.match(/<button/g) || []).length,
        controlsAfterMeta: html.indexOf('class="exercise__meta"') < html.indexOf('class="exercise__controls"'),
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
