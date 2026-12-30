/* Behavioural contract for the History period digest UI (issue #36):
 * collapsed by default with zero digest requests, 14/30/90 window chips
 * (aria-pressed + chip--on), on-demand action chip (aria-expanded + one glyph),
 * inline-SVG charts with omission rules, on-demand AI overview, and digest
 * invalidation on delete / refresh / language switch / backup restore.
 *
 * Runs static/app.js in a bare vm with a stub DOM and a recorded fetch, so the
 * real renderer and handlers are exercised without a browser.
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const APP_SOURCE = fs.readFileSync(path.join(ROOT, "static", "app.js"), "utf8");
const SW_SOURCE = fs.readFileSync(path.join(ROOT, "static", "sw.js"), "utf8");
const Draft = require(path.join(ROOT, "static", "draft.js"));
const Timer = require(path.join(ROOT, "static", "timer.js"));
const I18n = require(path.join(ROOT, "static", "i18n.js"));
const LANG_KEY = "gymTracker." + "lang";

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
    disabled: false,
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

function digestPayload(overrides = {}) {
  return Object.assign({
    period_days: 30,
    date_from: "2026-11-29",
    date_to: "2026-12-28",
    session_count: 5,
    completed_sessions_count: 4,
    sessions_per_week: 1.2,
    avg_gap_days: 5.5,
    weekly_cadence: [
      { week_start: "2026-11-30", sessions_count: 2, completed_sessions_count: 2 },
      { week_start: "2026-12-07", sessions_count: 1, completed_sessions_count: 0 },
      { week_start: "2026-12-14", sessions_count: 0, completed_sessions_count: 0 },
    ],
    workout_breakdown: [{ label: "Day A", count: 3 }, { label: "Day B", count: 2 }],
    total_exercises: 20,
    completed_exercises: 17,
    completion_rate: 85,
    muscle_balance: { upper_pct: 50, lower_pct: 40, core_pct: 10 },
    muscle_group_coverage: [
      { muscle_group_id: "chest", muscle_group_name: "Груди", sessions_count: 4, exercises_completed: 7, exercises_total: 8, sets_completed: 21 },
    ],
    most_skipped_groups: [
      { muscle_group_id: "calves", muscle_group_name: "Гомілки", skipped: 2 },
    ],
    most_skipped_exercises: [
      { exercise_id: 9, name: "Підйом на носки", muscle_group_id: "calves", muscle_group_name: "Гомілки", skipped: 2 },
    ],
    sets: {
      logged_sessions_count: 5,
      total_sets: 30,
      completed_sets: 26,
      total_reps: 250,
      total_volume_kg: 12000,
      total_hold_seconds: 120,
      volume_points: [
        { date: "2026-12-01", volume_kg: 2000 },
        { date: "2026-12-08", volume_kg: 2500 },
        { date: "2026-12-15", volume_kg: 3000 },
      ],
    },
    top_weight_progress: [
      { exercise_id: 1, name: "Присідання", muscle_group_id: "quads", muscle_group_name: "Квадрицепс", measure: "reps", first_max: 80, latest_max: 90, delta: 10 },
      { exercise_id: 2, name: "Планка", muscle_group_id: "abs", muscle_group_name: "Прес", measure: "seconds", first_max: 45, latest_max: 60, delta: 15 },
    ],
    avg_duration_minutes: 52.5,
    duration_sessions_count: 4,
    avg_calories: 430,
    calories_sessions_count: 4,
    body_weight: {
      first: 82,
      last: 80.5,
      delta: -1.5,
      entries_count: 2,
      points: [
        { date: "2026-12-01", body_weight: 82 },
        { date: "2026-12-20", body_weight: 80.5 },
      ],
    },
    feedback: {
      rated_count: 4,
      avg_feel_rating: 2.5,
      discomfort_count: 1,
      distribution: { "1": 1, "2": 1, "3": 1, "4": 1 },
    },
    restrictions_sessions: [{ zone: "lower_back", label: "Поперек", sessions_count: 2 }],
    unique_exercises_count: 8,
    compound_share_pct: 60,
    avg_same_template_repeats: 1.5,
    settings: {
      per_group_count: 3,
      compound_min: 1,
      rotation_window: 3,
      allowed_repeats: 2,
      max_level: "intermediate",
      active_restrictions: ["lower_back"],
    },
  }, overrides);
}

function loadApp({ lang = "uk", routes = {} } = {}) {
  const els = {};
  const byId = (id) => {
    if (!els[id]) els[id] = makeEl(id);
    return els[id];
  };
  const views = [
    "view-workout", "view-session", "view-history", "view-history-detail",
    "view-catalog", "view-catalog-detail", "view-templates",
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
  const storage = { [LANG_KEY]: lang };
  const calls = [];
  let reloads = 0;

  const fetchStub = async (url, options = {}) => {
    calls.push({ url, method: options.method || "GET", body: options.body || null });
    let entry = typeof routes === "function" ? routes(url, options) : routes[url];
    if (entry === undefined) entry = url === "/api/sessions?limit=50" ? [] : {};
    if (entry === "reject") throw new Error("network down");
    if (entry && entry.error) {
      return {
        ok: false,
        status: entry.error.status || 500,
        statusText: entry.error.statusText || "Server Error",
        json: async () => ({ detail: entry.error.detail || "boom" }),
      };
    }
    return {
      ok: true,
      status: 200,
      statusText: "OK",
      json: async () => entry,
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

  const location = {
    href: "http://localhost/",
    origin: "http://localhost",
    pathname: "/",
    reload: () => { reloads += 1; },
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
      location,
      confirm: () => true,
    },
    navigator: { onLine: true },
    localStorage: {
      getItem: (key) => (Object.prototype.hasOwnProperty.call(storage, key) ? storage[key] : null),
      setItem: (key, value) => { storage[key] = String(value); },
      removeItem: (key) => { delete storage[key]; },
    },
    location,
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
  return { sandbox, els, views, tabs, storage, calls, byId, get reloads() { return reloads; } };
}

function flush() {
  return new Promise((resolve) => setTimeout(resolve, 10));
}

function digestCalls(app) {
  return app.calls.filter((call) => call.url.indexOf("/api/history/digest") === 0);
}

function aiCalls(app) {
  return app.calls.filter((call) => call.url === "/api/ai/history-digest");
}

function digestClick(app, kind, value) {
  const handler = app.byId("history-digest").listeners.click[0];
  assert.ok(handler, "the digest card has a click handler wired");
  const selectors = {
    action: ["[data-digest-action]", null],
    days: ["[data-digest-days]", value],
    ai: ["[data-digest-ai]", null],
    details: ["[data-digest-details]", null],
  };
  const [match, wrapped] = selectors[kind];
  if (kind === "details") {
    const attrs = { "aria-controls": "history-digest-details", "aria-expanded": "false" };
    const button = {
      textContent: "",
      getAttribute: (name) => (name in attrs ? attrs[name] : null),
      setAttribute: (name, value) => { attrs[name] = String(value); },
    };
    handler({ target: { closest: (selector) => (selector === match ? button : null) } });
    return button;
  }
  const target = {
    closest: (selector) => {
      if (selector !== match) return null;
      return kind === "days" ? { dataset: { digestDays: String(wrapped) } } : { dataset: {} };
    },
  };
  handler({ target });
}

function openDigest(app, payload = digestPayload()) {
  const routes = (url) => {
    if (url.indexOf("/api/history/digest") === 0) return payload;
    if (url === "/api/sessions?limit=50") return [];
    return {};
  };
  if (app) return app;
  return loadApp({ routes });
}

test("opening History renders the digest collapsed with zero digest requests", async () => {
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  assert.equal(digestCalls(app).length, 0, "opening History must not request the digest");
  assert.equal(app.byId("history-digest-body").hidden, true);
  assert.equal(app.byId("history-digest-body").innerHTML, "");
  const controls = app.byId("history-digest-controls").innerHTML;
  assert.match(controls, /data-digest-action/);
  assert.match(controls, /aria-expanded="false"/);
  assert.match(controls, /📊 Статистика/);
  assert.match(controls, /aria-label="Статистика"/);
  for (const days of [14, 30, 90]) {
    assert.match(controls, new RegExp(`data-digest-days="${days}"`));
  }
  assert.match(controls, /data-digest-days="30" aria-pressed="true">30 дн<\/button>/);
  assert.match(controls, /class="chip history-digest__window chip--on" type="button" data-digest-days="30"/);
  /* Window chips stay text-only: the only glyph belongs to the action chip. */
  const windows = controls.split("history-digest__action")[0];
  assert.equal(windows.includes("📊"), false);
});

