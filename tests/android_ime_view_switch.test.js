/* Android IME view-switch fix (`2026-12-25-android-ime-view-switch`, #133), the
 * frame-aligned / touch-safe follow-up
 * (`2026-12-26-android-ime-focus-recovery`, #135) and the one-tap Android
 * Chrome IME warmup after a tab bar switch
 * (`2026-12-26-android-ime-tap-warmup`, #140).
 *
 * Runs the real `static/app.js` in a bare vm context with a stub DOM, a
 * frame-by-frame `requestAnimationFrame` stub and recorded event listeners,
 * calls `wireEvents()`, then fires the real click / keydown listeners. Pins:
 *   - a `.tabbar__btn` click leaves view visibility and the active tab
 *     untouched synchronously and after the first animation frame; the switch
 *     is applied on the second frame (loader still runs);
 *   - a `.tabbar__btn` click blurs its own button inside the click task and
 *     `showView(name)` blurs a focused `.tabbar__btn` synchronously, so no tab
 *     bar button holds focus after the view switch;
 *   - every click reveal (session sets toggle, session note editor, catalog
 *     detail panel, picker, the new-exercise screen open, back and cancel,
 *     template editor, BYOK AI panel, catalog detail open/back, history
 *     detail back, `[data-goto-workout]` and the immediate add-to-workout
 *     branch) defers the same way, reading `dataset` before the deferral;
 *   - the panel functions themselves stay synchronous when called directly;
 *   - programmatic field focus lands only with a fine pointer; a touch or
 *     missing `matchMedia` leaves the revealed field unfocused;
 *   - no zero-delay `setTimeout` click reveal survives in `wireEvents()`;
 *   - an Enter keydown while an IME composition is active does not submit or
 *     prevent the default, while a plain Enter still submits.
 *
 * Run: node --test tests/android_ime_view_switch.test.js
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const APP_SOURCE = fs.readFileSync(path.join(ROOT, "static", "app.js"), "utf8");
const Draft = require(path.join(ROOT, "static", "draft.js"));
const Timer = require(path.join(ROOT, "static", "timer.js"));
const I18n = require(path.join(ROOT, "static", "i18n.js"));
const LANG_KEY = "gymTracker." + "lang";

const UA_ANDROID_CHROME =
  "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36";
const UA_ANDROID_FIREFOX =
  "Mozilla/5.0 (Android 14; Mobile; rv:121.0) Gecko/121.0 Firefox/121.0";
const UA_SAMSUNG =
  "Mozilla/5.0 (Linux; Android 14; SM-S911B) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/23.0 Chrome/115.0.0.0 Mobile Safari/537.36";
const UA_IOS_SAFARI =
  "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1";
const UA_DESKTOP_CHROME =
  "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36";

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

function functionSource(name) {
  const start = APP_SOURCE.indexOf(`function ${name}(`);
  assert.notEqual(start, -1, `function ${name} exists in static/app.js`);
  const end = APP_SOURCE.indexOf("\n}\n", start);
  assert.notEqual(end, -1, `function ${name} has a top-level closing brace`);
  return APP_SOURCE.slice(start, end + 3);
}

function zeroDelaySetTimeoutCalls(source) {
  const found = [];
  let index = source.indexOf("setTimeout(");
  while (index !== -1) {
    let cursor = index + "setTimeout(".length;
    let depth = 1;
    while (cursor < source.length && depth > 0) {
      const ch = source[cursor];
      if (ch === "(") depth += 1;
      else if (ch === ")") depth -= 1;
      cursor += 1;
    }
    const call = source.slice(index, cursor);
    if (/,\s*0\s*\)$/.test(call)) found.push(call);
    index = source.indexOf("setTimeout(", cursor);
  }
  return found;
}

function loadApp(options = {}) {
  const pointer = options.pointer || "touch";
  const focusLog = [];
  const blurLog = [];
  const attrEls = {};
  const views = [];
  const tabs = [];
  let seq = 0;
  let rafQueue = [];
  let rafSeq = 0;
  const focusCalls = [];
  const docListeners = [];
  const winListeners = [];

  function makeEl(id) {
    const attrs = {};
    const classes = new Set();
    const listeners = {};
    const el = {
      id,
      hidden: true,
      innerHTML: "",
      outerHTML: "",
      textContent: "",
      value: "",
      disabled: false,
      checked: false,
      dataset: {},
      style: {},
      listeners,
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
      addEventListener: (name, fn) => {
        if (!listeners[name]) listeners[name] = [];
        listeners[name].push(fn);
      },
      querySelector: () => null,
      querySelectorAll: () => [],
      focus: (focusOptions) => {
        focusLog.push(id);
        const options = focusOptions && typeof focusOptions === "object"
          ? Object.fromEntries(Object.entries(focusOptions))
          : focusOptions;
        focusCalls.push({ id, options });
        document.activeElement = el;
      },
      blur: () => {
        blurLog.push(id);
        if (document.activeElement === el) document.activeElement = null;
      },
      closest: (selector) => (selector === ".tabbar__btn" && classes.has("tabbar__btn") ? el : null),
      contains: () => false,
    };
    return el;
  }

  const els = {};
  const byId = (id) => {
    if (!els[id]) els[id] = makeEl(id);
    return els[id];
  };

  [
    "view-workout",
    "view-session",
    "view-history",
    "view-history-detail",
    "view-catalog",
    "view-catalog-detail",
    "view-catalog-create",
    "view-templates",
  ].forEach((id) => {
    const el = byId(id);
    el.hidden = true;
    views.push(el);
  });
  ["workout", "session", "history", "catalog", "templates"].forEach((view) => {
    const el = makeEl("tab-" + view);
    el.dataset.view = view;
    el.classList.add("tabbar__btn");
    tabs.push(el);
  });

  const storage = {};
  storage[LANG_KEY] = "uk";
  const calls = [];
  const fetchStub = async (url) => {
    const target = String(url);
    calls.push({ url: target, method: "GET" });
    let body = {};
    if (target.startsWith("/api/exercises?")) body = [];
    else if (target.startsWith("/api/exercises/")) {
      body = { instructions: [], instructions_en: [] };
    }
    return {
      ok: true,
      status: 200,
      statusText: "OK",
      json: async () => body,
    };
  };

  const document = {
    title: "",
    readyState: "loading",
    activeElement: null,
    documentElement: makeEl("html"),
    body: { classList: { add: () => {}, remove: () => {} } },
    addEventListener: (type, fn, capture) => {
      docListeners.push({ type, fn, capture: Boolean(capture) });
    },
    querySelector: (selector) => {
      if (typeof selector !== "string") return null;
      if (selector[0] === "#") return byId(selector.slice(1));
      if (Object.prototype.hasOwnProperty.call(attrEls, selector)) return attrEls[selector];
      return null;
    },
    querySelectorAll: (selector) => {
      if (selector === ".view") return views;
      if (selector === ".tabbar__btn") return tabs;
      return [];
    },
    getElementById: (id) => byId(id),
    createElement: () => makeEl(""),
  };

  const matchMedia = (query) => ({
    matches: pointer === "fine" && /pointer:\s*fine/.test(String(query)),
    media: String(query),
    addEventListener: () => {},
    removeEventListener: () => {},
  });

  const window = {
    addEventListener: (type, fn, opts) => {
      const options = typeof opts === "boolean" ? { capture: opts } : (opts || {});
      winListeners.push({ type, fn, once: Boolean(options.once), capture: Boolean(options.capture) });
    },
    removeEventListener: (type, fn, opts) => {
      const capture = typeof opts === "boolean" ? opts : Boolean(opts && opts.capture);
      for (let i = winListeners.length - 1; i >= 0; i -= 1) {
        const entry = winListeners[i];
        if (entry.type === type && entry.fn === fn && entry.capture === capture) winListeners.splice(i, 1);
      }
    },
    innerHeight: options.innerHeight || 800,
    scrollY: 0,
    scrollTo: () => {},
    setInterval: () => 1,
    clearInterval: () => {},
    requestAnimationFrame: (cb) => {
      rafSeq += 1;
      rafQueue.push({ id: rafSeq, cb });
      return rafSeq;
    },
    cancelAnimationFrame: (id) => {
      rafQueue = rafQueue.filter((entry) => entry.id !== id);
    },
  };
  if (pointer === "missing") {
    window.matchMedia = undefined;
  } else if (pointer === "throw") {
    window.matchMedia = () => { throw new Error("matchMedia unavailable"); };
  } else {
    window.matchMedia = matchMedia;
  }

  const sandbox = {
    Draft,
    Timer,
    I18n,
    document,
    console,
    window,
    navigator: { onLine: true, userAgent: options.ua || "" },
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
    clearInterval: () => {},
    URL,
    URLSearchParams,
    Intl,
    AbortController,
    confirm: () => true,
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  sandbox.wireEvents();

  return {
    sandbox,
    els,
    byId,
    views,
    tabs,
    calls,
    focusLog,
    blurLog,
    focusCalls,
    docListeners,
    winListeners,
    flushFrame() {
      const batch = rafQueue;
      rafQueue = [];
      for (const entry of batch) entry.cb(Date.now());
      return batch.length;
    },
    pendingFrames() {
      return rafQueue.length;
    },
    setUA(ua) {
      this.run("navigator.userAgent = " + JSON.stringify(ua));
    },
    pointerdownListener() {
      const found = docListeners.filter((entry) => entry.type === "pointerdown");
      assert.equal(found.length, 1, "wireEvents wires exactly one document pointerdown listener");
      return found[0];
    },
    control(tagName, type, id) {
      const el = makeEl(id || String(tagName).toLowerCase() + "-" + (type || "field") + "-" + (seq += 1));
      el.tagName = tagName;
      el.type = type;
      el.closest = (selector) => {
        const tags = String(selector).split(",").map((part) => part.trim().toLowerCase());
        return tags.includes(String(tagName).toLowerCase()) ? el : null;
      };
      return el;
    },
    fireWindow(type) {
      const batch = winListeners.filter((entry) => entry.type === type);
      for (const entry of batch) {
        if (entry.once) {
          const index = winListeners.indexOf(entry);
          if (index !== -1) winListeners.splice(index, 1);
        }
        entry.fn({ type });
      }
      return batch.length;
    },
    el(selector) {
      const el = makeEl("attr-" + (seq += 1));
      attrEls[selector] = el;
      return el;
    },
    run(code) {
      return vm.runInContext(code, sandbox);
    },
    set(path, value) {
      sandbox.__json = JSON.stringify(value);
      this.run(`state.${path} = JSON.parse(__json);`);
    },
    stubLoaders() {
      this.run(`
        __loaders = [];
        loadHistory = async () => { __loaders.push("history"); };
        loadSession = async () => { __loaders.push("session"); };
        loadCatalog = async () => { __loaders.push("catalog"); };
        renderTemplatesScreen = () => { __loaders.push("templates"); };
        renderTimerDock = () => {};
      `);
    },
    loaders() {
      return JSON.parse(this.run("JSON.stringify(__loaders)"));
    },
  };
}

function eventFor(map) {
  return { target: { closest: (selector) => map[selector] || null } };
}

function exercise(extra = {}) {
  return Object.assign({
    id: 5,
    name: "Жим лежачи",
    name_en: "Bench press",
    notes: "",
    notes_en: "",
    muscle_group_id: "chest",
    muscle_group_name: "Груди",
    type: "compound",
    equipment: "barbell",
    rep_range: "8-12",
    measure: "reps",
    rest_seconds: 90,
    level: "beginner",
    risk_zones: [],
    secondary_muscles: [],
    instructions: ["Ляжте на лаву"],
    instructions_en: ["Lie on the bench"],
    active: true,
    source_id: "bench_press",
    stepsLoaded: true,
  }, extra);
}

function sessionRow(extra = {}) {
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
  }, extra);
}

function session(rows) {
  const exercises = rows || [sessionRow()];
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
    completed_count: exercises.filter((row) => row.completed).length,
    complete: exercises.every((row) => row.completed),
    exercises,
  };
}

/* ------------------------------------------------------------ static guard */

