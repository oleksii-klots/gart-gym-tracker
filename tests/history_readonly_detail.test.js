/* Behavioural contract for the read-only history session detail (issue #68 F11):
 * tapping a History card opens a read-only view inside the History tab and never
 * loads the session on «Заняття» / writes SESSION_KEY.
 *
 * Runs static/app.js in a bare vm context with a stub DOM + recorded event
 * listeners, so the real renderer, view switch, click handlers and storage are
 * exercised. Tests assert invariants (zero write controls, untouched
 * SESSION_KEY, delegation order), not a snapshot of the new copy.
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const APP_SOURCE = fs.readFileSync(path.join(ROOT, "static", "app.js"), "utf8");
const STYLES_CSS = fs.readFileSync(path.join(ROOT, "static", "styles.css"), "utf8");
const INDEX_HTML = fs.readFileSync(path.join(ROOT, "static", "index.html"), "utf8");
const Draft = require(path.join(ROOT, "static", "draft.js"));
const Timer = require(path.join(ROOT, "static", "timer.js"));
const I18n = require(path.join(ROOT, "static", "i18n.js"));
const LANG_KEY = "gymTracker." + "lang";
const SESSION_KEY = "gymTracker." + "sessionId";

const WRITE_ATTRIBUTES = [
  "data-session-add",
  "data-session-remove",
  "data-session-swap",
  "data-session-pick",
  "data-session-move",
  "data-toggle-exercise",
  "data-session-note-edit",
  "data-session-note-input",
  "data-coach-toggle",
  "data-debrief",
  "data-drag-handle",
  "data-rest-start",
  "data-photos-toggle",
  "data-menu-toggle",
  "aria-pressed",
];

function makeEl(id) {
  const attrs = {};
  const classes = new Set();
  const listeners = {};
  return {
    id,
    hidden: true,
    innerHTML: "",
    textContent: "",
    value: "",
    title: "",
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
    focus: () => {},
    isConnected: true,
  };
}

function dispatch(el, eventName, event) {
  const handlers = (el.listeners && el.listeners[eventName]) || [];
  assert.ok(handlers.length > 0, "no " + eventName + " handler wired");
  return handlers.map((handler) => handler(event));
}

function loadApp({ lang = "uk", storage: initialStorage = {}, routes = {} } = {}) {
  const els = {};
  const byId = (id) => {
    if (!els[id]) els[id] = makeEl(id);
    return els[id];
  };

  /* The shell views and tabs: showView toggles all `.view` sections and marks
     one `.tabbar__btn` active, so both collections must exist. */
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

  const storage = Object.assign({}, initialStorage);
  if (lang) storage[LANG_KEY] = lang;
  const calls = [];

  const fetchStub = async (url, options = {}) => {
    calls.push({ url, method: options.method || "GET", body: options.body || null });
    const route = routes[url];
    if (route === "reject") throw new Error("network down");
    if (route && route.error) {
      return {
        ok: false,
        status: route.error.status || 500,
        statusText: route.error.statusText || "Server Error",
        json: async () => ({ detail: route.error.detail || "boom" }),
      };
    }
    const body = route !== undefined ? route : {};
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
    documentElement: makeEl("html"),
    body: { classList: { add: () => {}, remove: () => {} } },
    addEventListener: () => {},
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
      addEventListener: () => {},
      removeEventListener: () => {},
      scrollY: 0,
      scrollTo: () => {},
      matchMedia: () => ({ matches: false, addEventListener: () => {} }),
      setInterval: () => 1,
      clearInterval: () => {},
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
    setInterval,
    clearInterval,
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
  return { sandbox, els, views, tabs, storage, calls };
}

function exercise(extra = {}) {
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
    notes: "Тримайте лопатки зведеними",
    notes_en: "Keep shoulder blades pinned",
    instructions: ["Ляжте на лаву", "Опустіть штангу"],
    instructions_en: ["Lie on the bench", "Lower the bar"],
    completed: false,
    completed_at: null,
    position: 0,
  }, extra);
}

