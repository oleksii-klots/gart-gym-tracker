/* DOM-free checks for the zone-aware coach preset chip (`2026-12-12-ai-active-zones`).
 *
 * The contract:
 *
 * * the safety chip names the zones the user actually restricted, in the
 *   canonical order and with the labels the restriction chips use —
 *   «🛡️ Безпека: Коліно, Поперек»;
 * * with no zone active — or before the stored set is known — it reads the
 *   neutral «🛡️ Безпека»;
 * * the chip sends `mode: "safety"`, never the legacy `shoulder_safety`;
 * * the glyph survives the change (it decorates the label, never replaces it).
 *
 * Run one case:   node tests/ai_active_zones.test.js <case>
 * Run all cases:  node tests/ai_active_zones.test.js
 *
 * tests/test_ai_active_zones.py runs each case from a pytest test named after
 * the contract, so a failure names the rule that broke.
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
    isConnected: false,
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
  const fetchStub = async (url, options) => {
    const opts = options || {};
    calls.push({ url: String(url), method: opts.method || "GET", body: opts.body || null });
    return {
      ok: true,
      status: 200,
      statusText: "",
      json: async () => ({ answer: "Ок", suggested_exercise_ids: [] }),
    };
  };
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
  sandbox.__calls = calls;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  /* The rendered preset row: one entry per `data-coach-mode` button, holding the
   * mode it sends and the label the user reads. */
  vm.runInContext(
    `
    function __presets(html) {
      const pattern = new RegExp(
        '<button class="chip" type="button" data-coach-mode="([a-z_]+)">([^<]*)</button>',
        "g"
      );
      const out = [];
      let match = pattern.exec(html);
      while (match) {
        out.push({ mode: match[1], label: match[2] });
        match = pattern.exec(html);
      }
      return out;
    }
    function __glyphs(text) {
      return Array.from(text).filter((char) => char.codePointAt(0) > 0x2100).length;
    }
  `,
    sandbox
  );
  return sandbox;
}

const CASES = {
  /* The chip names the restricted zones in the canonical order, whatever order
   * the stored set happens to be in. */
  safetyChipNamesTheActiveZonesInTheFixedOrder: `
    (() => {
      const label = (zones) => {
        state.restrictions = zones;
        const presets = __presets(coachPanel(3, "catalog"));
        const chip = presets.find((preset) => preset.mode === "safety");
        return {
          label: chip ? chip.label : null,
          glyphs: chip ? __glyphs(chip.label) : 0,
          modes: presets.map((preset) => preset.mode),
        };
      };
      return {
        kneeAndBack: label(["lower_back", "knee"]),
        everything: label(["elbow_wrist", "shoulder", "knee", "lower_back"]),
      };
    })()
  `,

  /* No zone active is the neutral label, and an unknown stored set is not "all
   * zones": both read «🛡️ Безпека». */
  safetyChipIsNeutralWithoutAnActiveZone: `
    (() => {
      const label = (zones) => {
        state.restrictions = zones;
        const chip = __presets(coachPanel(3, "catalog")).find((preset) => preset.mode === "safety");
        return { label: chip ? chip.label : null, glyphs: chip ? __glyphs(chip.label) : 0 };
      };
      return { empty: label([]), unknown: label(null), shoulderOnly: label(["shoulder"]) };
    })()
  `,

  /* The chip's own handler sends the current mode string, so the panel cannot
   * drift from the preset it renders. */
  safetyChipSendsTheSafetyMode: `
    (async () => {
      const modeButton = { dataset: { coachMode: "safety" } };
      const panel = {
        dataset: { coachKey: "catalog:3", exerciseId: "3" },
        querySelector: () => null,
      };
      const event = {
        target: {
          closest: (selector) =>
            selector === "[data-coach-panel]"
              ? panel
              : selector === "[data-coach-mode]"
                ? modeButton
                : null,
        },
      };
      const handled = handleCoachClick(event);
      await new Promise((resolve) => setTimeout(resolve, 0));
      const post = __calls.find((call) => call.url.includes("/api/ai/exercise-coach"));
      const body = post ? JSON.parse(post.body) : null;
      return {
        handled,
        mode: body ? body.mode : null,
        exerciseId: body ? body.exercise_id : null,
        posts: __calls.filter((call) => call.url.includes("/api/ai/exercise-coach")).length,
      };
    })()
  `,
};

async function runAll() {
  const out = {};
  for (const [name, body] of Object.entries(CASES)) {
    const ctx = loadApp();
    out[name] = await vm.runInContext(body, ctx);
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
  Promise.resolve(vm.runInContext(CASES[name], ctx)).then((value) => {
    process.stdout.write(JSON.stringify(value));
  });
} else {
  runAll().then((out) => process.stdout.write(JSON.stringify(out, null, 2)));
}