test("the action chip expands on demand, fetches days=30 and toggles to Hide", async () => {
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url === "/api/history/digest?days=30") return digestPayload();
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  assert.deepEqual(digestCalls(app).map((call) => call.url), ["/api/history/digest?days=30"]);
  assert.equal(app.byId("history-digest-body").hidden, false);
  let controls = app.byId("history-digest-controls").innerHTML;
  assert.match(controls, /aria-expanded="true"/);
  assert.match(controls, /history-digest__action chip--on/);
  assert.match(controls, /📊 Згорнути/);
  assert.match(controls, /aria-label="Згорнути"/);
  const body = app.byId("history-digest-body").innerHTML;
  assert.match(body, /digest-hero/);
  assert.match(body, /digest-tile--completion/);
  assert.match(body, /digest-chart-card--volume/);

  digestClick(app, "action");
  await flush();
  assert.equal(digestCalls(app).length, 1, "collapsing keeps the cached payload");
  controls = app.byId("history-digest-controls").innerHTML;
  assert.match(controls, /aria-expanded="false"/);
  assert.match(controls, /📊 Статистика/);
  assert.equal(app.byId("history-digest-body").hidden, true);
});

test("window chips switch the window and express selection with aria-pressed plus chip--on", async () => {
  const seen = [];
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      const match = url.match(/\/api\/history\/digest\?days=(\d+)/);
      if (match) {
        seen.push(Number(match[1]));
        return digestPayload({ period_days: Number(match[1]) });
      }
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  /* A window chip tapped while collapsed expands and loads. */
  digestClick(app, "days", 90);
  await flush();
  assert.deepEqual(seen, [90]);
  assert.equal(app.byId("history-digest-body").hidden, false);
  let controls = app.byId("history-digest-controls").innerHTML;
  assert.match(controls, /data-digest-days="90" aria-pressed="true">90 дн/);
  assert.match(controls, /history-digest__window chip--on" type="button" data-digest-days="90"/);
  assert.match(controls, /data-digest-days="30" aria-pressed="false">30 дн/);
  assert.doesNotMatch(controls, /history-digest__window chip--on" type="button" data-digest-days="30"/);

  digestClick(app, "days", 14);
  await flush();
  assert.deepEqual(seen, [90, 14]);
  controls = app.byId("history-digest-controls").innerHTML;
  assert.match(controls, /data-digest-days="14" aria-pressed="true"/);
  assert.match(controls, /history-digest__window chip--on" type="button" data-digest-days="14"/);
});

test("switching the window clears the AI summary without issuing an AI request", async () => {
  const app = loadApp({
    routes: (url, options) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      if (url === "/api/ai/history-digest") return { summary: "Steady progress." };
      return {};
    },
  });
  vm.runInContext("state.ai.enabled = true", app.sandbox);
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  digestClick(app, "ai");
  await flush();
  assert.equal(aiCalls(app).length, 1);
  assert.equal(vm.runInContext("state.historyDigest.aiSummary", app.sandbox), "Steady progress.");
  assert.match(app.byId("history-digest-body").innerHTML, /Steady progress\./);

  digestClick(app, "days", 90);
  await flush();
  assert.equal(aiCalls(app).length, 1, "a window switch never calls the AI endpoint");
  assert.equal(vm.runInContext("state.historyDigest.aiSummary", app.sandbox), "");
  assert.doesNotMatch(app.byId("history-digest-body").innerHTML, /Steady progress\./);
});

test("the AI overview chip only renders when AI is enabled and posts {days} on tap", async () => {
  const disabledApp = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      return {};
    },
  });
  vm.runInContext('showView("history")', disabledApp.sandbox);
  await flush();
  digestClick(disabledApp, "action");
  await flush();
  assert.equal(disabledApp.byId("history-digest-body").innerHTML.includes("data-digest-ai"), false);
  assert.equal(disabledApp.byId("history-digest-body").innerHTML.includes("digest-tile--sessions"), true);

  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      if (url === "/api/ai/history-digest") return { summary: "Keep the volume steady." };
      return {};
    },
  });
  vm.runInContext("state.ai.enabled = true", app.sandbox);
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  assert.match(app.byId("history-digest-body").innerHTML, /✨ AI-огляд/);
  assert.match(app.byId("history-digest-body").innerHTML, /aria-label="AI-огляд"/);
  assert.equal(aiCalls(app).length, 0, "the overview never fires on open");

  digestClick(app, "ai");
  await flush();
  assert.equal(aiCalls(app).length, 1);
  assert.deepEqual(JSON.parse(aiCalls(app)[0].body), { days: 30 });
  assert.equal(aiCalls(app)[0].method, "POST");
  assert.match(app.byId("history-digest-body").innerHTML, /Keep the volume steady\./);
});