test("wireEvents has no zero-delay setTimeout click reveal", () => {
  assert.deepEqual(zeroDelaySetTimeoutCalls(functionSource("wireEvents")), []);
  assert.deepEqual(zeroDelaySetTimeoutCalls(functionSource("commitCatalogAdd")), []);
});

/* ------------------------------------------------------ tab bar deferral */

test("tab bar click waits two animation frames before switching the view", () => {
  const app = loadApp();
  app.stubLoaders();
  app.run('showView("workout"); __loaders.length = 0;');
  const btn = app.tabs.find((tab) => tab.dataset.view === "catalog");
  assert.equal(btn.listeners.click.length, 1, "wireEvents wires one tab click listener");

  btn.listeners.click[0]({});

  assert.equal(app.run("state.view"), "workout", "listener body leaves the view alone");
  assert.equal(app.els["view-workout"].hidden, false);
  assert.equal(app.els["view-catalog"].hidden, true);
  assert.equal(btn.classList.contains("is-active"), false);
  assert.deepEqual(app.loaders(), [], "no loader runs from inside the click task");

  assert.equal(app.flushFrame(), 1, "the first animation frame runs the outer callback");
  assert.equal(app.run("state.view"), "workout", "first frame still leaves the view alone");
  assert.equal(app.els["view-catalog"].hidden, true);
  assert.equal(btn.classList.contains("is-active"), false);
  assert.deepEqual(app.loaders(), [], "no loader runs on the first frame");

  assert.equal(app.flushFrame(), 1, "the second animation frame applies the reveal");
  assert.equal(app.run("state.view"), "catalog");
  assert.equal(app.els["view-catalog"].hidden, false);
  assert.equal(app.els["view-workout"].hidden, true);
  app.views.forEach((view) => {
    if (view.id !== "view-catalog") assert.equal(view.hidden, true, view.id + " stays hidden");
  });
  assert.equal(btn.classList.contains("is-active"), true);
  assert.equal(
    app.tabs.filter((tab) => tab.classList.contains("is-active")).length,
    1,
    "exactly one tab is active",
  );
  assert.deepEqual(app.loaders(), ["catalog"], "the chosen view's loader still runs");
});