function session(extra = {}) {
  const exercises = extra.exercises || [
    exercise({ id: 5, completed: true, completed_at: "2026-12-10T10:00:00", position: 0 }),
    exercise({
      id: 6,
      exercise_id: 12,
      name: "Розводка гантелями",
      name_en: "Dumbbell fly",
      type: "isolation",
      level: "intermediate",
      rep_range: "10-15",
      notes: "",
      notes_en: "",
      completed: true,
      completed_at: "2026-12-10T10:10:00",
      position: 1,
    }),
    exercise({
      id: 7,
      exercise_id: 13,
      name: "Присідання",
      name_en: "Squat",
      muscle_group_id: "quadriceps",
      muscle_group_name: "Квадрицепс",
      type: "compound",
      level: "expert",
      rep_range: "6-10",
      risk_zones: ["knee"],
      notes: "Коліна за носками",
      notes_en: "Knees past toes",
      instructions: [],
      instructions_en: [],
      completed: true,
      completed_at: "2026-12-10T10:30:00",
      position: 2,
    }),
  ];
  return Object.assign({
    id: 58,
    day: 1,
    day_name: "День 1",
    template_id: 1,
    template_name: "День 1",
    restrictions: [],
    date: "2026-12-10",
    duration_minutes: 42,
    calories: 310,
    body_weight: 80.5,
    feel_rating: 2,
    discomfort: true,
    user_notes: "Плече боліло після жиму",
    created_at: "2026-12-10T10:00:00",
    exercise_count: exercises.length,
    completed_count: exercises.filter((item) => item.completed).length,
    complete: exercises.every((item) => item.completed),
    exercises,
  }, extra);
}

function renderDetail(app, data) {
  app.sandbox.__session = data;
  vm.runInContext("state.historyDetail = __session; renderHistoryDetail();", app.sandbox);
  return app.els["history-detail"].innerHTML;
}

/* ---------------------------------------------------------- read-only HTML */
test("completed session detail renders date, status, day, progress, metrics and note", () => {
  for (const lang of ["uk", "en"]) {
    const app = loadApp({ lang });
    const html = renderDetail(app, session());
    const day = I18n.templateDisplayName(lang, "День 1");
    assert.ok(html.includes("2026-12-10"), lang + ": session date");
    assert.ok(html.includes(`<span class="pill pill--good">${I18n.t(lang, "session.complete")}</span>`), lang + ": complete pill");
    assert.ok(html.includes(I18n.t(lang, "session.completedProgress", { day, done: 3, total: 3 })), lang + ": progress");
    assert.ok(html.includes(I18n.t(lang, "history.minutes", { value: 42 })), lang + ": duration");
    assert.ok(html.includes(I18n.t(lang, "history.kcal", { value: 310 })), lang + ": calories");
    assert.ok(html.includes(I18n.t(lang, "label.exercisesCount", { count: 3 })), lang + ": count");
    assert.ok(html.includes(I18n.t(lang, "history.weight", { value: "80.5" })), lang + ": weight");
    assert.ok(html.includes(I18n.t(lang, "history.feel", { value: I18n.feelLabel(lang, 2) })), lang + ": feel");
    assert.ok(html.includes(I18n.t(lang, "history.discomfort")), lang + ": discomfort");
    assert.ok(html.includes("Плече боліло після жиму"), lang + ": user note");
  }
});