test("an AI failure clears loading, keeps the deterministic charts and shows a localized toast", async () => {
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      if (url === "/api/ai/history-digest") {
        return { error: { status: 503, statusText: "Service Unavailable", detail: "AI unavailable" } };
      }
      return {};
    },
  });
  vm.runInContext("state.ai.enabled = true", app.sandbox);
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  digestClick(app, "ai");
  await flush();
  assert.equal(vm.runInContext("state.historyDigest.aiLoading", app.sandbox), false);
  assert.equal(vm.runInContext("state.historyDigest.aiError", app.sandbox), "AI unavailable");
  const body = app.byId("history-digest-body").innerHTML;
  assert.match(body, /digest-hero/);
  assert.match(body, /digest-tile--completion/);
  assert.match(body, /digest-chart-card--volume/);
  assert.match(app.byId("toast").textContent, /AI-огляд недоступний/);
  assert.equal(app.byId("toast").hidden, false);
});

test("an empty window shows only the empty-period message and no charts or AI chip", async () => {
  const empty = digestPayload({
    session_count: 0,
    completed_sessions_count: 0,
    total_exercises: 0,
    completed_exercises: 0,
    completion_rate: null,
    weekly_cadence: [],
    workout_breakdown: [],
    muscle_balance: null,
    muscle_group_coverage: [],
    most_skipped_groups: [],
    most_skipped_exercises: [],
    sets: {
      logged_sessions_count: 0,
      total_sets: 0,
      completed_sets: 0,
      total_reps: 0,
      total_volume_kg: null,
      total_hold_seconds: null,
      volume_points: [],
    },
    top_weight_progress: [],
    avg_duration_minutes: null,
    duration_sessions_count: 0,
    avg_calories: null,
    calories_sessions_count: 0,
    body_weight: { first: null, last: null, delta: null, entries_count: 0, points: [] },
    feedback: { rated_count: 0, avg_feel_rating: null, discomfort_count: 0, distribution: { "1": 0, "2": 0, "3": 0, "4": 0 } },
    restrictions_sessions: [],
    unique_exercises_count: 0,
    compound_share_pct: null,
    avg_same_template_repeats: null,
  });
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return empty;
      return {};
    },
  });
  vm.runInContext("state.ai.enabled = true", app.sandbox);
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  const body = app.byId("history-digest-body").innerHTML;
  assert.match(body, /<div class="digest-empty">За останні 30 днів тренувань не зафіксовано\.<\/div>/);
  assert.equal(body.includes("<svg"), false);
  assert.equal(body.includes("data-digest-ai"), false);
  assert.equal(body.includes("digest-hero"), false);
  assert.equal(body.includes("digest-section"), false);
});

