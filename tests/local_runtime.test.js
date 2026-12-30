/* Offline browser runtime pure contracts (offline-browser-runtime §2 + §5.1).
 *
 * These tests run under plain node (`node --test tests/*.test.js`) with no
 * browser and no Pyodide download. They pin the logic the Pyodide Web Worker
 * and the main-thread transport depend on:
 *   - first-visit language resolution (?lang= > navigator.languages > en)
 *   - mutating-endpoint classification (read-only POST exclusions)
 *   - atomic IndexedDB snapshot plan (gym.db + gym.db.prev in one transaction)
 *   - local-only manifest resolution with zero external URLs
 *   - binary-safe request/response serialization
 *   - local-mode app.js transport routing and the /app/-relative photo base
 */
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const Runtime = require(path.join(ROOT, "static", "local-runtime.js"));
const Worker = require(path.join(ROOT, "static", "local-worker.js"));
const Draft = require(path.join(ROOT, "static", "draft.js"));
const I18n = require(path.join(ROOT, "static", "i18n.js"));
const Timer = require(path.join(ROOT, "static", "timer.js"));
const APP_SOURCE = fs.readFileSync(path.join(ROOT, "static", "app.js"), "utf8");
const WORKER_SOURCE = fs.readFileSync(path.join(ROOT, "static", "local-worker.js"), "utf8");

/* ------------------------------------------- Pyodide ASGI compatibility shim */
test("local worker shim consumes AnyIO-only keywords instead of forwarding them to FastAPI", () => {
  assert.match(WORKER_SOURCE, /async def _gym_run_sync\(func, \*args, \*\*kwargs\):/);
  for (const keyword of ["limiter", "abandon_on_cancel", "cancellable"]) {
    assert.ok(
      WORKER_SOURCE.includes(`kwargs.pop("${keyword}", None)`),
      `run_sync shim must pop AnyIO keyword ${keyword}`
    );
  }
});

test("local worker provides an explicit ssl shim when Pyodide lacks the module", () => {
  assert.ok(WORKER_SOURCE.includes("except ImportError:"));
  assert.ok(WORKER_SOURCE.includes('sys.modules["ssl"] = _ssl_stub'));
  assert.ok(WORKER_SOURCE.includes("TLS sockets are not available in the offline browser runtime"));
});

/* ------------------------------------------------------- first-visit language */
test("first-visit language: explicit ?lang=uk or ?lang=en overrides the browser locale", () => {
  assert.equal(
    Runtime.resolveFirstVisitLanguage({ search: "?lang=uk", languages: ["en-US"], language: "en-US" }),
    "uk"
  );
  assert.equal(
    Runtime.resolveFirstVisitLanguage({ search: "?lang=en", languages: ["uk-UA"], language: "uk-UA" }),
    "en"
  );
  assert.equal(
    Runtime.resolveFirstVisitLanguage({ search: "?lang=UK", languages: ["en-US"] }),
    "uk"
  );
});

test("first-visit language: invalid ?lang= values are ignored and fall through to browser preferences", () => {
  assert.equal(
    Runtime.resolveFirstVisitLanguage({ search: "?lang=fr", languages: ["uk-UA"], language: "uk-UA" }),
    "uk"
  );
  assert.equal(
    Runtime.resolveFirstVisitLanguage({ search: "?lang=", languages: ["en-US"], language: "en-US" }),
    "en"
  );
  assert.equal(
    Runtime.resolveFirstVisitLanguage({ search: "?lang=english", languages: ["de-DE"], language: "de-DE" }),
    "en"
  );
});

test("first-visit language: uk locales select Ukrainian and every other locale falls back to English", () => {
  assert.equal(Runtime.resolveFirstVisitLanguage({ languages: ["uk-UA", "en-US"], language: "uk-UA" }), "uk");
  assert.equal(Runtime.resolveFirstVisitLanguage({ languages: ["uk"], language: "uk" }), "uk");
  assert.equal(Runtime.resolveFirstVisitLanguage({ languages: ["en-US"], language: "en-US" }), "en");
  assert.equal(Runtime.resolveFirstVisitLanguage({ languages: ["de-DE"], language: "de-DE" }), "en");
  assert.equal(Runtime.resolveFirstVisitLanguage({ languages: [], language: "uk-UA" }), "uk");
  assert.equal(Runtime.resolveFirstVisitLanguage({}), "en");
});

