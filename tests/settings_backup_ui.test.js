/* DOM-free wiring checks for Settings → Backup & Restore (db-backup-and-webp-media §3).
 *
 * The contract: picking a file posts its raw bytes to `/api/backup/inspect` and
 * opens the comparison preview (current vs incoming counts + latest session
 * date in the active language); Cancel — or a second tap on the Import chip —
 * closes the panel without ever calling `/api/backup/import`; Confirm posts the
 * same bytes, clears the stored session pointer and every per-session workout
 * timer, then reloads; a 400 shows the localized error with no preview; Export
 * fetches `/api/backup/export`, takes the dated filename from
 * `Content-Disposition` and downloads it without navigating.
 *
 * Run one case:   node tests/settings_backup_ui.test.js <case>
 * Run all cases:  node tests/settings_backup_ui.test.js
 *
 * tests/test_settings_backup_ui.py runs each case from a pytest test named
 * after the contract, so a failure names the rule that broke.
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
    fire(name, event) {
      (listeners[name] || []).forEach((fn) => fn(event || { target: node }));
    },
  };
  return node;
}

function makeStorage(initial) {
  /* A browser `Storage` exposes its stored keys as own enumerable properties,
   * so `Object.keys(localStorage)` is the real key list the app iterates. */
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
    blob: async () => spec.blob || { __blob: true },
  };
}

/* `static/app.js` is a classic script: the sandbox gives it a registry-backed
 * document, a recording fetch and a recording localStorage, then `wireEvents()`
 * attaches the real listeners the file picker and the chips would fire. */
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

  const calls = [];
  const responses = (opts.responses || []).slice();
  const fetchStub = (url, init) => {
    const config = init || {};
    const raw = config.body;
    const body = raw && typeof raw !== "string" && typeof raw.length === "number"
      ? Array.from(raw)
      : (raw || null);
    calls.push({
      url: String(url),
      method: config.method || "GET",
      headers: config.headers || {},
      cache: config.cache || null,
      body,
    });
    const spec = responses.shift();
    if (!spec) throw new Error("unexpected fetch: " + url);
    return Promise.resolve(makeResponse(spec));
  };

  let reloads = 0;
  const location = {
    href: "http://localhost/",
    origin: "http://localhost",
    pathname: "/",
    reload: () => { reloads += 1; },
  };
  const revoked = [];
  let objectUrls = 0;
  const URLStub = {
    createObjectURL: () => "blob:backup-" + (++objectUrls),
    revokeObjectURL: (url) => { revoked.push(url); },
  };
  const shortTimer = (fn, ms) => {
    const handle = setTimeout(fn, Math.min(Number(ms) || 0, 50));
    if (handle.unref) handle.unref();
    return handle;
  };
  const storage = makeStorage(opts.storage);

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
      location,
      setInterval,
      clearInterval,
    },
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
  sandbox.wireEvents();
  sandbox.__nodes = nodes;
  sandbox.__byId = byId;
  sandbox.__calls = calls;
  sandbox.__created = created;
  sandbox.__revoked = revoked;
  sandbox.__storage = storage;
  sandbox.__reloads = () => reloads;
  return sandbox;
}