test("omission rules hide empty sections and keep sparse tiles", async () => {
  const sparse = digestPayload({
    sets: {
      logged_sessions_count: 1,
      total_sets: 1,
      completed_sets: 1,
      total_reps: 10,
      total_volume_kg: 500,
      total_hold_seconds: null,
      volume_points: [{ date: "2026-12-01", volume_kg: 500 }],
    },
    top_weight_progress: [],
    body_weight: { first: 80, last: 80, delta: null, entries_count: 1, points: [{ date: "2026-12-01", body_weight: 80 }] },
    feedback: { rated_count: 0, avg_feel_rating: null, discomfort_count: 0, distribution: { "1": 0, "2": 0, "3": 0, "4": 0 } },
    avg_duration_minutes: null,
    avg_calories: null,
  });
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return sparse;
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  const body = app.byId("history-digest-body").innerHTML;
  assert.match(body, /digest-chart-card--volume/, "one logged session still shows the tonnage card");
  const volume = body.split("digest-chart-card--volume")[1].split("</section>")[0];
  assert.match(volume, /digest-chart-big">500 кг/);
  assert.match(volume, /1 підх\./);
  assert.equal(volume.includes("<svg"), false, "one volume point draws no sparkline");
  assert.equal(volume.includes("meta-badge"), false, "no delta badge for a single point");
  assert.equal(volume.includes("stroke-dasharray"), false, "no mean line");
  assert.equal(body.includes("digest-section--progress"), false, "no progress list without sets progress");
  assert.equal(body.includes("digest-section--effort"), false, "no effort spectrum without ratings");
  assert.equal(body.includes("digest-strip"), false, "no duration/calories strip when both are null");
  assert.match(body, /digest-chart-card--weight/);
  assert.match(body, /digest-chart-big">80 кг/);
  assert.match(body, /digest-chart-foot"><span>Остання<\/span>/);
  const weightSection = body.split("digest-chart-card--weight")[1].split("</section>")[0];
  assert.equal(weightSection.includes("<svg"), false, "one weight point is a value tile");
});

test("no weight points omits the weight card entirely", async () => {
  const payload = digestPayload({
    body_weight: { first: null, last: null, delta: null, entries_count: 0, points: [] },
  });
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return payload;
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  assert.equal(app.byId("history-digest-body").innerHTML.includes("digest-chart-card--weight"), false);
});

test("the hero row shows sessions beside completion with the arc on the right", async () => {
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      return {};
    },
  });
  vm.runInContext("state.ai.enabled = true", app.sandbox);
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  const body = app.byId("history-digest-body").innerHTML;
  assert.ok(body.startsWith('<div class="digest-hero">'), "hero row is the first block");
  const heroEnd = body.indexOf("</div><section class=\"digest-chart-card");
  const hero = body.slice(0, heroEnd);
  assert.ok(hero.startsWith('<div class="digest-hero"><section class="digest-tile digest-tile--sessions">'));
  const sessionsIndex = hero.indexOf("digest-tile--sessions");
  const completionIndex = hero.indexOf("digest-tile--completion");
  assert.ok(sessionsIndex >= 0 && completionIndex > sessionsIndex, "sessions tile is left of completion");
  assert.match(hero, /1\.2\/тиж/);
  assert.match(hero, /4\/5 повних · інт\. 5\.5 дн/);
  assert.match(hero, /digest-chart--cadence/);
  assert.match(hero, /digest-arc-gauge/);
  assert.match(hero, /digest-arc-gauge__text[^>]*>85%/);
  assert.match(hero, /17\/20 вправ/);
  assert.ok(body.indexOf("digest-hero") < body.indexOf("digest-chart-card--volume"), "hero precedes the tonnage card");
  assert.equal(body.includes("digest-kpis"), false);
  assert.equal(body.includes("digest-pair"), false);
});

