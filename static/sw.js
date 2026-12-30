/* GART service worker: app-shell cache + network-first for the API. */
const CACHE_NAME = "gym-tracker-v78";

const SHELL = [
  "/",
  "/static/app.js",
  "/static/draft.js",
  "/static/i18n.js",
  "/static/timer.js",
  "/static/styles.css",
  "/static/build-info.js",
  "/manifest.webmanifest",
  "/static/icons/logo.png",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
];

/* Version-sensitive shell files: network-first with cache fallback, so an
 * online open after a deploy receives the new HTML and shell scripts/styles in
 * the same load instead of mixing a fresh page with a stale cached shell. */
const NETWORK_FIRST = new Set([
  "/",
  "/manifest.webmanifest",
  "/static/app.js",
  "/static/draft.js",
  "/static/i18n.js",
  "/static/timer.js",
  "/static/styles.css",
  "/static/build-info.js",
]);

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      // A previous shell cache means this activation replaces an older release;
      // a first install has nobody to notify and must not prompt.
      const replacingOlderShell = keys.some((key) => key !== CACHE_NAME);

      await Promise.all(
        keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key))
      );
      await self.clients.claim();

      if (!replacingOlderShell) return;

      // Tell every open client that a new version is running. The page decides
      // when to reload; the worker never reloads a tab on its own.
      const clients = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      clients.forEach((client) => client.postMessage({ type: "sw-updated" }));
    })()
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // Never cache API responses: the log must always be fresh.
  if (url.pathname.startsWith("/api/")) {
    return;
  }

  // Navigations: try the network, fall back to the cached shell (offline).
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put("/", copy));
          return response;
        })
        .catch(() => caches.match("/").then((cached) => cached || caches.match("/static/index.html")))
    );
    return;
  }

  // Shell files: prefer the network, refresh the cache on success and fall
  // back to the cached copy when offline.
  if (NETWORK_FIRST.has(url.pathname)) {
    event.respondWith(
      fetch(request, { cache: "no-store" })
        .then((response) => {
          if (response && response.status === 200) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => caches.match(request, { ignoreSearch: true }))
    );
    return;
  }

  // Exercise photos: cache-first from the runtime cache. They are immutable
  // (content-addressed by exercise id, replaced only with a new CACHE_NAME) and
  // there are 696 WebP frames, so the install precache deliberately excludes them:
  // the first view of an exercise populates its pair.
  if (url.pathname.startsWith("/static/exercises/")) {
    event.respondWith(
      caches.open(CACHE_NAME).then((cache) =>
        cache.match(request).then((cached) => {
          if (cached) return cached;
          return fetch(request).then((response) => {
            if (response && response.status === 200) {
              const copy = response.clone();
              cache.put(request, copy);
            }
            return response;
          });
        })
      )
    );
    return;
  }

  // Static assets: cache-first, refresh in the background.
  event.respondWith(
    caches.match(request).then((cached) => {
      const network = fetch(request)
        .then((response) => {
          if (response && response.status === 200) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => cached);
      return cached || network;
    })
  );
});