test("incomplete session shows the completed/total status and omits unrecorded metrics", () => {
  for (const lang of ["uk", "en"]) {
    const app = loadApp({ lang });
    const html = renderDetail(app, session({
      complete: false,
      completed_count: 2,
      exercise_count: 3,
      body_weight: null,
      feel_rating: null,
      discomfort: false,
      user_notes: "",
    }));
    assert.ok(html.includes('<span class="pill pill--muted">2/3</span>'), lang + ": ratio pill");
    assert.equal(html.includes(`<span class="pill pill--good">${I18n.t(lang, "session.complete")}</span>`), false, lang + ": no complete pill");
    assert.equal(html.includes(I18n.t(lang, "history.discomfort")), false, lang + ": discomfort omitted");
    assert.equal(html.includes(I18n.t(lang, "history.weight", { value: "0.0" })), false, lang + ": weight omitted");
    assert.equal(/Feel|Самопочуття/.test(html), false, lang + ": feel omitted");
    assert.equal(html.includes("history-item__note"), false, lang + ": empty note omitted");
  }
});

test("exercises are grouped by muscle group in first-occurrence order with read-only state", () => {
  const app = loadApp({ lang: "uk" });
  /* stored order: chest(5), quadriceps(7), chest(6) -> groups chest then quadriceps,
     the second chest row stays after the quadriceps row in storage but inside chest. */
  const data = session({
    complete: false,
    completed_count: 2,
    exercise_count: 3,
    exercises: [
      exercise({ id: 5, completed: true, position: 0 }),
      exercise({
        id: 7,
        exercise_id: 13,
        name: "Присідання",
        name_en: "Squat",
        muscle_group_id: "quadriceps",
        muscle_group_name: "Квадрицепс",
        risk_zones: ["knee"],
        notes: "Коліна за носками",
        notes_en: "Knees past toes",
        instructions: [],
        instructions_en: [],
        completed: false,
        position: 1,
      }),
      exercise({
        id: 6,
        exercise_id: 12,
        name: "Розводка гантелями",
        name_en: "Dumbbell fly",
        notes: "",
        notes_en: "",
        completed: true,
        position: 2,
      }),
    ],
  });
  const html = renderDetail(app, data);
  const firstChest = html.indexOf("Груди");
  const firstQuad = html.indexOf("Квадрицепс");
  assert.ok(firstChest >= 0 && firstQuad > firstChest, "chest group before quadriceps group");
  const row5 = html.indexOf("Жим лежачи");
  const row6 = html.indexOf("Розводка гантелями");
  const quadHeader = html.indexOf("<h3>Квадрицепс</h3>");
  const quadRow = html.indexOf("Присідання");
  assert.ok(row5 >= 0 && row5 < quadHeader, "chest row stays in the chest group");
  assert.ok(row6 > row5 && row6 < quadHeader, "second chest row is grouped before the next group");
  assert.ok(quadRow > quadHeader, "quadriceps row follows its own group header");
  /* completion markers: green pill for done, muted pill for not done */
  assert.ok(html.includes(`<span class="pill pill--good">${I18n.t("uk", "history.done")}</span>`));
  assert.ok(html.includes(`<span class="pill pill--muted">${I18n.t("uk", "history.notDone")}</span>`));
  assert.ok(html.includes("Коліна за носками"), "stored exercise note (uk)");
  assert.ok(html.includes("Knees past toes") === false, "english note not shown in uk mode");
  assert.ok(html.includes("Squat"), "english caption under the uk name");
  assert.ok(html.includes("Жим лежачи"));
  assert.ok(html.includes("Bench press"));
});