const flush = async () => {
  for (let i = 0; i < 8; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};

const INSPECT_BODY = {
  current: {
    sessions_count: 3,
    exercises_count: 41,
    templates_count: 2,
    latest_session_date: "2026-12-16",
  },
  incoming: {
    sessions_count: 2,
    exercises_count: 36,
    templates_count: 2,
    latest_session_date: "2026-12-01",
  },
};

function fileWithBytes(bytes, name) {
  const payload = Uint8Array.from(bytes);
  return {
    name: name || "gym-tracker-backup-2026-12-16.db",
    arrayBuffer: async () => payload.buffer.slice(0),
  };
}

function pickFile(app, bytes) {
  const input = app.__byId("backup-file");
  input.files = [fileWithBytes(bytes)];
  input.fire("change", { target: input });
}

const CASES = {
  /* File pick → raw inspect POST → preview open with pressed chip + localized
   * rows; the button's ARIA and `.chip--on` are both set. */
  async inspectPreviewEn() {
    const app = loadApp({
      responses: [{ json: INSPECT_BODY }],
      storage: { "gymTracker.lang": "en" },
    });
    pickFile(app, [1, 2, 3, 4]);
    await flush();
    const button = app.__byId("btn-backup-import");
    const preview = app.__byId("backup-preview");
    const error = app.__byId("backup-error");
    return {
      calls: app.__calls,
      previewHidden: preview.hidden,
      compareHtml: app.__byId("backup-compare").innerHTML,
      ariaExpanded: button.getAttribute("aria-expanded"),
      ariaPressed: button.getAttribute("aria-pressed"),
      chipOn: button.__classes.has("chip--on"),
      errorHidden: error.hidden,
      errorText: error.textContent,
    };
  },

  /* The same preview in Ukrainian: labels and the no-session placeholder come
   * from the active dictionary, and a re-render after a language switch swaps
   * every label. */
  async previewLabelsUk() {
    const app = loadApp({
      responses: [{ json: INSPECT_BODY }],
      storage: { "gymTracker.lang": "uk" },
    });
    pickFile(app, [1, 2, 3, 4]);
    await flush();
    const ukHtml = app.__byId("backup-compare").innerHTML;
    vm.runInContext("LANG = 'en';", app);
    app.syncBackupState();
    const enHtml = app.__byId("backup-compare").innerHTML;
    const empty = loadApp({ responses: [{ json: {
      current: Object.assign({}, INSPECT_BODY.current, { latest_session_date: null }),
      incoming: INSPECT_BODY.incoming,
    } }], storage: { "gymTracker.lang": "en" } });
    pickFile(empty, [9]);
    await flush();
    return {
      ukHtml,
      enHtml,
      emptyHtml: empty.__byId("backup-compare").innerHTML,
    };
  },

  /* Cancel: preview closes, ARIA clears, no `/api/backup/import` request, the
   * stored bytes are dropped. A second tap on the Import chip closes an open
   * preview instead of opening the picker; a tap on a closed chip opens it. */
  async cancelAndSecondTap() {
    const app = loadApp({
      responses: [{ json: INSPECT_BODY }, { json: INSPECT_BODY }],
      storage: { "gymTracker.lang": "en" },
    });
    const button = app.__byId("btn-backup-import");
    const input = app.__byId("backup-file");

    /* Closed chip → opens the file picker. */
    button.fire("click");
    const pickerClicksClosed = input.clicks;

    pickFile(app, [5, 6, 7]);
    await flush();
    button.fire("click"); // second tap closes the open preview
    const afterSecondTap = {
      previewHidden: app.__byId("backup-preview").hidden,
      ariaExpanded: button.getAttribute("aria-expanded"),
      ariaPressed: button.getAttribute("aria-pressed"),
      chipOn: button.__classes.has("chip--on"),
      pickerClicks: input.clicks,
      calls: app.__calls.map((call) => call.url),
    };

    pickFile(app, [8, 9]);
    await flush();
    app.__byId("btn-backup-cancel").fire("click");
    const afterCancel = {
      previewHidden: app.__byId("backup-preview").hidden,
      compareHtml: app.__byId("backup-compare").innerHTML,
      ariaExpanded: button.getAttribute("aria-expanded"),
      chipOn: button.__classes.has("chip--on"),
      stateBytes: vm.runInContext("state.backup.bytes", app),
      calls: app.__calls.map((call) => call.url),
    };
    return { pickerClicksClosed, afterSecondTap, afterCancel };
  },

  /* Confirm: posts the exact same bytes as inspect, clears SESSION_KEY and
   * every per-session workout timer (keeping the language hint), toasts and
   * reloads. */
  async confirmImportsClearsStorageAndReloads() {
    const app = loadApp({
      responses: [
        { json: INSPECT_BODY },
        { json: { restored: INSPECT_BODY.incoming } },
      ],
      storage: {
        "gymTracker.sessionId": "7",
        "gymTracker.workoutTimer.7": '{"startedAtMs":1,"accumulatedMs":0,"paused":false}',
        "gymTracker.workoutTimer.9": '{"startedAtMs":1,"accumulatedMs":0,"paused":true}',
        "gymTracker.lang": "en",
        "unrelated": "keep",
      },
    });
    pickFile(app, [10, 20, 30, 40]);
    await flush();
    app.__byId("btn-backup-confirm").fire("click");
    await flush();
    return {
      calls: app.__calls,
      storage: Object.assign({}, app.__storage),
      reloads: app.__reloads(),
      toast: app.__byId("toast").textContent,
      previewHidden: app.__byId("backup-preview").hidden,
    };
  },

  /* A 400 on inspect shows the localized server message in the alert, keeps
   * the preview closed (so no Confirm is visible) and never reloads. */
  async inspectErrorShowsLocalizedDetail() {
    const app = loadApp({
      responses: [{
        ok: false,
        status: 400,
        statusText: "Bad Request",
        json: { detail: "The uploaded file is not a SQLite database" },
      }],
      storage: { "gymTracker.lang": "en" },
    });
    pickFile(app, [104, 105, 106]);
    await flush();
    const button = app.__byId("btn-backup-import");
    return {
      errorHidden: app.__byId("backup-error").hidden,
      errorText: app.__byId("backup-error").textContent,
      previewHidden: app.__byId("backup-preview").hidden,
      compareHtml: app.__byId("backup-compare").innerHTML,
      ariaExpanded: button.getAttribute("aria-expanded"),
      chipOn: button.__classes.has("chip--on"),
      calls: app.__calls.map((call) => call.url),
      reloads: app.__reloads(),
      statePreview: vm.runInContext("state.backup.preview", app),
    };
  },

  /* A 400 on import (the confirm path) closes the preview, shows the localized
   * detail, re-enables the Confirm button and never reloads or clears storage. */
  async importErrorKeepsData() {
    const app = loadApp({
      responses: [
        { json: INSPECT_BODY },
        {
          ok: false,
          status: 400,
          statusText: "Bad Request",
          json: { detail: "Завантажений файл не є базою даних SQLite" },
        },
      ],
      storage: { "gymTracker.lang": "uk", "gymTracker.sessionId": "7" },
    });
    pickFile(app, [1, 1, 2]);
    await flush();
    const confirm = app.__byId("btn-backup-confirm");
    confirm.fire("click");
    await flush();
    return {
      errorHidden: app.__byId("backup-error").hidden,
      errorText: app.__byId("backup-error").textContent,
      previewHidden: app.__byId("backup-preview").hidden,
      confirmDisabled: confirm.disabled,
      reloads: app.__reloads(),
      storage: Object.assign({}, app.__storage),
      calls: app.__calls.map((call) => call.url),
    };
  },

  /* Export fetches the dated attachment, clicks a blob-URL anchor with the
   * filename from Content-Disposition and toasts; no navigation happens. */
  async exportDownloadsDatedFile() {
    const app = loadApp({
      responses: [{
        headers: {
          "Content-Disposition": 'attachment; filename="gym-tracker-backup-2026-12-16.db"',
          "Content-Type": "application/x-sqlite3",
        },
        blob: { __blob: true },
      }],
      storage: { "gymTracker.lang": "en" },
    });
    app.__byId("btn-backup-export").fire("click");
    await flush();
    const anchor = app.__created.find((node) => node.download);
    return {
      calls: app.__calls,
      anchor: anchor ? {
        download: anchor.download,
        href: anchor.href,
        rel: anchor.rel,
        clicks: anchor.clicks,
        removed: Boolean(anchor.removed),
      } : null,
      toast: app.__byId("toast").textContent,
    };
  },

  /* Export errors surface as the localized failure toast (no anchor click). */
  async exportFailureToasts() {
    const app = loadApp({
      responses: [{
        ok: false,
        status: 500,
        statusText: "Internal Server Error",
        json: { detail: "boom" },
      }],
      storage: { "gymTracker.lang": "uk" },
    });
    app.__byId("btn-backup-export").fire("click");
    await flush();
    return {
      toast: app.__byId("toast").textContent,
      anchor: app.__created.some((node) => node.download),
    };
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
