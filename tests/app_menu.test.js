/* App bottom-sheet menu contract (app-menu-sheet §2/§4.2).
 *
 * Runs the real `static/app.js` in a bare vm context with a stub DOM so the
 * open/close/subpage state, focus targets, body scroll lock, footer status,
 * dynamic hints, update-check branches, install action and local/Docker
 * visibility are exercised without a browser. The static markup contract is
 * pinned in `tests/test_app_menu.py`.
 *
 * Run: node --test tests/app_menu.test.js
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

const INITIAL_HIDDEN = new Set([
  "app-menu",
  "menu-panel-training",
  "menu-panel-ai",
  "menu-panel-backup",
  "menu-panel-about",
  "menu-row-ai",
  "menu-row-install",
  "ai-byok-card",
  "ai-byok-panel",
  "ai-byok-error",
  "backup-preview",
  "backup-error",
  "update-banner",
  "install-tip",
  "toast",
  "offline-splash",
]);

function makeNode(id, onFocus) {
  const attrs = {};
  const classes = new Set();
  const listeners = {};
  const node = {
    id,
    hidden: false,
    innerHTML: "",
    textContent: "",
    value: "",
    disabled: false,
    checked: false,
    dataset: {},
    style: {},
    files: [],
    focusCalls: 0,
    classList: {
      add(name) { classes.add(name); },
      remove(name) { classes.delete(name); },
      toggle(name, force) {
        const on = force === undefined ? !classes.has(name) : Boolean(force);
        if (on) classes.add(name);
        else classes.delete(name);
        return on;
      },
      contains(name) { return classes.has(name); },
    },
    setAttribute(name, value) { attrs[name] = String(value); },
    getAttribute(name) { return name in attrs ? attrs[name] : null; },
    addEventListener(name, fn) { (listeners[name] = listeners[name] || []).push(fn); },
    fire(name, event) {
      (listeners[name] || []).forEach((fn) => fn(event || { target: node }));
    },
    focus() {
      node.focusCalls += 1;
      if (onFocus) onFocus(node);
    },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    appendChild() {},
    remove() {},
    click() {},
    __listeners: listeners,
    __classes: classes,
    __attrs: attrs,
  };
  return node;
}

const flush = async (rounds = 8) => {
  for (let i = 0; i < rounds; i += 1) await new Promise((resolve) => setImmediate(resolve));
};

function loadApp(options = {}) {
  const opts = options || {};
  const els = {};
  let lastFocused = null;
  const byId = (id) => {
    if (!els[id]) {
      els[id] = makeNode(id, (node) => { lastFocused = node; });
      if (INITIAL_HIDDEN.has(id)) els[id].hidden = true;
      if (id === "app-menu-conn-label") els[id].textContent = "Онлайн";
      if (id === "menu-updates-hint") els[id].textContent = "Перевірити наявність нової версії";
    }
    return els[id];
  };
  const storage = {};
  if (opts.lang) storage[LANG_KEY] = opts.lang;

  const docListeners = {};
  const winListeners = {};
  const langButtons = [makeNode("lang-en", (n) => { lastFocused = n; }), makeNode("lang-uk", (n) => { lastFocused = n; })];
  langButtons[0].dataset.lang = "en";
  langButtons[1].dataset.lang = "uk";
  langButtons[1].setAttribute("aria-pressed", "true");
  langButtons[1].classList.add("is-active");

  const body = byId("body");
  const html = byId("html");
  const document = {
    title: "",
    hidden: false,
    readyState: "loading",
    documentElement: html,
    body,
    addEventListener(name, fn) { (docListeners[name] = docListeners[name] || []).push(fn); },
    querySelector(selector) {
      if (typeof selector !== "string" || selector[0] !== "#") return null;
      return byId(selector.slice(1));
    },
    querySelectorAll(selector) {
      if (selector === ".lang-toggle__btn") return langButtons;
      return [];
    },
    getElementById: (id) => byId(id),
    createElement: () => makeNode("", (n) => { lastFocused = n; }),
  };

  let reloadCalls = 0;
  const location = {
    href: "http://localhost/",
    origin: "http://localhost",
    pathname: "/",
    search: "",
    reload() { reloadCalls += 1; },
  };
  const media = opts.media || {};
  const window = {
    addEventListener(name, fn) { (winListeners[name] = winListeners[name] || []).push(fn); },
    removeEventListener() {},
    scrollY: 0,
    scrollTo() {},
    matchMedia: (query) => ({ matches: Boolean(media[query]), addEventListener() {} }),
    location,
    setInterval: () => 1,
    clearInterval() {},
    __GYM_RUNTIME__: opts.local ? "local" : undefined,
    __GYM_BUILD_VERSION__: opts.buildVersion !== undefined ? opts.buildVersion : "",
  };

  const swRegistrations = [];
  let registrationFactory = () => Promise.resolve(null);
  const navigator = {
    onLine: true,
    userAgent: "Mozilla/5.0 (X11; Linux x86_64) Chrome/120.0.0.0 Safari/537.36",
    languages: ["uk", "en"],
    language: "uk",
    standalone: false,
    serviceWorker: {
      register(url) {
        swRegistrations.push(String(url));
        return Promise.resolve();
      },
      addEventListener() {},
      getRegistration() { return registrationFactory(); },
    },
  };
  if (opts.noServiceWorker) delete navigator.serviceWorker;
  if (opts.standalone) navigator.standalone = true;

  const calls = [];
  const fetchStub = async (url, init = {}) => {
    const method = init.method || "GET";
    calls.push({ url: String(url), method, body: init.body || null, cache: init.cache || null });
    if (opts.fetchAnswer) {
      const answer = await opts.fetchAnswer(String(url), init, { sandbox });
      if (answer) return answer;
    }
    if (url === "/api/version") {
      return { ok: true, status: 200, json: async () => ({ version: "v0.1.62" }) };
    }
    if (url === "/api/settings" && method === "PUT") {
      const payload = JSON.parse(init.body || "{}");
      return { ok: true, status: 200, json: async () => Object.assign({}, opts.settings || {}, payload) };
    }
    if (url === "/api/settings") {
      return { ok: true, status: 200, json: async () => opts.settings || { language: "uk" } };
    }
    if (url === "/api/ai/status") {
      return { ok: true, status: 200, json: async () => ({ enabled: Boolean(opts.aiEnabled) }) };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  };

  const sandbox = {
    Draft,
    Timer,
    I18n,
    document,
    console: { log() {}, warn() {}, error() {} },
    window,
    navigator,
    localStorage: {
      getItem: (key) => (key in storage ? storage[key] : null),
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
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  sandbox.wireEvents();

  return {
    sandbox,
    els,
    byId,
    document,
    window,
    navigator,
    storage,
    calls,
    langButtons,
    swRegistrations,
    lastFocused: () => lastFocused,
    reloadCalls: () => reloadCalls,
    fireWin(name, event) { (winListeners[name] || []).forEach((fn) => fn(event || {})); },
    fireDoc(name, event) { (docListeners[name] || []).forEach((fn) => fn(event || {})); },
    setRegistration(factory) { registrationFactory = factory; },
  };
}

test("the menu opens inside the dialog with focus, aria-expanded and body lock, and closes by X, scrim and Escape", () => {
  const app = loadApp({ lang: "uk" });
  const trigger = app.byId("app-menu-btn");
  const menu = app.byId("app-menu");

  trigger.fire("click");
  assert.equal(menu.hidden, false);
  assert.equal(app.document.body.classList.contains("is-app-menu-open"), true);
  assert.equal(trigger.getAttribute("aria-expanded"), "true");
  assert.equal(app.lastFocused(), app.byId("app-menu-close"));
  assert.equal(app.byId("app-menu-main").hidden, false);
  for (const name of ["training", "ai", "backup", "about"]) {
    assert.equal(app.byId(`menu-panel-${name}`).hidden, true, name);
  }

  app.byId("app-menu-close").fire("click");
  assert.equal(menu.hidden, true);
  assert.equal(app.document.body.classList.contains("is-app-menu-open"), false);
  assert.equal(trigger.getAttribute("aria-expanded"), "false");
  assert.equal(app.lastFocused(), trigger);

  trigger.fire("click");
  app.byId("app-menu-scrim").fire("click");
  assert.equal(menu.hidden, true);
  assert.equal(app.lastFocused(), trigger);

  trigger.fire("click");
  app.fireDoc("keydown", { key: "Escape" });
  assert.equal(menu.hidden, true);
  assert.equal(app.document.body.classList.contains("is-app-menu-open"), false);
  assert.equal(app.lastFocused(), trigger);
});

test("a subpage row shows its panel, focuses Back, and Back returns focus to the originating row; closing resets to main", () => {
  const app = loadApp({ lang: "uk" });
  app.byId("app-menu-btn").fire("click");

  app.byId("menu-row-training").fire("click");
  assert.equal(app.byId("app-menu-main").hidden, true);
  assert.equal(app.byId("menu-panel-training").hidden, false);
  assert.equal(app.byId("menu-panel-ai").hidden, true);
  assert.equal(app.lastFocused(), app.byId("menu-back-training"));
  assert.equal(vm.runInContext("state.appMenu.panel", app.sandbox), "training");

  app.byId("menu-back-training").fire("click");
  assert.equal(app.byId("app-menu-main").hidden, false);
  assert.equal(app.byId("menu-panel-training").hidden, true);
  assert.equal(app.lastFocused(), app.byId("menu-row-training"));

  app.byId("menu-row-about").fire("click");
  assert.equal(app.byId("menu-panel-about").hidden, false);
  assert.equal(app.lastFocused(), app.byId("menu-back-about"));
  assert.equal(app.calls.length, 0, "opening About must not require a network request");
  app.byId("app-menu-close").fire("click");
  assert.equal(app.byId("menu-panel-about").hidden, true);
  assert.equal(app.byId("app-menu-main").hidden, false);

  /* Reopening always starts on the main list. */
  app.byId("app-menu-btn").fire("click");
  assert.equal(vm.runInContext("state.appMenu.panel", app.sandbox), "main");
  assert.equal(app.byId("app-menu-main").hidden, false);
});