test("tab bar click reads the view dataset before scheduling the deferral", () => {
  const app = loadApp();
  app.stubLoaders();
  app.run('showView("workout");');
  const btn = app.tabs.find((tab) => tab.dataset.view === "catalog");
  btn.listeners.click[0]({});
  btn.dataset.view = "session";
  app.flushFrame();
  app.flushFrame();
  assert.equal(app.run("state.view"), "catalog");
});

test("tab bar click blurs its trigger before the first frame", () => {
  const app = loadApp();
  app.stubLoaders();
  app.run('showView("workout");');
  const btn = app.tabs.find((tab) => tab.dataset.view === "catalog");
  app.sandbox.document.activeElement = btn;

  btn.listeners.click[0]({});

  assert.deepEqual(app.blurLog, ["tab-catalog"], "trigger blurred inside the click task");
  assert.equal(app.sandbox.document.activeElement, null, "no tab button is focused after the click");
  assert.equal(app.run("state.view"), "workout", "view unchanged in the click task");
  assert.equal(app.els["view-catalog"].hidden, true);
  assert.equal(app.els["view-workout"].hidden, false);
  assert.equal(btn.classList.contains("is-active"), false, "the clicked tab is not lit yet");

  assert.equal(app.flushFrame(), 1);
  assert.equal(app.run("state.view"), "workout", "first frame still leaves the view alone");
  assert.equal(app.els["view-catalog"].hidden, true);
  assert.equal(app.sandbox.document.activeElement, null);
});

test("no tab bar button holds focus after the two frames of a tab bar tap", () => {
  const app = loadApp();
  app.stubLoaders();
  app.run('showView("workout");');
  const btn = app.tabs.find((tab) => tab.dataset.view === "catalog");
  app.sandbox.document.activeElement = btn;

  btn.listeners.click[0]({});
  app.flushFrame();
  app.flushFrame();

  assert.equal(app.run("state.view"), "catalog");
  assert.equal(app.els["view-catalog"].hidden, false);
  assert.ok(
    app.tabs.every((tab) => tab !== app.sandbox.document.activeElement),
    "document.activeElement is not any .tabbar__btn",
  );
  assert.equal(
    app.tabs.filter((tab) => tab.classList.contains("is-active")).length,
    1,
    "exactly one tab is active",
  );
  assert.deepEqual(app.loaders(), ["catalog"], "the view's loader still ran");
});

test("direct showView blurs a focused tab bar button synchronously", () => {
  const app = loadApp();
  app.stubLoaders();
  app.run('showView("workout");');
  const btn = app.tabs.find((tab) => tab.dataset.view === "catalog");
  app.sandbox.document.activeElement = btn;

  app.run('showView("catalog");');

  assert.deepEqual(app.blurLog, ["tab-catalog"]);
  assert.equal(app.sandbox.document.activeElement, null);
  assert.equal(app.run("state.view"), "catalog", "the switch happens synchronously");
  assert.equal(app.els["view-catalog"].hidden, false);
  assert.equal(app.els["view-workout"].hidden, true);
});

/* -------------------------------------------- click-triggered text reveals */

test("session sets toggle click defers the panel reveal and keeps its focus", () => {
  const app = loadApp();
  app.set("session", session());
  app.el('[data-sets-toggle="5"]');
  app.els["session-output"].listeners.click[0](
    eventFor({ "[data-sets-toggle]": { dataset: { setsToggle: "5" } } }),
  );
  assert.equal(app.run("state.sessionSetsOpen.has(5)"), false);
  assert.equal(app.focusLog.length, 0, "no synchronous focus inside the click task");

  app.flushFrame();
  assert.equal(app.run("state.sessionSetsOpen.has(5)"), false, "first frame keeps the panel closed");
  assert.equal(app.focusLog.length, 0, "no focus on the first frame");

  app.flushFrame();
  assert.equal(app.run("state.sessionSetsOpen.has(5)"), true);
  assert.ok(app.focusLog.length >= 1, "the revealed panel's trigger keeps focus");
});

