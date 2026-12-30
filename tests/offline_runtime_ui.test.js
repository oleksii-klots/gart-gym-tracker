/* Local-runtime shell UI contracts (offline-browser-runtime §3 + §5.2).
 *
 * Runs the real `static/app.js` in a bare vm context with a stub DOM, a
 * recording localStorage and a stub `window.GymLocalRuntime`, so the local-only
 * gating, splash lifecycle, install-tip dismissal, BYOK persistence and
 * worker sync are exercised end to end without a browser or Pyodide download.
 *
 * Run one case:   node tests/offline_runtime_ui.test.js <case>
 * Run all cases:  node tests/offline_runtime_ui.test.js
 *
 * `tests/test_offline_runtime_ui.py` runs each case from a pytest test named
 * after the contract, so a failure names the rule that broke.
 */
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const APP_SOURCE = fs.readFileSync(path.join(ROOT, "static", "app.js"), "utf8");
const LOCAL_RUNTIME_SOURCE = fs.readFileSync(path.join(ROOT, "static", "local-runtime.js"), "utf8");
const Draft = require(path.join(ROOT, "static", "draft.js"));
const Timer = require(path.join(ROOT, "static", "timer.js"));
const I18n = require(path.join(ROOT, "static", "i18n.js"));
const Runtime = require(path.join(ROOT, "static", "local-runtime.js"));

function stubNode(id) {
  const attributes = {};
  const classes = new Set();
  const listeners = {};
  const node = {
    id,
    hidden: true,
    innerHTML: "",
    textContent: "",
    value: "",
    disabled: false,
    dataset: {},
    style: {},
    setAttribute(name, value) { attributes[name] = String(value); },
    getAttribute(name) { return name in attributes ? attributes[name] : null; },
    classList: {
      add: (name) => { classes.add(name); },
      remove: (name) => { classes.delete(name); },
      toggle: (name, force) => {
        const on = force === undefined ? !classes.has(name) : Boolean(force);
        if (on) classes.add(name); else classes.delete(name);
        return on;
      },
      contains: (name) => classes.has(name),
    },
    addEventListener(name, fn) { (listeners[name] = listeners[name] || []).push(fn); },
    appendChild() {},
    querySelector: () => null,
    querySelectorAll: () => [],
    focus() {},
    __attributes: attributes,
    __classes: classes,
    __listeners: listeners,
    fire(name, event) {
      (listeners[name] || []).forEach((fn) => fn(event || { target: node }));
    },
  };
  return node;
}

function makeStorage(initial) {
  const data = Object.assign({}, initial || {});
  Object.defineProperties(data, {
    getItem: { value: (key) => (key in data ? data[key] : null) },
    setItem: { value: (key, value) => { data[key] = String(value); } },
    removeItem: { value: (key) => { delete data[key]; } },
    key: { value: (index) => Object.keys(data)[index] ?? null },
    length: { get: () => Object.keys(data).length },
  });
  return data;
}

function makeResponse(spec) {
  return {
    ok: spec.ok !== false,
    status: spec.status || 200,
    statusText: spec.statusText || "OK",
    headers: { get: () => null },
    json: async () => spec.json,
  };
}

const IPHONE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1";
const ANDROID_UA = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36";
const DESKTOP_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36";

