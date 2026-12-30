/* Android Chrome IME focus recovery (`2026-12-26-android-ime-focus-recovery`,
 * #135).
 *
 * Runs the real `static/app.js` in a bare vm context with a stub DOM and
 * recorded document / window listeners, then pins the helpers directly:
 *   - `isAndroidChrome` is true only for Chrome on Android (excludes Firefox,
 *     Samsung Internet, Opera, Edge, iOS and desktop Chrome);
 *   - `isTextEntry` accepts textareas and text-like inputs only;
 *   - `keyboardClosedHeight` keeps the tallest closed height seen while no
 *     text-entry control is focused, refreshes on `resize`, and
 *     `keyboardLikelyOpen()` crosses at `baseline - 120`;
 *   - the capture-phase `pointerdown` listener blurs a focused text field on
 *     Android Chrome while the keyboard looks closed without re-focusing it,
 *     and does nothing when the keyboard is open, the field is not focused,
 *     the control is not text-entry, or the platform is not Android Chrome.
 *
 * Run: node --test tests/android_ime_focus_recovery.test.js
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

const UA_ANDROID_CHROME =
  "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36";
const UA_ANDROID_FIREFOX =
  "Mozilla/5.0 (Android 14; Mobile; rv:121.0) Gecko/121.0 Firefox/121.0";
const UA_SAMSUNG =
  "Mozilla/5.0 (Linux; Android 14; SM-S911B) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/23.0 Chrome/115.0.0.0 Mobile Safari/537.36";
const UA_IOS_SAFARI =
  "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1";
const UA_DESKTOP_CHROME =
  "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36";

function loadApp() {
  const docListeners = [];
  const winListeners = [];
  const attrEls = {};
  const views = [];
  const tabs = [];
  let seq = 0;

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
      querySelector: () => null,
      querySelectorAll: () => [],
      contains: () => false,
    };
  }

  const els = {};
  const byId = (id) => {
    if (!els[id]) els[id] = makeEl(id);
    return els[id];
  };

  [
    "view-workout",
    "view-session",
    "view-history",
    "view-history-detail",
    "view-catalog",
    "view-catalog-detail",
    "view-templates",
  ].forEach((id) => {
    const el = byId(id);
    el.hidden = true;
    views.push(el);
  });
  ["workout", "session", "history", "catalog", "templates"].forEach((view) => {
    const el = makeEl("tab-" + view);
    el.dataset.view = view;
    tabs.push(el);
  });

  const storage = {};
  storage[LANG_KEY] = "uk";
  const fetchStub = async () => ({
    ok: true,
    status: 200,
    statusText: "OK",
    json: async () => ({}),
  });

  const document = {
    title: "",
    readyState: "loading",
    activeElement: null,
    hidden: false,
    documentElement: makeEl("html"),
    body: { classList: { add: () => {}, remove: () => {} } },
    addEventListener: (type, fn, capture) => {
      docListeners.push({ type, fn, capture: Boolean(capture) });
    },
    querySelector: (selector) => {
      if (typeof selector !== "string") return null;
      if (selector[0] === "#") return byId(selector.slice(1));
      if (Object.prototype.hasOwnProperty.call(attrEls, selector)) return attrEls[selector];
      return null;
    },
    querySelectorAll: (selector) => {
      if (selector === ".view") return views;
      if (selector === ".tabbar__btn") return tabs;
      return [];
    },
    getElementById: (id) => byId(id),
    createElement: () => makeEl(""),
  };

  const window = {
    addEventListener: (type, fn, capture) => {
      winListeners.push({ type, fn, capture: Boolean(capture) });
    },
    removeEventListener: () => {},
    scrollY: 0,
    scrollTo: () => {},
    innerHeight: 800,
    matchMedia: () => ({ matches: false, addEventListener: () => {} }),
    setInterval: () => 1,
    clearInterval: () => {},
    requestAnimationFrame: (cb) => { cb(Date.now()); return 1; },
  };

  const sandbox = {
    Draft,
    Timer,
    I18n,
    document,
    console,
    window,
    navigator: { onLine: true, userAgent: UA_DESKTOP_CHROME },
    localStorage: {
      getItem: (key) => (Object.prototype.hasOwnProperty.call(storage, key) ? storage[key] : null),
      setItem: (key, value) => { storage[key] = String(value); },
      removeItem: (key) => { delete storage[key]; },
    },
    location: { href: "http://localhost/", origin: "http://localhost", pathname: "/" },
    fetch: fetchStub,
    setTimeout,
    clearTimeout,
    setInterval: () => 1,
    clearInterval: () => {},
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

  return {
    sandbox,
    document,
    window,
    docListeners,
    winListeners,
    byId,
    el(selector) {
      const el = makeEl("attr-" + (seq += 1));
      attrEls[selector] = el;
      return el;
    },
    run(code) {
      return vm.runInContext(code, sandbox);
    },
    setUA(ua) {
      this.run("navigator.userAgent = " + JSON.stringify(ua));
    },
    setViewport(height) {
      this.window.innerHeight = height;
    },
    setActive(el) {
      this.document.activeElement = el;
    },
    refreshKeyboardBaseline() {
      this.run("refreshKeyboardClosedHeight()");
    },
    keyboardLikelyOpen() {
      return this.run("keyboardLikelyOpen()");
    },
    isAndroidChrome() {
      return this.run("isAndroidChrome()");
    },
    isTextEntry(el) {
      this.sandbox.__arg = el;
      return this.run("isTextEntry(__arg)");
    },
    pointerdownListener() {
      const found = this.docListeners.filter((entry) => entry.type === "pointerdown");
      assert.equal(found.length, 1, "wireEvents wires exactly one pointerdown listener");
      return found[0];
    },
    resizeListener() {
      const found = this.winListeners.filter((entry) => entry.type === "resize");
      assert.equal(found.length, 1, "wireEvents wires exactly one resize listener");
      return found[0];
    },
  };
}

function control(tagName, type) {
  const calls = { blur: 0, focus: 0 };
  return {
    tagName,
    type,
    id: String(tagName).toLowerCase() + (type ? "-" + type : ""),
    dataset: {},
    style: {},
    classList: {
      add: () => {},
      remove: () => {},
      toggle: () => {},
      contains: () => false,
    },
    getAttribute(name) {
      if (String(name).toLowerCase() === "type") return type === undefined ? null : String(type);
      return null;
    },
    setAttribute: () => {},
    addEventListener: () => {},
    querySelector: () => null,
    querySelectorAll: () => [],
    closest(selector) {
      const tags = String(selector).split(",").map((part) => part.trim().toLowerCase());
      return tags.includes(String(this.tagName).toLowerCase()) ? this : null;
    },
    blur() { calls.blur += 1; },
    focus() { calls.focus += 1; },
    calls,
  };
}

/* ---------------------------------------------------------- platform gate */