test("session note editor click defers the reveal and focus (fine pointer)", () => {
  const app = loadApp({ pointer: "fine" });
  app.set("session", session());
  app.el('[data-session-note-input="5"]');
  app.els["session-output"].listeners.click[0](
    eventFor({ "[data-session-note-edit]": { dataset: { sessionNoteEdit: "5" } } }),
  );
  assert.equal(app.run("state.sessionNoteEditor"), null);
  assert.equal(app.focusLog.length, 0);

  app.flushFrame();
  assert.equal(app.run("state.sessionNoteEditor"), null, "first frame still unchanged");
  assert.equal(app.focusLog.length, 0, "no focus on the first frame");

  app.flushFrame();
  assert.equal(app.run("state.sessionNoteEditor"), 5);
  assert.ok(app.focusLog.includes("attr-1"), "the note input is focused after the reveal");
});

test("catalog detail panel click defers the reveal and focus (fine pointer)", () => {
  const app = loadApp({ pointer: "fine" });
  app.set("catalog.detail", exercise({ stepsLoaded: true }));
  app.els["view-catalog-detail"].listeners.click[0](
    eventFor({ "[data-detail-panel]": { dataset: { detailPanel: "note" } } }),
  );
  assert.equal(app.run("state.catalog.noteEdit"), false);

  app.flushFrame();
  assert.equal(app.run("state.catalog.noteEdit"), false, "first frame still unchanged");
  assert.equal(app.focusLog.includes("detail-note-input"), false);

  app.flushFrame();
  assert.equal(app.run("state.catalog.noteEdit"), true);
  assert.ok(app.focusLog.includes("detail-note-input"));
});

test("touch reveal opens the panel but leaves the field unfocused", () => {
  const app = loadApp({ pointer: "touch" });
  app.set("catalog.detail", exercise({ stepsLoaded: true }));
  const previous = { id: "previous-control" };
  app.sandbox.document.activeElement = previous;
  app.els["view-catalog-detail"].listeners.click[0](
    eventFor({ "[data-detail-panel]": { dataset: { detailPanel: "note" } } }),
  );
  app.flushFrame();
  app.flushFrame();
  assert.equal(app.run("state.catalog.noteEdit"), true, "the note panel is open");
  assert.equal(app.focusLog.length, 0, "no programmatic focus on a touch device");
  assert.equal(app.sandbox.document.activeElement, previous, "previously focused element unchanged");
});

test("missing matchMedia also leaves the revealed field unfocused", () => {
  const app = loadApp({ pointer: "missing" });
  app.set("session", session());
  app.el('[data-session-note-input="5"]');
  app.run("openSessionNoteEditor(5)");
  assert.equal(app.run("state.sessionNoteEditor"), 5);
  assert.equal(app.focusLog.length, 0, "no focus call when matchMedia is unavailable");
});

test("catalog detail panel click reads the panel name before the deferral", () => {
  const app = loadApp();
  app.set("catalog.detail", exercise({ stepsLoaded: true }));
  const chip = { dataset: { detailPanel: "note" } };
  app.els["view-catalog-detail"].listeners.click[0](
    eventFor({ "[data-detail-panel]": chip }),
  );
  chip.dataset.detailPanel = "config";
  app.flushFrame();
  app.flushFrame();
  assert.equal(app.run("state.catalog.noteEdit"), true);
  assert.equal(app.run("state.catalog.configureOpen"), false);
});

test("workout add and replace picker clicks defer the picker reveal and focus (fine pointer)", async () => {
  const app = loadApp({ pointer: "fine" });
  const row = exercise({ id: 3 });
  app.set("workout", {
    groups: [{
      muscle_group_id: "chest",
      muscle_group_name: "Груди",
      exercise_ids: [3],
      exercises: [row],
    }],
    warnings: [],
  });

  const add = { dataset: { addGroup: "chest" } };
  app.els["workout-output"].listeners.click[0](
    eventFor({ "[data-add-group]": add }),
  );
  assert.equal(app.run("state.picker"), null);
  assert.equal(app.els["picker"].hidden, true);
  add.dataset.addGroup = "back";
  app.flushFrame();
  assert.equal(app.run("state.picker"), null, "first frame still leaves the picker closed");
  assert.equal(app.els["picker"].hidden, true);
  assert.equal(app.focusLog.length, 0, "no focus on the first frame");
  app.flushFrame();
  await tick();
  assert.equal(app.run("state.picker.groupId"), "chest");
  assert.equal(app.run("state.picker.mode"), "add");
  assert.equal(app.run("state.picker.target"), "workout");
  assert.equal(app.els["picker"].hidden, false);
  assert.ok(app.focusLog.includes("picker-search"));

  const app2 = loadApp({ pointer: "fine" });
  app2.set("workout", {
    groups: [{
      muscle_group_id: "chest",
      muscle_group_name: "Груди",
      exercise_ids: [3],
      exercises: [row],
    }],
    warnings: [],
  });
  app2.els["workout-output"].listeners.click[0](
    eventFor({ "[data-pick-id]": { dataset: { pickGroup: "chest", pickId: "3" } } }),
  );
  assert.equal(app2.run("state.picker"), null);
  app2.flushFrame();
  app2.flushFrame();
  await tick();
  assert.equal(app2.run("state.picker.groupId"), "chest");
  assert.equal(app2.run("state.picker.exerciseId"), 3);
  assert.equal(app2.run("state.picker.mode"), "replace");
  assert.equal(app2.run("state.picker.target"), "workout");
  assert.ok(app2.focusLog.includes("picker-search"));
});

test("session add and replace picker clicks defer the picker reveal", async () => {
  const app = loadApp();
  app.set("session", session());

  app.els["session-output"].listeners.click[0](
    eventFor({ "[data-session-add]": { dataset: { sessionAdd: "chest" } } }),
  );
  assert.equal(app.run("state.picker"), null);
  app.flushFrame();
  assert.equal(app.run("state.picker"), null, "first frame still leaves the picker closed");
  app.flushFrame();
  await tick();
  assert.equal(app.run("state.picker.groupId"), "chest");
  assert.equal(app.run("state.picker.mode"), "add");
  assert.equal(app.run("state.picker.target"), "session");

  const app2 = loadApp();
  app2.set("session", session());
  app2.els["session-output"].listeners.click[0](
    eventFor({
      "[data-session-pick]": { dataset: { sessionGroup: "chest", sessionPick: "5" } },
    }),
  );
  assert.equal(app2.run("state.picker"), null);
  app2.flushFrame();
  app2.flushFrame();
  await tick();
  assert.equal(app2.run("state.picker.groupId"), "chest");
  assert.equal(app2.run("state.picker.mode"), "replace");
  assert.equal(app2.run("state.picker.target"), "session");
  assert.equal(app2.run("state.picker.sessionExerciseId"), 5);
});