/* --------------------------------------------------- mutating classification */
test("mutating requests: POST/PUT/PATCH/DELETE persist, reads do not", () => {
  for (const method of ["POST", "PUT", "PATCH", "DELETE"]) {
    assert.equal(Runtime.isMutatingRequest(method, "/api/sessions"), true, method);
  }
  for (const method of ["GET", "HEAD", "OPTIONS"]) {
    assert.equal(Runtime.isMutatingRequest(method, "/api/sessions"), false, method);
  }
  assert.equal(Runtime.isMutatingRequest("post", "/api/settings"), true);
  assert.equal(Runtime.isMutatingRequest("DELETE", "/api/sessions/42"), true);
  assert.equal(Runtime.isMutatingRequest("PATCH", "/api/templates/1?x=1"), true);
});

test("mutating requests: read-only POST endpoints are excluded from persistence", () => {
  assert.equal(Runtime.isMutatingRequest("POST", "/api/backup/inspect"), false);
  assert.equal(Runtime.isMutatingRequest("POST", "/api/backup/inspect?x=1"), false);
  assert.equal(Runtime.isMutatingRequest("POST", "/api/ai/workout-explain"), false);
  assert.equal(Runtime.isMutatingRequest("POST", "/api/ai/status"), false);
  assert.equal(Runtime.isMutatingRequest("POST", "/api/workouts/generate"), false);
  assert.equal(Runtime.isMutatingRequest("POST", "/api/workouts/swap"), false);
  assert.equal(Runtime.isMutatingRequest("POST", "/api/ai"), false);
  // Backup import replaces /gym.db and is a real mutation.
  assert.equal(Runtime.isMutatingRequest("POST", "/api/backup/import"), true);
  assert.equal(Runtime.isMutatingRequest("PUT", "/api/settings"), true);
  assert.equal(Runtime.isMutatingRequest("POST", "/api/sessions"), true);
});

/* ----------------------------------------------- request target + atomic plan */
test("request targets stay same-origin and split pathname from query", () => {
  assert.deepEqual(Runtime.parseRequestTarget("/api/sessions?limit=200"), {
    pathname: "/api/sessions",
    query: "limit=200",
  });
  assert.deepEqual(Runtime.parseRequestTarget("/health"), { pathname: "/health", query: "" });
  assert.throws(
    () => Runtime.parseRequestTarget("https://pypi.org/simple/fastapi/"),
    /same-origin/
  );
  assert.throws(() => Runtime.isMutatingRequest("POST", "https://evil.test/api/sessions"), /same-origin/);
});

test("atomic snapshot plan: previous primary moves to gym.db.prev and new bytes become gym.db", () => {
  const oldBytes = Uint8Array.from([1, 2, 3, 4]);
  const newBytes = Uint8Array.from([5, 6, 7]);
  const entries = Runtime.planAtomicCommit(oldBytes, newBytes);
  assert.equal(entries.length, 2);
  assert.equal(entries[0][0], "gym.db.prev");
  assert.deepEqual(Array.from(entries[0][1]), [1, 2, 3, 4]);
  assert.equal(entries[1][0], "gym.db");
  assert.deepEqual(Array.from(entries[1][1]), [5, 6, 7]);
});

test("atomic snapshot plan: first visit writes only gym.db; empty snapshots are refused", () => {
  const entries = Runtime.planAtomicCommit(null, Uint8Array.from([9, 8]));
  assert.equal(entries.length, 1);
  assert.equal(entries[0][0], "gym.db");
  assert.throws(() => Runtime.planAtomicCommit(null, new Uint8Array(0)), /empty gym\.db/);
  assert.throws(() => Runtime.planAtomicCommit(null, "not-bytes"), /binary bytes/);
});

test("fingerprintBytes is deterministic and changes with content or length", () => {
  const a = Runtime.fingerprintBytes(Uint8Array.from([1, 2, 3]));
  const b = Runtime.fingerprintBytes(Uint8Array.from([1, 2, 3]));
  const c = Runtime.fingerprintBytes(Uint8Array.from([1, 2, 4]));
  const d = Runtime.fingerprintBytes(Uint8Array.from([1, 2, 3, 0]));
  assert.equal(a, b);
  assert.notEqual(a, c);
  assert.notEqual(a, d);
});

/* ---------------------------------------------------- manifest / local bundle */
function validManifest() {
  return {
    version: "v0.1.54",
    packages: ["sqlite3", "pydantic"],
    wheels: ["wheels/fastapi-0.165.0-py3-none-any.whl", "wheels/httpx-0.29.0-py3-none-any.whl"],
    backend: ["__init__.py", "main.py", "db.py"],
  };
}