test("isAndroidChrome accepts Chrome on Android and rejects every other platform", () => {
  const app = loadApp();
  app.setUA(UA_ANDROID_CHROME);
  assert.equal(app.isAndroidChrome(), true, "Chrome for Android");

  for (const [name, ua] of [
    ["Firefox Android", UA_ANDROID_FIREFOX],
    ["Samsung Internet", UA_SAMSUNG],
    ["iOS Safari", UA_IOS_SAFARI],
    ["desktop Chrome", UA_DESKTOP_CHROME],
    ["desktop Firefox", "Mozilla/5.0 (X11; Linux x86_64; rv:121.0) Gecko/20100101 Firefox/121.0"],
    ["Opera Android", UA_ANDROID_CHROME.replace("Chrome/", "OPR/")],
    ["Edge Android", UA_ANDROID_CHROME.replace("Chrome/", "Edg/")],
  ]) {
    app.setUA(ua);
    assert.equal(app.isAndroidChrome(), false, name);
  }
});

/* ------------------------------------------------------------- text entry */

test("isTextEntry accepts text-like inputs and textareas only", () => {
  const app = loadApp();
  for (const type of ["text", "search", "email", "url", "tel", "password", "number"]) {
    assert.equal(app.isTextEntry(control("INPUT", type)), true, `input type=${type}`);
  }
  assert.equal(app.isTextEntry(control("INPUT", undefined)), true, "input with absent type defaults to text");
  assert.equal(app.isTextEntry(control("TEXTAREA", undefined)), true, "textarea");

  for (const type of ["checkbox", "radio", "button", "submit", "file", "range", "color", "hidden", "date"]) {
    assert.equal(app.isTextEntry(control("INPUT", type)), false, `input type=${type}`);
  }
  assert.equal(app.isTextEntry(control("SELECT", undefined)), false, "select");
  assert.equal(app.isTextEntry(control("DIV", undefined)), false, "non-input element");
  assert.equal(app.isTextEntry(null), false, "missing element");
});

/* --------------------------------------------------------- keyboard state */

test("keyboardLikelyOpen crosses at 120 px below the closed baseline", () => {
  const app = loadApp();
  app.setUA(UA_ANDROID_CHROME);
  app.setActive(null);
  app.setViewport(800);
  app.refreshKeyboardBaseline();

  app.setViewport(800);
  assert.equal(app.keyboardLikelyOpen(), false, "closed height");
  app.setViewport(681);
  assert.equal(app.keyboardLikelyOpen(), false, "just above the threshold");
  app.setViewport(680);
  assert.equal(app.keyboardLikelyOpen(), false, "exactly 120 px below still open=false");
  app.setViewport(679);
  assert.equal(app.keyboardLikelyOpen(), true, "121 px below is keyboard-open");
});