test("catalog create button click defers the new-exercise view switch and focus (fine pointer)", () => {
  const app = loadApp({ pointer: "fine" });
  app.set("catalog.groups", [{ id: "chest", name: "Груди" }]);
  app.els["btn-catalog-create"].listeners.click[0]({});
  assert.equal(app.run("state.catalog.createOpen"), false);
  assert.equal(app.run("state.view"), "workout");
  assert.equal(app.els["view-catalog-create"].hidden, true);
  assert.equal(app.els["view-catalog"].hidden, true);

  app.flushFrame();
  assert.equal(app.run("state.catalog.createOpen"), false, "first frame still leaves the screen closed");
  assert.equal(app.run("state.view"), "workout");
  assert.equal(app.els["view-catalog-create"].hidden, true);
  assert.equal(app.focusLog.length, 0, "no focus on the first frame");

  app.flushFrame();
  assert.equal(app.run("state.catalog.createOpen"), true);
  assert.equal(app.run("state.view"), "catalog-create");
  assert.equal(app.els["view-catalog-create"].hidden, false);
  assert.equal(app.els["view-catalog"].hidden, true);
  assert.equal(app.tabs.find((tab) => tab.dataset.view === "catalog").classList.contains("is-active"), true);
  assert.ok(app.focusLog.includes("new-exercise-name"));
});

test("catalog create cancel click defers returning to the catalog view", () => {
  const app = loadApp({ pointer: "fine" });
  app.set("catalog.groups", [{ id: "chest", name: "Груди" }]);
  app.run("openCatalogCreate()");
  assert.equal(app.run("state.view"), "catalog-create");
  assert.equal(app.els["view-catalog-create"].hidden, false);

  app.els["catalog-create"].listeners.click[0](
    eventFor({ "[data-create-cancel]": {} }),
  );
  assert.equal(app.run("state.catalog.createOpen"), true, "listener body leaves the screen open");
  assert.equal(app.run("state.view"), "catalog-create");

  app.flushFrame();
  assert.equal(app.run("state.view"), "catalog-create", "first frame still leaves the screen open");
  assert.equal(app.run("state.catalog.createOpen"), true);

  app.flushFrame();
  assert.equal(app.run("state.catalog.createOpen"), false);
  assert.equal(app.run("state.view"), "catalog");
  assert.equal(app.els["view-catalog-create"].hidden, true);
  assert.equal(app.els["view-catalog"].hidden, false);
  assert.equal(app.els["catalog-create"].innerHTML, "");
  assert.equal(app.tabs.find((tab) => tab.dataset.view === "catalog").classList.contains("is-active"), true);
});

test("template editor clicks defer the editor reveal and read the id early", () => {
  const app = loadApp();
  app.set("muscleGroups", [{ id: "chest", name: "Груди" }]);
  app.set("templates", [{
    id: 9,
    name: "День A",
    groups: [{ muscle_group_id: "chest", exercise_count: 2 }],
  }]);

  app.els["btn-new-template"].listeners.click[0]({});
  assert.equal(app.run("state.templateEditor"), null);
  app.flushFrame();
  assert.equal(app.run("state.templateEditor"), null, "first frame still leaves the editor closed");
  app.flushFrame();
  assert.equal(app.run("state.templateEditor.id"), null);
  assert.equal(app.els["template-editor"].hidden, false);

  app.run("state.templateEditor = null;");
  const edit = { dataset: { templateEdit: "9" } };
  app.els["templates-list"].listeners.click[0](
    eventFor({ "[data-template-edit]": edit }),
  );
  assert.equal(app.run("state.templateEditor"), null);
  edit.dataset.templateEdit = "77";
  app.flushFrame();
  assert.equal(app.run("state.templateEditor"), null, "first frame still leaves the editor closed");
  app.flushFrame();
  assert.equal(app.run("state.templateEditor.id"), 9);
  assert.equal(app.run("state.templateEditor.name"), "День A");
});

test("BYOK AI panel toggle defers the panel reveal", () => {
  const app = loadApp();
  app.sandbox.window.__GYM_RUNTIME__ = "local";
  const panel = app.byId("ai-byok-panel");
  const toggle = app.els["btn-ai-toggle"].listeners.click[0];
  assert.equal(typeof toggle, "function");

  toggle({});
  assert.equal(app.run("state.aiUi.open"), false, "listener body leaves the panel closed");
  assert.equal(panel.hidden, true);

  app.flushFrame();
  assert.equal(app.run("state.aiUi.open"), false, "first frame still leaves the panel closed");
  assert.equal(panel.hidden, true);

  app.flushFrame();
  assert.equal(app.run("state.aiUi.open"), true);
  assert.equal(panel.hidden, false);
  assert.equal(app.els["btn-ai-toggle"].getAttribute("aria-expanded"), "true");
});

/* --------------------------------------------- tap-driven view navigation */

test("catalog detail open click defers the view switch and reads the id early", () => {
  const app = loadApp();
  app.stubLoaders();
  app.set("catalog.pool", [exercise({ id: 5 })]);
  app.run('state.catalog.groups = [{ id: "chest", name: "Груди" }]; showView("catalog"); __loaders.length = 0;');
  const card = { dataset: { openExercise: "5" } };
  app.els["catalog-list"].listeners.click[0](
    eventFor({ "[data-open-exercise]": card }),
  );
  assert.equal(app.run("state.view"), "catalog");
  assert.equal(app.run("state.catalog.detail"), null);
  card.dataset.openExercise = "999";

  app.flushFrame();
  assert.equal(app.run("state.view"), "catalog", "first frame still leaves the view alone");
  assert.equal(app.run("state.catalog.detail"), null);
  app.flushFrame();

  assert.equal(app.run("state.view"), "catalog-detail");
  assert.equal(app.run("state.catalog.detail.id"), 5);
  assert.equal(app.els["view-catalog-detail"].hidden, false);
  assert.equal(app.els["view-catalog"].hidden, true);
  assert.equal(
    app.tabs.find((tab) => tab.dataset.view === "catalog").classList.contains("is-active"),
    true,
  );
});