function loadApp(options) {
  const opts = options || {};
  const noop = () => {};
  const docListeners = {};
  const winListeners = {};
  const nodes = {};
  const byId = (id) => {
    if (!nodes[id]) nodes[id] = stubNode(id);
    return nodes[id];
  };
  const document = {
    addEventListener: (name, fn) => {
      (docListeners[name] = docListeners[name] || []).push(fn);
    },
    querySelector: (selector) => {
      if (typeof selector !== "string" || selector[0] !== "#") return null;
      return byId(selector.slice(1));
    },
    querySelectorAll: () => [],
    getElementById: (id) => byId(id),
    createElement: () => stubNode(""),
    documentElement: stubNode("html"),
    body: stubNode("body"),
    readyState: "loading",
    title: "",
  };

  const fetchCalls = [];
  const fetchStub = (url) => {
    fetchCalls.push(String(url));
    if (String(url) === "/api/version" && (opts.apiVersion !== undefined || opts.versionError)) {
      if (opts.versionError) return Promise.reject(new Error(opts.versionError));
      return Promise.resolve(makeResponse({ json: { version: opts.apiVersion } }));
    }
    throw new Error("unexpected fetch in this case: " + url);
  };

  const runtimeCalls = [];
  const setAiConfigCalls = [];
  const progressListeners = [];
  const requestQueue = (opts.responses || []).slice();
  let resolveReady;
  let rejectReady;
  const ready = new Promise((resolve, reject) => {
    resolveReady = resolve;
    rejectReady = reject;
  });
  ready.catch(() => { /* the app attaches its own handler */ });

  const runtime = {
    ready,
    onProgress(listener) {
      progressListeners.push(listener);
      return () => {
        const index = progressListeners.indexOf(listener);
        if (index !== -1) progressListeners.splice(index, 1);
      };
    },
    request(url, init) {
      runtimeCalls.push({ url: String(url), options: init || {} });
      if (String(url) === "/api/version" && (opts.apiVersion !== undefined || opts.versionError)) {
        if (opts.versionError) return Promise.reject(new Error(opts.versionError));
        return Promise.resolve(makeResponse({ json: { version: opts.apiVersion } }));
      }
      const spec = requestQueue.shift();
      if (!spec) throw new Error("unexpected local runtime request: " + url);
      return Promise.resolve(makeResponse(spec));
    },
    async setAiConfig(config) {
      setAiConfigCalls.push(config);
      if (opts.aiConfigError) throw new Error(opts.aiConfigError);
    },
  };

  const consoleLines = [];
  const recordingConsole = {
    log: (...args) => consoleLines.push(["log", args]),
    warn: (...args) => consoleLines.push(["warn", args]),
    error: (...args) => consoleLines.push(["error", args]),
  };

  const reloadCalls = [];
  const location = {
    href: "http://localhost/app/",
    origin: "http://localhost",
    pathname: "/app/",
    search: opts.search || "",
    reload: () => { reloadCalls.push(1); },
  };
  const media = opts.media || {};
  const windowStub = {
    addEventListener: (name, fn) => {
      (winListeners[name] = winListeners[name] || []).push(fn);
    },
    removeEventListener: noop,
    scrollY: 0,
    scrollTo: noop,
    matchMedia: (query) => ({ matches: Boolean(media[query]), addEventListener: noop }),
    location,
    setInterval,
    clearInterval,
    __GYM_RUNTIME__: opts.local ? "local" : undefined,
    __GYM_BUILD_VERSION__: opts.buildVersion !== undefined ? opts.buildVersion : "",
  };
  if (opts.local && !opts.noRuntime) windowStub.GymLocalRuntime = runtime;
  if (opts.helpers) windowStub.GymLocalRuntimeHelpers = opts.helpers;

  const swRegistrations = [];
  const swListeners = {};
  const swCalls = { getRegistration: 0, update: 0 };
  const serviceWorkerStub = {
    register: (url) => {
      swRegistrations.push(String(url));
      return Promise.resolve();
    },
    addEventListener: (name, fn) => {
      (swListeners[name] = swListeners[name] || []).push(fn);
    },
  };
  if (!opts.omitGetRegistration) {
    serviceWorkerStub.getRegistration = () => {
      swCalls.getRegistration += 1;
      if (opts.getRegistrationError) {
        return Promise.reject(new Error(opts.getRegistrationError));
      }
      if (opts.getRegistrationNull) return Promise.resolve(null);
      if (opts.omitUpdate) return Promise.resolve({});
      return Promise.resolve({
        update: () => {
          swCalls.update += 1;
          if (opts.updateError) return Promise.reject(new Error(opts.updateError));
          return Promise.resolve({});
        },
      });
    };
  }
  const navigatorStub = {
    onLine: true,
    userAgent: opts.userAgent || DESKTOP_UA,
    maxTouchPoints: opts.maxTouchPoints || 0,
    standalone: opts.navigatorStandalone === true,
  };
  if (!opts.noServiceWorker) navigatorStub.serviceWorker = serviceWorkerStub;
  if (opts.languages) {
    navigatorStub.languages = opts.languages.slice();
    navigatorStub.language = opts.language || opts.languages[0] || "";
  } else if (opts.language) {
    navigatorStub.language = opts.language;
  }

  const storage = makeStorage(opts.storage);
  const clock = { now: opts.now != null ? opts.now : 1700000000000 };
  class FakeDate extends Date {
    constructor(...args) {
      if (args.length === 0) super(clock.now);
      else super(...args);
    }
    static now() { return clock.now; }
  }
  const shortTimer = (fn) => {
    const handle = setTimeout(fn, 1);
    if (handle.unref) handle.unref();
    return handle;
  };

  const sandbox = {
    Draft,
    Timer,
    I18n,
    document,
    console: recordingConsole,
    window: windowStub,
    navigator: navigatorStub,
    localStorage: storage,
    location,
    Date: FakeDate,
    fetch: fetchStub,
    setTimeout: shortTimer,
    clearTimeout,
    setInterval,
    clearInterval,
    alert: noop,
    confirm: () => false,
    URL: { createObjectURL: () => "blob:x", revokeObjectURL: noop },
    URLSearchParams,
    Intl,
    AbortController,
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  sandbox.wireEvents();
  sandbox.__byId = byId;
  sandbox.__storage = storage;
  sandbox.__fetchCalls = fetchCalls;
  sandbox.__runtimeCalls = runtimeCalls;
  sandbox.__setAiConfigCalls = setAiConfigCalls;
  sandbox.__consoleLines = consoleLines;
  sandbox.__swRegistrations = swRegistrations;
  sandbox.__swCalls = swCalls;
  sandbox.__setBuildVersion = (value) => { windowStub.__GYM_BUILD_VERSION__ = value; };
  sandbox.__clock = clock;
  sandbox.__advanceClock = (ms) => { clock.now += ms; };
  sandbox.__reloadCalls = reloadCalls;
  sandbox.__fireSw = (name, event) => {
    (swListeners[name] || []).forEach((fn) => fn(event || {}));
  };
  sandbox.__fireDoc = (name) => {
    (docListeners[name] || []).forEach((fn) => fn({ type: name }));
  };
  sandbox.__fireWindow = (name) => {
    (winListeners[name] || []).forEach((fn) => fn({ type: name }));
  };
  sandbox.__emitProgress = (detail) => {
    progressListeners.slice().forEach((listener) => listener(detail));
  };
  sandbox.__resolveReady = (value) => resolveReady(value || {});
  sandbox.__rejectReady = (error) => rejectReady(error);
  return sandbox;
}

const flush = async (rounds) => {
  for (let i = 0; i < (rounds || 16); i += 1) await new Promise((resolve) => setImmediate(resolve));
};

function fillAi(app, config) {
  if (config.provider !== undefined) app.__byId("ai-provider").value = config.provider;
  if (config.base_url !== undefined) app.__byId("ai-base-url").value = config.base_url;
  if (config.model !== undefined) app.__byId("ai-model").value = config.model;
  if (config.api_key !== undefined) app.__byId("ai-api-key").value = config.api_key;
}

const COMPLETE_CONFIG = {
  provider: "OpenAI",
  base_url: "https://api.openai.com/v1",
  model: "gpt-4o-mini",
  api_key: "sk-secret-test-key-123",
};

/* Run the real local-runtime.js main-thread module in a vm sandbox so the
 * boot-time version guard and worker start order are exercised end to end. */
function loadLocalRuntime(options) {
  const opts = options || {};
  const workers = [];
  function FakeWorker(url) {
    workers.push({ url: String(url) });
    this.onmessage = null;
    this.onerror = null;
    this.postMessage = () => {};
  }
  const deletedCaches = [];
  let cacheKeys = (opts.cacheKeys || []).slice();
  const cacheStorage = {
    keys: async () => cacheKeys.slice(),
    delete: async (key) => {
      deletedCaches.push(key);
      cacheKeys = cacheKeys.filter((item) => item !== key);
      return true;
    },
  };
  const sessionStorage = makeStorage(opts.sessionStorage);
  const reloadCalls = [];
  const location = {
    href: "http://localhost/app/",
    origin: "http://localhost",
    pathname: "/app/",
    search: "",
    reload: () => { reloadCalls.push(1); },
  };
  const fetchCalls = [];
  const fetchStub = (url, init) => {
    fetchCalls.push({ url: String(url), options: init || {} });
    if (opts.fetchRejects) return Promise.reject(new Error("offline"));
    if (opts.fetchStatus) return Promise.resolve({ ok: false, status: opts.fetchStatus, json: async () => ({}) });
    if (opts.badJson) {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => { throw new SyntaxError("manifest is not JSON"); },
      });
    }
    return Promise.resolve({
      ok: true,
      status: 200,
      json: async () => ({ version: opts.nonStringVersion ? 42 : opts.manifestVersion }),
    });
  };
  const updateCalls = [];
  const serviceWorker = {
    getRegistration: () => Promise.resolve({
      update: () => { updateCalls.push(1); return Promise.resolve(); },
    }),
  };
  const windowStub = {
    __GYM_RUNTIME__: "local",
    location,
    GYM_VERSION: "gymVersion" in opts ? opts.gymVersion : "v0.1.57",
    addEventListener: () => {},
    removeEventListener: () => {},
  };
  if (!opts.noSessionStorage) windowStub.sessionStorage = sessionStorage;
  if ("inlineGuardReloading" in opts) {
    windowStub.__GYM_VERSION_GUARD__ = Promise.resolve(Boolean(opts.inlineGuardReloading));
  }
  const documentStub = {
    currentScript: { src: "http://localhost/app/static/local-runtime.js" },
    addEventListener: () => {},
    querySelector: () => null,
    querySelectorAll: () => [],
    documentElement: stubNode("html"),
    body: stubNode("body"),
  };
  const navigatorStub = { language: "en", languages: ["en"] };
  if (!opts.noServiceWorker) navigatorStub.serviceWorker = serviceWorker;
  const sandbox = {
    window: windowStub,
    document: documentStub,
    navigator: navigatorStub,
    location,
    fetch: fetchStub,
    URL,
    URLSearchParams,
    TextEncoder,
    Promise,
    console,
    Worker: FakeWorker,
  };
  if (!opts.noCaches) sandbox.caches = cacheStorage;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(LOCAL_RUNTIME_SOURCE, sandbox, { filename: "static/local-runtime.js" });
  return {
    workers,
    deletedCaches,
    remainingCaches: () => cacheKeys.slice(),
    sessionStorage,
    reloadCalls,
    fetchCalls,
    updateCalls,
  };
}

