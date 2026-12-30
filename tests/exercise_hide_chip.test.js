/* Behavioural checks for the hide/restore chip on the catalog detail screen.
 *
 * Run one case:   node tests/exercise_hide_chip.test.js <case>
 * Run all cases:  node tests/exercise_hide_chip.test.js
 *
 * `static/app.js` boots in a bare vm context with a stub DOM and a recording
 * `fetch`, so the chip is rendered by the real template and the tap runs the
 * real `toggleExerciseActive()`: one request, the real merge into every cache,
 * the real toast. Nothing here greps source text.
 */
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const APP_SOURCE = fs.readFileSync(path.join(ROOT, "static", "app.js"), "utf8");
const Draft = require(path.join(ROOT, "static", "draft.js"));
const I18n = require(path.join(ROOT, "static", "i18n.js"));

function stubNode(overrides) {
  const noop = () => {};
  const attributes = {};
  return Object.assign(
    {
      hidden: true,
      innerHTML: "",
      textContent: "",
      value: "",
      dataset: {},
      style: {},
      disabled: false,
      checked: false,
      classList: { add: noop, remove: noop, toggle: noop, contains: () => false },
      setAttribute: (name, value) => {
        attributes[name] = String(value);
      },
      getAttribute: (name) => (name in attributes ? attributes[name] : null),
      addEventListener: noop,
      appendChild: noop,
      querySelector: () => null,
      querySelectorAll: () => [],
      focus: noop,
    },
    overrides || {}
  );
}

function classTrackingNode() {
  const classes = new Set();
  const listeners = {};
  return stubNode({
    classList: {
      add: (name) => classes.add(name),
      remove: (name) => classes.delete(name),
      toggle: (name, force) => {
        const on = force === undefined ? !classes.has(name) : Boolean(force);
        if (on) classes.add(name);
        else classes.delete(name);
        return on;
      },
      contains: (name) => classes.has(name),
    },
    addEventListener: (name, fn) => {
      (listeners[name] || (listeners[name] = [])).push(fn);
    },
    __classes: classes,
    __click: () => {
      (listeners.click || []).forEach((fn) => fn({ target: null, preventDefault: () => {} }));
    },
  });
}

/* `respond(call)` returns `{status, body}`; every request is recorded with the
 * method and the parsed body so a case can assert the exact request shape. */