test("opening and closing never touches a draft, session or running timers", () => {
  const app = loadApp({ lang: "uk" });
  vm.runInContext(`
    state.workout = { groups: [{ exercises: [{ id: 1, name: "Тяга" }] }], warnings: [] };
    state.session = { id: 9, exercises: [] };
    state.rest = { itemId: 21, endsAtMs: Date.now() + 60000, finished: false };
    state.workoutTimer = { startedAtMs: Date.now() - 1000, accumulatedMs: 0, paused: false };
  `, app.sandbox);
  const before = vm.runInContext(
    "({ workout: state.workout, session: state.session, rest: state.rest, timer: state.workoutTimer })",
    app.sandbox
  );
  app.byId("app-menu-btn").fire("click");
  app.byId("menu-row-training").fire("click");
  app.byId("menu-back-training").fire("click");
  app.byId("app-menu-close").fire("click");
  const after = vm.runInContext(
    "({ workout: state.workout, session: state.session, rest: state.rest, timer: state.workoutTimer })",
    app.sandbox
  );
  assert.equal(after.workout, before.workout);
  assert.equal(after.session, before.session);
  assert.equal(after.rest, before.rest);
  assert.equal(after.rest.endsAtMs, before.rest.endsAtMs);
  assert.equal(after.timer, before.timer);
  assert.equal(after.timer.startedAtMs, before.timer.startedAtMs);
});