async function settleRuntime(runtime) {
  for (let i = 0; i < 60; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
    if (runtime.reloadCalls.length || runtime.workers.length) {
      for (let j = 0; j < 4; j += 1) await new Promise((resolve) => setImmediate(resolve));
      return;
    }
  }
}

/* Run the inline version bootstrap emitted into the generated /app/index.html
 * with a fetch/caches/SW sandbox. Simulates the old cache-first worker serving
 * a stale runtime manifest alongside the fresh HTML. */
function runInlineGuardScript(html, options) {
  const opts = options || {};
  const scripts = [];
  const scriptRe = /<script>([\s\S]*?)<\/script>/g;
  let match;
  while ((match = scriptRe.exec(html)) !== null) scripts.push(match[1]);
  const guardScript = scripts.find((source) => source.indexOf("__GYM_VERSION_GUARD__") !== -1);
  const versionMatch = html.match(/window\.GYM_VERSION = ("(?:[^"\\]|\\.)*")/);
  const bakedVersion = versionMatch ? JSON.parse(versionMatch[1]) : null;
  const deletedCaches = [];
  let cacheKeys = (opts.cacheKeys || []).slice();
  const cacheStorage = {
    keys: async () => cacheKeys.slice(),
    delete: async (key) => {
      deletedCaches.push(key);
      cacheKeys = cacheKeys.filter((item) => item !== key);
      return true;
    },
  };
  const fetchCalls = [];
  const fetchStub = (url, init) => {
    fetchCalls.push({ url: String(url), options: init || {} });
    if (opts.fetchRejects) return Promise.reject(new Error("offline"));
    if (opts.fetchStatus) return Promise.resolve({ ok: false, status: opts.fetchStatus, json: async () => ({}) });
    return Promise.resolve({
      ok: true,
      status: 200,
      json: async () => ({ version: opts.manifestVersion }),
    });
  };
  const updateCalls = [];
  const reloadCalls = [];
  const location = { reload: () => { reloadCalls.push(1); } };
  const storage = opts.storage || makeStorage({});
  const windowStub = { GYM_VERSION: bakedVersion, location, sessionStorage: storage };
  const sandbox = {
    window: windowStub,
    location,
    navigator: {
      serviceWorker: {
        getRegistration: () => Promise.resolve({
          update: () => { updateCalls.push(1); return Promise.resolve(); },
        }),
      },
    },
    fetch: fetchStub,
    Promise,
    console,
    URL,
  };
  if (!opts.noCaches) sandbox.caches = cacheStorage;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  if (guardScript) vm.runInContext(guardScript, sandbox, { filename: "generated-inline-guard" });
  return {
    guardPresent: Boolean(guardScript),
    promise: guardScript && windowStub.__GYM_VERSION_GUARD__,
    bakedVersion,
    deletedCaches,
    remainingCaches: () => cacheKeys.slice(),
    fetchCalls,
    updateCalls,
    reloadCalls,
    storage,
  };
}