test("a null completion rate drops the hero wrapper and leaves sessions full width", async () => {
  const payload = digestPayload({ completion_rate: null });
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return payload;
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  const body = app.byId("history-digest-body").innerHTML;
  assert.equal(body.includes("digest-hero"), false, "no wrapper without a completion tile");
  assert.equal(body.includes("digest-tile--completion"), false);
  assert.match(body, /digest-tile--sessions/);
});

test("the tonnage card draws a sparkline with a mean line and integer delta", async () => {
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  const body = app.byId("history-digest-body").innerHTML;
  const volume = body.split("digest-chart-card--volume")[1].split("</section>")[0];
  const line = volume.match(/<path class="digest-stroke--accent" d="([^"]+)" fill="none" stroke-width="2\.2"/);
  assert.ok(line, "accent sparkline path");
  const points = [...line[1].matchAll(/[ML]([\d.]+) ([\d.]+)/g)].map((match) => ({ x: Number(match[1]), y: Number(match[2]) }));
  assert.equal(points.length, 3, "one vertex per volume point");
  assert.ok(points[0].x < points[1].x && points[1].x < points[2].x, "vertices keep payload order");
  const highest = points.reduce((best, point) => (point.y < best.y ? point : best), points[0]);
  assert.equal(points.indexOf(highest), 2, "highest vertex belongs to the largest volume_kg (3000)");
  assert.match(volume, /digest-area--accent/);
  const mean = volume.match(/<line class="digest-stroke--muted" x1="8" y1="([\d.]+)" x2="302" y2="[\d.]+" stroke-width="1" stroke-dasharray="3 3">/);
  assert.ok(mean, "dashed mean line");
  assert.equal(Number(mean[1]), 28, "mean (2500) sits on the same scale");
  assert.match(volume, /digest-dot-start digest-stroke--accent/);
  assert.match(volume, /class="digest-shape--accent" cx="302\.0"/);
  assert.match(volume, /meta-badge digest-badge--good">\+50%/);
  assert.match(volume, /2\.0 т → 3\.0 т/, "first and last values print in tonnes");
  assert.match(volume, /сер\. 2\.5 т · 26 підх\./);
  assert.equal((volume.match(/<rect\b/g) || []).length, 0, "tonnage no longer uses bars");
});