test("bundle manifest resolves backend, runtime and starter URLs next to the worker", () => {
  const workerUrl = "https://example.test/app/static/local-worker.js";
  const bundle = Worker.resolveBundleManifest(validManifest(), workerUrl);
  assert.equal(bundle.version, "v0.1.54");
  assert.equal(bundle.runtimeUrl, "https://example.test/app/runtime/");
  assert.equal(bundle.starterUrl, "https://example.test/app/starter-gym.db");
  assert.deepEqual(bundle.wheelUrls, [
    "https://example.test/app/runtime/wheels/fastapi-0.165.0-py3-none-any.whl",
    "https://example.test/app/runtime/wheels/httpx-0.29.0-py3-none-any.whl",
  ]);
  const main = bundle.backendFiles.find((file) => file.name === "main.py");
  assert.equal(main.url, "https://example.test/app/backend/main.py");
});

test("bundle manifest rejects missing version, external URLs and path traversal", () => {
  const workerUrl = "https://example.test/app/static/local-worker.js";
  const noVersion = validManifest();
  delete noVersion.version;
  assert.throws(() => Worker.resolveBundleManifest(noVersion, workerUrl), /no version/);
  const blankVersion = validManifest();
  blankVersion.version = "   ";
  assert.throws(() => Worker.resolveBundleManifest(blankVersion, workerUrl), /no version/);

  const remoteWheel = validManifest();
  remoteWheel.wheels = ["https://pypi.org/packages/fastapi.whl"];
  assert.throws(() => Worker.resolveBundleManifest(remoteWheel, workerUrl), /stay local/);

  const protocolRelative = validManifest();
  protocolRelative.wheels = ["//cdn.example.test/fastapi.whl"];
  assert.throws(() => Worker.resolveBundleManifest(protocolRelative, workerUrl), /stay local/);

  const traversal = validManifest();
  traversal.wheels = ["wheels/../../secret.whl"];
  assert.throws(() => Worker.resolveBundleManifest(traversal, workerUrl), /traverse/);

  const noSqlite = validManifest();
  noSqlite.packages = ["pydantic"];
  assert.throws(() => Worker.resolveBundleManifest(noSqlite, workerUrl), /sqlite3/);

  const noMain = validManifest();
  noMain.backend = ["__init__.py", "db.py"];
  assert.throws(() => Worker.resolveBundleManifest(noMain, workerUrl), /main\.py/);
});

/* --------------------------------------- request/response binary transport */
test("request bodies serialize JSON strings, typed arrays and blobs to bytes", async () => {
  const encoded = await Runtime.bodyToBytes('{"language":"uk"}');
  assert.equal(new TextDecoder().decode(encoded), '{"language":"uk"}');

  const raw = await Runtime.bodyToBytes(Uint8Array.from([0, 255, 1]));
  assert.deepEqual(Array.from(raw), [0, 255, 1]);

  const sliced = await Runtime.bodyToBytes(new DataView(Uint8Array.from([7, 8, 9]).buffer, 1, 2));
  assert.deepEqual(Array.from(sliced), [8, 9]);

  const blob = await Runtime.bodyToBytes(new Blob([Uint8Array.from([4, 5, 6])]));
  assert.deepEqual(Array.from(blob), [4, 5, 6]);

  assert.equal((await Runtime.bodyToBytes(null)).byteLength, 0);
  await assert.rejects(() => Runtime.bodyToBytes({ not: "a body" }), /must be a string/);
});

test("responses are Response-compatible for JSON, text and binary bodies", async () => {
  const jsonPayload = new TextEncoder().encode(JSON.stringify({ language: "uk" }));
  const jsonResponse = Runtime.buildResponse({
    status: 200,
    headers: [["content-type", "application/json"]],
    body: jsonPayload,
  });
  assert.equal(jsonResponse.ok, true);
  assert.equal(jsonResponse.headers.get("content-type"), "application/json");
  assert.deepEqual(await jsonResponse.json(), { language: "uk" });

  const textResponse = Runtime.buildResponse({
    status: 400,
    headers: [["content-type", "application/json"]],
    body: new TextEncoder().encode(JSON.stringify({ detail: "backup_corrupt" })),
  });
  assert.equal(textResponse.ok, false);
  assert.equal(textResponse.status, 400);
  assert.deepEqual(await textResponse.json(), { detail: "backup_corrupt" });

  const binaryResponse = Runtime.buildResponse({
    status: 200,
    headers: [
      ["content-type", "application/x-sqlite3"],
      ["content-disposition", 'attachment; filename="gym-tracker-backup-2026-12-16.db"'],
    ],
    body: Uint8Array.from([0, 1, 2, 254, 255]),
  });
  assert.equal(binaryResponse.headers.get("Content-Disposition"), 'attachment; filename="gym-tracker-backup-2026-12-16.db"');
  assert.deepEqual(Array.from(new Uint8Array(await binaryResponse.arrayBuffer())), [0, 1, 2, 254, 255]);

  const empty = Runtime.buildResponse({ status: 204, headers: [], body: new Uint8Array(0) });
  assert.equal(empty.status, 204);
  assert.equal(empty.body, null);
});

