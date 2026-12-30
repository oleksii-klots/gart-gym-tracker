/* Session note input under Android IME composition (issue #68 F13).
 *
 * The contract: the «Нотатка до тренування» textarea is never overwritten by a
 * feedback repaint while the user is editing it (dirty input or an open IME
 * composition), and saving feedback does not rebuild the exercise list under
 * the user's fingers. A clean field still follows the loaded session.
 *
 * Run one case:   node tests/session_note_input.test.js <case>
 * Run all cases:  node tests/session_note_input.test.js
 */
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const APP_SOURCE = fs.readFileSync(path.join(ROOT, "static", "app.js"), "utf8");
const Draft = require(path.join(ROOT, "static", "draft.js"));
const I18n = require(path.join(ROOT, "static", "i18n.js"));

function loadApp() {
  const noop = () => {};
  const makeEl = (id) => ({
    id,
    hidden: true,
    innerHTML: "",
    textContent: "",
    value: "",
    dataset: {},
    style: {},
    disabled: false,
    checked: false,
    classList: { add: noop, remove: noop, toggle: noop, contains: () => false },
    setAttribute: noop,
    getAttribute: () => null,
    addEventListener: noop,
    appendChild: noop,
    querySelector: () => null,
    querySelectorAll: () => [],
    focus: noop,
  });
  const els = {};
  const byId = (id) => {
    if (!els[id]) els[id] = makeEl(id);
    return els[id];
  };
  const document = {
    addEventListener: noop,
    querySelector: (selector) => {
      if (typeof selector !== "string" || selector[0] !== "#") return null;
      return byId(selector.slice(1));
    },
    querySelectorAll: () => [],
    getElementById: (id) => byId(id),
    createElement: () => makeEl(""),
    documentElement: makeEl("html"),
    body: makeEl("body"),
    readyState: "loading",
  };
  const calls = [];
  let jsonHook = null;
  const fetchStub = (url, options) => {
    const opts = options || {};
    calls.push({ url: String(url), method: opts.method || "GET", body: opts.body || null });
    return Promise.resolve({
      ok: true,
      status: 200,
      json: async () => {
        if (jsonHook) jsonHook();
        return fetchStub.answer;
      },
    });
  };
  fetchStub.answer = {};
  const sandbox = {
    Draft,
    I18n,
    document,
    console,
    window: {
      addEventListener: noop,
      removeEventListener: noop,
      scrollY: 0,
      scrollTo: noop,
      matchMedia: () => ({ matches: false, addEventListener: noop }),
    },
    navigator: { onLine: true, serviceWorker: { register: () => Promise.resolve() } },
    localStorage: { getItem: () => null, setItem: noop, removeItem: noop },
    location: { href: "http://localhost/", origin: "http://localhost", pathname: "/" },
    fetch: fetchStub,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    alert: noop,
    confirm: () => false,
    URL,
    URLSearchParams,
    Intl,
    AbortController,
  };
  sandbox.globalThis = sandbox;
  sandbox.__els = els;
  sandbox.__byId = byId;
  sandbox.__calls = calls;
  sandbox.__answer = (value) => { fetchStub.answer = value; };
  sandbox.__onJson = (fn) => { jsonHook = fn; };
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return sandbox;
}

const CASES = {
  /* A dirty field (user typed, save not completed) survives a repaint. */
  keeps_dirty_note_on_render() {
    const app = loadApp();
    const els = app.__els;
    const notes = app.__byId("session-notes");
    vm.runInContext(
      'state.session = { id: 1, feel_rating: null, user_notes: "стара нотатка" };' +
      'state.feedback.notesDirty = true;',
      app,
    );
    notes.value = "привіт";
    vm.runInContext("renderFeedback()", app);
    return { value: notes.value, dirty: vm.runInContext("state.feedback.notesDirty", app) };
  },

  /* An open IME composition keeps the composed Cyrillic text even when the
   * field is not marked dirty yet. */
  keeps_composing_note_on_render() {
    const app = loadApp();
    const els = app.__els;
    const notes = app.__byId("session-notes");
    vm.runInContext(
      'state.session = { id: 1, feel_rating: null, user_notes: null };' +
      'state.feedback.notesDirty = false;' +
      'state.feedback.notesComposing = true;',
      app,
    );
    notes.value = "прив";
    vm.runInContext("renderFeedback()", app);
    return { value: notes.value };
  },

  /* A clean field still follows the loaded session (e.g. switching sessions). */
  syncs_clean_field_from_session() {
    const app = loadApp();
    const els = app.__els;
    const notes = app.__byId("session-notes");
    vm.runInContext(
      'state.session = { id: 2, feel_rating: null, user_notes: "збережене" };' +
      'state.feedback.notesDirty = false;' +
      'state.feedback.notesComposing = false;',
      app,
    );
    notes.value = "старе";
    vm.runInContext("renderFeedback()", app);
    return { value: notes.value };
  },

  /* Typing more while the PATCH is in flight keeps the newer text and leaves
   * the field dirty; the response must not overwrite it. */
  async save_keeps_text_typed_during_request() {
    const app = loadApp();
    const els = app.__els;
    const notes = app.__byId("session-notes");
    vm.runInContext(
      'state.session = { id: 1, feel_rating: null, user_notes: null };' +
      'state.feedback.notesDirty = true;',
      app,
    );
    notes.value = "привіт";
    app.__answer({ id: 1, feel_rating: null, user_notes: "привіт" });
    app.__onJson(() => { notes.value = "привіт ще"; });
    await vm.runInContext("(async () => { await saveFeedback(); })()", app);
    return { value: notes.value, dirty: vm.runInContext("state.feedback.notesDirty", app) };
  },

  /* A completed save clears the dirty flag and repaints feedback only: the
   * exercise list below is untouched (no renderSession()). */
  async save_clears_dirty_without_rebuilding_session() {
    const app = loadApp();
    const els = app.__els;
    const notes = app.__byId("session-notes");
    const output = app.__byId("session-output");
    vm.runInContext(
      'state.session = { id: 1, feel_rating: null, user_notes: null };' +
      'state.feedback.notesDirty = true;',
      app,
    );
    notes.value = "привіт";
    output.innerHTML = "sentinel";
    app.__answer({ id: 1, feel_rating: null, user_notes: "привіт" });
    await vm.runInContext("(async () => { await saveFeedback(); })()", app);
    return {
      value: notes.value,
      dirty: vm.runInContext("state.feedback.notesDirty", app),
      output: output.innerHTML,
    };
  },
};

const name = process.argv[2];
const run = async () => {
  if (name) {
    const value = await CASES[name]();
    console.log(JSON.stringify(value));
    return;
  }
  for (const key of Object.keys(CASES)) {
    const value = await CASES[key]();
    console.log(JSON.stringify({ case: key, ...value }));
  }
};
run().catch((err) => { console.error(err); process.exit(1); });