test("catalog detail back click defers the view switch", () => {
  const app = loadApp();
  app.stubLoaders();
  app.set("catalog.detail", exercise());
  app.set("catalog.pool", [exercise()]);
  app.set("catalog.groups", [{ id: "chest", name: "Груди" }]);
  app.run('showView("catalog-detail"); __loaders.length = 0;');
  app.els["view-catalog-detail"].listeners.click[0](
    eventFor({ "#btn-catalog-back": { dataset: {} } }),
  );
  assert.equal(app.run("state.view"), "catalog-detail");
  assert.notEqual(app.run("state.catalog.detail"), null);

  app.flushFrame();
  assert.equal(app.run("state.view"), "catalog-detail", "first frame still leaves the view alone");
  app.flushFrame();

  assert.equal(app.run("state.view"), "catalog");
  assert.equal(app.run("state.catalog.detail"), null);
  assert.equal(app.els["view-catalog"].hidden, false);
  assert.equal(app.els["view-catalog-detail"].hidden, true);
});

test("history detail back click defers the view switch", () => {
  const app = loadApp();
  app.stubLoaders();
  app.set("historyDetail", { id: 1 });
  app.run('showView("history-detail"); __loaders.length = 0;');
  app.els["btn-history-back"].listeners.click[0]({});
  assert.equal(app.run("state.view"), "history-detail");
  assert.notEqual(app.run("state.historyDetail"), null);

  app.flushFrame();
  assert.equal(app.run("state.view"), "history-detail", "first frame still leaves the view alone");
  app.flushFrame();

  assert.equal(app.run("state.view"), "history");
  assert.equal(app.run("state.historyDetail"), null);
  assert.equal(app.els["view-history"].hidden, false);
  assert.equal(app.els["view-history-detail"].hidden, true);
  assert.deepEqual(app.loaders(), ["history"]);
});

test("goto workout tap defers the view switch", () => {
  const app = loadApp();
  app.stubLoaders();
  app.set("catalog.detail", exercise());
  app.run('showView("catalog-detail");');
  app.els["view-catalog-detail"].listeners.click[0](
    eventFor({ "[data-goto-workout]": { dataset: {} } }),
  );
  assert.equal(app.run("state.view"), "catalog-detail");

  app.flushFrame();
  assert.equal(app.run("state.view"), "catalog-detail", "first frame still leaves the view alone");
  app.flushFrame();

  assert.equal(app.run("state.view"), "workout");
  assert.equal(app.els["view-workout"].hidden, false);
  assert.equal(app.els["view-catalog-detail"].hidden, true);
});

test("immediate add-to-draft commit defers closing the detail and switching to workout", () => {
  const app = loadApp();
  app.stubLoaders();
  app.set("restrictions", []);
  app.set("workout", {
    groups: [{
      muscle_group_id: "quadriceps",
      muscle_group_name: "Квадрицепси",
      exercise_ids: [],
      exercises: [],
    }],
    warnings: [],
  });
  app.set("catalog.detail", exercise({ id: 5, muscle_group_id: "chest" }));
  app.run('showView("catalog-detail");');
  app.els["view-catalog-detail"].listeners.click[0](
    eventFor({ "[data-catalog-add]": { dataset: {} } }),
  );
  assert.equal(app.run("state.view"), "catalog-detail");
  assert.notEqual(app.run("state.catalog.detail"), null, "detail stays open in the click task");

  app.flushFrame();
  assert.equal(app.run("state.view"), "catalog-detail", "first frame still leaves the view alone");
  assert.notEqual(app.run("state.catalog.detail"), null);
  app.flushFrame();

  assert.equal(app.run("state.view"), "workout");
  assert.equal(app.run("state.catalog.detail"), null);
  assert.equal(app.els["view-workout"].hidden, false);
  assert.equal(app.els["view-catalog-detail"].hidden, true);
  assert.equal(app.run("Draft.wants(state.workout, 5)"), true);
});

/* ---------------------------------------------- panel functions stay sync */

test("panel functions stay synchronous when called directly", () => {
  const app = loadApp({ pointer: "fine" });
  app.set("session", session());
  app.el('[data-sets-toggle="5"]');
  app.run("toggleSessionSets(5)");
  assert.equal(app.run("state.sessionSetsOpen.has(5)"), true, "toggleSessionSets immediate");

  app.set("catalog.detail", exercise({ stepsLoaded: true }));
  app.set("catalog.groups", [{ id: "chest", name: "Груди" }]);
  app.set("muscleGroups", [{ id: "chest", name: "Груди" }]);
  app.set("workout", {
    groups: [{
      muscle_group_id: "chest",
      muscle_group_name: "Груди",
      exercise_ids: [],
      exercises: [],
    }],
    warnings: [],
  });

  app.run("openSessionNoteEditor(5)");
  assert.equal(app.run("state.sessionNoteEditor"), 5, "openSessionNoteEditor immediate");

  app.run("openTemplateEditor(null)");
  assert.notEqual(app.run("state.templateEditor"), null, "openTemplateEditor immediate");

  app.run("toggleCatalogPanel(\"note\")");
  assert.equal(app.run("state.catalog.noteEdit"), true, "toggleCatalogPanel immediate");

  app.run("openPicker(\"chest\", null, \"add\")");
  assert.equal(app.run("state.picker.groupId"), "chest", "openPicker immediate");
  assert.equal(app.els["picker"].hidden, false, "openPicker shows its dialog synchronously");

  app.run("openCatalogCreate()");
  assert.equal(app.run("state.catalog.createOpen"), true, "openCatalogCreate immediate");
});

/* ------------------------------------------------------- Enter IME guards */

