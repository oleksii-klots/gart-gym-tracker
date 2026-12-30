/* Behavioural contract for the collapsible catalog «Як виконувати» section
 * (ui-findings-fixes F4): the steps start collapsed behind the disclosure,
 * expand and collapse on tap without a refetch, survive a language switch and
 * keep the language toggle working in both states.
 *
 * Runs static/app.js in a bare vm context with a stub DOM + recorded event
 * listeners, so the real click handler is dispatched, not grepped.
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
    listeners,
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
    addEventListener: (name, fn) => {
      if (!listeners[name]) listeners[name] = [];
      listeners[name].push(fn);
    },
    focus: () => {},
    isConnected: true,
  };
}

function loadApp({ lang = "uk" } = {}) {
  const els = {};
  const byId = (id) => {
    if (!els[id]) els[id] = makeEl(id);
    return els[id];
  };
  const storage = {};
  if (lang) storage[LANG_KEY] = lang;
  const calls = [];
  const html = makeEl("html");
  const document = {
    title: "",
    documentElement: html,
    body: { classList: { add: () => {}, remove: () => {} } },
    addEventListener: () => {},
    querySelector: (selector) => (typeof selector === "string" && selector[0] === "#" ? byId(selector.slice(1)) : null),
    querySelectorAll: () => [],
    getElementById: (id) => byId(id),
    createElement: () => makeEl(""),
  };
  const fetchStub = async (url, options = {}) => {
    calls.push({ url, method: options.method || "GET", body: options.body || null });
    return { ok: true, status: 200, json: async () => ({}) };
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
    },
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
    confirm: () => false,
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  sandbox.wireEvents();
  return { sandbox, els, storage, calls };
}

function exercise(extra = {}) {
  return Object.assign({
    id: 5,
    name: "Жим лежачи",
    name_en: "Bench press",
    notes: "Тримайте лопатки зведеними",
    notes_en: "Keep shoulder blades pinned",
    muscle_group_id: "chest",
    muscle_group_name: "Груди",
    type: "compound",
    equipment: "barbell",
    rep_range: "8-12",
    measure: "reps",
    rest_seconds: 90,
    level: "beginner",
    risk_zones: [],
    secondary_muscles: [],
    instructions: ["Ляжте на лаву", "Опустіть штангу"],
    instructions_en: ["Lie on the bench", "Lower the bar"],
    active: true,
    source_id: "bench_press",
  }, extra);
}

function openDetail(app, ex = exercise()) {
  app.sandbox.__ex = ex;
  vm.runInContext(`
    state.catalog.detail = __ex;
    state.view = "catalog-detail";
    state.catalog.groups = [{ id: "chest", name: "Груди" }];
    renderCatalogDetail();
  `, app.sandbox);
  return app.els["catalog-detail"].innerHTML;
}

function dispatchClick(app, selector, clickSelector, dataset = {}) {
  const el = app.els[selector];
  const handlers = (el.listeners && el.listeners.click) || [];
  assert.ok(handlers.length > 0, `no click handler wired on #${selector}`);
  const event = {
    target: { closest: (sel) => (sel === clickSelector ? { setAttribute: () => {}, dataset } : null) },
  };
  handlers.forEach((handler) => handler(event));
}

test("catalog steps start collapsed behind the localized disclosure", () => {
  const app = loadApp({ lang: "uk" });
  const html = openDetail(app);
  assert.equal(vm.runInContext("state.catalog.stepsOpen", app.sandbox), false);
  assert.match(html, /data-catalog-steps-toggle/);
  assert.match(html, /aria-controls="instructions-steps"/);
  assert.match(html, /aria-expanded="false"/);
  assert.match(html, />Як виконувати</);
  assert.match(html, /<ol id="instructions-steps"[^>]*\bhidden>/);
});

test("tapping the catalog steps disclosure expands then collapses without a refetch", () => {
  const app = loadApp({ lang: "uk" });
  openDetail(app);
  const before = app.calls.length;

  dispatchClick(app, "view-catalog-detail", "[data-catalog-steps-toggle]");
  assert.equal(vm.runInContext("state.catalog.stepsOpen", app.sandbox), true);
  let html = app.els["catalog-detail"].innerHTML;
  assert.match(html, /aria-expanded="true"/);
  const openOl = html.match(/<ol id="instructions-steps"[^>]*>/)[0];
  assert.equal(/\bhidden\b/.test(openOl), false);
  assert.match(html, /Ляжте на лаву/);

  dispatchClick(app, "view-catalog-detail", "[data-catalog-steps-toggle]");
  assert.equal(vm.runInContext("state.catalog.stepsOpen", app.sandbox), false);
  html = app.els["catalog-detail"].innerHTML;
  assert.match(html, /aria-expanded="false"/);
  assert.match(html, /<ol id="instructions-steps"[^>]*\bhidden>/);
  assert.equal(app.calls.length, before, "toggling steps must not call the API");
});

test("the expanded catalog steps survive a language switch", async () => {
  const app = loadApp({ lang: "uk" });
  openDetail(app);
  dispatchClick(app, "view-catalog-detail", "[data-catalog-steps-toggle]");
  assert.equal(vm.runInContext("state.catalog.stepsOpen", app.sandbox), true);

  vm.runInContext('applyLanguage("en")', app.sandbox);
  await new Promise((resolve) => setImmediate(resolve));

  assert.equal(vm.runInContext("state.catalog.stepsOpen", app.sandbox), true);
  const html = app.els["catalog-detail"].innerHTML;
  assert.match(html, /aria-expanded="true"/);
  assert.match(html, />How to perform</);
  assert.match(html, /Lie on the bench/);
  const openOl = html.match(/<ol id="instructions-steps"[^>]*>/)[0];
  assert.equal(/\bhidden\b/.test(openOl), false);
  assert.match(html, /data-lang="en"/);
});

test("the language switch swaps the hidden steps without a refetch in either state", () => {
  const app = loadApp({ lang: "uk" });
  openDetail(app);
  const before = app.calls.length;

  // Collapsed: tapping the other option rewrites the hidden list.
  dispatchClick(app, "view-catalog-detail", "[data-instructions-lang]", { instructionsLang: "en" });
  assert.equal(vm.runInContext("state.catalog.original", app.sandbox), true);
  assert.match(app.els["instructions-steps"].innerHTML, /Lie on the bench/);
  assert.equal(app.els["instructions-steps"].dataset.lang, "en");

  // Tapping the already-active option changes nothing.
  dispatchClick(app, "view-catalog-detail", "[data-instructions-lang]", { instructionsLang: "en" });
  assert.equal(vm.runInContext("state.catalog.original", app.sandbox), true);
  assert.match(app.els["instructions-steps"].innerHTML, /Lie on the bench/);
  assert.equal(app.els["instructions-steps"].dataset.lang, "en");

  // Expanding paints the swapped list and keeps the switch state.
  dispatchClick(app, "view-catalog-detail", "[data-catalog-steps-toggle]");
  let html = app.els["catalog-detail"].innerHTML;
  assert.match(html, /aria-expanded="true"/);
  assert.match(html, /Lie on the bench/);
  assert.doesNotMatch(html, /Ляжте на лаву/);
  assert.match(html, /data-lang="en"/);
  assert.match(html, /class="instructions__lang-btn is-active"[^>]*data-instructions-lang="en"[^>]*aria-pressed="true">Оригінал</);

  // Tapping the Ukrainian option while expanded restores the primary list in place.
  dispatchClick(app, "view-catalog-detail", "[data-instructions-lang]", { instructionsLang: "uk" });
  assert.equal(vm.runInContext("state.catalog.original", app.sandbox), false);
  assert.match(app.els["instructions-steps"].innerHTML, /Ляжте на лаву/);
  assert.equal(app.els["instructions-steps"].dataset.lang, "uk");
  html = app.els["catalog-detail"].innerHTML;
  assert.match(html, /aria-expanded="true"/);
  assert.equal(app.calls.length, before, "language switches must not call the API");
});

test("closing the catalog detail resets the steps disclosure", () => {
  const app = loadApp({ lang: "uk" });
  openDetail(app);
  dispatchClick(app, "view-catalog-detail", "[data-catalog-steps-toggle]");
  assert.equal(vm.runInContext("state.catalog.stepsOpen", app.sandbox), true);
  vm.runInContext("closeCatalogDetail()", app.sandbox);
  assert.equal(vm.runInContext("state.catalog.stepsOpen", app.sandbox), false);
});