test("footer status reflects online/offline events, the update hint, and language switches", () => {
  const app = loadApp({ lang: "uk" });
  const conn = app.byId("app-menu-conn");
  const label = app.byId("app-menu-conn-label");
  const hint = app.byId("menu-updates-hint");

  vm.runInContext("updateMenuConnection()", app.sandbox);
  assert.equal(conn.classList.contains("app-menu__conn--offline"), false);
  assert.equal(label.textContent, "Онлайн");
  assert.equal(hint.textContent, "Перевірити наявність нової версії");

  app.navigator.onLine = false;
  app.fireWin("offline");
  assert.equal(conn.classList.contains("app-menu__conn--offline"), true);
  assert.equal(label.textContent, "Офлайн");
  assert.equal(hint.textContent, "Потрібне підключення до мережі");

  app.navigator.onLine = true;
  app.fireWin("online");
  assert.equal(conn.classList.contains("app-menu__conn--offline"), false);
  assert.equal(label.textContent, "Онлайн");
  assert.equal(hint.textContent, "Перевірити наявність нової версії");

  vm.runInContext('applyLanguage("en", { persist: false })', app.sandbox);
  assert.equal(label.textContent, "Online");
  assert.equal(hint.textContent, "Check for a new version");

  app.navigator.onLine = false;
  vm.runInContext('applyLanguage("uk", { persist: false })', app.sandbox);
  assert.equal(label.textContent, "Офлайн");
  assert.equal(conn.classList.contains("app-menu__conn--offline"), true);
});

