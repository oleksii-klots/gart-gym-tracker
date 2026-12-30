/* Cached exercise photo refresh contract
 * (`2026-12-24-cached-exercise-photo-refresh`, #131).
 *
 * Pins:
 *   - `Draft.photoFrames()` appends `?v=PHOTO_ASSET_VERSION` to both curated
 *     frame URLs in Docker and local mode and leaves custom API URLs unchanged;
 *   - the service worker's `/static/exercises/` branch reads/writes only the
 *     cache named by `CACHE_NAME`, keeping cache-first first-view caching;
 *   - exercise photos stay out of the install precache and the activate
 *     cleanup still deletes older caches.
 *
 * Run: node --test tests/photo_refresh.test.js
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const Draft = require(path.join(ROOT, "static", "draft.js"));
const SW_SOURCE = fs.readFileSync(path.join(ROOT, "static", "sw.js"), "utf8");
const APP_SOURCE = fs.readFileSync(path.join(ROOT, "static", "app.js"), "utf8");

function makeResponse(body, status) {
  return {
    status: status || 200,
    body,
    clone() {
      return makeResponse(this.body, this.status);
    },
  };
}

function makeCacheStorage(initial) {
  const store = new Map();
  for (const [name, entries] of Object.entries(initial || {})) {
    store.set(name, new Map(Object.entries(entries)));
  }
  const opened = [];
  const globalMatchCalls = [];
  const caches = {
    store,
    opened,
    globalMatchCalls,
    open: async (name) => {
      opened.push(name);
      if (!store.has(name)) store.set(name, new Map());
      const data = store.get(name);
      return {
        match: async (request) => data.get(typeof request === "string" ? request : request.url),
        put: async (request, response) => {
          data.set(typeof request === "string" ? request : request.url, response);
        },
        addAll: async (entries) => {
          for (const entry of entries) data.set(entry, makeResponse("precached"));
        },
      };
    },
    keys: async () => Array.from(store.keys()),
    delete: async (name) => store.delete(name),
    // A global cross-cache match would return the stale entry; the photo
    // branch must never call it.
    match: async (request, options) => {
      const url = typeof request === "string" ? request : request.url;
      globalMatchCalls.push({ url, options: options || null });
      const strip = (value) => {
        if (!options || !options.ignoreSearch) return value;
        const parsed = new URL(value);
        return parsed.origin + parsed.pathname;
      };
      const wanted = strip(url);
      for (const data of store.values()) {
        for (const [key, value] of data.entries()) {
          if (key === url || (options && options.ignoreSearch && strip(key) === wanted)) {
            return value;
          }
        }
      }
      return undefined;
    },
  };
  return caches;
}

function loadServiceWorker(caches, fetchImpl) {
  const handlers = {};
  const selfStub = {
    location: { origin: "http://localhost" },
    addEventListener(name, fn) {
      handlers[name] = fn;
    },
    clients: { claim: async () => {}, matchAll: async () => [] },
    skipWaiting: async () => {},
  };
  const context = vm.createContext({
    self: selfStub,
    caches,
    fetch: fetchImpl,
    URL,
    Promise,
    console,
  });
  vm.runInContext(SW_SOURCE, context, { filename: "static/sw.js" });
  return handlers;
}

async function dispatchFetch(handlers, request) {
  let responsePromise = null;
  handlers.fetch({
    request,
    respondWith(promise) {
      responsePromise = Promise.resolve(promise);
    },
  });
  assert.ok(responsePromise, "fetch handler did not respond");
  return responsePromise;
}

test("curated photo frames append PHOTO_ASSET_VERSION while custom URLs stay unchanged", () => {
  const version = Draft.PHOTO_ASSET_VERSION;
  assert.equal(version, "gym-tracker-v78");
  const cacheName = SW_SOURCE.match(/const CACHE_NAME = "([^"]+)";/)[1];
  assert.equal(cacheName, "gym-tracker-v78");
  assert.equal(version, cacheName);
  const curated = { id: 7, source_id: "Barbell_Deadlift" };
  assert.deepEqual(Draft.photoFrames(curated), {
    start: "/static/exercises/Barbell_Deadlift/0.webp?v=gym-tracker-v78",
    end: "/static/exercises/Barbell_Deadlift/1.webp?v=gym-tracker-v78",
  });
  assert.deepEqual(Draft.photoFrames(curated, "local"), {
    start: "./static/exercises/Barbell_Deadlift/0.webp?v=gym-tracker-v78",
    end: "./static/exercises/Barbell_Deadlift/1.webp?v=gym-tracker-v78",
  });

  const stamp = "2026-12-23T10:20:30.123456Z";
  const custom = {
    id: 9,
    source_id: null,
    has_custom_photos: true,
    photo_updated_at: stamp,
  };
  const expectedCustom = {
    start: "/api/exercises/9/photos/0.webp?v=2026-12-23T10%3A20%3A30.123456Z",
    end: "/api/exercises/9/photos/1.webp?v=2026-12-23T10%3A20%3A30.123456Z",
    custom: true,
  };
  assert.deepEqual(Draft.photoFrames(custom), expectedCustom);
  assert.deepEqual(Draft.photoFrames(custom, "local"), expectedCustom);
});

test("service worker photo branch reads and writes only the current CACHE_NAME cache", async () => {
  const currentName = "gym-tracker-v78";
  const staleName = "gym-tracker-v" + "65";
  const requestUrl = "/static/exercises/Barbell_Deadlift/0.webp?v=gym-tracker-v78";
  const absoluteUrl = `http://localhost${requestUrl}`;
  const caches = makeCacheStorage({
    [staleName]: { [absoluteUrl]: makeResponse("stale", 200) },
    [currentName]: {},
  });
  const fetchCalls = [];
  const fetchImpl = async (request) => {
    fetchCalls.push(request);
    return makeResponse("fresh", 200);
  };
  const handlers = loadServiceWorker(caches, fetchImpl);

  const request = {
    url: absoluteUrl,
    method: "GET",
    mode: "cors",
  };
  const first = await dispatchFetch(handlers, request);
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(first.body, "fresh");
  assert.equal(fetchCalls.length, 1);
  assert.deepEqual(caches.opened, [currentName]);
  assert.deepEqual(caches.globalMatchCalls, []);
  assert.equal(caches.store.get(staleName).get(absoluteUrl).body, "stale");
  assert.equal(caches.store.get(currentName).get(absoluteUrl).body, "fresh");

  // Second view is served from the current cache without another fetch.
  const second = await dispatchFetch(handlers, request);
  assert.equal(second.body, "fresh");
  assert.equal(fetchCalls.length, 1);
  assert.deepEqual(caches.globalMatchCalls, []);
});

test("exercise photos stay out of SHELL and activate still deletes older caches", () => {
  assert.ok(SW_SOURCE.includes('const CACHE_NAME = "gym-tracker-v78";'));
  const oldCacheName = "gym-tracker-v" + "65";
  assert.equal(SW_SOURCE.includes(oldCacheName), false);
  const shell = SW_SOURCE.match(/const SHELL = \[([\s\S]*?)\];/)[1];
  assert.equal(shell.includes("/static/exercises"), false);
  assert.ok(SW_SOURCE.includes('keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key))'));
});

test("offline versioned shell request falls back to the un-versioned precache entry", async () => {
  const currentName = "gym-tracker-v78";
  const precachedUrl = "http://localhost/static/app.js";
  const caches = makeCacheStorage({
    [currentName]: { [precachedUrl]: makeResponse("cached-shell", 200) },
  });
  const fetchCalls = [];
  const handlers = loadServiceWorker(caches, async (request) => {
    fetchCalls.push(request);
    throw new Error("offline");
  });
  const request = {
    url: "http://localhost/static/app.js?v=v9.9.9",
    method: "GET",
    mode: "cors",
  };
  const response = await dispatchFetch(handlers, request);
  assert.equal(fetchCalls.length, 1);
  assert.equal(response.body, "cached-shell");
  assert.equal(caches.globalMatchCalls.length, 1);
  assert.equal(caches.globalMatchCalls[0].url, request.url);
  assert.equal(caches.globalMatchCalls[0].options.ignoreSearch, true);
});

test("versioned lookup without ignoreSearch misses the un-versioned cache entry", async () => {
  const currentName = "gym-tracker-v78";
  const precachedUrl = "http://localhost/static/app.js";
  const caches = makeCacheStorage({
    [currentName]: { [precachedUrl]: makeResponse("cached-shell", 200) },
  });
  const request = { url: "http://localhost/static/app.js?v=v9.9.9" };
  // The cache is consulted (the entry is present) but a plain lookup misses,
  // proving the query has to be ignored for the offline fallback to work.
  assert.equal(await caches.match(request), undefined);
  assert.equal(caches.globalMatchCalls.length, 1);
  const cached = await caches.match(request, { ignoreSearch: true });
  assert.equal(cached.body, "cached-shell");
});

test("foreground update helper is throttled, silent and never reloads", () => {
  assert.ok(APP_SOURCE.includes("const SW_UPDATE_CHECK_INTERVAL_MS = 5 * 60 * 1000;"));
  const body = APP_SOURCE.slice(
    APP_SOURCE.indexOf("function checkForServiceWorkerUpdate()"),
    APP_SOURCE.indexOf("function initUpdatePrompt()")
  );
  assert.ok(body.includes("getRegistration()"));
  assert.ok(body.includes("registration.update()"));
  assert.ok(body.includes("refreshServerVersion()"));
  assert.ok(body.includes(".catch(() =>"));
  assert.equal(body.includes("location.reload"), false);
  const refresh = APP_SOURCE.slice(
    APP_SOURCE.indexOf("async function refreshServerVersion()"),
    APP_SOURCE.indexOf("function checkForServiceWorkerUpdate()")
  );
  assert.ok(refresh.includes('api("/api/version", { cache: "no-store" })'));
  assert.ok(refresh.includes("applyUpdateStatus(latest)"));
  assert.equal(refresh.includes("location.reload"), false);
  const visibility = APP_SOURCE.slice(
    APP_SOURCE.indexOf('document.addEventListener("visibilitychange"'),
    APP_SOURCE.indexOf('window.addEventListener("focus"')
  );
  assert.ok(visibility.includes("if (!document.hidden)"));
  assert.ok(visibility.includes("checkForServiceWorkerUpdate();"));
  const focus = APP_SOURCE.slice(
    APP_SOURCE.indexOf('window.addEventListener("focus"'),
    APP_SOURCE.indexOf('on("#session-feedback"')
  );
  assert.ok(focus.includes("checkForServiceWorkerUpdate();"));
});