test("detail row renders meta badges, stored note and a read-only steps disclosure", () => {
  const app = loadApp({ lang: "uk" });
  const html = renderDetail(app, session());
  const withSteps = html.slice(html.indexOf("Жим лежачи"));
  /* workout-ui spec: the session row omits the group badge and renders the
     meta line in fixed order type -> equipment -> range -> level. */
  assert.match(
    withSteps,
    /<div class="exercise__meta"><span class="meta-badge meta-badge--type meta-badge--type-compound">Базова<\/span><span class="meta-badge meta-badge--equipment meta-badge--equipment-barbell">Штанга<\/span><span class="meta-badge meta-badge--range">8-12 повт\.<\/span><span class="meta-badge meta-badge--level meta-badge--level-beginner">Початківець<\/span><\/div>/
  );
  assert.equal(withSteps.includes("meta-badge--group"), false, "session row omits the group badge");
  assert.match(withSteps, /class="meta-badge meta-badge--type meta-badge--type-compound">Базова</);
  assert.match(withSteps, /class="meta-badge meta-badge--level meta-badge--level-beginner">Початківець</);
  assert.ok(withSteps.includes("повторень: 8-12") || withSteps.includes("8-12"), "target range text");
  assert.ok(withSteps.includes('class="note-block note-block--session"'));
  assert.ok(withSteps.includes('class="note-block__text">Тримайте лопатки зведеними</p>'));
  assert.ok(withSteps.includes('data-steps-toggle'));
  assert.ok(withSteps.includes('aria-controls="steps-history-5"'));
  assert.ok(withSteps.includes('aria-expanded="false"'));
  assert.ok(withSteps.includes('<ol id="steps-history-5" class="instructions__steps instructions__steps--compact" hidden>'));
  assert.ok(withSteps.includes("Ляжте на лаву"));
  assert.ok(withSteps.includes("Опустіть штангу"));
  /* no steps -> no empty disclosure */
  const noSteps = html.slice(html.indexOf("Присідання"));
  assert.equal(noSteps.includes("steps-history-7"), false);
});

test("detail contains zero write controls and only the steps disclosure buttons", () => {
  for (const lang of ["uk", "en"]) {
    const app = loadApp({ lang });
    const html = renderDetail(app, session());
    for (const attribute of WRITE_ATTRIBUTES) {
      assert.equal(html.includes(attribute), false, lang + ": write control " + attribute);
    }
    assert.equal(/<input\b/i.test(html), false, lang + ": no input");
    assert.equal(/<textarea\b/i.test(html), false, lang + ": no textarea");
    assert.equal(html.includes("exercise__check"), false, lang + ": no completion checkbox");
    assert.equal(html.includes("grip"), false, lang + ": no drag handle");
    const buttons = html.match(/<button\b[^>]*>/g) || [];
    /* Two exercises have steps -> exactly two disclosure buttons, nothing else. */
    assert.equal(buttons.length, 2, lang + ": only the two disclosures");
    for (const button of buttons) {
      assert.ok(button.includes('class="disclosure"'), lang + ": disclosure class");
      assert.ok(button.includes("data-steps-toggle"), lang + ": disclosure attribute");
      assert.equal(/data-(?!steps-toggle)[a-z-]+/.test(button), false, lang + ": no other data attribute: " + button);
    }
    assert.equal(html.includes("aria-pressed"), false, lang + ": no toggle state");
  }
});