test("training hint refreshes from active settings after load, save and language switch", async () => {
  const app = loadApp({
    lang: "uk",
    settings: {
      language: "uk",
      per_group_count: 4,
      compound_min: 1,
      rotation_window: 3,
      allowed_repeats: 2,
      max_level: "beginner",
    },
  });
  await vm.runInContext("loadSettings()", app.sandbox);
  assert.equal(app.byId("menu-training-hint").textContent, "Початківець · 4 вправи");

  app.byId("set-max-level").value = "expert";
  app.byId("set-count").value = "3";
  app.byId("set-compound-min").value = "1";
  app.byId("set-rotation").value = "3";
  app.byId("set-repeats").value = "2";
  await vm.runInContext("saveSettings()", app.sandbox);
  assert.equal(app.byId("menu-training-hint").textContent, "Досвідчений · 3 вправи");

  vm.runInContext('applyLanguage("en", { persist: false })', app.sandbox);
  assert.equal(app.byId("menu-training-hint").textContent, "Expert · 3 exercises");
});

test("AI row and card stay hidden in Docker and show in local mode while the install row follows standalone mode", async () => {
  const docker = loadApp({ lang: "en", local: false });
  await docker.sandbox.initLocalByok();
  docker.sandbox.syncAppMenuRows();
  assert.equal(docker.byId("ai-byok-card").hidden, true);
  assert.equal(docker.byId("menu-row-ai").hidden, true);
  assert.equal(docker.byId("menu-row-install").hidden, true);

  const local = loadApp({ lang: "en", local: true, aiEnabled: true });
  await local.sandbox.initLocalByok();
  local.sandbox.syncAppMenuRows();
  local.sandbox.loadAiStatus && await local.sandbox.loadAiStatus();
  assert.equal(local.byId("ai-byok-card").hidden, false);
  assert.equal(local.byId("menu-row-ai").hidden, false);
  assert.equal(local.byId("menu-row-install").hidden, false);
  assert.equal(local.byId("menu-ai-hint").textContent, "Enabled · your own API key");
  vm.runInContext("state.ai.enabled = false; updateMenuSummaries();", local.sandbox);
  assert.equal(local.byId("menu-ai-hint").textContent, "Disabled · your own API key");

  local.navigator.standalone = true;
  local.sandbox.syncAppMenuRows();
  assert.equal(local.byId("menu-row-install").hidden, true);
});

async function bootedApp(options = {}) {
  const opts = { ...options };
  const app = loadApp(opts);
  await vm.runInContext("loadVersion()", app.sandbox);
  return { app, opts };
}

function versionFetch(version) {
  return async (url) => {
    if (url === "/api/version") {
      return { ok: true, status: 200, json: async () => ({ version }) };
    }
    return null;
  };
}