test("catalog search Enter ignores an active composition and plain Enter still submits", () => {
  const app = loadApp();
  app.run("__intentCalls = 0; submitCatalogIntent = () => { __intentCalls += 1; };");
  const handler = app.els["catalog-search"].listeners.keydown[0];

  for (const variant of [
    { key: "Enter", isComposing: true, keyCode: 13 },
    { key: "Enter", isComposing: false, keyCode: 229 },
  ]) {
    let prevented = false;
    handler(Object.assign({}, variant, { preventDefault: () => { prevented = true; } }));
    assert.equal(prevented, false, "composition Enter does not prevent default");
  }
  assert.equal(app.run("__intentCalls"), 0, "composition Enter does not submit");

  let prevented = false;
  handler({
    key: "Enter",
    isComposing: false,
    keyCode: 13,
    preventDefault: () => { prevented = true; },
  });
  assert.equal(app.run("__intentCalls"), 1, "plain Enter still submits");
  assert.equal(prevented, true, "plain Enter prevents default");
});

test("steering request Enter ignores an active composition and plain Enter still applies", () => {
  const app = loadApp();
  app.run("__steerCalls = 0; applySteering = () => { __steerCalls += 1; };");
  const handler = app.els["steer-request"].listeners.keydown[0];

  for (const variant of [
    { key: "Enter", isComposing: true, keyCode: 13 },
    { key: "Enter", isComposing: false, keyCode: 229 },
  ]) {
    let prevented = false;
    handler(Object.assign({}, variant, { preventDefault: () => { prevented = true; } }));
    assert.equal(prevented, false, "composition Enter does not prevent default");
  }
  assert.equal(app.run("__steerCalls"), 0, "composition Enter does not apply steering");

  let prevented = false;
  handler({
    key: "Enter",
    isComposing: false,
    keyCode: 13,
    preventDefault: () => { prevented = true; },
  });
  assert.equal(app.run("__steerCalls"), 1, "plain Enter still applies steering");
  assert.equal(prevented, true, "plain Enter prevents default");
});

/* -------------------------------------------------- Android Chrome warmup */

function armWarmup(app, view = "catalog") {
  const btn = app.tabs.find((tab) => tab.dataset.view === view);
  btn.listeners.click[0]({});
  app.flushFrame();
  app.flushFrame();
  return btn;
}

function tapField(app, el) {
  let prevented = false;
  app.pointerdownListener().fn({
    target: el,
    preventDefault: () => { prevented = true; },
  });
  return { prevented: () => prevented };
}

test("first tap after a tab bar switch warms the field inside the gesture and blurs it on the first frame", () => {
  for (const [tagName, type, id] of [
    ["INPUT", "search", "catalog-search"],
    ["TEXTAREA", undefined, "session-notes"],
  ]) {
    const app = loadApp({ ua: UA_ANDROID_CHROME });
    app.stubLoaders();
    app.run('showView("workout");');
    armWarmup(app, "catalog");
    const field = app.control(tagName, type, id);
    assert.equal(app.focusLog.length, 0, "no focus before the tap");

    const tap = tapField(app, field);

    assert.deepEqual(
      app.focusCalls,
      [{ id, options: { preventScroll: true } }],
      id + " focused synchronously with preventScroll",
    );
    assert.equal(app.sandbox.document.activeElement, field, id + " holds focus after pointerdown");
    assert.equal(tap.prevented(), false, "the listener never calls preventDefault");
    assert.equal(app.blurLog.filter((entry) => entry === id).length, 0, "no blur inside pointerdown");
    assert.equal(app.pendingFrames(), 1, "exactly one warmup animation frame scheduled");

    assert.equal(app.flushFrame(), 1, "the warmup frame runs");

    assert.equal(app.blurLog.filter((entry) => entry === id).length, 1, id + " blurred on the first frame");
    assert.equal(app.sandbox.document.activeElement, null, id + " blurred while the pointer is still down");
  }
});

test("a pointerup before the frame suppresses the warmup blur and keeps focus", () => {
  const app = loadApp({ ua: UA_ANDROID_CHROME });
  app.stubLoaders();
  app.run('showView("workout");');
  armWarmup(app, "catalog");
  const field = app.control("INPUT", "search", "catalog-search");

  tapField(app, field);
  assert.equal(app.sandbox.document.activeElement, field);
  assert.equal(
    app.winListeners.filter((entry) => entry.type === "pointerup" || entry.type === "pointercancel").length,
    2,
    "both release listeners registered as capture listeners",
  );
  assert.equal(app.fireWindow("pointerup"), 1, "one pointerup listener fires");
  assert.equal(
    app.winListeners.filter((entry) => entry.type === "pointerup" || entry.type === "pointercancel").length,
    0,
    "release listeners removed on pointerup",
  );
  app.flushFrame();
  assert.equal(app.blurLog.filter((entry) => entry === "catalog-search").length, 0, "pointerup suppresses the blur");
  assert.equal(app.sandbox.document.activeElement, field, "field keeps focus for the browser's own tap action");
});

test("a pointercancel before the frame suppresses the warmup blur and removes the listeners", () => {
  const app = loadApp({ ua: UA_ANDROID_CHROME });
  app.stubLoaders();
  app.run('showView("workout");');
  armWarmup(app, "catalog");
  const field = app.control("TEXTAREA", undefined, "session-notes");

  tapField(app, field);
  assert.equal(app.fireWindow("pointercancel"), 1, "one pointercancel listener fires");
  assert.equal(
    app.winListeners.filter((entry) => entry.type === "pointerup" || entry.type === "pointercancel").length,
    0,
    "release listeners removed on pointercancel",
  );
  app.flushFrame();
  assert.equal(app.blurLog.filter((entry) => entry === "session-notes").length, 0, "pointercancel suppresses the blur");
  assert.equal(app.sandbox.document.activeElement, field, "field keeps focus after pointercancel");
});