/* ------------------------------------------------------------- open/close */
test("opening a history session never touches SESSION_KEY, state.session or the Session tab", async () => {
  const data = session();
  const app = loadApp({
    lang: "uk",
    storage: { [SESSION_KEY]: "41" },
    routes: { "/api/sessions/58": data },
  });
  app.sandbox.__active = { id: 41, exercises: [] };
  vm.runInContext("state.session = __active; state.view = 'history';", app.sandbox);
  /* Recorders for the screens that must stay untouched. */
  vm.runInContext(`
    __loadHistoryCalls = 0;
    __loadSessionCalls = 0;
    __renderSessionCalls = 0;
    __stopRestCalls = 0;
    __restoreTimerCalls = 0;
    __origLoadHistory = loadHistory;
    __origLoadSession = loadSession;
    __origRenderSession = renderSession;
    __origStopRest = stopRestTimer;
    __origRestoreTimer = restoreWorkoutTimer;
    loadHistory = async () => { __loadHistoryCalls += 1; };
    loadSession = async () => { __loadSessionCalls += 1; };
    renderSession = () => { __renderSessionCalls += 1; };
    stopRestTimer = () => { __stopRestCalls += 1; };
    restoreWorkoutTimer = () => { __restoreTimerCalls += 1; };
  `, app.sandbox);

  await vm.runInContext("openHistoryDetail(58)", app.sandbox);

  assert.equal(app.storage[SESSION_KEY], "41", "SESSION_KEY stays byte-identical");
  assert.equal(vm.runInContext("state.session", app.sandbox), app.sandbox.__active, "state.session unchanged");
  assert.equal(app.calls.length, 1, "exactly one request");
  assert.equal(app.calls[0].method, "GET");
  assert.equal(app.calls[0].url, "/api/sessions/58");
  assert.equal(vm.runInContext("state.historyDetail.id", app.sandbox), 58);
  assert.equal(vm.runInContext("state.view", app.sandbox), "history-detail");
  assert.equal(app.els["view-history-detail"].hidden, false);
  assert.equal(app.els["view-history"].hidden, true);
  assert.equal(app.els["view-session"].hidden, true);
  assert.ok(app.els["history-detail"].innerHTML.includes("2026-12-10"));
  assert.equal(app.tabs.find((tab) => tab.dataset.view === "history").classList.contains("is-active"), true);
  assert.equal(app.tabs.find((tab) => tab.dataset.view === "session").classList.contains("is-active"), false);
  assert.equal(vm.runInContext("__loadHistoryCalls", app.sandbox), 0, "detail does not reload the list");
  assert.equal(vm.runInContext("__loadSessionCalls", app.sandbox), 0, "detail never loads the session screen");
  assert.equal(vm.runInContext("__renderSessionCalls", app.sandbox), 0);
  assert.equal(vm.runInContext("__stopRestCalls", app.sandbox), 0);
  assert.equal(vm.runInContext("__restoreTimerCalls", app.sandbox), 0);
});

test("opening a history session leaves an absent SESSION_KEY absent", async () => {
  const app = loadApp({
    lang: "uk",
    routes: { "/api/sessions/58": session() },
  });
  const stored = await vm.runInContext(
    `(async () => { await openHistoryDetail(58); return localStorage.getItem(${JSON.stringify(SESSION_KEY)}); })()`,
    app.sandbox,
  );
  assert.equal(stored, null);
  assert.equal(Object.prototype.hasOwnProperty.call(app.storage, SESSION_KEY), false);
  assert.equal(vm.runInContext("state.session", app.sandbox), null);
});

test("opening failure toasts and leaves the History list untouched", async () => {
  const app = loadApp({
    lang: "uk",
    storage: { [SESSION_KEY]: "41" },
    routes: {
      "/api/sessions/99": { error: { status: 404, detail: "no such workout" } },
      "/api/sessions/100": "reject",
    },
  });
  vm.runInContext("state.view = 'history'; state.historyDetail = null;", app.sandbox);
  app.els["history-output"].innerHTML = "<article class=\"card history-item\">list</article>";
  app.els["view-history"].hidden = false;
  app.els["view-history-detail"].hidden = true;

  await vm.runInContext("openHistoryDetail(99)", app.sandbox);

  assert.equal(app.els["toast"].textContent, I18n.t("uk", "toast.sessionOpenFailed", { error: "no such workout" }));
  assert.equal(app.els["toast"].hidden, false);
  assert.equal(app.els["toast"].style.borderColor, "var(--danger)");
  assert.equal(vm.runInContext("state.view", app.sandbox), "history");
  assert.equal(vm.runInContext("state.historyDetail", app.sandbox), null);
  assert.equal(vm.runInContext("state.session", app.sandbox), null);
  assert.equal(app.els["view-history"].hidden, false);
  assert.equal(app.els["view-history-detail"].hidden, true);
  assert.equal(app.els["history-output"].innerHTML, "<article class=\"card history-item\">list</article>");
  assert.equal(app.els["history-detail"].innerHTML, "");
  assert.equal(app.storage[SESSION_KEY], "41");

  await vm.runInContext("openHistoryDetail(100)", app.sandbox);
  assert.equal(app.els["toast"].textContent, I18n.t("uk", "toast.sessionOpenFailed", { error: "network down" }));
  assert.ok(
    app.calls.every((call) => call.method === "GET"),
    "no mutating request on either failure path",
  );
});