function loadApp(options) {
  const opts = options || {};
  const calls = [];
  const respond = opts.respond || (() => ({ status: 200, body: {} }));
  const nodes = {
    "#toast": stubNode(),
    "[data-exercise-active]": stubNode(),
    "#catalog-detail": stubNode(),
    "#catalog-list": stubNode(),
    "#detail-note-input": stubNode(),
    "#catalog-inactive-toggle": stubNode(),
    ...(opts.nodes || {}),
  };

  const noop = () => {};
  const document = {
    addEventListener: noop,
    querySelector: (selector) => (selector in nodes ? nodes[selector] : null),
    querySelectorAll: () => [],
    getElementById: () => null,
    createElement: stubNode,
    documentElement: stubNode(),
    body: stubNode(),
    readyState: "loading",
  };
  const fetchStub = (url, init) => {
    const settings = init || {};
    const call = {
      method: String(settings.method || "GET").toUpperCase(),
      url: String(url),
      body: settings.body === undefined ? null : JSON.parse(settings.body),
    };
    calls.push(call);
    const reply = respond(call) || { status: 200, body: {} };
    return Promise.resolve({
      ok: reply.status >= 200 && reply.status < 300,
      status: reply.status,
      statusText: reply.statusText || "",
      json: () => Promise.resolve(reply.body),
    });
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
    __calls: () => calls,
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return { sandbox, calls, nodes };
}

/* Helpers defined inside the sandbox so a case can call them next to the app's
 * own render functions. */
const HELPERS = `
function _afterBlock(html, marker) {
  const start = html.indexOf(marker);
  if (start < 0) return null;
  let depth = 0;
  let i = start;
  while (i < html.length) {
    const open = html.indexOf("<div", i);
    const close = html.indexOf("</div>", i);
    if (close < 0) return null;
    if (open >= 0 && open < close) {
      depth += 1;
      i = open + 4;
      continue;
    }
    depth -= 1;
    i = close + 6;
    if (depth === 0) return html.slice(i);
  }
  return null;
}

function _block(html, marker) {
  const after = _afterBlock(html, marker);
  if (after === null) return null;
  const start = html.indexOf(marker);
  return html.slice(start, html.length - after.length);
}

/* Every .chip button in a fragment, in document order, with the attributes the
 * hide/restore contract reads. */
function _chipButtons(html) {
  const out = [];
  const re = /<button([^>]*class="chip[^"]*"[^>]*)>([^<]*)<\\/button>/g;
  let match = re.exec(html || "");
  while (match) {
    const attrs = match[1];
    const read = (name) => {
      const found = new RegExp(name + '="([^"]*)"').exec(attrs);
      return found ? found[1] : null;
    };
    out.push({
      label: match[2].trim(),
      attrs,
      ariaExpanded: read("aria-expanded"),
      ariaControls: read("aria-controls"),
      ariaPressed: read("aria-pressed"),
      ariaDescribedby: read("aria-describedby"),
      danger: /chip--danger/.test(attrs),
      add: /chip--add/.test(attrs),
      activeAction: /data-exercise-active/.test(attrs),
      disabled: /\\sdisabled(\\s|$|=)/.test(attrs),
      selected: /chip--on/.test(attrs),
    });
    match = re.exec(html);
  }
  return out;
}

function _rowChips(exercise) {
  return _chipButtons(_block(detailActions(exercise), '<div class="exercise__controls detail-actions"'));
}

function _exercise(extra) {
  return Object.assign(
    {
      id: 5,
      name: "Тяга блока",
      name_en: "Lat pulldown",
      muscle_group_id: "back",
      muscle_group_name: "Спина",
      type: "compound",
      equipment: "cable",
      rep_range: "8-12",
      rest_seconds: 90,
      shoulder_safe: true,
      risk_zones: [],
      active: true,
      level: "beginner",
      source_id: "Lat_Pulldown",
      notes: "Сидіння 4, блок 6",
      instructions: ["Сядь рівно", "Тягни до грудей"],
      instructions_en: [],
      stepsLoaded: true,
      has_steps: true,
    },
    extra || {}
  );
}

function _resetCatalogFlags() {
  state.catalog.noteEdit = false;
  state.catalog.configureOpen = false;
  state.catalog.coachOpen = false;
  state.catalog.addOpen = false;
}

/* The minimal catalog world a detail screen needs: the row is in the pool, the
 * coach's id index, and (optionally) a loaded draft/session row. */
function _catalogWorld(exercise) {
  state.catalog.detail = exercise;
  state.catalog.pool = [exercise];
  state.exerciseIndex = new Map([[exercise.id, { ...exercise }]]);
  state.catalog.groups = [{ id: "back", name: "Спина", day: 1 }];
}
`;

const CASES = {
  /* Label, position and tint are read off the rendered row, not the source. */
  chipLabels: `
    (() => {
      state.ai.enabled = true;
      _resetCatalogFlags();
      const active = _exercise();
      const inactive = _exercise({ active: false });
      const pinned = _exercise({
        id: 9,
        name: "Скручування",
        source_id: "Crunches",
        muscle_group_id: "abs",
        muscle_group_name: "Прес",
      });
      const last = (chips) => chips[chips.length - 1];
      const pinnedHtml = catalogDetailHtml(pinned);
      const activeHtml = catalogDetailHtml(active);
      return {
        activeChips: _rowChips(active),
        inactiveChips: _rowChips(inactive),
        pinnedChips: _rowChips(pinned),
        activeLast: last(_rowChips(active)),
        inactiveLast: last(_rowChips(inactive)),
        pinnedLast: last(_rowChips(pinned)),
        pinnedHint: pinnedHtml.includes(
          '<p class="muted detail-actions__hint" id="catalog-hide-reason">'
            + "Фіксований слот генератора — приховати не можна</p>"
        ),
        activeHasHint: activeHtml.includes("catalog-hide-reason"),
        pinnedHintAfterRow:
          activeHtml.indexOf("detail-actions") < pinnedHtml.indexOf("catalog-hide-reason"),
        allLabels: _rowChips(active).map((chip) => chip.label),
      };
    })()
  `,

  /* Hiding: one DELETE, the chip flips, the active pool and id index drop it. */
  hideSendsOneDelete: `
    (async () => {
      state.ai.enabled = true;
      _resetCatalogFlags();
      const exercise = _exercise();
      _catalogWorld(exercise);
      state.session = {
        day: 1,
        date: "2026-12-10",
        exercises: [{ id: 11, exercise_id: exercise.id, active: true, name: exercise.name }],
      };
      state.workout = {
        day: 1,
        total_exercises: 1,
        warnings: [],
        groups: [{ muscle_group_id: "back", exercises: [{ ...exercise }] }],
      };
      const before = _rowChips(state.catalog.detail);
      await toggleExerciseActive();
      const after = _rowChips(state.catalog.detail);
      return {
        calls: __calls(),
        detailActive: state.catalog.detail.active,
        configFieldGone: !Object.prototype.hasOwnProperty.call(state.catalog, "configActive"),
        poolIds: state.catalog.pool.map((row) => row.id),
        indexHas: state.exerciseIndex.has(exercise.id),
        sessionRowActive: state.session.exercises[0].active,
        workoutRowActive: state.workout.groups[0].exercises[0].active,
        beforeLabel: before[before.length - 1].label,
        afterLabel: after[after.length - 1].label,
        afterChips: after.map((chip) => chip.label),
        toast: document.querySelector("#toast").textContent,
        toastIsError: document.querySelector("#toast").style.borderColor === "var(--danger)",
        detailOpen: Boolean(state.catalog.detail),
      };
    })()
  `,

  /* Restoring: one PATCH {active: true} from an exercise opened as inactive. */
  restoreSendsOnePatch: `
    (async () => {
      state.ai.enabled = true;
      _resetCatalogFlags();
      const exercise = _exercise({ active: false });
      _catalogWorld(exercise);
      state.session = null;
      state.workout = null;
      const before = _rowChips(state.catalog.detail);
      await toggleExerciseActive();
      const after = _rowChips(state.catalog.detail);
      return {
        calls: __calls(),
        detailActive: state.catalog.detail.active,
        poolIds: state.catalog.pool.map((row) => row.id),
        indexHas: state.exerciseIndex.has(exercise.id),
        beforeLabel: before[before.length - 1].label,
        afterLabel: after[after.length - 1].label,
        toast: document.querySelector("#toast").textContent,
      };
    })()
  `,

  /* The pinned core default never sends a request, tapped or not. */
  pinnedSendsNoRequest: `
    (async () => {
      state.ai.enabled = true;
      _resetCatalogFlags();
      const pinned = _exercise({
        id: 9,
        name: "Скручування",
        source_id: "Crunches",
        muscle_group_id: "abs",
      });
      _catalogWorld(pinned);
      state.session = null;
      state.workout = null;
      await toggleExerciseActive();
      const after = _rowChips(state.catalog.detail);
      return {
        calls: __calls(),
        detailActive: state.catalog.detail.active,
        afterLabel: after[after.length - 1].label,
        disabled: after[after.length - 1].disabled,
      };
    })()
  `,

  /* A rejected request changes nothing and never claims success. */
  failureKeepsTheLabel: `
    (async () => {
      state.ai.enabled = true;
      _resetCatalogFlags();
      const exercise = _exercise();
      _catalogWorld(exercise);
      state.session = null;
      state.workout = null;
      await toggleExerciseActive();
      const after = _rowChips(state.catalog.detail);
      return {
        calls: __calls(),
        detailActive: state.catalog.detail.active,
        afterLabel: after[after.length - 1].label,
        toast: document.querySelector("#toast").textContent,
        toastIsError: document.querySelector("#toast").style.borderColor === "var(--danger)",
      };
    })()
  `,

  /* Hiding flips one fact; every other detail flow keeps working afterwards. */
  detailFlowsSurviveTheFlip: `
    (async () => {
      state.ai.enabled = true;
      _resetCatalogFlags();
      const exercise = _exercise();
      _catalogWorld(exercise);
      state.session = null;
      state.workout = null;
      await toggleExerciseActive();
      const hidden = state.catalog.detail.active === false;

      await toggleCatalogPanel("note");
      const noteOpen = state.catalog.noteEdit;
      const noteChips = _rowChips(state.catalog.detail);
      document.querySelector("#detail-note-input").value = "Нова нотатка";
      await saveDetailNote();
      const noteCalls = __calls().filter((call) => call.method === "PATCH");
      const noteSaved = state.catalog.detail.notes;

      await toggleCatalogPanel("config");
      const configOpen = state.catalog.configureOpen;
      const configPanel = catalogConfigPanel(state.catalog.detail);

      state.catalog.filters.only_inactive = true;
      renderCatalogInactiveToggle();
      const togglePressed = document.querySelector("#catalog-inactive-toggle")
        .getAttribute("aria-pressed");
      const query = Draft.catalogQuery({ only_inactive: true });
      state.catalog.filters.only_inactive = false;

      return {
        hidden,
        noteOpen,
        noteChipSelected: noteChips.filter((chip) => chip.label === "📝 Нотатка")[0].selected,
        noteCalls,
        noteSaved,
        configOpen,
        configHasActiveControl: configPanel.includes("data-config-active"),
        configLabelAbsent: !configPanel.includes("У генераторі"),
        togglePressed,
        query,
      };
    })()
  `,

  /* The settings panel renders no visibility control at all: the slot carries
   * the form, while the only hide/restore control stays in the actions row. */
  panelHasNoVisibilityControl: `
    (() => {
      state.ai.enabled = true;
      _resetCatalogFlags();
      state.catalog.configureOpen = true;
      const slotOf = (exercise) => {
        const html = catalogDetailHtml(exercise);
        return _block(html, '<div id="catalog-config-slot">') || "";
      };
      const active = _exercise();
      const inactive = _exercise({ active: false });
      const pinned = _exercise({
        id: 9,
        name: "Скручування",
        source_id: "Crunches",
        muscle_group_id: "abs",
        muscle_group_name: "Прес",
      });
      const pinnedChips = _rowChips(pinned);
      return {
        activeSlot: slotOf(active),
        inactiveSlot: slotOf(inactive),
        pinnedSlot: slotOf(pinned),
        pinnedChips: pinnedChips.map((chip) => chip.label),
        pinnedChipDisabled: pinnedChips[pinnedChips.length - 1].disabled,
      };
    })()
  `,

  /* The panel saves one PATCH with only the fields it owns — never `active`. */
  panelSaveSendsNoActive: `
    (async () => {
      state.ai.enabled = true;
      _resetCatalogFlags();
      const exercise = _exercise();
      _catalogWorld(exercise);
      state.session = null;
      state.workout = null;
      $("#config-name").value = exercise.name;
      $("#config-reps").value = "10-12";
      $("#config-rest").value = "90";
      $("#config-type").value = exercise.type;
      $("#config-equipment").value = exercise.equipment;
      /* No zone ticked and none stored: the clean form sends no risk_zones. */
      $("#config-zone-shoulder").checked = false;
      $("#config-zone-knee").checked = false;
      $("#config-zone-lower_back").checked = false;
      $("#config-zone-elbow_wrist").checked = false;
      $("#config-steps").value = exercise.instructions.join(String.fromCharCode(10));
      $("#config-notes").value = exercise.notes;
      const fields = collectConfigPatch(exercise);
      state.catalog.configureOpen = true;
      await saveCatalogConfig();
      const mutations = __calls().filter((call) => call.method !== "GET");
      const panelClosed = state.catalog.configureOpen === false;
      const toast = document.querySelector("#toast").textContent;
      /* A second save on the now-clean form sends nothing at all. */
      const before = __calls().length;
      state.catalog.configureOpen = true;
      await saveCatalogConfig();
      return {
        fields,
        mutations,
        panelClosed,
        toast,
        secondMutations: __calls().slice(before).filter((call) => call.method !== "GET"),
        secondToast: document.querySelector("#toast").textContent,
      };
    })()
  `,
  /* The pressed «Показати вимкнені» renders a hidden-only pool: every card
   * carries the inactive modifier, the count pill counts the hidden rows, and
   * an empty pool exposes the empty state. */
  catalogInactivePool: `
    (() => {
      state.ai.enabled = true;
      const hidden = [
        _exercise({ id: 5, active: false }),
        _exercise({ id: 6, name: "Тяга горизонтального блока", active: false }),
      ];
      state.catalog.filters.only_inactive = true;
      state.catalog.pool = hidden;
      renderCatalog();
      const toggle = $("#catalog-inactive-toggle");
      const list = $("#catalog-list");
      const empty = $("#catalog-empty");
      const count = $("#catalog-count");
      const filled = {
        pressed: toggle.getAttribute("aria-pressed"),
        chipOn: toggle.classList.contains("chip--on"),
        countText: count.textContent,
        hiddenCount: hidden.length,
        cards: (list.innerHTML.match(/<article class="catalog-card/g) || []).length,
        inactiveCards: (list.innerHTML.match(/catalog-card--inactive/g) || []).length,
        emptyHidden: empty.hidden,
      };
      state.catalog.pool = [];
      renderCatalog();
      return {
        ...filled,
        emptyPoolHidden: empty.hidden,
        emptyPoolCount: count.textContent,
        emptyPoolPressed: toggle.getAttribute("aria-pressed"),
      };
    })()
  `,

  /* Tapping the chip twice toggles the pressed contract and issues a
   * hidden-only GET followed by the bare active-list GET. */
  inactiveToggleClickPath: `
    (async () => {
      state.ai.enabled = true;
      const wait = () => new Promise((resolve) => setTimeout(resolve, 0));
      state.catalog.groups = [{ id: "back", name: "Спина" }];
      state.catalog.pool = [];
      state.catalog.filters = { group: "", q: "", equipment: "", level: "", only_inactive: false };
      wireEvents();
      const toggle = $("#catalog-inactive-toggle");
      toggle.__click();
      await wait();
      const first = {
        pressed: toggle.getAttribute("aria-pressed"),
        chipOn: toggle.classList.contains("chip--on"),
      };
      const firstCalls = __calls().filter((call) => call.url.startsWith("/api/exercises"));
      toggle.__click();
      await wait();
      const second = {
        pressed: toggle.getAttribute("aria-pressed"),
        chipOn: toggle.classList.contains("chip--on"),
      };
      const secondCalls = __calls().filter((call) => call.url.startsWith("/api/exercises"));
      return {
        firstPressed: first.pressed,
        firstChipOn: first.chipOn,
        firstUrl: firstCalls.length ? firstCalls[firstCalls.length - 1].url : null,
        secondPressed: second.pressed,
        secondChipOn: second.chipOn,
        secondUrl: secondCalls.length ? secondCalls[secondCalls.length - 1].url : null,
      };
    })()
  `,
};

/* One responder shared by the behaviour cases: the exercise starts absent from
 * the active list and the DELETE/PATCH flip it, so the follow-up GETs prove the
 * pool and the id index were really re-read. */
function flippableResponder(exercise) {
  let hidden = false;
  return (call) => {
    if (call.method === "DELETE") {
      hidden = true;
      return { status: 200, body: { ...exercise, active: false } };
    }
    if (call.method === "PATCH") {
      if (call.body && call.body.active === true) hidden = false;
      return {
        status: 200,
        body: { ...exercise, ...(call.body || {}), active: !hidden },
      };
    }
    return { status: 200, body: hidden ? [] : [exercise] };
  };
}

async function runCase(name) {
  const exercise = {
    id: 5,
    name: "Тяга блока",
    name_en: "Lat pulldown",
    muscle_group_id: "back",
    muscle_group_name: "Спина",
    type: "compound",
    equipment: "cable",
    rep_range: "8-12",
    rest_seconds: 90,
    shoulder_safe: true,
    risk_zones: [],
    active: true,
    level: "beginner",
    source_id: "Lat_Pulldown",
    notes: "Сидіння 4, блок 6",
    has_steps: true,
  };
  let responder = flippableResponder(exercise);
  let nodes = {};
  if (name === "pinnedSendsNoRequest") {
    nodes = { "[data-exercise-active]": stubNode({ disabled: true }) };
  }
  if (name === "failureKeepsTheLabel") {
    responder = (call) => {
      if (call.method === "DELETE") {
        return { status: 500, statusText: "Server Error", body: { detail: "Не вдалося" } };
      }
      return { status: 200, body: [exercise] };
    };
  }
  if (name === "catalogInactivePool") {
    nodes = {
      "#catalog-count": stubNode(),
      "#catalog-empty": stubNode(),
      "#catalog-inactive-toggle": classTrackingNode(),
    };
  }
  if (name === "inactiveToggleClickPath") {
    nodes = {
      "#catalog-count": stubNode(),
      "#catalog-empty": stubNode(),
      "#catalog-inactive-toggle": classTrackingNode(),
    };
  }
  if (name === "panelSaveSendsNoActive") {
    /* The panel's controls are looked up by id; the case fills them in itself. */
    nodes = {
      "#config-name": stubNode(),
      "#config-reps": stubNode(),
      "#config-rest": stubNode(),
      "#config-type": stubNode(),
      "#config-equipment": stubNode(),
      "#config-zone-shoulder": stubNode(),
      "#config-zone-knee": stubNode(),
      "#config-zone-lower_back": stubNode(),
      "#config-zone-elbow_wrist": stubNode(),
      "#config-steps": stubNode(),
      "#config-notes": stubNode(),
    };
  }
  const harness = loadApp({ respond: (call) => responder(call), nodes });
  return vm.runInContext(HELPERS + CASES[name], harness.sandbox);
}

async function runAll() {
  const out = {};
  for (const name of Object.keys(CASES)) {
    out[name] = await runCase(name);
  }
  return out;
}

const name = process.argv[2];
if (name) {
  if (!CASES[name]) {
    console.error(`unknown case: ${name}`);
    process.exit(2);
  }
  runCase(name).then((value) => process.stdout.write(JSON.stringify(value)));
} else {
  runAll().then((results) => process.stdout.write(JSON.stringify(results, null, 2)));
}