test("the warmup runs at most once per tab bar switch", () => {
  const app = loadApp({ ua: UA_ANDROID_CHROME });
  app.stubLoaders();
  app.run('showView("workout");');
  armWarmup(app, "catalog");
  const field = app.control("INPUT", "search", "catalog-search");

  tapField(app, field);
  app.flushFrame();
  assert.equal(app.focusCalls.length, 1, "first tap focused once");
  assert.equal(app.blurLog.filter((entry) => entry === "catalog-search").length, 1, "first tap blurred once");

  const tap = tapField(app, field);

  assert.equal(app.focusCalls.length, 1, "second tap issues no warmup focus");
  assert.equal(app.pendingFrames(), 0, "second tap schedules no warmup frame");
  assert.equal(tap.prevented(), false);
  app.flushFrame();
  assert.equal(app.blurLog.filter((entry) => entry === "catalog-search").length, 1, "second tap schedules no blur");
});

test("a text-entry tap without a tab bar switch never warms up", () => {
  const app = loadApp({ ua: UA_ANDROID_CHROME });
  app.stubLoaders();
  app.run('showView("workout");');
  const field = app.control("INPUT", "search", "catalog-search");

  const tap = tapField(app, field);
  app.flushFrame();

  assert.deepEqual(app.focusCalls, [], "no focus without an armed switch");
  assert.equal(app.pendingFrames(), 0, "no frame scheduled");
  assert.equal(app.blurLog.filter((entry) => entry === "catalog-search").length, 0, "no blur scheduled");
  assert.equal(tap.prevented(), false);
});

test("other platforms arm nothing and never warm up after a tab bar switch", () => {
  for (const [name, ua] of [
    ["Firefox Android", UA_ANDROID_FIREFOX],
    ["Samsung Internet", UA_SAMSUNG],
    ["iOS Safari", UA_IOS_SAFARI],
    ["desktop Chrome", UA_DESKTOP_CHROME],
  ]) {
    const app = loadApp({ ua });
    app.stubLoaders();
    app.run('showView("workout");');
    armWarmup(app, "catalog");
    const field = app.control("INPUT", "search", "catalog-search");

    tapField(app, field);
    app.flushFrame();

    assert.deepEqual(app.focusCalls, [], name + " never focuses");
    assert.equal(app.pendingFrames(), 0, name + " schedules no warmup frame");
    assert.equal(app.blurLog.filter((entry) => entry === "catalog-search").length, 0, name + " never blurs");
  }
});

test("an open keyboard cancels the warmup and consumes the flag", () => {
  const app = loadApp({ ua: UA_ANDROID_CHROME });
  app.stubLoaders();
  app.run('showView("workout");');
  armWarmup(app, "catalog");
  app.sandbox.document.activeElement = null;
  app.sandbox.window.innerHeight = 800;
  app.run("refreshKeyboardClosedHeight();");
  app.sandbox.window.innerHeight = 480;
  assert.equal(app.run("keyboardLikelyOpen()"), true, "viewport baseline marks the keyboard open");

  const field = app.control("INPUT", "search", "catalog-search");
  tapField(app, field);
  app.flushFrame();
  assert.deepEqual(app.focusCalls, [], "no focus with the keyboard open");
  assert.equal(app.pendingFrames(), 0, "no warmup frame with the keyboard open");
  assert.equal(app.blurLog.filter((entry) => entry === "catalog-search").length, 0, "no blur");

  app.sandbox.window.innerHeight = 800;
  assert.equal(app.run("keyboardLikelyOpen()"), false);
  tapField(app, field);
  assert.deepEqual(app.focusCalls, [], "the guarded tap consumed the flag");
  assert.equal(app.pendingFrames(), 0, "the later tap does not rerun the warmup");
});

test("an armed warmup yields to the already-focused recovery", () => {
  const app = loadApp({ ua: UA_ANDROID_CHROME });
  app.stubLoaders();
  app.run('showView("workout");');
  armWarmup(app, "catalog");
  const field = app.control("INPUT", "search", "catalog-search");
  app.sandbox.document.activeElement = field;

  tapField(app, field);

  assert.equal(app.blurLog.filter((entry) => entry === "catalog-search").length, 1, "recovery blurs once");
  assert.deepEqual(app.focusCalls, [], "recovery issues no focus call");
  assert.equal(app.pendingFrames(), 0, "no warmup frame follows");
  assert.equal(app.sandbox.document.activeElement, null, "field was blurred, not re-focused");

  tapField(app, field);
  assert.deepEqual(app.focusCalls, [], "the recovery tap consumed the armed flag");
  assert.equal(app.pendingFrames(), 0);
});

test("a warmup target that lost focus before the frame is not blurred", () => {
  const app = loadApp({ ua: UA_ANDROID_CHROME });
  app.stubLoaders();
  app.run('showView("workout");');
  armWarmup(app, "catalog");
  const field = app.control("INPUT", "search", "catalog-search");
  const other = app.control("INPUT", "text", "other-field");

  tapField(app, field);
  assert.equal(app.sandbox.document.activeElement, field);
  app.sandbox.document.activeElement = other;
  app.flushFrame();

  assert.equal(app.blurLog.filter((entry) => entry === "catalog-search").length, 0, "warmup target was not blurred");
  assert.equal(app.sandbox.document.activeElement, other, "the new active element keeps focus");
  assert.equal(
    app.winListeners.filter((entry) => entry.type === "pointerup" || entry.type === "pointercancel").length,
    0,
    "the frame callback removed the release listeners",
  );
  assert.equal(app.pendingFrames(), 0, "pending frame id cleared");
});

test("a non-text pointerdown leaves the armed warmup flag untouched", () => {
  const app = loadApp({ ua: UA_ANDROID_CHROME });
  app.stubLoaders();
  app.run('showView("workout");');
  armWarmup(app, "catalog");
  const button = app.control("BUTTON", undefined, "some-button");

  tapField(app, button);
  assert.deepEqual(app.focusCalls, [], "a button tap does not warm up");

  const field = app.control("INPUT", "search", "catalog-search");
  tapField(app, field);
  app.flushFrame();

  assert.deepEqual(
    app.focusCalls,
    [{ id: "catalog-search", options: { preventScroll: true } }],
    "the first text-entry tap still warms up",
  );
  assert.equal(app.blurLog.filter((entry) => entry === "catalog-search").length, 1, "and blurs on the frame");
});