test("back control clears the detail and returns to the History list", async () => {
  const app = loadApp({
    lang: "uk",
    routes: { "/api/sessions/58": session() },
  });
  await vm.runInContext("openHistoryDetail(58)", app.sandbox);
  vm.runInContext(`
    __loadHistoryCalls = 0;
    loadHistory = async () => { __loadHistoryCalls += 1; };
  `, app.sandbox);

  dispatch(app.els["btn-history-back"], "click", {});
  /* the back handler is wrapped in deferAfterTap(), which falls back to
     setTimeout(fn, 0) when requestAnimationFrame is unavailable in this sandbox. */
  await new Promise((resolve) => setTimeout(resolve, 0));

  assert.equal(vm.runInContext("state.historyDetail", app.sandbox), null);
  assert.equal(vm.runInContext("state.view", app.sandbox), "history");
  assert.equal(app.els["view-history"].hidden, false);
  assert.equal(app.els["view-history-detail"].hidden, true);
  assert.equal(app.tabs.find((tab) => tab.dataset.view === "history").classList.contains("is-active"), true);
  assert.equal(vm.runInContext("__loadHistoryCalls", app.sandbox), 1, "list reloads on return");
});

/* --------------------------------------------------------------- wiring */
test("history card delegation opens the read-only detail and keeps repeat -> delete -> open", () => {
  const app = loadApp({ lang: "uk" });
  vm.runInContext(`
    __calls = [];
    openHistoryDetail = (id) => { __calls.push(["open", id]); return Promise.resolve(); };
    repeatSession = (id) => { __calls.push(["repeat", id]); return Promise.resolve(); };
    deleteSession = (id) => { __calls.push(["delete", id]); return Promise.resolve(); };
  `, app.sandbox);
  const handler = app.els["history-output"].listeners.click[0];
  const card = { dataset: { openSession: "58" } };
  const repeat = { dataset: { repeatSession: "58" } };
  const del = { dataset: { deleteSession: "58" } };
  /* Real bubbling: the button's closest() also finds the card, but the earlier
     branch must win and return. */
  handler({ target: { closest: (sel) => (sel === "[data-repeat-session]" ? repeat : sel === "[data-open-session]" ? card : null) } });
  handler({ target: { closest: (sel) => (sel === "[data-delete-session]" ? del : sel === "[data-open-session]" ? card : null) } });
  handler({ target: { closest: (sel) => (sel === "[data-open-session]" ? card : null) } });
  const calls = JSON.parse(JSON.stringify(vm.runInContext("__calls", app.sandbox)));
  assert.deepEqual(calls, [
    ["repeat", 58],
    ["delete", 58],
    ["open", 58],
  ]);

  const start = APP_SOURCE.indexOf('on("#history-output", "click"');
  const delegation = APP_SOURCE.slice(start, APP_SOURCE.indexOf("});", start))
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/\/\/[^\n]*/g, "");
  assert.ok(delegation.includes("openHistoryDetail("), "delegation calls openHistoryDetail");
  assert.equal(delegation.includes("openSession("), false, "delegation never calls openSession");
  assert.ok(delegation.indexOf("[data-repeat-session]") < delegation.indexOf("[data-delete-session]"));
  assert.ok(delegation.indexOf("[data-delete-session]") < delegation.indexOf("[data-open-session]"));
  assert.ok(/function openSession\(sessionId\)/.test(APP_SOURCE), "openSession symbol stays defined");
});