test("AI config maps to worker env updates and empty values clear variables", () => {
  assert.deepEqual(
    Runtime.aiConfigEnvChanges({
      provider: "ollama",
      base_url: "http://localhost:11434/v1",
      model: "llama3",
      api_key: "secret",
    }),
    {
      GYM_AI_PROVIDER: "ollama",
      GYM_AI_BASE_URL: "http://localhost:11434/v1",
      GYM_AI_MODEL: "llama3",
      GYM_AI_API_KEY: "secret",
    }
  );
  assert.deepEqual(Runtime.aiConfigEnvChanges({ provider: " ", base_url: "", model: null }), {
    GYM_AI_PROVIDER: null,
    GYM_AI_BASE_URL: null,
    GYM_AI_MODEL: null,
    GYM_AI_API_KEY: null,
  });
});

test("local mode is opt-in only through window.__GYM_RUNTIME__ === 'local'", () => {
  assert.equal(Runtime.isLocalRuntimeMode({ __GYM_RUNTIME__: "local" }), true);
  assert.equal(Runtime.isLocalRuntimeMode({ __GYM_RUNTIME__: "docker" }), false);
  assert.equal(Runtime.isLocalRuntimeMode({}), false);
  assert.equal(Runtime.isLocalRuntimeMode(null), false);
});

/* ------------------------------------------------- photo base under /app/ */
test("photo frames keep /static/exercises in Docker and ./static/exercises in local mode", () => {
  const exercise = { id: 7, source_id: "Barbell_Deadlift" };
  assert.deepEqual(Draft.photoFrames(exercise), {
    start: "/static/exercises/Barbell_Deadlift/0.webp?v=gym-tracker-v78",
    end: "/static/exercises/Barbell_Deadlift/1.webp?v=gym-tracker-v78",
  });
  assert.deepEqual(Draft.photoFrames(exercise, "local"), {
    start: "./static/exercises/Barbell_Deadlift/0.webp?v=gym-tracker-v78",
    end: "./static/exercises/Barbell_Deadlift/1.webp?v=gym-tracker-v78",
  });
  assert.equal(Draft.assetBase("local"), "./static");
  assert.equal(Draft.assetBase(), "/static");
});

/* ------------------------------------- app.js transport boundary under node */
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
    download: "",
    href: "",
    rel: "",
    disabled: false,
    files: [],
    clicks: 0,
    dataset: {},
    style: {},
    click() { this.clicks += 1; },
    remove() { this.removed = true; },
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
    length: { get() { return Object.keys(data).length; } },
  });
  return data;
}

function makeResponse(spec) {
  const headers = {};
  Object.keys(spec.headers || {}).forEach((name) => { headers[name.toLowerCase()] = spec.headers[name]; });
  return {
    ok: spec.ok !== false,
    status: spec.status || 200,
    statusText: spec.statusText || "OK",
    headers: { get: (name) => headers[String(name).toLowerCase()] ?? null },
    json: async () => spec.json,
    text: async () => spec.text || "",
    blob: async () => spec.blob || { __blob: true },
  };
}