test("check for updates offline reports menu.updateOffline without fetching /api/version", async () => {
  const app = loadApp({ lang: "uk" });
  app.navigator.onLine = false;
  app.byId("menu-row-updates").fire("click");
  await flush();
  assert.equal(app.byId("toast").textContent, "Немає мережі — підключіться, щоб перевірити оновлення");
  assert.equal(app.byId("update-banner").hidden, true);
  assert.equal(app.reloadCalls(), 0);
  assert.equal(app.calls.some((call) => call.url === "/api/version"), false);
});

test("check for updates reveals the banner when the server version differs from the running build version", async () => {
  const { app, opts } = await bootedApp({ lang: "en", buildVersion: "v0.1.62" });
  assert.equal(vm.runInContext("state.version", app.sandbox), "v0.1.62");
  let registrationCalls = 0;
  app.setRegistration(async () => {
    registrationCalls += 1;
    return { update: async () => ({ waiting: null, installing: null }) };
  });
  opts.fetchAnswer = versionFetch("v0.1.64");
  app.byId("menu-row-updates").fire("click");
  await flush();
  assert.equal(app.byId("toast").textContent, "A new version is available");
  assert.equal(app.byId("update-banner").hidden, false);
  assert.equal(registrationCalls, 0);
  assert.equal(app.reloadCalls(), 0);
  const versionCalls = app.calls.filter((call) => call.url === "/api/version");
  assert.equal(versionCalls.length, 2);
  assert.equal(versionCalls[versionCalls.length - 1].cache, "no-store");
});

test("check for updates reports latest when the server version matches the running build version", async () => {
  const { app } = await bootedApp({ lang: "en", buildVersion: "v0.1.62" });
  let registrationCalls = 0;
  app.setRegistration(async () => {
    registrationCalls += 1;
    return { update: async () => ({ waiting: null, installing: null }) };
  });
  app.byId("menu-row-updates").fire("click");
  await flush();
  assert.equal(app.byId("toast").textContent, "You are on the latest version");
  assert.equal(app.byId("update-banner").hidden, true);
  assert.equal(registrationCalls, 0);
  assert.equal(app.reloadCalls(), 0);
  const versionCalls = app.calls.filter((call) => call.url === "/api/version");
  assert.equal(versionCalls.length, 2);
  assert.equal(versionCalls[versionCalls.length - 1].cache, "no-store");
});

test("check for updates reports available without a service-worker registration when the server version differs", async () => {
  const { app, opts } = await bootedApp({ lang: "en", buildVersion: "v0.1.62" });
  app.setRegistration(async () => null);
  opts.fetchAnswer = versionFetch("v0.1.64");
  app.byId("menu-row-updates").fire("click");
  await flush();
  assert.equal(app.byId("toast").textContent, "A new version is available");
  assert.equal(app.byId("update-banner").hidden, false);
  assert.equal(app.reloadCalls(), 0);
});

test("check for updates reports latest without a service-worker registration when the server version matches", async () => {
  const { app } = await bootedApp({ lang: "en", buildVersion: "v0.1.62" });
  app.setRegistration(async () => null);
  app.byId("menu-row-updates").fire("click");
  await flush();
  assert.equal(app.byId("toast").textContent, "You are on the latest version");
  assert.equal(app.byId("update-banner").hidden, true);
  assert.equal(app.reloadCalls(), 0);
});

test("check for updates works when navigator.serviceWorker is missing", async () => {
  const { app, opts } = await bootedApp({ lang: "en", noServiceWorker: true, buildVersion: "v0.1.62" });
  opts.fetchAnswer = versionFetch("v0.1.64");
  app.byId("menu-row-updates").fire("click");
  await flush();
  assert.equal(app.byId("toast").textContent, "A new version is available");
  assert.equal(app.byId("update-banner").hidden, false);
  assert.equal(app.reloadCalls(), 0);
});