test("keyboard baseline keeps the tallest height seen while no text field is focused", () => {
  const app = loadApp();
  app.setActive(null);
  app.setViewport(900);
  app.refreshKeyboardBaseline();
  app.setViewport(780);
  assert.equal(app.keyboardLikelyOpen(), false, "900 - 120 = 780 is still closed");
  app.setViewport(779);
  assert.equal(app.keyboardLikelyOpen(), true, "below 900 - 120 is open");

  app.setViewport(700);
  app.refreshKeyboardBaseline();
  assert.equal(app.keyboardLikelyOpen(), true, "a smaller closed reading does not lower the baseline");
});

test("keyboard baseline is not refreshed while a text-entry control is focused", () => {
  const app = loadApp();
  const field = control("INPUT", "text");
  app.setActive(null);
  app.setViewport(800);
  app.refreshKeyboardBaseline();

  app.setActive(field);
  app.setViewport(1000);
  app.refreshKeyboardBaseline();

  app.setViewport(750);
  assert.equal(
    app.keyboardLikelyOpen(),
    false,
    "the 1000 px reading was ignored, so baseline 800 keeps 750 px closed",
  );
});

test("resize refreshes the keyboard baseline and boot primes it", () => {
  const app = loadApp();
  const resize = app.resizeListener();
  app.setActive(null);
  app.setViewport(844);
  resize.fn({});
  app.setViewport(700);
  assert.equal(app.keyboardLikelyOpen(), true, "resize registered the 844 px closed height");

  assert.ok(
    /async function boot\(\) \{\s*refreshKeyboardClosedHeight\(\);/.test(APP_SOURCE),
    "boot primes the keyboard baseline",
  );
});

/* ---------------------------------------------------- pointerdown blur-only */

test("pointerdown blurs a focused text field on Android Chrome when the keyboard is closed", () => {
  const app = loadApp();
  app.setUA(UA_ANDROID_CHROME);
  const listener = app.pointerdownListener();
  assert.equal(listener.capture, true, "listener runs in the capture phase");
  app.setActive(null);
  app.setViewport(800);
  app.refreshKeyboardBaseline();

  const input = control("INPUT", "text");
  app.setActive(input);
  app.setViewport(800);
  listener.fn({ target: input });
  assert.deepEqual(input.calls, { blur: 1, focus: 0 });

  const textarea = control("TEXTAREA", undefined);
  app.setActive(textarea);
  listener.fn({ target: textarea });
  assert.deepEqual(textarea.calls, { blur: 1, focus: 0 });
});

test("pointerdown leaves an open-keyboard field alone", () => {
  const app = loadApp();
  app.setUA(UA_ANDROID_CHROME);
  const listener = app.pointerdownListener();
  app.setActive(null);
  app.setViewport(800);
  app.refreshKeyboardBaseline();

  const input = control("INPUT", "text");
  app.setActive(input);
  app.setViewport(480);
  assert.equal(app.keyboardLikelyOpen(), true);
  listener.fn({ target: input });
  assert.deepEqual(input.calls, { blur: 0, focus: 0 });
});

test("pointerdown leaves an unfocused field alone", () => {
  const app = loadApp();
  app.setUA(UA_ANDROID_CHROME);
  const listener = app.pointerdownListener();
  app.setActive(null);
  app.setViewport(800);
  app.refreshKeyboardBaseline();

  const input = control("INPUT", "search");
  app.setActive(null);
  listener.fn({ target: input });
  assert.deepEqual(input.calls, { blur: 0, focus: 0 });
});

test("pointerdown leaves non-text controls alone", () => {
  const app = loadApp();
  app.setUA(UA_ANDROID_CHROME);
  const listener = app.pointerdownListener();
  app.setActive(null);
  app.setViewport(800);
  app.refreshKeyboardBaseline();

  const targets = [
    control("INPUT", "checkbox"),
    control("INPUT", "radio"),
    control("INPUT", "file"),
    control("INPUT", "range"),
    control("INPUT", "color"),
    control("INPUT", "hidden"),
    control("INPUT", "date"),
    control("INPUT", "button"),
    control("INPUT", "submit"),
    control("SELECT", undefined),
    control("DIV", undefined),
  ];
  for (const target of targets) {
    app.setActive(target);
    app.setViewport(800);
    listener.fn({ target });
    assert.deepEqual(
      target.calls,
      { blur: 0, focus: 0 },
      `no blur or focus for ${target.tagName}/${target.type}`,
    );
  }
});

test("pointerdown never runs on non-Android-Chrome platforms", () => {
  const app = loadApp();
  const listener = app.pointerdownListener();
  app.setActive(null);
  app.setViewport(800);
  app.refreshKeyboardBaseline();

  for (const [name, ua] of [
    ["Firefox Android", UA_ANDROID_FIREFOX],
    ["Samsung Internet", UA_SAMSUNG],
    ["iOS Safari", UA_IOS_SAFARI],
    ["desktop Chrome", UA_DESKTOP_CHROME],
  ]) {
    app.setUA(ua);
    const input = control("INPUT", "text");
    app.setActive(input);
    app.setViewport(800);
    listener.fn({ target: input });
    assert.deepEqual(input.calls, { blur: 0, focus: 0 }, name);
  }
});