test("openHistoryDetail source never reaches the active-session write path", () => {
  const start = APP_SOURCE.indexOf("async function openHistoryDetail(");
  assert.ok(start >= 0, "openHistoryDetail defined");
  const end = APP_SOURCE.indexOf("\n}\n", start);
  const body = APP_SOURCE.slice(start, end + 2);
  for (const forbidden of [
    "SESSION_KEY",
    "setItem",
    "localStorage",
    "state.session =",
    "openSession(",
    "stopRestTimer",
    "restoreWorkoutTimer",
    "renderSession",
    'showView("session")',
    'method: "PATCH"',
    'method: "POST"',
    'method: "DELETE"',
  ]) {
    assert.equal(body.includes(forbidden), false, "openHistoryDetail contains " + forbidden);
  }
  assert.ok(body.includes("api(`/api/sessions/${sessionId}`)"));
  assert.ok(body.includes("state.historyDetail = session"));
  assert.ok(body.includes("showView(\"history-detail\")"));
});

test("showView keeps the History tab lit for the detail and loads only that screen", () => {
  const app = loadApp({ lang: "uk" });
  vm.runInContext(`
    __calls = [];
    loadHistory = async () => { __calls.push("history"); };
    loadSession = async () => { __calls.push("session"); };
    state.historyDetail = { id: 1 };
    showView("history-detail");
  `, app.sandbox);
  assert.equal(app.tabs.find((tab) => tab.dataset.view === "history").classList.contains("is-active"), true);
  assert.equal(app.tabs.find((tab) => tab.dataset.view === "session").classList.contains("is-active"), false);
  assert.equal(app.els["view-history-detail"].hidden, false);
  assert.equal(app.els["view-history"].hidden, true);
  const callsOf = () => JSON.parse(JSON.stringify(vm.runInContext("__calls", app.sandbox)));
  assert.deepEqual(callsOf(), [], "history-detail loads neither list nor session");
  assert.equal(vm.runInContext("state.historyDetail.id", app.sandbox), 1, "the open detail survives its own showView");

  vm.runInContext('showView("history")', app.sandbox);
  assert.deepEqual(callsOf(), ["history"]);
  assert.equal(vm.runInContext("state.historyDetail", app.sandbox), null, "leaving clears the detail copy");
  vm.runInContext('showView("session")', app.sandbox);
  assert.deepEqual(callsOf(), ["history", "session"]);
});

test("the steps disclosure toggles its panel with no request and no session write", async () => {
  const app = loadApp({
    lang: "uk",
    storage: { [SESSION_KEY]: "41" },
    routes: { "/api/sessions/58": session() },
  });
  await vm.runInContext("openHistoryDetail(58)", app.sandbox);
  const requestsBefore = app.calls.length;

  const button = makeEl("steps-toggle");
  button.setAttribute("aria-controls", "steps-history-5");
  button.setAttribute("aria-expanded", "false");
  const panel = app.els["steps-history-5"] || (app.els["steps-history-5"] = makeEl("steps-history-5"));
  panel.hidden = true;

  const handler = app.els["history-detail"].listeners.click[0];
  handler({ target: { closest: (sel) => (sel === "[data-steps-toggle]" ? button : null) } });
  assert.equal(panel.hidden, false);
  assert.equal(button.getAttribute("aria-expanded"), "true");
  assert.equal(app.calls.length, requestsBefore, "no request on disclosure");
  assert.equal(app.storage[SESSION_KEY], "41");
});

test("language switch re-renders an open detail in the new language", async () => {
  const app = loadApp({
    lang: "uk",
    storage: { [SESSION_KEY]: "41" },
    routes: { "/api/sessions/58": session() },
  });
  await vm.runInContext("openHistoryDetail(58)", app.sandbox);
  const before = app.els["history-detail"].innerHTML;
  assert.ok(before.includes("Жим лежачи"));
  assert.ok(before.includes(I18n.t("uk", "history.done")));

  vm.runInContext('LANG = "en"; rerenderForLanguage();', app.sandbox);

  const after = app.els["history-detail"].innerHTML;
  assert.ok(after.includes("Bench press"), "exercise name follows the language");
  assert.ok(after.includes(I18n.t("en", "history.done")));
  assert.ok(after.includes(I18n.t("en", "session.complete")));
  assert.ok(after.includes("Lie on the bench"), "steps follow the language");
  assert.ok(after.includes(I18n.t("en", "session.completedProgress", {
    day: I18n.templateDisplayName("en", "День 1"),
    done: 3,
    total: 3,
  })));
  assert.equal(app.storage[SESSION_KEY], "41", "language switch never writes SESSION_KEY");
  assert.equal(vm.runInContext("state.view", app.sandbox), "history-detail");

  assert.ok(APP_SOURCE.includes('if (state.view === "history-detail") renderHistoryDetail();'));
});