test("check for updates reports unavailable when the /api/version fetch fails", async () => {
  const { app, opts } = await bootedApp({ lang: "en", buildVersion: "v0.1.62" });
  app.setRegistration(async () => ({ update: async () => ({ waiting: null, installing: null }) }));
  opts.fetchAnswer = async (url) => {
    if (url === "/api/version") {
      return { ok: false, status: 500, statusText: "Error", json: async () => ({}) };
    }
    return null;
  };
  app.byId("menu-row-updates").fire("click");
  await flush();
  assert.equal(app.byId("toast").textContent, "Could not check for updates");
  assert.equal(app.byId("update-banner").hidden, true);
  assert.equal(app.reloadCalls(), 0);
});

test("versions equal keeps the banner hidden regardless of registration waiting or installing state", async () => {
  const waiting = await bootedApp({ lang: "en", buildVersion: "v0.1.62" });
  let waitingUpdates = 0;
  waiting.app.setRegistration(async () => ({
    waiting: true,
    update: async () => { waitingUpdates += 1; return { waiting: true }; },
  }));
  waiting.app.byId("menu-row-updates").fire("click");
  await flush();
  assert.equal(waiting.app.byId("update-banner").hidden, true);
  assert.equal(waiting.app.byId("toast").textContent, "You are on the latest version");
  assert.equal(waitingUpdates, 0);
  assert.equal(waiting.app.reloadCalls(), 0);

  /* Available: installing worker is no longer a banner trigger either. */
  const installing = await bootedApp({ lang: "en", buildVersion: "v0.1.62" });
  let installingUpdates = 0;
  installing.app.setRegistration(async () => ({
    installing: true,
    update: async () => { installingUpdates += 1; return undefined; },
  }));
  installing.app.byId("menu-row-updates").fire("click");
  await flush();
  assert.equal(installing.app.byId("update-banner").hidden, true);
  assert.equal(installing.app.byId("toast").textContent, "You are on the latest version");
  assert.equal(installingUpdates, 0);
  assert.equal(installing.app.reloadCalls(), 0);

  /* A failing registration update cannot turn an equal version into an error
   * or an available prompt: the menu check never asks the registration. */
  const failing = await bootedApp({ lang: "en", buildVersion: "v0.1.62" });
  let failingRegistrationCalls = 0;
  failing.app.setRegistration(async () => {
    failingRegistrationCalls += 1;
    return { update: async () => { throw new Error("network down"); } };
  });
  failing.app.byId("menu-row-updates").fire("click");
  await flush();
  assert.equal(failing.app.byId("toast").textContent, "You are on the latest version");
  assert.equal(failing.app.byId("update-banner").hidden, true);
  assert.equal(failingRegistrationCalls, 0);
  assert.equal(failing.app.reloadCalls(), 0);
});

test("install row invokes a captured beforeinstallprompt or reveals the existing install tip", async () => {
  const app = loadApp({ lang: "uk", local: true });
  await app.sandbox.initLocalByok();
  app.sandbox.syncAppMenuRows();
  assert.equal(app.byId("menu-row-install").hidden, false);
  assert.equal(app.byId("install-tip").hidden, true);

  let preventDefaultCalls = 0;
  let promptCalls = 0;
  app.fireWin("beforeinstallprompt", {
    preventDefault() { preventDefaultCalls += 1; },
    prompt() { promptCalls += 1; return Promise.resolve(); },
  });
  assert.equal(preventDefaultCalls, 1);
  app.byId("menu-row-install").fire("click");
  await flush();
  assert.equal(promptCalls, 1);
  assert.equal(app.byId("install-tip").hidden, true);

  /* No deferred prompt now: the existing install tip is revealed instead. */
  app.byId("menu-row-install").fire("click");
  await flush();
  assert.equal(app.byId("install-tip").hidden, false);
  assert.equal(app.byId("install-tip-text").textContent, I18n.t("uk", "install.tip"));
});

