/* AI text follows a language switch + open client reconciles the stored
 * language (ui-findings-fixes §5, issue #68 F2).
 *
 * Runs `static/app.js` in a bare vm context with a stub DOM and fetch, the same
 * harness style as tests/language_switch.test.js, and records every request so
 * the contract is asserted on calls and rendered state, not private helpers.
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
    style: { width: "" },
    classList: {
      add: (name) => classes.add(name),
      remove: (name) => classes.delete(name),
      toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)),
      contains: (name) => classes.has(name),
    },
    setAttribute: (name, value) => { attrs[name] = String(value); },
    getAttribute: (name) => (name in attrs ? attrs[name] : null),
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: (type, handler) => {
      if (!listeners[type]) listeners[type] = [];
      listeners[type].push(handler);
    },
    dispatch: (type, event) => {
      (listeners[type] || []).forEach((handler) => handler(event || {}));
    },
    focus: () => {},
    isConnected: true,
  };
}

function respond(payload, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 200 ? "OK" : "Error",
    json: async () => payload,
  };
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

function loadApp({ hint = "uk", settings = {}, onFetch = null } = {}) {
  const els = {};
  const byId = (id) => {
    if (!els[id]) els[id] = makeEl(id);
    return els[id];
  };
  const storage = {};
  if (hint) storage[LANG_KEY] = hint;
  const calls = [];
  let serverSettings = Object.assign({
    language: "uk",
    per_group_count: 3,
    compound_min: 1,
    rotation_window: 3,
    allowed_repeats: 2,
    max_level: "intermediate",
    active_restrictions: [],
  }, settings);

  const docListeners = {};
  const winListeners = {};
  const langButtons = [makeEl("lang-uk"), makeEl("lang-en")];
  langButtons[0].dataset.lang = "uk";
  langButtons[1].dataset.lang = "en";

  const document = {
    title: "",
    hidden: false,
    readyState: "loading",
    documentElement: makeEl("html"),
    body: { classList: { add: () => {}, remove: () => {} } },
    addEventListener: (type, handler) => {
      if (!docListeners[type]) docListeners[type] = [];
      docListeners[type].push(handler);
    },
    querySelector: (selector) => {
      if (typeof selector !== "string" || selector[0] !== "#") return null;
      return byId(selector.slice(1));
    },
    querySelectorAll: (selector) => (selector === ".lang-toggle__btn" ? langButtons : []),
    getElementById: (id) => byId(id),
    createElement: () => makeEl(""),
  };
  const window = {
    addEventListener: (type, handler) => {
      if (!winListeners[type]) winListeners[type] = [];
      winListeners[type].push(handler);
    },
    removeEventListener: () => {},
    scrollY: 0,
    scrollTo: () => {},
    matchMedia: () => ({ matches: false, addEventListener: () => {} }),
    setInterval: () => 1,
    clearInterval: () => {},
  };
  const fetchStub = async (url, options = {}) => {
    const method = options.method || "GET";
    calls.push({ url, method, body: options.body || null });
    if (onFetch) {
      const hooked = await onFetch(url, options, {
        getServer: () => serverSettings,
      });
      if (hooked) return hooked;
    }
    if (url === "/api/settings" && method === "PUT") {
      const payload = JSON.parse(options.body);
      serverSettings = Object.assign({}, serverSettings, payload);
      return respond(serverSettings);
    }
    if (url === "/api/settings") return respond(serverSettings);
    if (url === "/api/ai/status") return respond({ enabled: true });
    if (url === "/api/ai/workout-explain") {
      return respond({
        rationale: serverSettings.language === "en"
          ? "Because you recovered well"
          : "Бо ти добре відновився",
      });
    }
    if (url === "/api/ai/exercise-coach") {
      return respond({
        answer: serverSettings.language === "en"
          ? "Keep elbows close"
          : "Тримай лікті ближче",
        suggested_exercise_ids: [],
      });
    }
    if (url === "/api/ai/session-debrief") {
      return respond({
        debrief: serverSettings.language === "en" ? "Good session" : "Гарне тренування",
      });
    }
    if (url === "/api/sessions?limit=200") return respond([]);
    if (url === "/api/exercises") return respond([]);
    return respond({});
  };

  const sandbox = {
    Draft,
    Timer,
    I18n,
    document,
    console,
    window,
    navigator: { onLine: true },
    localStorage: {
      getItem: (key) => (key in storage ? storage[key] : null),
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
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return {
    sandbox,
    els,
    storage,
    calls,
    document,
    langButtons,
    getServer: () => serverSettings,
    setServer: (next) => { serverSettings = next; },
    fireDoc: (type, event) => (docListeners[type] || []).forEach((fn) => fn(event || {})),
    fireWin: (type, event) => (winListeners[type] || []).forEach((fn) => fn(event || {})),
  };
}

function exercise(extra = {}) {
  return Object.assign({
    id: 5,
    name: "Тяга",
    name_en: "Barbell Deadlift",
    notes: "нотатка",
    notes_en: "note",
    muscle_group_id: "back",
    muscle_group_name: "Спина",
    type: "compound",
    equipment: "barbell",
    rep_range: "8-12",
    measure: "reps",
    rest_seconds: 90,
    level: "beginner",
    risk_zones: [],
    instructions: ["Крок 1"],
    instructions_en: ["Step 1"],
  }, extra);
}

function seedDraft(sandbox, language = "uk") {
  const row = exercise();
  const workout = {
    groups: [{
      muscle_group_id: "back",
      muscle_group_name: "Спина",
      exercise_ids: [5],
      exercises: [row],
    }],
    warnings: [],
  };
  const session = {
    id: 9,
    day_name: "Тренування",
    date: "2026-12-14",
    complete: false,
    completed_count: 0,
    exercise_count: 1,
    exercises: [Object.assign({ id: 21, exercise_id: 5, completed: false }, exercise())],
  };
  sandbox.__seed = { workout, session };
  sandbox.__language = language;
  vm.runInContext(`
    state.muscleGroups = [{ id: "back", name: "Спина", name_en: "Back" }];
    state.settings = {
      language: __language, per_group_count: 3, compound_min: 1,
      rotation_window: 3, allowed_repeats: 2, max_level: "intermediate",
    };
    state.workout = __seed.workout;
    state.pinned.set(5, { groupId: "back", exercise: __seed.workout.groups[0].exercises[0] });
    state.session = __seed.session;
    state.rest = { itemId: 21, name: "Тяга", restSeconds: 90, endsAtMs: Date.now() + 60000, finished: false };
    state.workoutTimer = { startedAtMs: Date.now() - 5000, accumulatedMs: 0, paused: false };
    renderWorkout();
  `, sandbox);
  return vm.runInContext(`({ workout: state.workout, pinned: state.pinned, session: state.session,
    rest: state.rest, workoutTimer: state.workoutTimer })`, sandbox);
}

const aiCalls = (app, suffix = "") =>
  app.calls.filter((call) => call.url.startsWith("/api/ai/") && (!suffix || call.url === suffix));

test("the visible explanation is re-requested in the new language after a switch", async () => {
  const app = loadApp({ hint: "uk", settings: { language: "uk" } });
  const before = seedDraft(app.sandbox);
  vm.runInContext(`
    state.ai.enabled = true;
    state.steering.rationale = "Бо ти добре відновився";
    renderRationale();
  `, app.sandbox);
  assert.equal(app.els["rationale-text"].textContent, "Бо ти добре відновився");

  const switched = vm.runInContext('applyLanguage("en")', app.sandbox);
  /* The old-language text is replaced by the loading text before the PUT lands. */
  assert.equal(
    vm.runInContext("state.steering.rationale", app.sandbox),
    I18n.t("en", "steering.explaining"),
  );
  await switched;
  await flush();

  const puts = app.calls.filter((call) => call.url === "/api/settings" && call.method === "PUT");
  const explains = aiCalls(app, "/api/ai/workout-explain");
  assert.equal(puts.length, 1);
  assert.equal(explains.length, 1);
  assert.ok(
    app.calls.indexOf(puts[0]) < app.calls.indexOf(explains[0]),
    "the language PUT lands before the AI re-request so the server answers in the new language",
  );
  assert.equal(vm.runInContext("state.steering.rationale", app.sandbox), "Because you recovered well");
  assert.equal(app.els["rationale-text"].textContent, "Because you recovered well");
  const after = vm.runInContext(`({ workout: state.workout, pinned: state.pinned, session: state.session,
    rest: state.rest, workoutTimer: state.workoutTimer })`, app.sandbox);
  assert.equal(after.workout, before.workout);
  assert.equal(after.pinned, before.pinned);
  assert.equal(after.session, before.session);
  assert.equal(after.rest, before.rest);
  assert.equal(after.rest.endsAtMs, before.rest.endsAtMs);
  assert.equal(after.workoutTimer, before.workoutTimer);
});