test("falling tonnage draws the warn stroke and a negative warn badge", async () => {
  const payload = digestPayload({
    sets: {
      logged_sessions_count: 2,
      total_sets: 12,
      completed_sets: 12,
      total_reps: 100,
      total_volume_kg: 4500,
      total_hold_seconds: null,
      volume_points: [
        { date: "2026-12-01", volume_kg: 3000 },
        { date: "2026-12-08", volume_kg: 2500 },
      ],
    },
  });
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return payload;
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  const volume = app.byId("history-digest-body").innerHTML.split("digest-chart-card--volume")[1].split("</section>")[0];
  assert.match(volume, /digest-stroke--warn/);
  assert.match(volume, /digest-area--warn/);
  assert.match(volume, /digest-shape--warn/);
  assert.match(volume, /meta-badge digest-badge--warn">-17%/);
});

test("an empty volume_points list omits the tonnage card", async () => {
  const payload = digestPayload({
    sets: {
      logged_sessions_count: 0,
      total_sets: 0,
      completed_sets: 0,
      total_reps: 0,
      total_volume_kg: null,
      total_hold_seconds: null,
      volume_points: [],
    },
  });
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return payload;
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  assert.equal(app.byId("history-digest-body").innerHTML.includes("digest-chart-card--volume"), false);
});

test("the completion arc picks its tone from the completion rate", async () => {
  for (const [rate, tone] of [[85, "digest-stroke--good"], [84.9, "digest-stroke--accent"], [65, "digest-stroke--accent"], [64.9, "digest-stroke--warn"]]) {
    const payload = digestPayload({ completion_rate: rate });
    const app = loadApp({
      routes: (url) => {
        if (url === "/api/sessions?limit=50") return [];
        if (url.indexOf("/api/history/digest") === 0) return payload;
        return {};
      },
    });
    vm.runInContext('showView("history")', app.sandbox);
    await flush();
    digestClick(app, "action");
    await flush();
    const body = app.byId("history-digest-body").innerHTML;
    const arc = body.split("digest-tile--completion")[1].split("</section>")[0];
    assert.match(arc, new RegExp(tone));
    assert.match(arc, /aria-hidden="true"/);
    assert.match(arc, new RegExp(`digest-arc-gauge__text[^>]*>${Math.round(rate)}%<`));
    assert.match(arc, /17\/20 вправ/);
  }
});

test("every rendered svg is decorative and no external chart asset is loaded", async () => {
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  const body = app.byId("history-digest-body").innerHTML;
  const svgs = body.match(/<svg\b[^>]*>/g) || [];
  assert.ok(svgs.length >= 4, "cadence, completion, volume and weight charts are inline svg");
  for (const tag of svgs) {
    assert.match(tag, /aria-hidden="true"/);
  }
  assert.equal(/<script|<link/i.test(body), false);
  const source = APP_SOURCE.replace(/\/\*[\s\S]*?\*\//g, "");
  assert.equal(/cdn\.|chart\.js|echarts|d3\.min/i.test(source), false);
});

test("deleteSession and the refresh button invalidate and refetch an open digest", async () => {
  let sessions = [
    { id: 7, date: "2026-12-20", template_name: "Day A", duration_minutes: 50, calories: 400, body_weight: 80, feel_rating: 2, discomfort: false },
  ];
  let digestHits = 0;
  const app = loadApp({
    routes: (url, options) => {
      if (url === "/api/sessions?limit=50") return sessions;
      if (url.indexOf("/api/history/digest") === 0) {
        digestHits += 1;
        return digestPayload({ session_count: digestHits === 1 ? 5 : 1 });
      }
      if (url === "/api/sessions/7" && options.method === "DELETE") {
        sessions = [];
        return { ok: true };
      }
      if (url === "/api/last-session" || url === "/api/sessions/last") return null;
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  assert.equal(digestHits, 1);

  await vm.runInContext("deleteSession(7)", app.sandbox);
  await flush();
  assert.equal(digestHits, 2, "an open digest refetches after a delete");
  assert.equal(app.calls.some((call) => call.url === "/api/sessions/7" && call.method === "DELETE"), true);

  await vm.runInContext("refreshHistory()", app.sandbox);
  await flush();
  assert.equal(digestHits, 3, "the refresh action refetches an open digest");
});

test("deleteSession while collapsed only invalidates, so the next open refetches", async () => {
  let digestHits = 0;
  const app = loadApp({
    routes: (url, options) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) {
        digestHits += 1;
        return digestPayload();
      }
      if (url === "/api/sessions/7" && options.method === "DELETE") return { ok: true };
      if (url === "/api/last-session" || url === "/api/sessions/last") return null;
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  digestClick(app, "action");
  await flush();
  assert.equal(digestHits, 1);
  await vm.runInContext("deleteSession(7)", app.sandbox);
  await flush();
  assert.equal(digestHits, 1, "closed digest does not refetch on delete");
  assert.equal(vm.runInContext("state.historyDigest.data", app.sandbox), null);
  digestClick(app, "action");
  await flush();
  assert.equal(digestHits, 2, "next expand refetches after invalidation");
});

test("a language switch clears the cached digest and refetches only after the PUT when open", async () => {
  const calls = [];
  const app = loadApp({
    lang: "uk",
    routes: (url, options) => {
      calls.push({ url, method: options.method || "GET" });
      if (url === "/api/settings" && options.method === "PUT") {
        return { per_group_count: 3, compound_min: 1, rotation_window: 3, allowed_repeats: 2, max_level: "intermediate", language: "en" };
      }
      if (url === "/api/settings") {
        return { per_group_count: 3, compound_min: 1, rotation_window: 3, allowed_repeats: 2, max_level: "intermediate", language: "uk" };
      }
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      return {};
    },
  });
  vm.runInContext(`state.settings = { per_group_count: 3, compound_min: 1, rotation_window: 3, allowed_repeats: 2, max_level: "intermediate", language: "uk" };`, app.sandbox);
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  assert.equal(digestCalls(app).length, 1);

  const before = app.calls.length;
  const switched = vm.runInContext('applyLanguage("en")', app.sandbox);
  /* Immediately after the call the cached payload is cleared and static copy repainted. */
  assert.equal(vm.runInContext("state.historyDigest.data", app.sandbox), null);
  assert.match(app.byId("history-digest-controls").innerHTML, /📊 Hide/);
  assert.match(app.byId("history-digest-controls").innerHTML, /14 d/);
  assert.equal(app.byId("history-digest-title").textContent, "Period digest");
  await switched;
  await flush();
  const after = app.calls.slice(before);
  const putIndex = after.findIndex((call) => call.url === "/api/settings" && call.method === "PUT");
  const digestIndex = after.findIndex((call) => call.url.indexOf("/api/history/digest") === 0);
  assert.ok(putIndex !== -1 && digestIndex !== -1, "language PUT and digest refetch both ran");
  assert.ok(putIndex < digestIndex, "the digest refetch must not race the language PUT");
  assert.equal(digestCalls(app).length, 2);
  assert.equal(app.byId("history-digest-title").textContent, "Period digest");
});

test("a language switch while collapsed clears cached data without fetching", async () => {
  const app = loadApp({
    lang: "uk",
    routes: (url, options) => {
      if (url === "/api/settings" && options.method === "PUT") return { per_group_count: 3, compound_min: 1, rotation_window: 3, allowed_repeats: 2, max_level: "intermediate", language: "en" };
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      return {};
    },
  });
  vm.runInContext(`state.settings = { per_group_count: 3, compound_min: 1, rotation_window: 3, allowed_repeats: 2, max_level: "intermediate", language: "uk" };`, app.sandbox);
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  digestClick(app, "action");
  await flush();
  const before = digestCalls(app).length;
  await vm.runInContext('applyLanguage("en")', app.sandbox);
  await flush();
  assert.equal(digestCalls(app).length, before, "closed digest is not refetched on switch");
  assert.equal(vm.runInContext("state.historyDigest.data", app.sandbox), null);
  assert.match(app.byId("history-digest-controls").innerHTML, /📊 Stats/);
});

test("backup restore invalidates the digest and reloads the page", async () => {
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      if (url === "/api/backup/import") return {};
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  vm.runInContext("state.backup.bytes = new Uint8Array([1, 2, 3])", app.sandbox);
  const before = digestCalls(app).length;
  await vm.runInContext("confirmBackupImport()", app.sandbox);
  await flush();
  assert.equal(digestCalls(app).length, before + 1, "an open digest refetches after restore");
  assert.equal(vm.runInContext("state.historyDigest.aiSummary", app.sandbox), "");
  assert.ok(vm.runInContext("state.historyDigest.data", app.sandbox), "the refetched payload replaces the cleared one");
  assert.equal(app.reloads, 1);
});

test("the read-only detail flow stays unchanged beside the digest", async () => {
  const detail = {
    id: 7,
    date: "2026-12-20",
    template_name: "Day A",
    duration_minutes: 50,
    calories: 400,
    body_weight: 80,
    feel_rating: 2,
    discomfort: true,
    note: "good session",
    exercises: [
      {
        id: 5, exercise_id: 11, name: "Жим лежачи", name_en: "Bench press",
        muscle_group_id: "chest", muscle_group_name: "Груди", type: "compound",
        equipment: "barbell", level: "beginner", rep_range: "8-12", measure: "reps",
        rest_seconds: 90, risk_zones: [], notes: "", notes_en: "", instructions: [],
        instructions_en: [], completed: true, position: 0,
      },
    ],
  };
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url === "/api/sessions/7") return detail;
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  await vm.runInContext("openHistoryDetail(7)", app.sandbox);
  await flush();
  assert.equal(app.byId("view-history-detail").hidden, false);
  assert.match(app.byId("history-detail").innerHTML, /Жим лежачи/);
  assert.equal(vm.runInContext("state.historyDigest.open", app.sandbox), false);
  assert.equal(digestCalls(app).length, 0, "opening the detail never requests the digest");
});

test("the header shows a short-month range and an uppercase window pill in both languages", async () => {
  for (const [lang, range, pill] of [
    ["uk", "29 лис — 28 гру", "30 ДН"],
    ["en", "Nov 29 — Dec 28", "30 D"],
  ]) {
    const app = loadApp({
      lang,
      routes: (url) => {
        if (url === "/api/sessions?limit=50") return [];
        if (url.indexOf("/api/history/digest") === 0) return digestPayload();
        return {};
      },
    });
    vm.runInContext('showView("history")', app.sandbox);
    await flush();
    digestClick(app, "action");
    await flush();
    assert.equal(app.byId("history-digest-range").textContent, range);
    assert.equal(app.byId("history-digest-window").textContent, pill);
  }
});

test("the digest renders the mockup section list in order with the AI box last", async () => {
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      if (url === "/api/ai/history-digest") return { summary: "First point.\nSecond point." };
      return {};
    },
  });
  vm.runInContext("state.ai.enabled = true", app.sandbox);
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  digestClick(app, "ai");
  await flush();
  const body = app.byId("history-digest-body").innerHTML;
  const order = [
    "digest-hero",
    "digest-chart-card--volume",
    "digest-chart-card--weight",
    "digest-strip",
    "digest-section--effort",
    "digest-section--balance",
    "digest-section--split",
    "digest-section--progress",
    "digest-section--skipped",
    "digest-section--details",
    "digest-ai-box",
  ];
  const positions = order.map((name) => body.indexOf(name));
  assert.ok(positions.every((pos) => pos >= 0), "every mockup block is rendered");
  assert.deepEqual(positions, [...positions].sort((a, b) => a - b), "blocks follow the mockup order");
  assert.equal((body.match(/<li>/g) || []).length, 2, "AI summary splits into bullet lines");
  assert.match(body, /digest-ai-box__hint/);
  assert.match(body, /<span class="pill">AI<\/span>/);

  const strip = body.split('<div class="digest-strip">')[1].split("</div>")[0];
  assert.match(strip, /Сер\. час: 53 хв/);
  assert.match(strip, /Калорії: ~430 ккал/);

  const effort = body.split("digest-section--effort")[1].split("</section>")[0];
  assert.match(effort, /2\.5\/4/);
  assert.match(effort, /😌 Легко 1/);
  assert.match(effort, /🙂 Норм 1/);
  assert.match(effort, /😣 Важко 1/);
  assert.match(effort, /😫 Макс 1/);
  assert.match(effort, /digest-section__tag--warn/);
  assert.match(effort, /⚠ дискомфорт: 1/);
  assert.equal(effort.includes("digest-section__meta--danger"), false);

  const balance = body.split("digest-section--balance")[1].split("</section>")[0];
  assert.match(balance, /Верх 50%/);
  assert.match(balance, /Низ 40%/);
  assert.match(balance, /Кор 10%/);
  assert.match(balance, /digest-balance__seg digest-surface--violet" style="width:10%"/);
  assert.match(balance, /digest-bar-name">Груди/);
  assert.match(balance, /4 трен\. · 21 підх\./);

  const split = body.split("digest-section--split")[1].split("</section>")[0];
  assert.match(split, /digest-bar-name">Day A/);
  assert.match(split, /3 трен\./);

  const progress = body.split("digest-section--progress")[1].split("</section>")[0];
  assert.match(progress, /80 кг → 90 кг/);
  assert.match(progress, /\+10 кг/);
  assert.match(progress, /45 с → 60 с/);
  assert.match(progress, /\+15 с/);

  const skipped = body.split("digest-section--skipped")[1].split("</section>")[0];
  assert.match(skipped, /Гомілки · проп\. 2/);
  assert.match(skipped, /Підйом на носки · проп\. 2/);
  assert.equal(skipped.includes("total"), false, "no invented total field");
});

test("the details disclosure starts collapsed, toggles label and hidden state, and carries the settings line", async () => {
  const app = loadApp({
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  const body = app.byId("history-digest-body").innerHTML;
  const details = body.split("digest-section--details")[1].split("</section>")[0];
  assert.match(details, /<button class="digest-disclosure" type="button" data-digest-details aria-expanded="false" aria-controls="history-digest-details">▾ Різноманітність/);
  assert.match(details, /<div id="history-digest-details" class="digest-details" hidden>/);
  assert.match(details, /digest-balance digest-balance--thin/);
  assert.match(details, /Базові 60%/);
  assert.match(details, /Ізоляційні 40%/);
  assert.match(details, /Унікальних: 8/);
  assert.match(details, /Повторів у шаблоні: 1\.5/);
  assert.match(details, /⚠ Поперек: 2 трен\./);
  assert.match(details, /Налаштування: 3\/групу · мін\. 1 баз\. · ротація 3 · повт\. 2 · Середній/);
  assert.match(details, /<span class="meta-badge">Поперек<\/span>/);

  const panel = app.byId("history-digest-details");
  assert.equal(panel.hidden, true);
  let button = digestClick(app, "details");
  assert.equal(panel.hidden, false);
  assert.equal(button.getAttribute("aria-expanded"), "true");
  assert.equal(button.textContent, "▴ Сховати деталі");
  button = digestClick(app, "details");
  assert.equal(panel.hidden, true);
  assert.equal(button.getAttribute("aria-expanded"), "false");
  assert.equal(button.textContent, "▾ Різноманітність, базові/ізоляція та налаштування");
});

test("English switches the digest section titles and legend copy", async () => {
  const app = loadApp({
    lang: "en",
    routes: (url) => {
      if (url === "/api/sessions?limit=50") return [];
      if (url.indexOf("/api/history/digest") === 0) return digestPayload();
      return {};
    },
  });
  vm.runInContext('showView("history")', app.sandbox);
  await flush();
  digestClick(app, "action");
  await flush();
  const body = app.byId("history-digest-body").innerHTML;
  for (const phrase of [
    "Sessions",
    "Completion",
    "Volume per session",
    "Body weight",
    "Avg duration: 53 min",
    "Calories: ~430 kcal",
    "Effort profile",
    "Muscle group balance",
    "Workout split",
    "Working weight progress",
    "Most skipped",
    "▾ Variety, compound split &amp; settings",
    "Settings: 3/group",
  ]) {
    assert.ok(body.includes(phrase), phrase);
  }
});

test("the shell cache is bumped to v78 and the previous literal is gone", () => {
  assert.ok(SW_SOURCE.includes('const CACHE_NAME = "gym-tracker-v78";'));
  const old = "gym-tracker-v7" + "7";
  assert.equal(SW_SOURCE.includes(old), false);
  assert.equal(fs.readFileSync(path.join(ROOT, "static", "draft.js"), "utf8").includes(old), false);
  assert.equal(fs.readFileSync(path.join(ROOT, "static", "draft.js"), "utf8").includes('"gym-tracker-v78"'), true);
});
