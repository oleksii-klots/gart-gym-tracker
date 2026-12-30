/* Local offline runtime client (offline-browser-runtime §2.2, issue #91).
 *
 * Loaded only by the static `/app/` build when `window.__GYM_RUNTIME__ === "local"`.
 * It owns the Pyodide Web Worker lifecycle, serializes concurrent tabs with Web
 * Locks + BroadcastChannel, and exposes one promise-based transport:
 *
 *   window.GymLocalRuntime.request(path, options) -> Response-compatible
 *   window.GymLocalRuntime.setAiConfig({provider, base_url, model, api_key})
 *   window.GymLocalRuntime.ready                      -> Promise (boot done)
 *   window.GymLocalRuntime.onProgress(listener)       -> unsubscribe fn
 *
 * Docker mode never loads this file: `static/app.js` keeps plain `fetch()`.
 *
 * The pure helpers are also exported for plain node (`module.exports`), so the
 * first-visit language rule, mutating-endpoint classification, atomic snapshot
 * plan, manifest rejection and response building are unit-tested without a
 * browser or a Pyodide download.
 */
(function (root) {
  "use strict";

  const RUNTIME_GLOBAL = "__GYM_RUNTIME__";
  const LOCAL_MODE = "local";
  const LOCK_NAME = "gym-tracker-db-write";
  const CHANNEL_NAME = "gym-tracker-db";
  const DB_NAME = "gym-tracker-db";
  const STORE_NAME = "files";
  const PRIMARY_KEY = "gym.db";
  const PREVIOUS_KEY = "gym.db.prev";
  const PROGRESS_EVENT = "gym-local-progress";
  const DB_UPDATED_EVENT = "gym-local-db-updated";
  const VERSION_RELOAD_KEY = "gymTracker.versionReload";
  const APP_CACHE_PREFIX = "gym-tracker-app-";
  const DELETE_METHODS = ["POST", "PUT", "PATCH", "DELETE"];
  const READ_ONLY_MUTATION_EXACT = ["/api/backup/inspect", "/api/workouts/generate", "/api/workouts/swap"];
  const READ_ONLY_MUTATION_PREFIXES = ["/api/ai/"];
  const AI_ENV_FIELDS = {
    provider: "GYM_AI_PROVIDER",
    base_url: "GYM_AI_BASE_URL",
    model: "GYM_AI_MODEL",
    api_key: "GYM_AI_API_KEY",
  };
  const BOOT_PHASES = [
    "loading-runtime",
    "loading-packages",
    "loading-backend",
    "restoring-database",
    "ready",
  ];

  const STATUS_TEXT = {
    200: "OK",
    201: "Created",
    204: "No Content",
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    409: "Conflict",
    422: "Unprocessable Entity",
    500: "Internal Server Error",
    502: "Bad Gateway",
    503: "Service Unavailable",
  };

  function isLocalRuntimeMode(win) {
    return Boolean(win && win[RUNTIME_GLOBAL] === LOCAL_MODE);
  }

  /* `?lang=uk|en` is an explicit handoff from the public docs site and wins;
   * otherwise the first browser preference that is a Ukrainian locale (`uk`,
   * `uk-UA`, ...) selects Ukrainian and everything else falls back to English.
   * Invalid `?lang=` values are ignored, never treated as the language. */
  function resolveFirstVisitLanguage(input) {
    const options = input || {};
    const search = typeof options.search === "string" ? options.search : "";
    const params = new URLSearchParams(search.replace(/^\?/, ""));
    const requested = (params.get("lang") || "").trim().toLowerCase();
    if (requested === "uk" || requested === "en") return requested;
    const languages = [];
    if (Array.isArray(options.languages)) {
      options.languages.forEach((tag) => languages.push(tag));
    } else if (typeof options.languages === "string") {
      languages.push(options.languages);
    }
    if (typeof options.language === "string") languages.push(options.language);
    for (const tag of languages) {
      if (typeof tag === "string" && tag.trim().toLowerCase().startsWith("uk")) return "uk";
    }
    return "en";
  }

  /* Accept only same-origin request targets. The app calls `api("/api/...")`;
   * a remote absolute URL would silently bypass the local transport contract. */
  function parseRequestTarget(path) {
    const value = path == null ? "" : String(path);
    const base = "http://gym-tracker.local/";
    let url;
    try {
      url = new URL(value, base);
    } catch (err) {
      throw new TypeError("local runtime request path is invalid: " + value);
    }
    if (url.origin !== base.slice(0, -1)) {
      throw new Error("local runtime only accepts same-origin paths: " + value);
    }
    return {
      pathname: url.pathname || "/",
      query: url.search.startsWith("?") ? url.search.slice(1) : url.search,
    };
  }

  /* Every mutating request is persisted to IndexedDB before the UI sees the
   * response, except the read-only POSTs that cannot change `gym.db`:
   * backup inspect (validation only), AI coaching calls (outbound, read-only)
   * and workout generation / swap (pure proposals). Backup import is a real
   * mutation and IS persisted. */
  function isMutatingRequest(method, path) {
    const verb = String(method || "GET").toUpperCase();
    if (DELETE_METHODS.indexOf(verb) === -1) return false;
    const target = parseRequestTarget(path);
    const pathname = target.pathname;
    if (READ_ONLY_MUTATION_EXACT.indexOf(pathname) !== -1) return false;
    if (pathname === "/api/ai") return false;
    if (READ_ONLY_MUTATION_PREFIXES.some((prefix) => pathname.startsWith(prefix))) return false;
    return true;
  }

  function toBytes(value) {
    if (value instanceof Uint8Array) return value;
    if (typeof ArrayBuffer !== "undefined" && value instanceof ArrayBuffer) return new Uint8Array(value);
    if (typeof ArrayBuffer !== "undefined" && ArrayBuffer.isView(value)) {
      return new Uint8Array(value.buffer, value.byteOffset, value.byteLength);
    }
    return null;
  }

  /* One atomic IndexedDB transaction carries both slots: the previous active
   * snapshot moves to `gym.db.prev` and the new bytes become `gym.db`. The
   * first visit has no previous snapshot, so only `gym.db` is written. */
  function planAtomicCommit(currentPrimary, nextBytes) {
    const next = toBytes(nextBytes);
    if (!next) throw new TypeError("gym.db snapshot must be binary bytes");
    if (!next.byteLength) throw new Error("refusing to persist an empty gym.db snapshot");
    const entries = [];
    const previous = currentPrimary == null ? null : toBytes(currentPrimary);
    if (previous && previous.byteLength) {
      entries.push([PREVIOUS_KEY, new Uint8Array(previous)]);
    }
    entries.push([PRIMARY_KEY, new Uint8Array(next)]);
    return entries;
  }

  /* Cheap deterministic fingerprint (length + FNV-1a) used as the revision
   * token across tabs; no extra IndexedDB keys beyond the two contract slots. */
  function fingerprintBytes(bytes) {
    const view = toBytes(bytes);
    if (!view) throw new TypeError("fingerprintBytes expects binary bytes");
    let hash = 0x811c9dc5;
    for (let i = 0; i < view.length; i += 1) {
      hash ^= view[i];
      hash = Math.imul(hash, 0x01000193);
    }
    return `${view.byteLength}:${(hash >>> 0).toString(16).padStart(8, "0")}`;
  }

  /* Map BYOK settings to worker env updates. A null value means "remove the
   * variable"; the values are forwarded only, never written to gym.db. */
  function aiConfigEnvChanges(config) {
    const source = config || {};
    const changes = {};
    Object.keys(AI_ENV_FIELDS).forEach((field) => {
      const raw = source[field];
      const value = typeof raw === "string" ? raw.trim() : "";
      changes[AI_ENV_FIELDS[field]] = value ? value : null;
    });
    return changes;
  }

  function normalizeHeaders(headers) {
    const result = {};
    if (!headers) return result;
    if (typeof headers.forEach === "function" && typeof headers.get === "function") {
      headers.forEach((value, name) => { result[String(name)] = String(value); });
      return result;
    }
    if (Array.isArray(headers)) {
      headers.forEach((pair) => {
        if (Array.isArray(pair) && pair.length >= 2) result[String(pair[0])] = String(pair[1]);
      });
      return result;
    }
    Object.keys(headers).forEach((name) => {
      const value = headers[name];
      if (value != null) result[String(name)] = String(value);
    });
    return result;
  }

  async function bodyToBytes(body) {
    if (body == null) return new Uint8Array(0);
    if (typeof body === "string") return new TextEncoder().encode(body);
    if (typeof URLSearchParams !== "undefined" && body instanceof URLSearchParams) {
      return new TextEncoder().encode(body.toString());
    }
    if (body instanceof Uint8Array) return new Uint8Array(body);
    if (typeof ArrayBuffer !== "undefined" && body instanceof ArrayBuffer) {
      return new Uint8Array(body.slice(0));
    }
    if (typeof ArrayBuffer !== "undefined" && ArrayBuffer.isView(body)) {
      return new Uint8Array(body.buffer.slice(body.byteOffset, body.byteOffset + body.byteLength));
    }
    if (typeof Blob !== "undefined" && body instanceof Blob) {
      return new Uint8Array(await body.arrayBuffer());
    }
    throw new TypeError("local runtime request body must be a string, Blob, URLSearchParams or binary buffer");
  }

  function statusTextFor(status) {
    return STATUS_TEXT[status] || "";
  }

  /* Response-compatible result for the app: real `Response` methods (json,
   * text, arrayBuffer, blob, headers.get) so `api()` and the backup helpers
   * behave exactly as they do against HTTP. Binary bodies stay untouched. */
  function buildResponse(payload) {
    const status = Number(payload && payload.status);
    if (!Number.isInteger(status) || status < 200 || status > 599) {
      throw new Error("local runtime returned an invalid HTTP status: " + String(payload && payload.status));
    }
    const headers = new Headers();
    const pairs = payload && Array.isArray(payload.headers) ? payload.headers : [];
    pairs.forEach((pair) => {
      if (Array.isArray(pair) && pair.length >= 2) {
        headers.append(String(pair[0]), String(pair[1]));
      }
    });
    const nullBody = status === 204 || status === 205 || status === 304;
    const body = nullBody ? null : (payload.body == null ? new Uint8Array(0) : payload.body);
    return new Response(body, {
      status,
      statusText: payload.statusText || statusTextFor(status),
      headers,
    });
  }

  const helpers = {
    RUNTIME_GLOBAL,
    LOCAL_MODE,
    LOCK_NAME,
    CHANNEL_NAME,
    DB_NAME,
    STORE_NAME,
    PRIMARY_KEY,
    PREVIOUS_KEY,
    PROGRESS_EVENT,
    DB_UPDATED_EVENT,
    BOOT_PHASES,
    AI_ENV_FIELDS,
    isLocalRuntimeMode,
    resolveFirstVisitLanguage,
    parseRequestTarget,
    isMutatingRequest,
    planAtomicCommit,
    fingerprintBytes,
    aiConfigEnvChanges,
    normalizeHeaders,
    bodyToBytes,
    statusTextFor,
    buildResponse,
  };

  if (typeof module !== "undefined" && module.exports) module.exports = helpers;
  if (root) root.GymLocalRuntimeHelpers = helpers;

  /* ------------------------------------------------------------------ */
  /* Main-thread runtime. Skipped in node and in the Web Worker itself.  */
  /* ------------------------------------------------------------------ */
  if (typeof window === "undefined" || typeof document === "undefined" || typeof Worker === "undefined") {
    return;
  }
  if (!isLocalRuntimeMode(window) || window.GymLocalRuntime) return;

  function resolveRuntimeScriptUrl() {
    const current = document.currentScript && document.currentScript.src
      ? document.currentScript.src
      : new URL("static/local-runtime.js", window.location.href).href;
    return current;
  }

  const RUNTIME_SCRIPT_URL = resolveRuntimeScriptUrl();

  function workerScriptUrl() {
    return new URL("local-worker.js", RUNTIME_SCRIPT_URL).href;
  }

  function runtimeManifestUrl() {
    return new URL("../runtime/manifest.json", RUNTIME_SCRIPT_URL).href;
  }

  /* Read/write the per-tab reload marker without letting a storage exception
   * (private mode, disabled storage) abort boot. Returns null/false when the
   * marker cannot be used, which makes the guard fall through to normal boot. */
  function readVersionMarker() {
    try {
      const storage = window.sessionStorage;
      if (!storage) return null;
      if (typeof storage.getItem === "function") return storage.getItem(VERSION_RELOAD_KEY);
      const value = storage[VERSION_RELOAD_KEY];
      return typeof value === "string" ? value : null;
    } catch (err) {
      return null;
    }
  }

  function writeVersionMarker(version) {
    try {
      const storage = window.sessionStorage;
      if (!storage) return false;
      if (typeof storage.setItem === "function") storage.setItem(VERSION_RELOAD_KEY, version);
      else storage[VERSION_RELOAD_KEY] = version;
      return true;
    } catch (err) {
      return false;
    }
  }

  function clearVersionMarker() {
    try {
      const storage = window.sessionStorage;
      if (!storage) return;
      if (typeof storage.removeItem === "function") storage.removeItem(VERSION_RELOAD_KEY);
      else delete storage[VERSION_RELOAD_KEY];
    } catch (err) { /* clearing the marker is best effort */ }
  }

  /* Boot-time version-mismatch self-heal (#102). The page HTML carries the
   * release version (`window.GYM_VERSION`); the local worker reads its version
   * from `runtime/manifest.json`. If a stale service-worker cache served an old
   * manifest, clear the app caches, nudge the worker registration to update,
   * record the manifest version in sessionStorage and reload exactly once.
   * Missing APIs, malformed manifests or network failure fall through to the
   * normal boot so offline startups keep working. */
  async function runVersionGuard() {
    /* The generated index.html runs the same check inline before this script
     * loads (#102): an old cache-first worker cannot hide the mismatch from the
     * fresh HTML. If that bootstrap already started a self-heal reload, skip
     * the worker boot in this page instance too. */
    const inlineGuard = window.__GYM_VERSION_GUARD__;
    if (inlineGuard && typeof inlineGuard.then === "function") {
      let inlineReloading = false;
      try { inlineReloading = await inlineGuard; } catch (err) { inlineReloading = false; }
      if (inlineReloading) return true;
    }
    const expected = typeof window.GYM_VERSION === "string" ? window.GYM_VERSION : "";
    if (!expected) return false;
    if (typeof fetch !== "function") return false;
    const cacheStorage = typeof caches !== "undefined" && caches
      && typeof caches.keys === "function" && typeof caches.delete === "function"
      ? caches
      : null;
    if (!cacheStorage) return false;
    /* Without sessionStorage there is no loop guard, so never reload. */
    let hasSessionStorage = false;
    try { hasSessionStorage = Boolean(window.sessionStorage); } catch (err) { hasSessionStorage = false; }
    if (!hasSessionStorage) return false;

    let manifest;
    try {
      const response = await fetch(runtimeManifestUrl(), { cache: "no-store" });
      if (!response || !response.ok) return false;
      manifest = await response.json();
    } catch (err) {
      return false;
    }
    const manifestVersion = manifest && typeof manifest.version === "string" ? manifest.version : "";
    if (!manifestVersion) return false;

    if (manifestVersion === expected) {
      clearVersionMarker();
      return false;
    }
    if (readVersionMarker() === manifestVersion) return false;

    try {
      const keys = await cacheStorage.keys();
      const stale = keys.filter((key) => typeof key === "string" && key.indexOf(APP_CACHE_PREFIX) === 0);
      await Promise.all(stale.map((key) => cacheStorage.delete(key)));
    } catch (err) { /* cache cleanup is best effort */ }

    if (!writeVersionMarker(manifestVersion)) return false;

    try {
      if (navigator.serviceWorker && typeof navigator.serviceWorker.getRegistration === "function") {
        const registration = await Promise.resolve(navigator.serviceWorker.getRegistration()).catch(() => null);
        if (registration && typeof registration.update === "function") {
          try { Promise.resolve(registration.update()).catch(() => { /* best effort */ }); }
          catch (err) { /* best effort */ }
        }
      }
    } catch (err) { /* service-worker update is best effort */ }

    if (!window.location || typeof window.location.reload !== "function") return false;
    window.location.reload();
    return true;
  }

  function createRuntime() {
    let worker = null;
    let nextId = 1;
    let bootSettled = false;
    const pending = new Map();
    const progressListeners = new Set();
    let readyResolve;
    let readyReject;
    const ready = new Promise((resolve, reject) => {
      readyResolve = resolve;
      readyReject = reject;
    });
    let channel = null;
    let localWriteQueue = Promise.resolve();
    let queuedAiConfig = null;
    let pendingRemoteSync = false;

    function emitProgress(detail) {
      progressListeners.forEach((listener) => {
        try { listener(detail); } catch (err) { /* listener failures must not stall boot */ }
      });
      if (typeof CustomEvent === "function") {
        window.dispatchEvent(new CustomEvent(PROGRESS_EVENT, { detail }));
      }
    }

    function emitDbUpdated(revision) {
      if (typeof CustomEvent === "function") {
        window.dispatchEvent(new CustomEvent(DB_UPDATED_EVENT, { detail: { revision: revision || null } }));
      }
    }

    function rejectPending(error) {
      pending.forEach((entry) => entry.reject(error));
      pending.clear();
    }

    function send(type, payload) {
      const id = nextId++;
      return new Promise((resolve, reject) => {
        pending.set(id, { resolve, reject });
        worker.postMessage(Object.assign({ id, type }, payload || {}));
      });
    }

    function onWorkerMessage(event) {
      const message = event.data || {};
      if (message.type === "boot-progress") {
        emitProgress({ phase: message.phase, message: message.message || "" });
        return;
      }
      if (message.type === "boot-ready") {
        const entry = pending.get(message.id);
        if (entry) {
          pending.delete(message.id);
          entry.resolve(message);
        }
        if (!bootSettled) {
          bootSettled = true;
          readyResolve({ revision: message.revision || null });
          if (queuedAiConfig) {
            const changes = queuedAiConfig;
            queuedAiConfig = null;
            send("set-ai-config", { changes }).catch(() => { /* config is best-effort */ });
          }
          if (pendingRemoteSync) {
            pendingRemoteSync = false;
            send("sync-db", {}).then((ack) => emitDbUpdated(ack.revision)).catch(() => {});
          }
        }
        return;
      }
      if (message.type === "boot-error") {
        const error = new Error(message.message || "local runtime failed to start");
        const entry = pending.get(message.id);
        if (entry) {
          pending.delete(message.id);
          entry.reject(error);
        }
        if (!bootSettled) {
          bootSettled = true;
          readyReject(error);
          rejectPending(error);
        }
        return;
      }
      const entry = pending.get(message.id);
      if (!entry) return;
      pending.delete(message.id);
      if (message.type === "response-error" || message.type === "message-error") {
        const error = new Error(message.message || "local runtime request failed");
        error.code = message.code || "local_runtime_error";
        entry.reject(error);
        return;
      }
      entry.resolve(message);
    }

    function failTransport(error) {
      const failure = error instanceof Error ? error : new Error(String(error));
      if (!bootSettled) {
        bootSettled = true;
        readyReject(failure);
      }
      rejectPending(failure);
    }

    function acquireLock(task) {
      const locks = typeof navigator !== "undefined" && navigator.locks
        && typeof navigator.locks.request === "function"
        ? navigator.locks
        : null;
      if (locks) return locks.request(LOCK_NAME, task);
      const run = localWriteQueue.then(task, task);
      localWriteQueue = run.catch(() => { /* keep the queue alive */ });
      return run;
    }

    function broadcastDbUpdated(revision) {
      if (!channel) return;
      try { channel.postMessage({ type: "db-updated", revision: revision || null }); } catch (err) { /* tabs keep working */ }
    }

    function ensureChannel() {
      if (channel || typeof BroadcastChannel !== "function") return;
      try {
        channel = new BroadcastChannel(CHANNEL_NAME);
        channel.onmessage = (event) => {
          const data = event && event.data;
          if (!data || data.type !== "db-updated") return;
          if (!bootSettled) {
            pendingRemoteSync = true;
            return;
          }
          send("sync-db", {})
            .then((ack) => emitDbUpdated((ack && ack.revision) || data.revision || null))
            .catch(() => { /* the next mutating request re-syncs under the lock */ });
        };
      } catch (err) {
        channel = null;
      }
    }

    function requestStoragePersistence() {
      try {
        if (typeof navigator !== "undefined" && navigator.storage
            && typeof navigator.storage.persist === "function") {
          Promise.resolve(navigator.storage.persist()).catch(() => { /* optional */ });
        }
      } catch (err) { /* optional */ }
    }

    async function request(path, options) {
      const opts = options || {};
      const method = String(opts.method || "GET").toUpperCase();
      const target = parseRequestTarget(path);
      const body = await bodyToBytes(opts.body);
      const headers = normalizeHeaders(opts.headers);
      const payload = {
        method,
        pathname: target.pathname,
        query: target.query,
        headers,
        body,
      };
      await ready;
      if (!isMutatingRequest(method, path)) {
        const message = await send("request", payload);
        return buildResponse(message);
      }
      let result = null;
      await acquireLock(async () => {
        await send("sync-db", {});
        result = await send("request", payload);
      });
      if (result && result.persisted) {
        broadcastDbUpdated(result.revision || null);
        emitDbUpdated(result.revision || null);
      }
      return buildResponse(result);
    }

    function setAiConfig(config) {
      const changes = aiConfigEnvChanges(config);
      if (!bootSettled) {
        queuedAiConfig = changes;
        return ready.then(() => undefined);
      }
      return send("set-ai-config", { changes }).then(() => undefined);
    }

    function onProgress(listener) {
      if (typeof listener !== "function") throw new TypeError("onProgress expects a function");
      progressListeners.add(listener);
      return () => progressListeners.delete(listener);
    }

    function start() {
      ensureChannel();
      requestStoragePersistence();
      try {
        worker = new Worker(workerScriptUrl());
      } catch (err) {
        failTransport(err);
        return;
      }
      worker.onmessage = onWorkerMessage;
      worker.onerror = (event) => {
        failTransport(new Error((event && event.message) || "local runtime worker error"));
      };
      const bootId = nextId++;
      pending.set(bootId, { resolve: () => {}, reject: (err) => failTransport(err) });
      const language = typeof navigator.language === "string" ? navigator.language : "";
      const languages = Array.isArray(navigator.languages) ? navigator.languages.slice() : [];
      worker.postMessage({
        id: bootId,
        type: "boot",
        info: {
          search: typeof window.location !== "undefined" ? window.location.search : "",
          languages,
          language,
        },
      });
    }

    let started = false;
    function bootWorker() {
      if (started) return;
      started = true;
      try {
        start();
      } catch (err) {
        failTransport(err);
      }
    }

    runVersionGuard()
      .then((reloading) => { if (!reloading) bootWorker(); })
      .catch(() => bootWorker());
    return { ready, request, setAiConfig, onProgress };
  }

  window.GymLocalRuntime = createRuntime();
})(typeof self !== "undefined" ? self : globalThis);