test("the visible debrief is re-requested in the new language after a switch", async () => {
  const app = loadApp({ hint: "uk", settings: { language: "uk" } });
  seedDraft(app.sandbox);
  vm.runInContext(`
    state.ai.enabled = true;
    state.session.complete = true;
    state.view = "session";
    state.debrief.set(state.session.id, { loading: false, text: "Гарне тренування" });
    renderDebrief();
  `, app.sandbox);
  assert.equal(app.els["debrief-text"].textContent, "Гарне тренування");

  await vm.runInContext('applyLanguage("en")', app.sandbox);
  await flush();

  const debriefs = aiCalls(app, "/api/ai/session-debrief");
  assert.equal(debriefs.length, 1);
  assert.equal(JSON.parse(debriefs[0].body).session.date, "2026-12-14");
  assert.equal(JSON.parse(debriefs[0].body).session.complete, true);
  assert.equal(vm.runInContext("state.debrief.get(9).text", app.sandbox), "Good session");
  assert.equal(app.els["debrief-text"].textContent, "Good session");
  assert.equal(vm.runInContext("state.session.id", app.sandbox), 9);
});

test("an answered coach prompt re-asks the same question under the same scope key", async () => {
  const app = loadApp({ hint: "uk", settings: { language: "uk" } });
  seedDraft(app.sandbox);
  vm.runInContext("state.ai.enabled = true; renderWorkout();", app.sandbox);
  const panel = { dataset: { coachKey: "workout-5:5", exerciseId: "5" }, querySelector: () => null };
  app.sandbox.__panel = panel;
  await vm.runInContext('askCoach(__panel, { question: "Як тримати лікті?" })', app.sandbox);
  assert.equal(vm.runInContext('state.coach.get("workout-5:5").answer', app.sandbox), "Тримай лікті ближче");

  await vm.runInContext('applyLanguage("en")', app.sandbox);
  await flush();

  const posts = aiCalls(app, "/api/ai/exercise-coach");
  assert.equal(posts.length, 2);
  const first = JSON.parse(posts[0].body);
  const second = JSON.parse(posts[1].body);
  assert.deepEqual(first, { exercise_id: 5, question: "Як тримати лікті?" });
  assert.deepEqual(second, first);
  assert.equal(vm.runInContext('state.coach.get("workout-5:5").answer', app.sandbox), "Keep elbows close");
  assert.match(vm.runInContext('coachAnswerHtml("workout-5:5")', app.sandbox), /Keep elbows close/);
  assert.ok(
    app.calls.indexOf(app.calls.find((c) => c.url === "/api/settings" && c.method === "PUT"))
      < app.calls.indexOf(posts[1]),
    "the language PUT lands before the coach re-ask",
  );
});