/* ---------------------------------------------------------- shell / copy */
test("back label carries one arrow marker before the label in both languages", () => {
  const en = I18n.DICTS.en["history.back"];
  const uk = I18n.DICTS.uk["history.back"];
  for (const label of [en, uk]) {
    assert.ok(label.startsWith("← "), "leading arrow marker: " + label);
    assert.equal(label.includes("←", 1), false, "exactly one arrow: " + label);
    assert.ok(label.slice(2).trim().length > 0, "label after the marker: " + label);
  }
  assert.equal(en.slice(0, 2), uk.slice(0, 2), "same marker in both languages");
  assert.equal(I18n.DICTS.en["history.detailAria"], "Workout details");
  assert.equal(I18n.DICTS.uk["history.detailAria"], "Деталі тренування");
  assert.equal(I18n.DICTS.en["history.hint"], "Newest first. Tap a workout to see its details.");
  assert.equal(I18n.DICTS.uk["history.hint"], "Спочатку новіші. Торкніться тренування, щоб побачити деталі.");
  for (const key of ["history.back", "history.detailAria", "history.done", "history.notDone"]) {
    assert.ok(Object.prototype.hasOwnProperty.call(I18n.DICTS.en, key), "en " + key);
    assert.ok(Object.prototype.hasOwnProperty.call(I18n.DICTS.uk, key), "uk " + key);
  }
});

test("shell declares the read-only history detail view with its back control", () => {
  const section = INDEX_HTML.slice(INDEX_HTML.indexOf('<section id="view-history-detail"'));
  const openTag = section.slice(0, section.indexOf(">") + 1);
  assert.ok(openTag.includes('class="view"'), "a view section");
  assert.ok(/\bhidden\b/.test(openTag), "hidden by default");
  assert.ok(openTag.includes('data-i18n-aria="history.detailAria"'), "localized aria-label");
  const back = section.slice(section.indexOf('<button id="btn-history-back"'));
  const backTag = back.slice(0, back.indexOf(">") + 1);
  assert.ok(backTag.includes('class="btn btn--ghost btn--small"'));
  assert.ok(backTag.includes('data-i18n="history.back"'));
  assert.ok(section.includes('<div id="history-detail"></div>'));
  assert.equal(INDEX_HTML.includes('data-view="history-detail"'), false, "a screen, not a sixth tab");
});

test("new history-detail CSS uses layout properties and existing tokens only", () => {
  for (const selector of [".history-detail__head {", ".history-detail__status {"]) {
    const start = STYLES_CSS.indexOf(selector);
    assert.ok(start >= 0, selector);
    const body = STYLES_CSS.slice(start + selector.length, STYLES_CSS.indexOf("}", start));
    assert.equal(/#[0-9a-fA-F]{3,8}\b/.test(body), false, selector + " no hex colour");
    assert.equal(body.includes("rgba("), false, selector + " no rgba colour");
    assert.equal(body.includes("font-size"), false, selector + " no one-off font size");
    assert.equal(body.includes("border-radius"), false, selector + " no one-off radius");
  }
  const head = STYLES_CSS.slice(STYLES_CSS.indexOf(".history-detail__head {"));
  const headBody = head.slice(0, head.indexOf("}"));
  assert.ok(headBody.includes("flex-wrap: wrap"), "long names wrap instead of overflowing 390 px");
});