const CASES = {
  /* Docker mode: splash, install tip and BYOK card stay hidden; no runtime is
   * present and nothing is written to localStorage. */
  async dockerKeepsLocalShellHidden() {
    const app = loadApp({ local: false, storage: { "gymTracker.lang": "en" } });
    const before = {
      splashHidden: app.__byId("offline-splash").hidden,
      installHidden: app.__byId("install-tip").hidden,
      aiCardHidden: app.__byId("ai-byok-card").hidden,
      hasRuntime: Boolean(app.window && app.window.GymLocalRuntime),
    };
    app.renderInstallTip();
    await app.initLocalByok();
    app.__byId("btn-ai-toggle").fire("click");
    app.__byId("btn-ai-save").fire("click");
    await flush();
    return {
      before,
      splashHidden: app.__byId("offline-splash").hidden,
      installHidden: app.__byId("install-tip").hidden,
      aiCardHidden: app.__byId("ai-byok-card").hidden,
      aiPanelHidden: app.__byId("ai-byok-panel").hidden,
      aiExpanded: app.__byId("btn-ai-toggle").getAttribute("aria-expanded"),
      storage: Object.assign({}, app.__storage),
      fetchCalls: app.__fetchCalls,
    };
  },

  /* Local mode: splash is revealed before boot, advances percentage across
   * phases with calm non-technical copy, and hides on ready. */
  async splashFollowsProgressAndHidesOnReady() {
    const app = loadApp({ local: true, storage: { "gymTracker.lang": "en" } });
    const splash = app.__byId("offline-splash");
    const status = app.__byId("offline-splash-status");
    const pct = app.__byId("offline-splash-pct");
    const initial = { hidden: splash.hidden, text: status.textContent, pct: pct.textContent };
    app.__emitProgress({ phase: "loading-runtime" });
    const runtime = { text: status.textContent, pct: pct.textContent };
    app.__emitProgress({ phase: "loading-packages" });
    const packages = { text: status.textContent, pct: pct.textContent };
    app.__emitProgress({ phase: "loading-backend" });
    const backend = { text: status.textContent, pct: pct.textContent };
    app.__emitProgress({ phase: "restoring-database" });
    const db = { text: status.textContent, pct: pct.textContent };
    app.__emitProgress({ phase: "ready" });
    return {
      initial,
      runtime,
      packages,
      backend,
      db,
      pctAfterReady: pct.textContent,
      hiddenAfterReady: splash.hidden,
    };
  },

  /* Local mode in Ukrainian: splash status text comes from the uk dictionary. */
  async splashIsLocalizedInUkrainian() {
    const app = loadApp({ local: true, storage: { "gymTracker.lang": "uk" } });
    const status = app.__byId("offline-splash-status");
    const pct = app.__byId("offline-splash-pct");
    const initial = status.textContent;
    app.__emitProgress({ phase: "loading-runtime" });
    const runtimeText = status.textContent;
    const runtimePct = pct.textContent;
    app.__emitProgress({ phase: "ready" });
    return { initial, runtimeText, runtimePct, hiddenAfterReady: app.__byId("offline-splash").hidden };
  },

  /* Splash first paint resolves the same first-visit language rule before the
   * worker delivers /api/settings: stored hint > ?lang= > browser locale > en. */
  async splashResolvesFirstVisitLanguage() {
    const localized = (opts) => {
      const app = loadApp(Object.assign({ local: true, storage: {}, helpers: Runtime }, opts));
      const initial = app.__byId("offline-splash-status").textContent;
      app.__emitProgress({ phase: "loading-runtime" });
      return { initial, runtimeText: app.__byId("offline-splash-status").textContent };
    };
    const enBrowser = localized({ languages: ["en-US", "en"], language: "en-US" });
    const ukBrowser = localized({ languages: ["uk-UA", "en"], language: "uk-UA" });
    const deBrowser = localized({ languages: ["de-DE"], language: "de-DE" });
    const paramUk = localized({ languages: ["en-US"], language: "en-US", search: "?lang=uk" });
    const paramEn = localized({ languages: ["uk-UA"], language: "uk-UA", search: "?lang=en" });
    const storedWins = localized({
      storage: { "gymTracker.lang": "uk" },
      languages: ["en-US"],
      language: "en-US",
      search: "?lang=en",
    });
    return { enBrowser, ukBrowser, deBrowser, paramUk, paramEn, storedWins };
  },

  /* Worker boot failure: the splash shows an explicit localized error instead
   * of silently hanging. */
  async splashShowsExplicitBootError() {
    const app = loadApp({ local: true, storage: { "gymTracker.lang": "en" } });
    app.__rejectReady(new Error("pyodide failed"));
    await flush();
    const splash = app.__byId("offline-splash");
    return {
      hidden: splash.hidden,
      errorClass: splash.__classes.has("splash--error"),
      text: app.__byId("offline-splash-status").textContent,
    };
  },

  /* iOS Safari local mode: banner shows the Share → Add to Home Screen wording,
   * dismissal hides it and persists under gymTracker.installTipDismissed. */
  async installTipIosShownAndDismissPersists() {
    const storage = { "gymTracker.lang": "en" };
    const app = loadApp({ local: true, userAgent: IPHONE_UA, storage });
    app.renderInstallTip();
    const banner = app.__byId("install-tip");
    const shown = { hidden: banner.hidden, text: app.__byId("install-tip-text").textContent };
    app.__byId("btn-install-dismiss").fire("click");
    const afterDismiss = {
      hidden: banner.hidden,
      flag: app.__storage["gymTracker.installTipDismissed"],
    };
    const reloaded = loadApp({ local: true, userAgent: IPHONE_UA, storage: app.__storage });
    reloaded.renderInstallTip();
    return {
      shown,
      afterDismiss,
      afterReloadHidden: reloaded.__byId("install-tip").hidden,
    };
  },

  /* Gating: Docker, standalone display, navigator.standalone, non-mobile and
   * an Android browser (generic copy, not the iOS Share wording). */
  async installTipGatingAndAndroidCopy() {
    const docker = loadApp({ local: false, userAgent: IPHONE_UA, storage: { "gymTracker.lang": "en" } });
    docker.renderInstallTip();

    const standalone = loadApp({
      local: true,
      userAgent: IPHONE_UA,
      storage: { "gymTracker.lang": "en" },
      media: { "(display-mode: standalone)": true },
    });
    standalone.renderInstallTip();

    const iosStandalone = loadApp({
      local: true,
      userAgent: IPHONE_UA,
      storage: { "gymTracker.lang": "en" },
      navigatorStandalone: true,
    });
    iosStandalone.renderInstallTip();

    const desktop = loadApp({ local: true, userAgent: DESKTOP_UA, storage: { "gymTracker.lang": "en" } });
    desktop.renderInstallTip();

    const android = loadApp({ local: true, userAgent: ANDROID_UA, storage: { "gymTracker.lang": "en" } });
    android.renderInstallTip();
    return {
      dockerHidden: docker.__byId("install-tip").hidden,
      standaloneHidden: standalone.__byId("install-tip").hidden,
      iosStandaloneHidden: iosStandalone.__byId("install-tip").hidden,
      desktopHidden: desktop.__byId("install-tip").hidden,
      androidHidden: android.__byId("install-tip").hidden,
      androidText: android.__byId("install-tip-text").textContent,
    };
  },

  /* Local BYOK card: revealed in local mode, collapsed by default with ARIA +
   * accent fill on first tap, collapsed again on a second tap. */
  async aiCardLocalCollapsibleWithState() {
    const app = loadApp({ local: true, storage: { "gymTracker.lang": "en" } });
    await app.initLocalByok();
    const card = app.__byId("ai-byok-card");
    const toggle = app.__byId("btn-ai-toggle");
    const panel = app.__byId("ai-byok-panel");
    const closed = {
      cardHidden: card.hidden,
      panelHidden: panel.hidden,
      ariaExpanded: toggle.getAttribute("aria-expanded"),
      ariaPressed: toggle.getAttribute("aria-pressed"),
      chipOn: toggle.__classes.has("chip--on"),
    };
    toggle.fire("click");
    await new Promise((resolve) => setTimeout(resolve, 5));
    const opened = {
      panelHidden: panel.hidden,
      ariaExpanded: toggle.getAttribute("aria-expanded"),
      ariaPressed: toggle.getAttribute("aria-pressed"),
      chipOn: toggle.__classes.has("chip--on"),
    };
    toggle.fire("click");
    await new Promise((resolve) => setTimeout(resolve, 5));
    const reclosed = {
      panelHidden: panel.hidden,
      ariaExpanded: toggle.getAttribute("aria-expanded"),
      ariaPressed: toggle.getAttribute("aria-pressed"),
      chipOn: toggle.__classes.has("chip--on"),
    };
    return { closed, opened, reclosed };
  },

  /* Save: complete fields persist to gymTracker.localAiConfig, are forwarded
   * as one set-ai-config call, then /api/ai/status is re-read; the API key never
   * appears in the toast, the alert or console output. */
  async savePersistsSyncsAndNeverLeaksKey() {
    const app = loadApp({
      local: true,
      storage: { "gymTracker.lang": "en" },
      responses: [{ json: { enabled: true, provider: "OpenAI", detail: null } }],
    });
    await app.initLocalByok();
    app.__byId("btn-ai-toggle").fire("click");
    fillAi(app, COMPLETE_CONFIG);
    app.__byId("btn-ai-save").fire("click");
    await flush();
    const key = COMPLETE_CONFIG.api_key;
    const consoleText = JSON.stringify(app.__consoleLines);
    return {
      storage: Object.assign({}, app.__storage),
      stored: JSON.parse(app.__storage["gymTracker.localAiConfig"] || "null"),
      storageKeys: Object.keys(app.__storage).sort(),
      setAiConfigCalls: app.__setAiConfigCalls,
      runtimeUrls: app.__runtimeCalls.map((call) => call.url),
      runtimeMethods: app.__runtimeCalls.map((call) => call.options.method || "GET"),
      fetchCalls: app.__fetchCalls,
      toast: app.__byId("toast").textContent,
      toastHidden: app.__byId("toast").hidden,
      errorHidden: app.__byId("ai-byok-error").hidden,
      errorText: app.__byId("ai-byok-error").textContent,
      aiEnabled: vm.runInContext("state.ai.enabled", app),
      consoleText,
      keyInConsole: consoleText.includes(key),
      keyInToast: app.__byId("toast").textContent.includes(key),
      keyInError: app.__byId("ai-byok-error").textContent.includes(key),
    };
  },

  /* Incomplete fields: localized error, nothing stored, nothing sent. */
  async saveIncompleteShowsErrorWithoutPersisting() {
    const app = loadApp({ local: true, storage: { "gymTracker.lang": "en" } });
    await app.initLocalByok();
    app.__byId("btn-ai-toggle").fire("click");
    fillAi(app, {
      provider: "OpenAI",
      base_url: "https://api.openai.com/v1",
      model: "gpt-4o-mini",
      api_key: "   ",
    });
    app.__byId("btn-ai-save").fire("click");
    await flush();
    return {
      errorHidden: app.__byId("ai-byok-error").hidden,
      errorText: app.__byId("ai-byok-error").textContent,
      storage: Object.assign({}, app.__storage),
      setAiConfigCalls: app.__setAiConfigCalls,
      runtimeUrls: app.__runtimeCalls.map((call) => call.url),
      toastHidden: app.__byId("toast").hidden,
    };
  },

  /* Boot: saved config prefills the password field, is forwarded to the worker
   * before any status check, and never lands in gym.db (no runtime request). */
  async bootAppliesSavedConfig() {
    const storage = {
      "gymTracker.lang": "en",
      "gymTracker.localAiConfig": JSON.stringify(COMPLETE_CONFIG),
    };
    const app = loadApp({ local: true, storage });
    await app.initLocalByok();
    return {
      provider: app.__byId("ai-provider").value,
      baseUrl: app.__byId("ai-base-url").value,
      model: app.__byId("ai-model").value,
      apiKeyValue: app.__byId("ai-api-key").value,
      setAiConfigCalls: app.__setAiConfigCalls,
      runtimeUrls: app.__runtimeCalls.map((call) => call.url),
      storageKeys: Object.keys(app.__storage).sort(),
    };
  },

  /* Clear: removes the storage key, empties the fields, sends an empty config
   * (worker clears GYM_AI_*), re-reads status and toasts; no key leak. */
  async clearRemovesStorageSyncsAndDisables() {
    const storage = {
      "gymTracker.lang": "en",
      "gymTracker.localAiConfig": JSON.stringify(COMPLETE_CONFIG),
    };
    const app = loadApp({
      local: true,
      storage,
      responses: [{ json: { enabled: false, provider: null, detail: null } }],
    });
    await app.initLocalByok();
    app.__byId("btn-ai-toggle").fire("click");
    app.__byId("btn-ai-clear").fire("click");
    await flush();
    const key = COMPLETE_CONFIG.api_key;
    return {
      storage: Object.assign({}, app.__storage),
      provider: app.__byId("ai-provider").value,
      baseUrl: app.__byId("ai-base-url").value,
      model: app.__byId("ai-model").value,
      apiKeyValue: app.__byId("ai-api-key").value,
      setAiConfigCalls: app.__setAiConfigCalls,
      runtimeUrls: app.__runtimeCalls.map((call) => call.url),
      toast: app.__byId("toast").textContent,
      errorHidden: app.__byId("ai-byok-error").hidden,
      aiEnabled: vm.runInContext("state.ai.enabled", app),
      toastHasKey: app.__byId("toast").textContent.includes(key),
      consoleText: JSON.stringify(app.__consoleLines),
    };
  },

  /* Sync failure: explicit localized error in the alert + toast, no key leak. */
  async syncFailureShowsLocalizedErrorWithoutLeak() {
    const app = loadApp({
      local: true,
      storage: { "gymTracker.lang": "en" },
      aiConfigError: "worker rejected config",
    });
    await app.initLocalByok();
    app.__byId("btn-ai-toggle").fire("click");
    fillAi(app, COMPLETE_CONFIG);
    app.__byId("btn-ai-save").fire("click");
    await flush();
    const key = COMPLETE_CONFIG.api_key;
    return {
      errorHidden: app.__byId("ai-byok-error").hidden,
      errorText: app.__byId("ai-byok-error").textContent,
      toast: app.__byId("toast").textContent,
      runtimeUrls: app.__runtimeCalls.map((call) => call.url),
      errorHasKey: app.__byId("ai-byok-error").textContent.includes(key),
      toastHasKey: app.__byId("toast").textContent.includes(key),
      consoleText: JSON.stringify(app.__consoleLines),
    };
  },

  /* Save when the backend status rejects the URL: explicit not-enabled error,
   * not a silent "saved" toast. */
  async saveReportsNotEnabledStatus() {
    const app = loadApp({
      local: true,
      storage: { "gymTracker.lang": "en" },
      responses: [{ json: {
        enabled: false,
        provider: "OpenAI",
        detail: "GYM_AI_BASE_URL має починатися з http:// або https://",
      } }],
    });
    await app.initLocalByok();
    fillAi(app, COMPLETE_CONFIG);
    app.__byId("btn-ai-save").fire("click");
    await flush();
    return {
      errorHidden: app.__byId("ai-byok-error").hidden,
      errorText: app.__byId("ai-byok-error").textContent,
      toast: app.__byId("toast").textContent,
      aiEnabled: vm.runInContext("state.ai.enabled", app),
    };
  },

  /* Language switch repaints the dynamic install copy and the BYOK alert. */
  async languageSwitchRepaintsDynamicCopy() {
    const app = loadApp({
      local: true,
      userAgent: IPHONE_UA,
      storage: { "gymTracker.lang": "en" },
    });
    app.renderInstallTip();
    const enTip = app.__byId("install-tip-text").textContent;
    await app.initLocalByok();
    fillAi(app, {
      provider: "OpenAI",
      base_url: "https://api.openai.com/v1",
      model: "gpt-4o-mini",
      api_key: "",
    });
    app.__byId("btn-ai-save").fire("click");
    await flush();
    const enError = app.__byId("ai-byok-error").textContent;
    app.applyLanguage("uk", { persist: false, rerender: false });
    app.renderInstallTip();
    app.renderAiError();
    return {
      enTip,
      ukTip: app.__byId("install-tip-text").textContent,
      enError,
      ukError: app.__byId("ai-byok-error").textContent,
    };
  },

  /* §3.3 (#102, #68 F21): service-worker registration and update listeners
   * start synchronously at script evaluation (before boot awaits). A signal
   * only triggers a version re-check: equal versions (including a first-install
   * claim) keep the banner hidden, a stale shell reveals it, nothing
   * auto-reloads, and only the Update button reloads. */
  async swRegistrationIsEarlyAndUpdateSignalsShowBannerWithoutReload() {
    const equal = loadApp({
      local: true,
      storage: { "gymTracker.lang": "uk" },
      buildVersion: "v0.1.62",
      apiVersion: "v0.1.62",
    });
    const localRegistrations = equal.__swRegistrations.slice();
    const bannerBefore = equal.__byId("update-banner").hidden;
    equal.__fireSw("message", { data: { type: "sw-updated" } });
    await flush();
    const afterMessage = equal.__byId("update-banner").hidden;
    const reloadAfterMessage = equal.__reloadCalls.length;
    equal.__fireSw("controllerchange", {});
    await flush();
    const afterControllerChange = equal.__byId("update-banner").hidden;
    const reloadAfterController = equal.__reloadCalls.length;
    equal.__byId("btn-update").fire("click");
    const reloadAfterTap = equal.__reloadCalls.length;

    /* First-install claim: no prior controller, matching versions. */
    const controllerOnly = loadApp({
      local: true,
      storage: { "gymTracker.lang": "en" },
      buildVersion: "v0.1.62",
      apiVersion: "v0.1.62",
    });
    const controllerBannerBefore = controllerOnly.__byId("update-banner").hidden;
    controllerOnly.__fireSw("controllerchange", {});
    await flush();
    const controllerBannerAfter = controllerOnly.__byId("update-banner").hidden;
    const controllerReloadCalls = controllerOnly.__reloadCalls.length;

    /* A genuinely stale shell still gets the prompt through the re-check. */
    const stale = loadApp({
      local: true,
      storage: { "gymTracker.lang": "en" },
      buildVersion: "v0.1.61",
      apiVersion: "v0.1.62",
    });
    const staleBannerBefore = stale.__byId("update-banner").hidden;
    stale.__fireSw("message", { data: { type: "sw-updated" } });
    await flush();
    const staleBannerAfter = stale.__byId("update-banner").hidden;
    const staleReloadCalls = stale.__reloadCalls.length;

    /* Repo placeholder: no build version, so a signal never fakes a prompt. */
    const placeholder = loadApp({
      local: true,
      storage: { "gymTracker.lang": "en" },
      apiVersion: "v0.1.62",
    });
    placeholder.__fireSw("message", { data: { type: "sw-updated" } });
    await flush();
    const placeholderBannerAfter = placeholder.__byId("update-banner").hidden;

    const docker = loadApp({ local: false, storage: { "gymTracker.lang": "en" } });
    return {
      localRegistrations,
      dockerRegistrations: docker.__swRegistrations.slice(),
      bannerBefore,
      afterMessage,
      afterControllerChange,
      reloadAfterMessage,
      reloadAfterController,
      reloadAfterTap,
      controllerBannerBefore,
      controllerBannerAfter,
      controllerReloadCalls,
      staleBannerBefore,
      staleBannerAfter,
      staleReloadCalls,
      placeholderBannerAfter,
    };
  },

  /* #68 F21: foreground resume rechecks /api/version and reveals the prompt
   * for a stale running shell, never reloading on its own. */
  async foregroundResumeRevealsBannerForStaleShellBuild() {
    const app = loadApp({
      local: true,
      storage: { "gymTracker.lang": "en" },
      buildVersion: "v0.1.61",
      apiVersion: "v0.1.62",
    });
    app.document.hidden = false;
    app.__fireDoc("visibilitychange");
    await flush();
    const versionCalls = app.__runtimeCalls.filter((call) => call.url === "/api/version");
    return {
      bannerHidden: app.__byId("update-banner").hidden,
      reloadCalls: app.__reloadCalls.length,
      versionCalls: versionCalls.length,
      versionCache: versionCalls.length ? versionCalls[versionCalls.length - 1].options.cache : null,
      updateCalls: app.__swCalls.update,
    };
  },

  /* #68 F21: offline boot keeps the shell build version in the footer, and an
   * offline resume stays silent with no banner. */
  async offlineBootAndResumeNameTheRunningBuildWithoutBanner() {
    const app = loadApp({
      local: true,
      storage: { "gymTracker.lang": "en" },
      buildVersion: "v0.1.62",
      versionError: "offline",
    });
    await vm.runInContext("loadVersion()", app);
    const footerAfterBoot = app.__byId("app-version").textContent;
    const bannerAfterBoot = app.__byId("update-banner").hidden;
    app.document.hidden = false;
    app.__fireDoc("visibilitychange");
    await flush();
    return {
      footerAfterBoot,
      bannerAfterBoot,
      bannerAfterResume: app.__byId("update-banner").hidden,
      reloadCalls: app.__reloadCalls.length,
      toast: app.__byId("toast").textContent,
    };
  },

  /* §3.2 (#102): stale runtime manifest triggers one guarded self-heal:
   * clear gym-tracker-app-* caches, mark the manifest version, ask the SW
   * registration to update, reload once and never start the worker. */
  async versionGuardMismatchClearsCachesMarkerUpdatesAndReloadsOnce() {
    const runtime = loadLocalRuntime({
      gymVersion: "v0.1.57",
      manifestVersion: "v0.1.56",
      cacheKeys: [
        "gym-tracker-app-v0.1.56",
        "gym-tracker-app-v0.1.57",
        "gym-tracker-v78",
        "other-cache",
      ],
      sessionStorage: {},
    });
    await settleRuntime(runtime);

    const withoutSw = loadLocalRuntime({
      gymVersion: "v0.1.57",
      manifestVersion: "v0.1.56",
      cacheKeys: ["gym-tracker-app-old"],
      sessionStorage: {},
      noServiceWorker: true,
    });
    await settleRuntime(withoutSw);

    const manifestFetch = runtime.fetchCalls.find((call) => call.url.indexOf("runtime/manifest.json") !== -1);
    return {
      reloadCount: runtime.reloadCalls.length,
      deletedCaches: runtime.deletedCaches.slice().sort(),
      remainingCaches: runtime.remainingCaches().sort(),
      marker: runtime.sessionStorage.getItem("gymTracker.versionReload"),
      updateCalls: runtime.updateCalls.length,
      workers: runtime.workers.length,
      manifestUrl: manifestFetch ? manifestFetch.url : null,
      fetchOptions: manifestFetch ? manifestFetch.options : null,
      withoutSw: {
        reloadCount: withoutSw.reloadCalls.length,
        deletedCaches: withoutSw.deletedCaches.slice().sort(),
        marker: withoutSw.sessionStorage.getItem("gymTracker.versionReload"),
        updateCalls: withoutSw.updateCalls.length,
        workers: withoutSw.workers.length,
      },
    };
  },

  /* §3.2 (#102): the sessionStorage marker matching the manifest version
   * prevents a reload loop; the worker starts on the second attempt. */
  async versionGuardMarkerPreventsReloadLoopAndBoots() {
    const runtime = loadLocalRuntime({
      gymVersion: "v0.1.57",
      manifestVersion: "v0.1.56",
      cacheKeys: ["gym-tracker-app-v0.1.56"],
      sessionStorage: { "gymTracker.versionReload": "v0.1.56" },
    });
    await settleRuntime(runtime);
    return {
      reloadCount: runtime.reloadCalls.length,
      deletedCaches: runtime.deletedCaches.slice(),
      updateCalls: runtime.updateCalls.length,
      workers: runtime.workers.length,
      marker: runtime.sessionStorage.getItem("gymTracker.versionReload"),
      workerUrl: runtime.workers[0] ? runtime.workers[0].url : null,
    };
  },

  /* §3.2 (#102): agreeing versions clear the marker and boot normally. */
  async versionGuardMatchClearsMarkerAndBoots() {
    const runtime = loadLocalRuntime({
      gymVersion: "v0.1.57",
      manifestVersion: "v0.1.57",
      cacheKeys: ["gym-tracker-app-v0.1.57"],
      sessionStorage: { "gymTracker.versionReload": "v0.1.56" },
    });
    await settleRuntime(runtime);
    return {
      reloadCount: runtime.reloadCalls.length,
      deletedCaches: runtime.deletedCaches.slice(),
      updateCalls: runtime.updateCalls.length,
      workers: runtime.workers.length,
      marker: runtime.sessionStorage.getItem("gymTracker.versionReload"),
    };
  },

  /* §3.2 (#102): offline / malformed manifest / missing APIs fall through to
   * the normal boot so the app still starts from cache. */
  async versionGuardFallsThroughToBootOnFailureOrMissingApis() {
    const scenario = async (opts) => {
      const runtime = loadLocalRuntime(opts);
      await settleRuntime(runtime);
      return {
        reloadCount: runtime.reloadCalls.length,
        workers: runtime.workers.length,
        deletedCaches: runtime.deletedCaches.slice(),
        updateCalls: runtime.updateCalls.length,
        manifestFetches: runtime.fetchCalls.filter((call) => call.url.indexOf("runtime/manifest.json") !== -1).length,
      };
    };
    return {
      fetchRejected: await scenario({ fetchRejects: true, cacheKeys: ["gym-tracker-app-old"] }),
      badStatus: await scenario({ fetchStatus: 503, cacheKeys: ["gym-tracker-app-old"] }),
      badJson: await scenario({ badJson: true, cacheKeys: ["gym-tracker-app-old"] }),
      nonStringVersion: await scenario({ nonStringVersion: true, cacheKeys: ["gym-tracker-app-old"] }),
      missingBakedVersion: await scenario({ gymVersion: undefined, manifestVersion: "v0.1.56" }),
      noCaches: await scenario({ noCaches: true, manifestVersion: "v0.1.56" }),
      noSessionStorage: await scenario({ noSessionStorage: true, manifestVersion: "v0.1.56", cacheKeys: ["gym-tracker-app-old"] }),
    };
  },

  /* #102 remediation: the generated index.html runs the version check inline
   * before local-runtime.js, so an old cache-first worker that serves stale
   * cached subresources with the fresh HTML still self-heals once. */
  async staleCacheFirstSwFreshIndexSelfHealsOnceBeforeBoot() {
    const indexPath = process.env.GYM_GENERATED_INDEX;
    if (!indexPath) {
      return {
        inlineGuardPresent: false,
        guardBeforeRuntime: false,
        bakedVersion: null,
        firstPass: { reloading: false, reloadCount: 0 },
      };
    }
    const html = fs.readFileSync(indexPath, "utf8");
    const localTagIndex = html.indexOf('src="./static/local-runtime.js"');
    const guardIndex = html.indexOf("__GYM_VERSION_GUARD__");
    const guardBeforeRuntime = guardIndex !== -1 && localTagIndex !== -1 && guardIndex < localTagIndex;

    const storage = makeStorage({});
    const first = runInlineGuardScript(html, {
      manifestVersion: "v0.1.56",
      cacheKeys: ["gym-tracker-app-v0.1.56", "gym-tracker-v78", "other-cache"],
      storage,
    });
    if (!first.guardPresent) {
      return {
        inlineGuardPresent: false,
        guardBeforeRuntime,
        bakedVersion: first.bakedVersion,
        firstPass: { reloading: false, reloadCount: 0 },
      };
    }
    const firstReloading = await first.promise;
    const firstFetch = first.fetchCalls.find((call) => call.url.indexOf("runtime/manifest.json") !== -1);
    const firstMarker = storage.getItem("gymTracker.versionReload");
    const firstRemainingCaches = first.remainingCaches().sort();

    const second = runInlineGuardScript(html, {
      manifestVersion: first.bakedVersion,
      cacheKeys: first.remainingCaches(),
      storage,
    });
    const secondReloading = await second.promise;
    const secondMarker = storage.getItem("gymTracker.versionReload");

    const loopStorage = makeStorage({ "gymTracker.versionReload": "v0.1.56" });
    const loop = runInlineGuardScript(html, {
      manifestVersion: "v0.1.56",
      cacheKeys: ["gym-tracker-app-v0.1.56"],
      storage: loopStorage,
    });
    const loopReloading = await loop.promise;

    return {
      inlineGuardPresent: true,
      guardBeforeRuntime,
      bakedVersion: first.bakedVersion,
      firstPass: {
        reloading: firstReloading,
        reloadCount: first.reloadCalls.length,
        deletedCaches: first.deletedCaches.slice().sort(),
        remainingCaches: firstRemainingCaches,
        marker: firstMarker,
        updateCalls: first.updateCalls.length,
        manifestUrl: firstFetch ? firstFetch.url : null,
        fetchOptions: firstFetch ? firstFetch.options : null,
      },
      secondPass: {
        reloading: secondReloading,
        reloadCount: second.reloadCalls.length,
        deletedCaches: second.deletedCaches.slice(),
        marker: secondMarker,
        updateCalls: second.updateCalls.length,
      },
      loopGuardPass: {
        reloading: loopReloading,
        reloadCount: loop.reloadCalls.length,
        marker: loopStorage.getItem("gymTracker.versionReload"),
        updateCalls: loop.updateCalls.length,
      },
    };
  },

  /* #102 remediation: once the inline bootstrap has started the guarded
   * self-heal reload, the local runtime must not also boot the old worker. */
  async localRuntimeSkipsWorkerWhenInlineGuardSelfHeals() {
    const runtime = loadLocalRuntime({
      inlineGuardReloading: true,
      gymVersion: "v9.9.9-gate",
      manifestVersion: "v9.9.9-gate",
      cacheKeys: ["gym-tracker-v78"],
      sessionStorage: {},
    });
    await settleRuntime(runtime);
    return {
      workers: runtime.workers.length,
      reloadCount: runtime.reloadCalls.length,
      manifestFetches: runtime.fetchCalls.filter((call) => call.url.indexOf("runtime/manifest.json") !== -1).length,
      marker: runtime.sessionStorage.getItem("gymTracker.versionReload"),
    };
  },

  /* Resuming the app asks the browser for a fresh worker at most once per
   * five minutes: hidden/visible transitions and focus inside the window are
   * throttled, and the page never reloads automatically. */
  async foregroundSwUpdateCheckIsThrottledAndNeverReloads() {
    const app = loadApp({ local: true, storage: { "gymTracker.lang": "uk" } });
    app.document.hidden = true;
    app.__fireDoc("visibilitychange");
    await flush();
    const hiddenCalls = Object.assign({}, app.__swCalls);

    app.document.hidden = false;
    app.__fireDoc("visibilitychange");
    await flush();
    const afterVisible = Object.assign({}, app.__swCalls);

    app.__fireWindow("focus");
    await flush();
    const afterFocusInsideWindow = Object.assign({}, app.__swCalls);

    app.__advanceClock(5 * 60 * 1000 - 1);
    app.__fireWindow("focus");
    await flush();
    const beforeWindowEnd = Object.assign({}, app.__swCalls);

    app.__advanceClock(1);
    app.__fireWindow("focus");
    await flush();
    const afterWindowEnd = Object.assign({}, app.__swCalls);

    return {
      hiddenCalls,
      afterVisible,
      afterFocusInsideWindow,
      beforeWindowEnd,
      afterWindowEnd,
      reloadCalls: app.__reloadCalls.length,
      bannerHidden: app.__byId("update-banner").hidden,
    };
  },

  /* Missing service-worker APIs, a missing registration and offline errors
   * are swallowed silently: no toast, no reload, no thrown exception. */
  async foregroundSwUpdateFailuresStaySilent() {
    const probes = [
      ["missingSw", { noServiceWorker: true }],
      ["missingGetRegistration", { omitGetRegistration: true }],
      ["nullRegistration", { getRegistrationNull: true }],
      ["noUpdateMethod", { omitUpdate: true }],
      ["offlineRegistration", { getRegistrationError: "offline" }],
      ["offlineUpdate", { updateError: "offline" }],
    ];
    const results = {};
    for (const [name, options] of probes) {
      const app = loadApp(Object.assign({
        local: true,
        storage: { "gymTracker.lang": "en" },
      }, options));
      app.document.hidden = false;
      app.__fireDoc("visibilitychange");
      app.__fireWindow("focus");
      await flush();
      results[name] = {
        getRegistrationCalls: app.__swCalls.getRegistration,
        updateCalls: app.__swCalls.update,
        reloadCalls: app.__reloadCalls.length,
        toast: app.__byId("toast").textContent,
        bannerHidden: app.__byId("update-banner").hidden,
      };
    }
    return results;
  },
};

async function main() {
  const wanted = process.argv[2];
  const names = wanted ? [wanted] : Object.keys(CASES);
  const out = {};
  for (const name of names) {
    if (!CASES[name]) throw new Error("unknown case " + name);
    out[name] = await CASES[name]();
  }
  process.stdout.write(JSON.stringify(wanted ? out[wanted] : out));
}

main().catch((err) => {
  process.stderr.write((err && err.stack) || String(err));
  process.exit(1);
});