test("nothing displayed makes no AI request on a language switch", async () => {
  const app = loadApp({ hint: "uk", settings: { language: "uk" } });
  seedDraft(app.sandbox);
  vm.runInContext("state.ai.enabled = true;", app.sandbox);
  await vm.runInContext('applyLanguage("en")', app.sandbox);
  await flush();
  assert.equal(aiCalls(app).length, 0);
  assert.equal(vm.runInContext("LANG", app.sandbox), "en");
});

test("AI disabled makes no AI request on a language switch even with cached text", async () => {
  const app = loadApp({ hint: "uk", settings: { language: "uk" } });
  seedDraft(app.sandbox);
  vm.runInContext(`
    state.ai.enabled = false;
    state.session.complete = true;
    state.steering.rationale = "Бо ти добре відновився";
    state.debrief.set(state.session.id, { loading: false, text: "Гарне тренування" });
    state.coach.set("workout-5:5", {
      loading: false, answer: "Тримай лікті ближче", suggested: [],
      request: { question: "Як тримати лікті?" }, exerciseId: 5,
    });
  `, app.sandbox);
  await vm.runInContext('applyLanguage("en", { persist: false })', app.sandbox);
  await flush();
  assert.equal(aiCalls(app).length, 0);
  assert.equal(vm.runInContext("LANG", app.sandbox), "en");
});

