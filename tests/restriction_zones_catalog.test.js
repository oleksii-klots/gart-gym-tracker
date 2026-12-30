/* DOM-free rendering checks for the restriction-zone catalog surface: the ⚠
 * marker on a card and on the detail screen, and the four-checkbox «Ризик для
 * зон» group in the create form and the «Налаштувати» panel.
 *
 * Run one case:   node tests/restriction_zones_catalog.test.js <case>
 * Run all cases:  node tests/restriction_zones_catalog.test.js
 *
 * tests/test_restriction_zones_catalog.py runs each case from a pytest test
 * named after the contract, so a failure names the rule that broke.
 */
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const APP_SOURCE = fs.readFileSync(path.join(ROOT, "static", "app.js"), "utf8");
const Draft = require(path.join(ROOT, "static", "draft.js"));
const I18n = require(path.join(ROOT, "static", "i18n.js"));

/* `static/app.js` is a classic script whose only top-level side effect is the
 * DOMContentLoaded listener, so it loads in a bare context as soon as the
 * browser globals exist. Every render function then runs for real. */
function loadApp() {
  const noop = () => {};
  const stubNode = () => ({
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
  const document = {
    addEventListener: noop,
    querySelector: () => null,
    querySelectorAll: () => [],
    getElementById: () => null,
    createElement: stubNode,
    documentElement: stubNode(),
    body: stubNode(),
    readyState: "loading",
  };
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
      AudioContext: function AudioContextStub() {
        return {
          currentTime: 0,
          destination: {},
          createOscillator: () => ({
            type: "",
            frequency: { value: 0, setValueAtTime: noop },
            connect: noop,
            start: noop,
            stop: noop,
          }),
          createGain: () => ({
            connect: noop,
            gain: { value: 0, setValueAtTime: noop, exponentialRampToValueAtTime: noop },
          }),
          suspend: () => Promise.resolve(),
          resume: () => Promise.resolve(),
          close: noop,
        };
      },
    },
    navigator: { onLine: true, serviceWorker: { register: () => Promise.resolve() } },
    localStorage: { getItem: () => null, setItem: noop, removeItem: noop },
    location: { href: "http://localhost/", origin: "http://localhost", pathname: "/" },
    fetch: () => Promise.reject(new Error("offline")),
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
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return sandbox;
}

/* One catalog exercise, shaped exactly like the API payload. */
const EXERCISE = `{
  id: 5,
  name: "Жим ногами",
  name_en: "Leg press",
  source_id: null,
  muscle_group_id: "quads",
  muscle_group_name: "Квадрицепс",
  type: "compound",
  equipment: "machine",
  rep_range: "8-12",
  rest_seconds: 90,
  shoulder_safe: true,
  risk_zones: ["knee", "lower_back"],
  active: true,
  level: null,
  secondary_muscles: null,
  notes: null,
  instructions: [],
  instructions_en: [],
  stepsLoaded: true,
  has_steps: false
}`;

const CASES = {
  /* A card names every risky zone, in the payload's fixed order. */
  cardMarker: `
    (() => {
      const html = catalogCard(${EXERCISE});
      const name = html.slice(html.indexOf('<span class="exercise__name">'));
      return { name: name.slice(0, name.indexOf("</span>") + 7) };
    })()
  `,

  /* The detail screen's heading carries the same marker. */
  detailMarker: `
    (() => {
      state.catalog.detail = ${EXERCISE};
      const html = catalogDetailHtml(${EXERCISE});
      const head = html.slice(html.indexOf('<h2 class="exercise__name">'));
      return { head: head.slice(0, head.indexOf("</h2>") + 5) };
    })()
  `,

  /* A clean exercise carries no marker on either surface. */
  cleanExerciseHasNoMarker: `
    (() => {
      const clean = Object.assign({}, ${EXERCISE}, { risk_zones: [], knee_safe: 1 });
      const card = catalogCard(clean);
      const detail = catalogDetailHtml(clean);
      return { card: card.indexOf("⚠") === -1, detail: detail.indexOf("⚠") === -1 };
    })()
  `,

  /* The create form's group: four checkboxes, one legend, fixed order. */
  createFormZoneGroup: `
    (() => {
      const html = zoneCheckboxes("new-exercise-zone", []).split("&#39;").join("'");
      return {
        ids: ["shoulder", "knee", "lower_back", "elbow_wrist"]
          .map((zone) => html.indexOf('id="new-exercise-zone-' + zone + '"') >= 0),
        labels: ["Плече", "Коліно", "Поперек", "Лікоть / зап'ястя"]
          .map((label) => html.indexOf(label) >= 0),
        checked: html.indexOf("checked") >= 0,
        order: ["shoulder", "knee", "lower_back", "elbow_wrist"]
          .map((zone) => html.indexOf('id="new-exercise-zone-' + zone + '"')),
      };
    })()
  `,

  /* The panel's group mirrors the stored zones and carries no shoulder-only box. */
  configPanelZoneGroup: `
    (() => {
      state.catalog.configureOpen = true;
      const html = catalogConfigPanel(${EXERCISE});
      const kneeAt = html.indexOf('id="config-zone-knee"');
      const knee = html.slice(kneeAt, html.indexOf(">", kneeAt));
      return {
        title: html.indexOf("Ризик для зон") >= 0,
        zones: ["shoulder", "knee", "lower_back", "elbow_wrist"]
          .map((zone) => html.indexOf('id="config-zone-' + zone + '"') >= 0),
        kneeChecked: /checked/.test(knee),
        shoulderChecked: /checked/.test(
          html.slice(html.indexOf('id="config-zone-shoulder"'),
                    html.indexOf(">", html.indexOf('id="config-zone-shoulder"')))
        ),
        shoulderOnlyControl: html.indexOf("Безпечна для плечей") >= 0,
        noOldId: html.indexOf("config-shoulder") === -1,
      };
    })()
  `,
};

function runAll() {
  const ctx = loadApp();
  const out = {};
  for (const [name, body] of Object.entries(CASES)) {
    out[name] = vm.runInContext(body, ctx);
  }
  return out;
}

const name = process.argv[2];
if (name) {
  if (!CASES[name]) {
    console.error(`unknown case: ${name}`);
    process.exit(2);
  }
  const ctx = loadApp();
  process.stdout.write(JSON.stringify(vm.runInContext(CASES[name], ctx)));
} else {
  process.stdout.write(JSON.stringify(runAll(), null, 2));
}
