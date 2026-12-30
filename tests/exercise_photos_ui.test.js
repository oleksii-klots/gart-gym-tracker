/* Custom-exercise-photos UI contract (`2026-12-23-custom-exercise-photos`, §5–§6).
 *
 * Runs the real `static/app.js` renderers and handlers in a bare vm context
 * with a stub DOM, a recorded fetch and a stub local runtime, so the photo
 * frame URLs, the state merge, the local object-URL cache, the pre-decode
 * helper, the create/Configure photo fieldset and the save orchestration are
 * exercised as values and requests rather than as a snapshot of copy.
 *
 * Run one case:   node tests/exercise_photos_ui.test.js <case> [lang]
 * Run all cases:  node tests/exercise_photos_ui.test.js
 *
 * tests/test_exercise_photos_ui.py runs each case from a pytest test named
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
const LANG_KEY = "gymTracker." + "lang";

function makeEl(id) {
  const attrs = {};
  const classes = new Set();
  return {
    id,
    hidden: true,
    innerHTML: "",
    outerHTML: "",
    textContent: "",
    value: "",
    src: "",
    className: "",
    disabled: false,
    checked: false,
    dataset: {},
    style: {},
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
    removeAttribute: (name) => { delete attrs[name]; },
    addEventListener: () => {},
    appendChild: () => {},
    querySelector: () => null,
    querySelectorAll: () => [],
    focus: () => {},
    click: () => {},
    contains: () => false,
  };
}

function loadApp({ lang = "uk", runtime = "docker" } = {}) {
  const els = {};
  const byId = (id) => {
    if (!els[id]) els[id] = makeEl(id);
    return els[id];
  };
  const storage = {};
  if (lang) storage[LANG_KEY] = lang;
  const document = {
    title: "",
    documentElement: makeEl("html"),
    body: { classList: { add: () => {}, remove: () => {} } },
    addEventListener: () => {},
    querySelector: (selector) => (typeof selector === "string" && selector[0] === "#"
      ? byId(selector.slice(1)) : null),
    querySelectorAll: () => [],
    getElementById: (id) => byId(id),
    createElement: (tag) => {
      if (tag === "canvas") {
        const canvas = {
          width: 0,
          height: 0,
          getContext: () => ({
            drawImage: (...args) => { drawLog.push(args.map((a) => (a && a.width ? a.width + "x" + a.height : a))); },
          }),
          toBlob: (cb, type, quality) => {
            toBlobLog.push({ type, quality, width: canvas.width, height: canvas.height });
            sandbox.__toBlobImpl(type, quality, cb, canvas);
          },
        };
        return canvas;
      }
      return makeEl(tag);
    },
  };
  const drawLog = [];
  const toBlobLog = [];
  const objectUrlState = { created: [], revoked: [] };
  const fetchCalls = [];
  const localCalls = [];
  class FakeFileReader {
    readAsDataURL(blob) {
      this.result = "data:" + (blob && blob.type ? blob.type : "image/webp") + ";base64,QUJD";
      if (typeof this.onload === "function") this.onload();
    }
  }
  class FakeImage {
    constructor() {
      this.naturalWidth = 0;
      this.naturalHeight = 0;
    }
    set src(value) {
      this._src = value;
      if (typeof this.onerror === "function") this.onerror();
    }
    get src() { return this._src; }
  }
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
      __GYM_RUNTIME__: runtime,
      GymLocalRuntime: {
        request: async (url, options) => {
          localCalls.push(url);
          return sandbox.__localResponder(url, options);
        },
      },
    },
    navigator: { onLine: true },
    localStorage: {
      getItem: (key) => (key in storage ? storage[key] : null),
      setItem: (key, value) => { storage[key] = String(value); },
      removeItem: (key) => { delete storage[key]; },
    },
    location: { href: "http://localhost/", origin: "http://localhost", pathname: "/" },
    fetch: async (url, options = {}) => {
      const method = String(options.method || "GET").toUpperCase();
      const body = options.body === undefined || options.body === null ? null : JSON.parse(options.body);
      const entry = { url: String(url), method, body };
      fetchCalls.push(entry);
      return sandbox.__fetchResponder(entry);
    },
    URL: {
      createObjectURL: (blob) => {
        const value = "blob:obj-" + (objectUrlState.created.length + 1);
        objectUrlState.created.push({ url: value, blob });
        return value;
      },
      revokeObjectURL: (value) => { objectUrlState.revoked.push(value); },
    },
    URLSearchParams,
    Intl,
    AbortController,
    confirm: () => false,
    createImageBitmap: (file) => sandbox.__bitmapImpl(file),
    __bitmapImpl: async () => ({ width: 1200, height: 800, close: () => {} }),
    __toBlobImpl: (type, quality, cb) => cb({
      type: type === "image/webp" ? "image/webp" : "image/jpeg",
      size: 4,
    }),
    __fetchResponder: async () => ({
      ok: true,
      status: 200,
      json: async () => ({}),
      text: async () => "{}",
      blob: async () => ({}),
    }),
    __localResponder: async (url) => ({
      ok: true,
      status: 200,
      blob: async () => ({ url }),
    }),
    __drawLog: drawLog,
    __toBlobLog: toBlobLog,
    __fetchCalls: fetchCalls,
    __localCalls: localCalls,
    __objectUrlState: objectUrlState,
    FileReader: FakeFileReader,
    Image: FakeImage,
    setTimeout: () => 1,
    clearTimeout: () => {},
    setInterval: () => 1,
    clearInterval: () => {},
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(APP_SOURCE, sandbox, { filename: "static/app.js" });
  return { sandbox, els, byId };
}

const HELPERS = `
  function __resp(data, status) {
    const code = status === undefined ? 200 : status;
    return {
      ok: code >= 200 && code < 300,
      status: code,
      json: async () => data,
      text: async () => JSON.stringify(data),
      blob: async () => data,
    };
  }
  function __exercise(extra) {
    return Object.assign({
      id: 9,
      name: "Моя вправа",
      name_en: null,
      muscle_group_id: "chest",
      muscle_group_name: "Груди",
      type: "compound",
      equipment: "barbell",
      measure: "reps",
      rep_range: "8-12",
      rest_seconds: 90,
      level: "beginner",
      risk_zones: [],
      secondary_muscles: [],
      instructions: ["Підніми ноги"],
      instructions_en: [],
      notes: "",
      active: true,
      source_id: null,
      has_custom_photos: false,
      photo_updated_at: null,
    }, extra || {});
  }
  function __fillCreateForm() {
    document.getElementById("new-exercise-name").value = "Моя вправа";
    document.getElementById("new-exercise-reps").value = "8-12";
    document.getElementById("new-exercise-group").value = "chest";
    document.getElementById("new-exercise-rest").value = "90";
    document.getElementById("new-exercise-type").value = "compound";
    document.getElementById("new-exercise-equipment").value = "barbell";
    document.getElementById("new-exercise-steps").value = "";
    document.getElementById("new-exercise-notes").value = "";
  }
  function __fillConfigFields(ex) {
    document.getElementById("config-name").value = ex.name || "";
    document.getElementById("config-reps").value = ex.rep_range || "";
    document.getElementById("config-rest").value = String(ex.rest_seconds || "");
    document.getElementById("config-type").value = ex.type || "";
    document.getElementById("config-equipment").value = ex.equipment || "";
    document.getElementById("config-steps").value = (ex.instructions || []).join("\\n");
    document.getElementById("config-notes").value = ex.notes || "";
  }
`;

const CASES = {
  /* §6.7 bilingual photo copy and emoji-free aria labels. */
  photoCopy: `
    (() => ({
      legend: T("catalog.form.photosLegend"),
      hint: T("catalog.form.photosHint"),
      start: T("catalog.form.photoStart"),
      end: T("catalog.form.photoEnd"),
      pairRequired: T("catalog.photoPairRequired"),
      unreadable: T("catalog.photoUnreadable"),
      choose: T("btn.photoChoose"),
      replace: T("btn.photoReplace"),
      remove: T("btn.photoRemove"),
      ariaChoose: T("label.photoChooseAria", { slot: T("catalog.form.photoStart") }),
      ariaReplace: T("label.photoReplaceAria", { slot: T("catalog.form.photoEnd") }),
      ariaRemove: T("label.photoRemoveAria", { slot: T("catalog.form.photoStart") }),
    }))()
  `,

  /* §5.1 photoFrames in Docker and local mode: custom URL shape, curated
   * pair carries the PHOTO_ASSET_VERSION query, seeded rows null. */
  photoFramesModes: `
    (() => {
      const custom = { id: 9, source_id: null, has_custom_photos: true,
        photo_updated_at: "2026-12-23T10:20:30.123456Z" };
      const customNoStamp = { id: 9, has_custom_photos: true, photo_updated_at: null };
      const curated = { id: 7, source_id: "Barbell_Deadlift" };
      const seeded = { id: 10, source_id: null };
      const sessionRow = { id: 77, exercise_id: 9, source_id: null,
        has_custom_photos: true, photo_updated_at: "2026-12-23T10:20:30.123456Z" };
      const version = Draft.PHOTO_ASSET_VERSION;
      if (version !== "gym-tracker-v78") throw new Error("unexpected photo version: " + version);
      const curatedExpected = {
        start: "/static/exercises/Barbell_Deadlift/0.webp?v=" + version,
        end: "/static/exercises/Barbell_Deadlift/1.webp?v=" + version,
      };
      const curatedLocalExpected = {
        start: "./static/exercises/Barbell_Deadlift/0.webp?v=" + version,
        end: "./static/exercises/Barbell_Deadlift/1.webp?v=" + version,
      };
      return {
        customDocker: Draft.photoFrames(custom),
        customLocal: Draft.photoFrames(custom, "local"),
        customNoStamp: Draft.photoFrames(customNoStamp),
        sessionRow: Draft.photoFrames(sessionRow),
        curatedDocker: Draft.photoFrames(curated),
        curatedLocal: Draft.photoFrames(curated, "local"),
        curatedExpected,
        curatedLocalExpected,
        seeded: Draft.photoFrames(seeded),
        nullExercise: Draft.photoFrames(null),
        emptySource: Draft.photoFrames({ id: 11, source_id: "", has_custom_photos: false }),
      };
    })()
  `,

  /* §5.2 fromSession carries the metadata so a repeated session keeps its pair. */
  fromSessionFields: `
    (() => {
      const session = { exercises: [
        { exercise_id: 9, name: "Моя вправа", source_id: null, has_custom_photos: true,
          photo_updated_at: "2026-12-23T10:20:30.000001Z", muscle_group_id: "chest",
          muscle_group_name: "Груди", type: "compound", equipment: "barbell",
          rep_range: "8-12", rest_seconds: 90, shoulder_safe: true, risk_zones: [],
          instructions: [] },
        { exercise_id: 12, name: "Планка", source_id: "Plank", muscle_group_id: "abs",
          muscle_group_name: "Прес", type: "isolation", equipment: "bodyweight",
          rep_range: "30-45", rest_seconds: 60, shoulder_safe: true, risk_zones: [],
          instructions: [] },
      ] };
      const draft = Draft.fromSession(session);
      return draft.groups.flatMap((group) => group.exercises).map((row) => ({
        id: row.id,
        source_id: row.source_id,
        has_custom_photos: row.has_custom_photos,
        photo_updated_at: row.photo_updated_at,
        frames: Draft.photoFrames(row),
      }));
    })()
  `,

  /* §5.2 mergeExerciseIntoState syncs catalog pool/detail/index, draft and
   * session rows without a reload, and removes the chip when photos go away. */
  stateMergeSync: `
    (() => {
      const row = { id: 9, exercise_id: 9, name: "Моя вправа", source_id: null,
        has_custom_photos: false, photo_updated_at: null };
      state.catalog.pool = [Object.assign({}, row)];
      state.catalog.detail = Object.assign({}, row);
      state.exerciseIndex = new Map([[9, Object.assign({}, row)]]);
      state.workout = { groups: [{ exercises: [Object.assign({}, row)] }] };
      state.session = { exercises: [Object.assign({}, row, { id: 77 })] };
      const before = {
        draftFrames: Draft.photoFrames(state.workout.groups[0].exercises[0]),
        draftChip: photoChip(state.workout.groups[0].exercises[0], "p-9") !== "",
      };
      const updated = { id: 9, name: "Моя вправа", source_id: null,
        has_custom_photos: true, photo_updated_at: "2026-12-23T10:20:30.123456Z" };
      mergeExerciseIntoState(updated);
      const draftRow = state.workout.groups[0].exercises[0];
      const sessionRow = state.session.exercises[0];
      const after = {
        pool: [state.catalog.pool[0].has_custom_photos, state.catalog.pool[0].photo_updated_at],
        detail: [state.catalog.detail.has_custom_photos, state.catalog.detail.photo_updated_at],
        index: [state.exerciseIndex.get(9).has_custom_photos, state.exerciseIndex.get(9).photo_updated_at],
        draft: [draftRow.has_custom_photos, draftRow.photo_updated_at, draftRow.id],
        session: [sessionRow.has_custom_photos, sessionRow.photo_updated_at, sessionRow.id],
        draftFrames: Draft.photoFrames(draftRow),
        sessionFrames: Draft.photoFrames(sessionRow),
        draftChip: photoChip(draftRow, "p-9") !== "",
        panel: photoPanel(draftRow, "p-9"),
      };
      mergeExerciseIntoState({ id: 9, name: "Моя вправа", source_id: null,
        has_custom_photos: false, photo_updated_at: null });
      const removed = {
        draftHas: state.workout.groups[0].exercises[0].has_custom_photos,
        sessionHas: state.session.exercises[0].has_custom_photos,
        draftFrames: Draft.photoFrames(state.workout.groups[0].exercises[0]),
        draftChip: photoChip(state.workout.groups[0].exercises[0], "p-9") !== "",
      };
      return { before, after, removed };
    })()
  `,

  /* §5.3 local mode loads custom frames through transportFetch into a cached
   * object URL; stale URLs revoke on merge; a failed fetch stays blank. */
  objectUrlCache: `
    (async () => {
      window.__GYM_RUNTIME__ = "local";
      const url = "/api/exercises/9/photos/0.webp?v=t1";
      const img1 = { src: "", loading: "lazy" };
      const img2 = { src: "", loading: "lazy" };
      await loadPhotoFrame(img1, url);
      await loadPhotoFrame(img2, url);
      const reuse = {
        localCalls: __localCalls.length,
        first: img1.src,
        second: img2.src,
        cached: photoObjectUrls.get(url),
        created: __objectUrlState.created.length,
      };
      releaseStalePhotoUrls({ id: 9, has_custom_photos: true, photo_updated_at: "t2" });
      const stale = {
        size: photoObjectUrls.size,
        revoked: __objectUrlState.revoked.slice(),
      };
      const keepUrl = "/api/exercises/9/photos/0.webp?v=t2";
      await loadPhotoFrame(img1, keepUrl);
      releaseStalePhotoUrls({ id: 9, has_custom_photos: true, photo_updated_at: "t2" });
      const kept = { size: photoObjectUrls.size, revoked: __objectUrlState.revoked.length };
      const img3 = { src: "", loading: "lazy" };
      __localResponder = async () => ({ ok: false, status: 404, blob: async () => ({}) });
      await loadPhotoFrame(img3, "/api/exercises/9/photos/1.webp?v=t2");
      const failed = { src: img3.src, size: photoObjectUrls.size };
      return { reuse, stale, kept, failed };
    })()
  `,

  /* §6.3 pre-decode geometry mirrors the backend: ≤560 width, even scaled height,
   * narrow originals keep their size. */
  photoTargetSize: `
    (() => ({
      wideOdd: photoTargetSize(1200, 800),
      wideEven: photoTargetSize(1000, 500),
      narrow: photoTargetSize(320, 240),
      maxWidth: photoTargetSize(560, 301),
      flat: photoTargetSize(1000, 1),
      invalid: photoTargetSize(0, 0),
    }))()
  `,

  /* §6.3 pre-decode returns bare base64 + preview object URL, draws to the
   * scaled canvas and falls back to JPEG when WebP is refused (iOS Safari). */
  preparePhotoEncode: `
    (async () => {
      const webp = await preparePhotoFile({ name: "a.jpg" });
      const webpState = {
        base64: webp.base64,
        previewUrl: webp.previewUrl,
        blobType: webp.blob.type,
        canvas: __toBlobLog.filter((call) => call.type === "image/webp").map((c) => [c.width, c.height]),
        draw: __drawLog.slice(),
      };
      __bitmapImpl = async () => ({ width: 320, height: 240, close: () => {} });
      __toBlobLog.length = 0;
      __drawLog.length = 0;
      __toBlobImpl = (type, quality, cb) => cb({
        type: type === "image/webp" ? "image/png" : "image/jpeg",
        size: 4,
      });
      const fallback = await preparePhotoFile({ name: "b.jpg" });
      const fallbackState = {
        base64: fallback.base64,
        previewUrl: fallback.previewUrl,
        blobType: fallback.blob.type,
        attempts: __toBlobLog.map((call) => [call.type, call.quality, call.width, call.height]),
        draw: __drawLog.slice(),
      };
      return { webpState, fallbackState };
    })()
  `,

  /* §6.3 decode failure returns null so the caller toasts and clears the slot. */
  prepareUnreadable: `
    (async () => {
      __bitmapImpl = async () => { throw new Error("bad image"); };
      return { result: await preparePhotoFile({ name: "bad.heic" }) };
    })()
  `,

  /* §6.2 create form: Photos fieldset after zones, before steps, both slots
   * empty with Choose visible and Replace/Remove hidden. */
  createFormFieldset: `
    (() => {
      state.catalog.createOpen = true;
      state.catalog.groups = [{ id: "chest", name: "Груди", name_en: "Chest" }];
      renderCatalogCreate();
      const html = document.getElementById("catalog-create").innerHTML;
      return {
        html,
        zonesIndex: html.indexOf("catalog-form__zones"),
        photosIndex: html.indexOf("catalog-form__photos"),
        stepsIndex: html.indexOf('id="new-exercise-steps"'),
        buttons: {
          choose: T("btn.photoChoose"),
          replace: T("btn.photoReplace"),
          remove: T("btn.photoRemove"),
        },
        legend: T("catalog.form.photosLegend"),
        hint: T("catalog.form.photosHint"),
        start: T("catalog.form.photoStart"),
        end: T("catalog.form.photoEnd"),
      };
    })()
  `,

  /* §6.2 submitCatalogCreate refuses one frame without a request and sends
   * photos: {start, end} when both are present; a 422 keeps the form values. */
  createSubmitPairRules: `
    (async () => {
      state.catalog.createOpen = true;
      __fillCreateForm();
      __fetchResponder = async ({ url, method }) => {
        if (url === "/api/muscle-groups") return __resp([]);
        if (method === "POST" && url === "/api/exercises") {
          return __resp({ id: 42, name: "Моя вправа", source_id: null,
            has_custom_photos: true, photo_updated_at: "t1" });
        }
        if (url.indexOf("/api/exercises") === 0) {
          return __resp([{ id: 42, name: "Моя вправа", source_id: null,
            has_custom_photos: true, photo_updated_at: "t1" }]);
        }
        return __resp({});
      };
      state.catalog.createPhotos = {
        start: { base64: "U1RBUlQ=", previewUrl: "blob:s" },
        end: null,
      };
      await submitCatalogCreate();
      const refused = {
        calls: __fetchCalls.length,
        toast: document.getElementById("toast").textContent,
        kept: state.catalog.createPhotos.start.base64,
        open: state.catalog.createOpen,
      };
      state.catalog.createPhotos.end = { base64: "RU5E", previewUrl: "blob:e" };
      __fetchCalls.length = 0;
      await submitCatalogCreate();
      const posted = __fetchCalls.find((call) => call.method === "POST");
      const accepted = {
        posts: __fetchCalls.filter((call) => call.method === "POST").length,
        body: posted ? posted.body : null,
        open: state.catalog.createOpen,
        photosAfter: state.catalog.createPhotos,
      };
      document.getElementById("catalog-create").innerHTML = "SENTINEL";
      state.catalog.createOpen = true;
      state.catalog.createPhotos = {
        start: { base64: "QQ==", previewUrl: "blob:a" },
        end: { base64: "Qg==", previewUrl: "blob:b" },
      };
      __fetchResponder = async () => __resp({ detail: "Потрібні обидва фото" }, 422);
      __fetchCalls.length = 0;
      await submitCatalogCreate();
      const rejected = {
        posts: __fetchCalls.filter((call) => call.method === "POST").length,
        toast: document.getElementById("toast").textContent,
        html: document.getElementById("catalog-create").innerHTML,
        open: state.catalog.createOpen,
        start: state.catalog.createPhotos.start.base64,
        end: state.catalog.createPhotos.end.base64,
      };
      return { refused, accepted, rejected };
    })()
  `,

  /* §6.5 panel table stakes: curated rows render no photo section; a
   * photo-less custom row shows two empty slots; a stored pair previews both
   * frames through data-photo-url with Replace/Remove per slot. */
  configPanelVariants: `
    (() => {
      state.catalog.configureOpen = true;
      state.catalog.configPhotos = null;
      const curated = __exercise({ id: 5, source_id: "bench_press",
        has_custom_photos: false, photo_updated_at: null });
      state.catalog.detail = curated;
      const curatedHtml = catalogConfigPanel(curated);

      state.catalog.configPhotos = null;
      const custom = __exercise({ id: 9 });
      state.catalog.detail = custom;
      const customHtml = catalogConfigPanel(custom);

      state.catalog.configPhotos = null;
      const stored = __exercise({ id: 9, has_custom_photos: true,
        photo_updated_at: "2026-12-23T10:20:30.123456Z" });
      state.catalog.detail = stored;
      const storedHtml = catalogConfigPanel(stored);

      const gallery = {
        custom: photoPanel(stored, "p-9"),
        curated: photoPanel(__exercise({ id: 7, source_id: "Barbell_Deadlift" }), "p-7"),
        none: photoPanel(custom, "p-9"),
      };
      return { curatedHtml, customHtml, storedHtml, gallery };
    })()
  `,

  /* §6.5 slot state transitions and in-place DOM sync (no form rebuild). */
  configSlotVisuals: `
    (() => {
      const custom = __exercise({ id: 9 });
      state.catalog.detail = custom;
      state.catalog.configureOpen = true;
      state.catalog.configPhotos = null;
      ensureConfigPhotos(custom);
      const empty = photoSlotVisual("config", "start", custom);
      state.catalog.configPhotos.start = {
        mode: "new",
        frame: { base64: "QQ==", previewUrl: "blob:new" },
      };
      const pending = photoSlotVisual("config", "start", custom);
      const dom = syncPhotoSlotDom("config", "start", custom);
      const elements = {
        previewHidden: document.getElementById("photo-config-start-preview").hidden,
        previewSrc: document.getElementById("photo-config-start-preview").src,
        chooseHidden: document.getElementById("photo-config-start-choose").hidden,
        replaceHidden: document.getElementById("photo-config-start-replace").hidden,
        removeHidden: document.getElementById("photo-config-start-remove").hidden,
      };
      clearConfigPhotoSelection("start");
      const cleared = photoSlotVisual("config", "start", custom);
      const clearedDom = {
        previewHidden: document.getElementById("photo-config-start-preview").hidden,
        chooseHidden: document.getElementById("photo-config-start-choose").hidden,
        replaceHidden: document.getElementById("photo-config-start-replace").hidden,
        removeHidden: document.getElementById("photo-config-start-remove").hidden,
      };
      const stored = __exercise({ id: 9, has_custom_photos: true,
        photo_updated_at: "2026-12-23T10:20:30.123456Z" });
      state.catalog.detail = stored;
      state.catalog.configPhotos.start = { mode: "keep", frame: null };
      state.catalog.configPhotos.end = { mode: "keep", frame: null };
      const storedVisual = photoSlotVisual("config", "end", stored);
      removeConfigPhoto("start");
      const removedStates = {
        start: state.catalog.configPhotos.start.mode,
        end: state.catalog.configPhotos.end.mode,
        startVisual: photoSlotVisual("config", "start", stored).hasPreview,
        endVisual: photoSlotVisual("config", "end", stored).hasPreview,
      };
      return { empty, pending, dom, elements, cleared, clearedDom, storedVisual, removedStates };
    })()
  `,

  /* §6.5 Save sends photo PUT with both pending frames BEFORE the field PATCH. */
  configSaveOrder: `
    (async () => {
      const ex = __exercise({ id: 9 });
      state.catalog.detail = ex;
      state.catalog.configureOpen = true;
      state.catalog.configPhotos = null;
      ensureConfigPhotos(ex);
      state.catalog.configPhotos.start = { mode: "new", frame: { base64: "U1RBUlQ=", previewUrl: "blob:s" } };
      state.catalog.configPhotos.end = { mode: "new", frame: { base64: "RU5E", previewUrl: "blob:e" } };
      __fillConfigFields(ex);
      document.getElementById("config-name").value = "Нова назва";
      const updated = Object.assign({}, ex, {
        name: "Нова назва", has_custom_photos: true, photo_updated_at: "t2",
      });
      __fetchResponder = async ({ url, method }) => {
        if (method === "PUT" && url === "/api/exercises/9/photos") return __resp(updated);
        if (method === "PATCH" && url === "/api/exercises/9") return __resp(updated);
        if (url === "/api/muscle-groups") return __resp([]);
        if (url.indexOf("/api/exercises") === 0) return __resp([updated]);
        return __resp({});
      };
      await saveCatalogConfig();
      const writes = __fetchCalls.filter((call) => call.method !== "GET");
      return {
        writes,
        configureOpen: state.catalog.configureOpen,
        configPhotos: state.catalog.configPhotos,
        toast: document.getElementById("toast").textContent,
      };
    })()
  `,

  /* §6.5 single-frame replace body carries ONLY that frame; Remove sends one
   * DELETE; untouched Save keeps toast.noChanges and sends nothing. */
  configReplaceAndDelete: `
    (async () => {
      const stored = __exercise({ id: 9, has_custom_photos: true, photo_updated_at: "t1" });
      state.catalog.detail = stored;
      state.catalog.configureOpen = true;
      state.catalog.configPhotos = null;
      ensureConfigPhotos(stored);
      state.catalog.configPhotos.start = { mode: "new", frame: { base64: "TkVX", previewUrl: "blob:new" } };
      __fillConfigFields(stored);
      const updated = Object.assign({}, stored, { photo_updated_at: "t2" });
      __fetchResponder = async ({ url, method }) => {
        if (method === "PUT" && url === "/api/exercises/9/photos") return __resp(updated);
        if (url === "/api/muscle-groups") return __resp([]);
        if (url.indexOf("/api/exercises") === 0) return __resp([updated]);
        return __resp({});
      };
      await saveCatalogConfig();
      const replace = __fetchCalls.filter((call) => call.method !== "GET");

      __fetchCalls.length = 0;
      state.catalog.detail = updated;
      state.catalog.configureOpen = true;
      state.catalog.configPhotos = null;
      ensureConfigPhotos(updated);
      removeConfigPhoto("end");
      __fillConfigFields(updated);
      const cleared = Object.assign({}, updated, { has_custom_photos: false, photo_updated_at: null });
      __fetchResponder = async ({ url, method }) => {
        if (method === "DELETE" && url === "/api/exercises/9/photos") return __resp(cleared);
        if (url === "/api/muscle-groups") return __resp([]);
        if (url.indexOf("/api/exercises") === 0) return __resp([cleared]);
        return __resp({});
      };
      await saveCatalogConfig();
      const deletion = __fetchCalls.filter((call) => call.method !== "GET");

      __fetchCalls.length = 0;
      state.catalog.detail = cleared;
      state.catalog.configureOpen = true;
      state.catalog.configPhotos = null;
      ensureConfigPhotos(cleared);
      __fillConfigFields(cleared);
      await saveCatalogConfig();
      const noChanges = {
        writes: __fetchCalls.filter((call) => call.method !== "GET"),
        toast: document.getElementById("toast").textContent,
        open: state.catalog.configureOpen,
      };
      return { replace, deletion, noChanges };
    })()
  `,

  /* §6.5 pair validation and failure: a single pending frame on a photo-less
   * exercise is refused before any request; a refused photo PUT skips PATCH
   * and keeps the panel + pending state open. */
  configRefuseAndFail: `
    (async () => {
      const ex = __exercise({ id: 9 });
      state.catalog.detail = ex;
      state.catalog.configureOpen = true;
      state.catalog.configPhotos = null;
      ensureConfigPhotos(ex);
      state.catalog.configPhotos.start = { mode: "new", frame: { base64: "QQ==", previewUrl: "blob:a" } };
      __fillConfigFields(ex);
      document.getElementById("config-name").value = "Зміна";
      await saveCatalogConfig();
      const single = {
        writes: __fetchCalls.filter((call) => call.method !== "GET"),
        toast: document.getElementById("toast").textContent,
        open: state.catalog.configureOpen,
        start: state.catalog.configPhotos.start.mode,
      };

      state.catalog.configPhotos.end = { mode: "new", frame: { base64: "Qg==", previewUrl: "blob:b" } };
      __fetchCalls.length = 0;
      __fetchResponder = async ({ url, method }) => {
        if (method === "PUT" && url === "/api/exercises/9/photos") {
          return __resp({ detail: "Не вдалося обробити фото" }, 422);
        }
        return __resp({});
      };
      await saveCatalogConfig();
      const failed = {
        writes: __fetchCalls.filter((call) => call.method !== "GET"),
        toast: document.getElementById("toast").textContent,
        open: state.catalog.configureOpen,
        hasState: state.catalog.configPhotos !== null,
        end: state.catalog.configPhotos.end.mode,
        busy: state.busy,
      };
      return { single, failed };
    })()
  `,

  /* §6.5 Cancel/close discards pending previews and sends nothing; the preview
   * object URL is revoked. */
  configCancelDiscards: `
    (() => {
      const ex = __exercise({ id: 9 });
      state.catalog.detail = ex;
      state.catalog.configureOpen = true;
      state.catalog.configPhotos = null;
      ensureConfigPhotos(ex);
      state.catalog.configPhotos.start = { mode: "new", frame: { base64: "QQ==", previewUrl: "blob:pick" } };
      __objectUrlState.revoked.length = 0;
      setCatalogPanel(null);
      return {
        photos: state.catalog.configPhotos,
        open: state.catalog.configureOpen,
        revoked: __objectUrlState.revoked.slice(),
        writes: __fetchCalls.length,
      };
    })()
  `,

  /* §6.5 applyConfigPhotoFile stages a frame, revokes the replaced preview and
   * keeps the DOM slot in sync; an unreadable file toasts and clears. */
  configApplyFile: `
    (async () => {
      const ex = __exercise({ id: 9 });
      state.catalog.detail = ex;
      state.catalog.configureOpen = true;
      state.catalog.configPhotos = null;
      ensureConfigPhotos(ex);
      const input = { files: [{ name: "start.jpg" }], value: "start.jpg" };
      await applyConfigPhotoFile("start", input);
      const staged = {
        mode: state.catalog.configPhotos.start.mode,
        base64: state.catalog.configPhotos.start.frame.base64,
        preview: state.catalog.configPhotos.start.frame.previewUrl,
        previewHidden: document.getElementById("photo-config-start-preview").hidden,
        replaceHidden: document.getElementById("photo-config-start-replace").hidden,
        inputValue: input.value,
      };
      __bitmapImpl = async () => { throw new Error("bad image"); };
      __objectUrlState.revoked.length = 0;
      const badInput = { files: [{ name: "bad.heic" }], value: "bad.heic" };
      await applyConfigPhotoFile("start", badInput);
      const unreadable = {
        mode: state.catalog.configPhotos.start.mode,
        previewHidden: document.getElementById("photo-config-start-preview").hidden,
        chooseHidden: document.getElementById("photo-config-start-choose").hidden,
        toast: document.getElementById("toast").textContent,
        revoked: __objectUrlState.revoked.slice(),
      };
      return { staged, unreadable };
    })()
  `,

  /* §6.2 applyCreatePhotoFile stages a frame in place, revokes the replaced
   * preview and clears the slot on decode failure. */
  createApplyFile: `
    (async () => {
      state.catalog.createOpen = true;
      state.catalog.createPhotos = { start: null, end: null };
      const input = { files: [{ name: "start.png" }], value: "start.png" };
      await applyCreatePhotoFile("start", input);
      const staged = {
        base64: state.catalog.createPhotos.start.base64,
        preview: state.catalog.createPhotos.start.previewUrl,
        previewHidden: document.getElementById("photo-start-preview").hidden,
        chooseHidden: document.getElementById("photo-start-choose").hidden,
        replaceHidden: document.getElementById("photo-start-replace").hidden,
        removeHidden: document.getElementById("photo-start-remove").hidden,
        inputValue: input.value,
      };
      __bitmapImpl = async () => { throw new Error("bad image"); };
      __objectUrlState.revoked.length = 0;
      const badInput = { files: [{ name: "bad.heic" }], value: "bad.heic" };
      await applyCreatePhotoFile("start", badInput);
      const unreadable = {
        frame: state.catalog.createPhotos.start,
        previewHidden: document.getElementById("photo-start-preview").hidden,
        chooseHidden: document.getElementById("photo-start-choose").hidden,
        toast: document.getElementById("toast").textContent,
        revoked: __objectUrlState.revoked.slice(),
      };
      return { staged, unreadable };
    })()
  `,
};

async function runCase(name, options) {
  if (!CASES[name]) throw new Error("unknown case: " + name);
  const app = loadApp(options || {});
  const code = HELPERS + "(" + CASES[name] + ")";
  return Promise.resolve(vm.runInContext(code, app.sandbox));
}

async function runAll() {
  const out = {};
  for (const name of Object.keys(CASES)) {
    out[name] = { en: await runCase(name, { lang: "en" }), uk: await runCase(name, { lang: "uk" }) };
  }
  return out;
}

const name = process.argv[2];
if (name) {
  if (!CASES[name]) {
    console.error("unknown case: " + name);
    process.exit(2);
  }
  runCase(name, { lang: process.argv[3] || "uk" }).then((value) => {
    process.stdout.write(JSON.stringify(value));
  }).catch((err) => {
    console.error(err && err.stack ? err.stack : err);
    process.exit(1);
  });
} else {
  runAll().then((out) => process.stdout.write(JSON.stringify(out, null, 2)))
    .catch((err) => {
      console.error(err && err.stack ? err.stack : err);
      process.exit(1);
    });
}