test("a stale in-flight explanation from the old language is ignored", async () => {
  const pending = deferred();
  const app = loadApp({
    hint: "uk",
    settings: { language: "uk" },
    onFetch: (url) => (url === "/api/ai/workout-explain" ? pending.promise : null),
  });
  seedDraft(app.sandbox);
  vm.runInContext("state.ai.enabled = true;", app.sandbox);
  const explainPromise = vm.runInContext("explainWorkout()", app.sandbox);
  await flush();
  assert.equal(aiCalls(app, "/api/ai/workout-explain").length, 1);
  assert.equal(
    vm.runInContext("state.steering.rationale", app.sandbox),
    I18n.t("uk", "steering.explaining"),
  );

  await vm.runInContext('applyLanguage("en", { persist: false })', app.sandbox);
  await flush();
  assert.equal(aiCalls(app, "/api/ai/workout-explain").length, 1, "in-flight explanation is dropped, not re-sent");
  assert.equal(vm.runInContext("state.steering.rationale", app.sandbox), "");

  pending.resolve(respond({ rationale: "Стара відповідь" }));
  await explainPromise;
  await flush();
  assert.equal(vm.runInContext("state.steering.rationale", app.sandbox), "");
  assert.equal(app.els["rationale-text"].textContent, "");
});

test("a stale in-flight coach reply from the old language is ignored", async () => {
  const pending = deferred();
  const app = loadApp({
    hint: "uk",
    settings: { language: "uk" },
    onFetch: (url) => (url === "/api/ai/exercise-coach" ? pending.promise : null),
  });
  seedDraft(app.sandbox);
  vm.runInContext("state.ai.enabled = true; renderWorkout();", app.sandbox);
  const panel = { dataset: { coachKey: "workout-5:5", exerciseId: "5" }, querySelector: () => null };
  app.sandbox.__panel = panel;
  const askPromise = vm.runInContext('askCoach(__panel, { mode: "cues" })', app.sandbox);
  await flush();
  assert.equal(vm.runInContext('state.coach.get("workout-5:5").loading', app.sandbox), true);

  await vm.runInContext('applyLanguage("en", { persist: false })', app.sandbox);
  await flush();
  assert.equal(aiCalls(app, "/api/ai/exercise-coach").length, 1, "in-flight coach question is dropped, not re-sent");
  assert.equal(vm.runInContext('state.coach.has("workout-5:5")', app.sandbox), false);

  pending.resolve(respond({ answer: "Стара відповідь", suggested_exercise_ids: [] }));
  await askPromise;
  await flush();
  assert.equal(vm.runInContext('state.coach.has("workout-5:5")', app.sandbox), false);
});

test("focus adoption of another client's stored language repaints and re-requests AI without PUT", async () => {
  const app = loadApp({ hint: "uk", settings: { language: "uk" } });
  const before = seedDraft(app.sandbox);
  vm.runInContext(`
    state.ai.enabled = true;
    state.steering.rationale = "Бо ти добре відновився";
    renderRationale();
    wireEvents();
  `, app.sandbox);
  app.setServer(Object.assign({}, app.getServer(), { language: "en" }));

  app.document.hidden = true;
  app.fireDoc("visibilitychange");
  await flush();
  assert.equal(app.calls.filter((c) => c.url === "/api/settings" && c.method === "GET").length, 0);

  app.document.hidden = false;
  app.fireDoc("visibilitychange");
  await flush();

  assert.equal(app.calls.filter((c) => c.url === "/api/settings" && c.method === "GET").length, 1);
  assert.equal(app.calls.filter((c) => c.method === "PUT").length, 0, "adoption never writes the language back");
  assert.equal(vm.runInContext("LANG", app.sandbox), "en");
  assert.equal(app.document.documentElement.getAttribute("lang"), "en");
  assert.equal(app.storage[LANG_KEY], "en");
  assert.equal(vm.runInContext("state.settings.language", app.sandbox), "en");
  assert.match(app.els["workout-output"].innerHTML, /Barbell Deadlift/);
  assert.equal(aiCalls(app, "/api/ai/workout-explain").length, 1);
  assert.equal(vm.runInContext("state.steering.rationale", app.sandbox), "Because you recovered well");
  assert.equal(vm.runInContext("state.workout", app.sandbox), before.workout);

  /* The focus listener adopts the next change the same way. */
  app.setServer(Object.assign({}, app.getServer(), { language: "uk" }));
  app.fireWin("focus");
  await flush();
  assert.equal(vm.runInContext("LANG", app.sandbox), "uk");
  assert.equal(app.calls.filter((c) => c.method === "PUT").length, 0);
});