function loadApp(options) {
  const opts = options || {};
  const noop = () => {};
  const nodes = {};
  const byId = (id) => {
    if (!nodes[id]) nodes[id] = stubNode(id);
    return nodes[id];
  };
  const created = [];
  const document = {
    addEventListener: noop,
    querySelector: (selector) => {
      if (typeof selector !== "string" || selector[0] !== "#") return null;
      return byId(selector.slice(1));
    },
    querySelectorAll: () => [],
    getElementById: (id) => byId(id),
    createElement: () => {
      const node = stubNode("");
      created.push(node);
      return node;
    },
    documentElement: stubNode("html"),
    body: stubNode("body"),
    readyState: "loading",
  };
  created.push(document.body);

  const fetchCalls = [];
  const fetchStub = (url, init) => {
    const config = init || {};
    fetchCalls.push({ url: String(url), method: config.method || "GET", options: config });
    const spec = (opts.responses || []).shift();
    if (!spec) throw new Error("unexpected fetch: " + url);
    return Promise.resolve(makeResponse(spec));
  };

  const runtimeCalls = [];
  const responseQueue = (opts.responses || []).slice();
  const runtimeRequest = (url, init) => {
    runtimeCalls.push({ url: String(url), options: init || {} });
    const spec = responseQueue.shift();
    if (!spec) throw new Error("unexpected local runtime request: " + url);
    return Promise.resolve(makeResponse(spec));
  };

  const location = {
    href: "http://localhost/app/",
    origin: "http://localhost",
    pathname: "/app/",
    search: "",
    reload: noop,
  };
  const URLStub = {
    createObjectURL: () => "blob:backup",
    revokeObjectURL: noop,
  };
  const shortTimer = (fn) => {
    const handle = setTimeout(fn, 1);
    if (handle.unref) handle.unref();
    return handle;
  };
  const storage = makeStorage({ "gymTracker.lang": "en" });
  const windowStub = {
    addEventListener: noop,
    removeEventListener: noop,
    scrollY: 0,
    scrollTo: noop,
    matchMedia: () => ({ matches: false, addEventListener: noop }),
    location,
    setInterval,
    clearInterval,
    __GYM_RUNTIME__: opts.local ? "local" : "docker",
  };
  if (opts.local) windowStub.GymLocalRuntime = { request: runtimeRequest };

  const sandbox = {
    Draft,
    Timer,
    I18n,
    document,
    console,
    window: windowStub,
    navigator: { onLine: true, serviceWorker: { register: () => Promise.resolve() } },
    localStorage: storage,
    location,
    fetch: fetchStub,
    setTimeout: shortTimer,
    clearTimeout,
    setInterval,
    clearInterval,
    alert: noop,
    confirm: () => false,
    URL: URLStub,
    URLSearchParams,
    Intl,
    AbortController,
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return { sandbox, fetchCalls, runtimeCalls, created };
}

const flush = async () => {
  for (let i = 0; i < 8; i += 1) await new Promise((resolve) => setImmediate(resolve));
};

test("app.js api, backup inspect/import and export route through GymLocalRuntime in local mode", async () => {
  const app = loadApp({
    local: true,
    responses: [
      { json: { language: "uk" } },
      { json: { current: {}, incoming: {} } },
      { json: { restored: {} } },
      { headers: { "Content-Disposition": 'attachment; filename="gym-tracker-backup-2026-12-16.db"' }, blob: { __blob: true } },
    ],
  });
  const settings = await app.sandbox.api("/api/settings");
  assert.deepEqual(settings, { language: "uk" });
  assert.equal(app.runtimeCalls[0].url, "/api/settings");
  assert.equal(app.runtimeCalls[0].options.headers["Content-Type"], "application/json");

  const bytes = Uint8Array.from([1, 2, 3]);
  const inspected = await app.sandbox.postBackup("/api/backup/inspect", bytes);
  assert.deepEqual(inspected, { current: {}, incoming: {} });
  assert.equal(app.runtimeCalls[1].url, "/api/backup/inspect");
  assert.equal(app.runtimeCalls[1].options.method, "POST");
  assert.equal(app.runtimeCalls[1].options.headers["Content-Type"], "application/octet-stream");
  assert.equal(app.runtimeCalls[1].options.body, bytes);

  await app.sandbox.exportBackup();
  assert.equal(app.runtimeCalls[2].url, "/api/backup/export");
  assert.equal(app.runtimeCalls[2].options.cache, "no-store");
  assert.equal(app.fetchCalls.length, 0);
});

test("app.js keeps plain fetch() in Docker mode with no GymLocalRuntime loaded", async () => {
  const app = loadApp({ local: false, responses: [{ json: { language: "en" } }] });
  const settings = await app.sandbox.api("/api/settings");
  assert.deepEqual(settings, { language: "en" });
  assert.equal(app.fetchCalls.length, 1);
  assert.equal(app.fetchCalls[0].url, "/api/settings");
  assert.equal(app.runtimeCalls.length, 0);
});