test("footer renders the running shell build version while state.version tracks the server answer", async () => {
  const app = loadApp({ lang: "uk", buildVersion: "v0.1.62" });
  await vm.runInContext("loadVersion()", app.sandbox);
  assert.equal(app.byId("app-version").textContent, "v0.1.62");
  assert.equal(vm.runInContext("state.version", app.sandbox), "v0.1.62");
  assert.equal(vm.runInContext("state.latestVersion", app.sandbox), "v0.1.62");
  assert.equal(app.byId("update-banner").hidden, true);

  /* Equal versions never show the prompt, even after a server-bearing check. */
  const stale = loadApp({ lang: "uk", buildVersion: "v0.1.61" });
  await vm.runInContext("loadVersion()", stale.sandbox);
  assert.equal(stale.byId("app-version").textContent, "v0.1.61");
  assert.equal(vm.runInContext("state.version", stale.sandbox), "v0.1.62");
  assert.equal(stale.byId("update-banner").hidden, false);
});

test("empty build placeholder falls back to /api/version and never shows a mismatch banner", async () => {
  const app = loadApp({ lang: "uk" });
  await vm.runInContext("loadVersion()", app.sandbox);
  assert.equal(app.byId("app-version").textContent, "v0.1.62");
  assert.equal(vm.runInContext("state.version", app.sandbox), "v0.1.62");
  assert.equal(app.byId("update-banner").hidden, true);

  const moved = loadApp({ lang: "uk", fetchAnswer: versionFetch("v0.1.64") });
  await vm.runInContext("loadVersion()", moved.sandbox);
  assert.equal(moved.byId("app-version").textContent, "v0.1.64");
  assert.equal(moved.byId("update-banner").hidden, true);
});

test("failing version fetch keeps the shell build version offline and stays empty for the placeholder", async () => {
  const failing = loadApp({
    lang: "uk",
    buildVersion: "v0.1.62",
    fetchAnswer: (url) => (url === "/api/version"
      ? Promise.resolve({ ok: false, status: 500, statusText: "Error", json: async () => ({}) })
      : null),
  });
  await vm.runInContext("loadVersion()", failing.sandbox);
  assert.equal(failing.byId("app-version").textContent, "v0.1.62");
  assert.equal(vm.runInContext("state.version", failing.sandbox), null);
  assert.equal(vm.runInContext("state.latestVersion", failing.sandbox), null);
  assert.equal(failing.byId("update-banner").hidden, true);

  const placeholderFailing = loadApp({
    lang: "uk",
    fetchAnswer: (url) => (url === "/api/version"
      ? Promise.resolve({ ok: false, status: 500, statusText: "Error", json: async () => ({}) })
      : null),
  });
  await vm.runInContext("loadVersion()", placeholderFailing.sandbox);
  assert.equal(placeholderFailing.byId("app-version").textContent, "");
  assert.equal(vm.runInContext("state.version", placeholderFailing.sandbox), null);
  assert.equal(placeholderFailing.byId("update-banner").hidden, true);
});

test("stale shell build version shows the banner when the menu check sees a newer server release", async () => {
  const { app, opts } = await bootedApp({
    lang: "en",
    buildVersion: "v0.1.61",
    fetchAnswer: versionFetch("v0.1.61"),
  });
  assert.equal(app.byId("app-version").textContent, "v0.1.61");
  assert.equal(app.byId("update-banner").hidden, true);
  opts.fetchAnswer = versionFetch("v0.1.62");
  app.byId("menu-row-updates").fire("click");
  await flush();
  assert.equal(app.byId("toast").textContent, "A new version is available");
  assert.equal(app.byId("update-banner").hidden, false);
  assert.equal(app.byId("app-version").textContent, "v0.1.61");
  assert.equal(app.reloadCalls(), 0);
});

test("missing footer element never aborts boot version tracking or the banner check", async () => {
  const missing = loadApp({ lang: "uk", buildVersion: "v0.1.62" });
  const originalQuery = missing.document.querySelector;
  missing.document.querySelector = (selector) => (selector === "#app-version" ? null : originalQuery(selector));
  await vm.runInContext("loadVersion()", missing.sandbox);
  assert.equal(vm.runInContext("state.version", missing.sandbox), "v0.1.62");
  assert.equal(vm.runInContext("state.latestVersion", missing.sandbox), "v0.1.62");
  assert.equal(missing.byId("update-banner").hidden, true);
});