test("an equal stored language on focus is a no-op", async () => {
  const app = loadApp({ hint: "uk", settings: { language: "uk" } });
  seedDraft(app.sandbox);
  vm.runInContext("wireEvents();", app.sandbox);
  app.els["workout-output"].innerHTML = "SENTINEL";
  app.fireWin("focus");
  await flush();
  assert.equal(app.calls.filter((c) => c.url === "/api/settings" && c.method === "GET").length, 1);
  assert.equal(app.calls.filter((c) => c.method === "PUT").length, 0);
  assert.equal(vm.runInContext("LANG", app.sandbox), "uk");
  assert.equal(app.storage[LANG_KEY], "uk");
  assert.equal(app.els["workout-output"].innerHTML, "SENTINEL", "an equal language must not repaint");
  assert.equal(aiCalls(app).length, 0);
});

test("overlapping focus re-reads share one in-flight settings request", async () => {
  const first = deferred();
  let settingsReads = 0;
  const app = loadApp({
    hint: "uk",
    settings: { language: "uk" },
    onFetch: (url, options) => {
      if (url === "/api/settings" && (options.method || "GET") === "GET") {
        settingsReads += 1;
        if (settingsReads === 1) return first.promise;
      }
      return null;
    },
  });
  vm.runInContext("wireEvents();", app.sandbox);
  app.fireWin("focus");
  app.fireWin("focus");
  await flush();
  assert.equal(app.calls.filter((c) => c.url === "/api/settings" && c.method === "GET").length, 1);
  first.resolve(respond({ language: "uk" }));
  await flush();
  app.fireWin("focus");
  await flush();
  assert.equal(app.calls.filter((c) => c.url === "/api/settings" && c.method === "GET").length, 2);
});

test("a failed focus settings read is silent", async () => {
  const app = loadApp({
    hint: "uk",
    settings: { language: "uk" },
    onFetch: (url, options) => (
      url === "/api/settings" && (options.method || "GET") === "GET"
        ? Promise.reject(new Error("offline"))
        : null
    ),
  });
  vm.runInContext("wireEvents();", app.sandbox);
  const toast = app.document.getElementById("toast");
  app.fireWin("focus");
  await flush();
  assert.equal(vm.runInContext("LANG", app.sandbox), "uk");
  assert.equal(toast.hidden, true);
  assert.equal(toast.textContent, "");
});

test("the menu footer language control still persists through PUT", async () => {
  const app = loadApp({ hint: "uk", settings: { language: "uk" } });
  vm.runInContext(`
    state.settings = {
      language: "uk", per_group_count: 3, compound_min: 1,
      rotation_window: 3, allowed_repeats: 2, max_level: "intermediate",
    };
    wireEvents();
  `, app.sandbox);

  app.langButtons[1].dispatch("click");
  await flush();
  let puts = app.calls.filter((c) => c.url === "/api/settings" && c.method === "PUT");
  assert.equal(puts.length, 1);
  assert.equal(JSON.parse(puts[0].body).language, "en");
  assert.equal(vm.runInContext("LANG", app.sandbox), "en");
  assert.equal(app.storage[LANG_KEY], "en");

  /* A later focus re-read observes the same stored value and does nothing. */
  app.fireWin("focus");
  await flush();
  assert.equal(app.calls.filter((c) => c.url === "/api/settings" && c.method === "GET").length, 1);
  assert.equal(app.calls.filter((c) => c.method === "PUT").length, 1);
  assert.equal(vm.runInContext("LANG", app.sandbox), "en");

  app.langButtons[0].dispatch("click");
  await flush();
  puts = app.calls.filter((c) => c.url === "/api/settings" && c.method === "PUT");
  assert.equal(puts.length, 2);
  assert.equal(JSON.parse(puts[1].body).language, "uk");
  assert.equal(vm.runInContext("LANG", app.sandbox), "uk");
});
