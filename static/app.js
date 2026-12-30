/* GART: Gym Tracker & Coach — mobile-first PWA frontend (vanilla JS, no build step).
 *
 * UI strings live in static/i18n.js and follow the persisted
 * `settings.language` (`en` / `uk`). API values (type/equipment enums,
 * `muscle_group_id` slugs) stay English; the label maps below are display-only
 * getters over the active language's dictionary.
 */
const SESSION_KEY = "gymTracker.sessionId";
const LANG_KEY = "gymTracker." + "lang";
/* Offline local-runtime settings (issue #91): BYOK AI credentials live only in
 * this browser and the install-tip dismissal is a one-bit flag. */
const AI_CONFIG_KEY = "gymTracker.localAiConfig";
const INSTALL_TIP_KEY = "gymTracker.installTipDismissed";
const INSTALL_TIP_DISMISSED = "1";
const AI_CONFIG_FIELDS = ["provider", "base_url", "model", "api_key"];
/* Foreground release check: resuming the app asks the browser for a fresh
 * service worker at most once per interval; offline failures stay silent and
 * the page never reloads on its own. */
const SW_UPDATE_CHECK_INTERVAL_MS = 5 * 60 * 1000;
let lastSwUpdateCheckAt = null;
let deferredInstallPrompt = null;

/* The persisted hint only covers the very first paint (before
 * GET /api/settings resolves); SQLite `settings.language` is authoritative. */
let LANG = (function () {
  try {
    const hint = localStorage.getItem(LANG_KEY);
    if (I18n.SUPPORTED.indexOf(hint) !== -1) return hint;
  } catch (err) { /* storage unavailable: keep the default */ }
  return I18n.DEFAULT_LANGUAGE;
})();

/* Translate a UI key in the active language. */
function T(key, vars) {
  return I18n.t(LANG, key, vars);
}

/* First-paint static shell copy from the stored hint; deferred scripts run
 * after the markup is parsed, so this happens before the browser paints. */
if (typeof document !== "undefined" && document.documentElement) {
  I18n.applyStaticTranslations(LANG, document);
}

function displayName(exercise) {
  return I18n.exerciseTitle(LANG, exercise);
}

/* Enum label maps are live getters, so a language switch needs no map rebuild
 * and every existing caller reads the active language's word. */
function dynamicLabelMap(prefix, keys) {
  const map = {};
  keys.forEach((key) => Object.defineProperty(map, key, {
    enumerable: true,
    get() { return I18n.t(LANG, prefix + "." + key); },
  }));
  return map;
}
const TYPE_LABELS = dynamicLabelMap("type", ["compound", "isolation"]);
const EQUIPMENT_LABELS = dynamicLabelMap("equipment", [
  "barbell", "dumbbell", "machine", "cable", "bodyweight",
]);
/* Snapshot difficulty levels. The API keeps the English enum, the UI names it. */
const LEVEL_LABELS = dynamicLabelMap("level", ["beginner", "intermediate", "expert"]);
/* The tiers easiest first: a plan's ceiling admits every row at or below its
 * own rank, so this order is the whole rule (and the server's `LEVEL_RANK`). */
const LEVEL_ORDER = ["beginner", "intermediate", "expert"];
/* The four restriction zones, in the fixed order every payload and every
 * checkbox group uses. The slugs stay English; the labels are display-only. */
const ZONE_ORDER = ["shoulder", "knee", "lower_back", "elbow_wrist"];
const ZONE_LABELS = dynamicLabelMap("zone", ZONE_ORDER);
/* Session effort scale (issue #18): fixed at four points, display only. */
const FEEL_LABELS = dynamicLabelMap("feel", ["1", "2", "3", "4"]);
const feelLabel = (value) => (value == null ? "" : I18n.feelLabel(LANG, value));
/* Snapshot secondary-muscle slugs -> active-language label. A slug without a
 * mapping renders as the small muted English slug, the same convention as the
 * English exercise caption. */
const MUSCLE_LABELS = dynamicLabelMap("muscle", [
  "abdominals", "abductors", "adductors", "biceps", "calves", "chest",
  "forearms", "glutes", "hamstrings", "lats", "lower back", "middle back",
  "neck", "quadriceps", "shoulders", "traps", "triceps",
]);

const typeLabel = (value) => I18n.typeLabel(LANG, value);
const equipmentLabel = (value) => I18n.equipmentLabel(LANG, value);
const levelLabel = (value) => I18n.levelLabel(LANG, value);

/* Canonical stored name of the ad-hoc day; displayed through
 * `templateDisplayName` so it reads "Custom day" / «Custom day». */
const AD_HOC_NAME = I18n.t("uk", "template.customDay");
/* The picker's sentinel for the ad-hoc builder; a template id is always numeric. */
const AD_HOC_VALUE = "__own__";

const state = {
  view: "workout",
  /* GET /api/version loaded by loadVersion() at boot (the server release).
   * The footer renders the running shell build version from static/build-info.js
   * when present and falls back to this only when the build file is empty;
   * the menu's update check compares the fresh server answer against the
   * running shell build version (legacy fallback: this boot value). */
  version: null,
  /* The latest /api/version answer from a boot, resume, menu or signal check. */
  latestVersion: null,
  /* The active workout selection: a stored template or the ad-hoc "Custom day"
   * builder. `templateId === null` means ad-hoc, and the groups live in
   * `adHocGroups` in the order the user picked them. Everything that used to
   * send a training day sends this selection instead. The picker is the only
   * control that changes it. */
  selection: { templateId: null, name: AD_HOC_NAME },
  adHocGroups: [],    // [{muscle_group_id, exercise_count}] in generation order
  templates: [],      // GET /api/templates in cycle order
  muscleGroups: [],   // the taxonomy, one chip per group in the builder
  templateEditor: null, // {id: number|null, name: string, groups: [...]} while open
  workout: null,      // the editable draft (a proposal until saved)
  editContext: null,  // rotation history used by the soft warnings
  manualIds: new Set(), // exercises the user picked/swapped in this draft
  /* "Pin" (issue #40): exercise.id -> {groupId, exercise}. In-memory
   * only: a template switch, a "Custom day" change, "Reset changes", "Start
   * workout" or a repeat from a session clears it, so a pin never outlives
   * the draft it belongs to. */
  pinned: new Map(),
  picker: null,       // open picker: {groupId, exerciseId, pool, query, loading}
  catalog: {          // catalog tab: server-filtered list + the open detail screen
    pool: [],         // rows returned for the current filter selection
    groups: [],       // muscle_groups rows, one chip each
    filters: { group: "", q: "", equipment: "", level: "", only_inactive: false },
    /* AI intent search (issue #35): the pool is the AI result set while
     * `active`, and the banner shows the one-sentence interpretation. Any
     * manual filter, "Reset" or an emptied field leaves this mode. */
    intent: { active: false, explanation: "", loading: false },
    detail: null,     // exercise open on the detail screen
    addOpen: false,   // "Add to workout" panel open
    original: false,  // "Original" toggle: show the English steps instead of the UA ones
    stepsOpen: false, // "How to perform" disclosure: the detail steps start collapsed
    createOpen: false,    // "New exercise" screen active
    createPhotos: { start: null, end: null }, // pending create-form photo frames
    configureOpen: false, // "Configure" chip: settings panel open
    configPhotos: null,   // pending Configure photo actions (created on open)
    noteEdit: false,      // "Note" chip: the detail note editor is open
    coachOpen: false,     // "Coach" chip: the detail coach section is open
    loading: false,
    scrollY: 0,       // list offset restored when coming back from the detail
  },
  session: null,
  /* F11: the past session open on the read-only History detail screen. A copy
   * of its own — opening or closing a detail never replaces `state.session`,
   * the stored `SESSION_KEY` or the Session screen DOM. */
  historyDetail: null,
  /* #36: periodic training & balance digest on History. Collapsed on entry,
   * lazily loaded on the first tap, invalidated on delete / refresh /
   * language switch / backup restore. */
  historyDigest: {
    days: 30,
    open: false,
    data: null,
    loading: false,
    aiSummary: "",
    aiLoading: false,
    error: "",
    aiError: "",
  },
  /* A failed `GET /api/sessions/{id}` is not "the session is gone": the stored
   * id survives any non-404 failure and this carries the reason so the screen
   * can offer a retry instead of the empty state. */
  sessionError: null,
  /* Session timers (issue #38). The rest countdown is in-memory by design: a
   * reload clears it. The workout timer keeps one localStorage entry per
   * session, so it survives a reload and switching sessions. */
  rest: null,          // {itemId, name, restSeconds, endsAtMs, finished}
  workoutTimer: null,  // {startedAtMs, accumulatedMs, paused}
  workoutSaved: false, // "Saved" hint after a successful duration save
  timerTick: null,     // the single 500 ms interval, only while something runs
  restAudio: null,     // AudioContext created on the starting tap
  /* Sticky timer dock (#115): whether the in-card `#workout-timer` intersects
   * the viewport below the sticky header, tracked by IntersectionObserver. */
  workoutTimerInlineVisible: true,
  workoutTimerObserver: null,
  drag: null,          // {scope, id, groupId, index, pointerId, …} during a row drag
  settings: null,
  /* Settings → Backup & Restore: the picked file's bytes stay here until the
   * user confirms the preview; `preview` is null whenever the panel is closed. */
  backup: { bytes: null, preview: null, error: "" },
  /* "Restrictions today": the stored active restriction set, canonical order.
   * `null` means "not known yet" and is deliberately distinct from `[]`
   * ("all off"), so the bar can tell the user which of the two it is showing. */
  restrictions: null,
  restrictionsSaving: false,
  /* #63: the draft rows today's active zones rule out, recomputed on every
   * render from `Draft.staleRows`. Derived in memory only — never stored on the
   * server, never persisted, and cleared with the draft it describes. */
  draftStale: [],
  /* #66: the stale banner's "✕ Close" was tapped, so the plan's conflict has
   * been read and answered for this draft. In memory only: a new plan, a zone
   * toggle or a reload clears it, and nothing is ever sent to the server. */
  staleAcknowledged: false,
  prefillWeight: null,
  lastSession: null, // newest logged session, for the localized last-workout hint
  /* Optional technique coach (issue #16). A failed status check counts as
   * disabled, so the screens stay exactly as they were before this change. */
  ai: { enabled: false, detail: null },
  /* Local-mode BYOK AI Settings card: panel open state + the last explicit
   * error key so a language switch repaints the alert in the new language. */
  aiUi: { open: false, error: null },
  /* App bottom-sheet menu: open flag, active panel ("main" or a subpage name)
   * and the row that opened the subpage so Back can return focus to it. */
  appMenu: { open: false, panel: "main", originRow: null },
  installTipForced: false,
  coach: new Map(),      // coachKey -> {loading, answer, suggested: [{id, name}]}
  exerciseIndex: null,   // id -> exercise row, used to name tappable suggestions
  /* Session row ("Session") note editor: the session_exercises row id whose
   * in-place editor is open, or null. One editor at a time. */
  sessionNoteEditor: null,
  /* Per-set logging (issue #120): the `session_exercise_id`s whose set panel
   * is open, the optimistic set list per row while its PUT is in flight, and
   * the per-row request sequence so a slow response never overwrites a newer
   * tap. All in memory: a different session clears the scope. */
  sessionSetsOpen: new Set(),
  sessionSetsDraft: new Map(),
  sessionSetsSeq: new Map(),
  sessionSetsScope: null,
  /* Pre-workout steering (issue #17): one-shot, never saved as settings.
   * `rationale` is rendered by the "Why this today" block after every
   * AI-enabled generation, steered or not. */
  steering: {
    overrides: null,
    request: null,
    unachievable: [],
    rationale: "",
    rationaleToken: null,
  },
  /* Session debrief (issue #18): per-session {loading, text}; the section is
   * only ever shown when AI is enabled and the session is complete. */
  debrief: new Map(),
  /* `discomfort` is the one feedback field that must not be stamped by
   * unrelated saves: it is sent only after the user touched the checkbox or
   * when the session already carries a recorded value. */
  /* `notesDirty` / `notesComposing` keep an in-progress note safe: Android
   * keyboards compose Cyrillic text through the IME, and assigning `value` (or
   * re-rendering the feedback block) while a composition is open drops the
   * composed letters. The field is only synced from the server when the user is
   * not editing it. */
  feedback: {
    discomfortTouched: false,
    notesDirty: false,
    notesComposing: false,
  },
  busy: false,
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

/* Mismatched HTML/JS (a cached script against newer markup) must not abort
 * startup. Optional controls are looked up defensively: a missing element
 * disables that one control instead of throwing out of boot(). */
function on(selector, eventName, handler) {
  const el = $(selector);
  if (el) el.addEventListener(eventName, handler);
}

const valueOf = (selector) => {
  const el = $(selector);
  return el ? el.value : "";
};

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[char]));
}

/* ------------------------------------------------------ row label helpers */
/* The English original of the curated library, small and muted under the
 * Ukrainian name. Rows without one (hand-seeded exercises) render no line at
 * all — never an empty placeholder. */
function nameEnLine(exercise) {
  /* English mode renders the English title as primary and never repeats it as
   * a subtitle; uk mode keeps the muted English original under the name. */
  if (LANG === "en") return "";
  const value = Draft.englishName(exercise);
  if (!value || value === exercise.name) return "";
  return `<span class="exercise__name-en" lang="en">${esc(value)}</span>`;
}

function rangeLabel(exercise, { bare = false } = {}) {
  if (exercise.measure === "seconds") {
    return T("range.seconds", { range: exercise.rep_range });
  }
  return bare ? `${exercise.rep_range}` : T("range.reps", { range: exercise.rep_range });
}

/* The session meta line leads with the target range as a neutral badge: the
 * short count form for repetition rows and the existing duration wording for
 * timed rows. The draft/picker keep `rangeLabel()`. */
function rangeBadgeLabel(exercise) {
  if (exercise.measure === "seconds") {
    return T("range.seconds", { range: exercise.rep_range });
  }
  return T("range.repsBadge", { range: exercise.rep_range });
}

/* The risk marker (⚠) names the exercise's risky zones in the fixed order.
 * What differs per surface is the *scope*: the draft passes today's active
 * set (a plan built with no restrictions carries no warning paint, #66), while
 * the picker, the catalog, "Session" and "History" pass `null` — every zone the
 * exercise is risky for, because those surfaces describe the exercise itself
 * and must never imply it is safe. `limit` is that filter: `null` = all. */
function markerZones(exercise, limit) {
  const risky = Array.isArray(exercise && exercise.risk_zones) ? exercise.risk_zones : [];
  if (!risky.length) return [];
  const allowed = Array.isArray(limit) ? new Set(limit) : null;
  return ZONE_ORDER.filter((zone) => risky.includes(zone) && (allowed ? allowed.has(zone) : true));
}

/* The one label builder every surface uses ("Shoulder, Lower back"), so the catalog
 * and the live rows can never name the same exercise differently. */
function riskZoneLabels(zones) {
  return zones.map((zone) => I18n.zoneLabel(LANG, zone)).join(", ");
}

/* `⚠ Knee, Lower back` naming the zones `limit` allows. The draft passes today's
 * active set; the catalog, the picker, "Session" and "History" pass `null` (all
 * zones), so the label stays one implementation for every surface. */
function riskMarker(exercise, limit = null, className = "exercise__risk") {
  const marked = markerZones(exercise, limit);
  if (!marked.length) return "";
  const labels = riskZoneLabels(marked);
  const title = T("label.riskZones", { zones: labels });
  return `<span class="${className}" title="${esc(title)}"`
    + ` aria-label="${esc(title)}">⚠ ${esc(labels)}</span>`;
}

/* -------------------------------------------------- "Restrictions today" */
/* The stored set, or `null` while the server's answer is still unknown. */
function activeZones() {
  return Array.isArray(state.restrictions) ? state.restrictions : null;
}

/* Four chips, one per zone, in the fixed order. A chip reads pressed only when
 * the stored set (or the answer to the last write) says so — the bar never
 * invents a selection — and carries no glyph: it toggles state, it is not an
 * action. With nothing stored the explicit "No restrictions" line says "all
 * off", which is not the same thing as "not loaded yet". */
function renderRestrictions() {
  const chips = $("#restriction-chips");
  const none = $("#restrictions-none");
  if (chips) {
    const active = new Set(activeZones() || []);
    const locked = state.restrictionsSaving || activeZones() === null;
    chips.innerHTML = ZONE_ORDER.map((zone) => `
        <button class="chip restriction-chip${active.has(zone) ? " chip--on" : ""}" type="button"
                data-restriction="${zone}" aria-pressed="${active.has(zone) ? "true" : "false"}"
                ${locked ? "disabled" : ""}>${esc(ZONE_LABELS[zone])}</button>`).join("");
  }
  if (none) none.hidden = !Array.isArray(state.restrictions) || state.restrictions.length > 0;
}

/* One tap writes the whole set and the server's answer — not a local guess — is
 * what the bar paints, so a failed write can never leave a chip pressed for a
 * zone the stored set does not hold. The draft stays as it is; only its markers
 * follow the new set, and the next "Generate" is filtered by it. */
async function toggleRestriction(zone) {
  if (state.restrictionsSaving || activeZones() === null) return;
  const current = activeZones();
  const next = ZONE_ORDER.filter((item) => (item === zone ? !current.includes(item) : current.includes(item)));
  state.restrictionsSaving = true;
  renderRestrictions();
  try {
    const saved = await api("/api/restrictions", {
      method: "PUT",
      body: JSON.stringify({ restrictions: next }),
    });
    if (!saved || !Array.isArray(saved.restrictions)) {
      throw new Error(T("toast.restrictionsNoSet"));
    }
    state.restrictions = saved.restrictions.slice();
    if (state.settings) state.settings.active_restrictions = state.restrictions.slice();
    /* The set changed what the draft violates, so the banner asks again: a new
     * zone must never inherit the old plan's acknowledgement. */
    resetStaleAcknowledged();
  } catch (err) {
    toast(T("toast.restrictionsNotSaved", { error: err.message }), true);
  } finally {
    state.restrictionsSaving = false;
    renderRestrictions();
    renderWorkout();
    if (state.picker) renderPicker();
  }
}

/* Catalog marker: the catalog is where the library is inspected, so it always
 * names every zone the exercise is risky for — "⚠ Shoulder, Knee" — regardless
 * of which zones are active today. An exercise with no risky zone carries no
 * marker at all. Same builder as the live screens: one implementation only. */
function catalogRiskMarker(exercise) {
  return riskMarker(exercise, null);
}

/* The create form and the "Configure" panel share one control group: four
 * independent checkboxes, one per zone. `prefix` namespaces the ids so both
 * forms can live in the same document without colliding. */
function zoneCheckboxes(prefix, selected) {
  const chosen = new Set(Array.isArray(selected) ? selected : []);
  return ZONE_ORDER.map((zone) => `
        <label class="catalog-form__check">
          <input id="${prefix}-${zone}" type="checkbox" data-zone="${zone}"${chosen.has(zone) ? " checked" : ""}> ${esc(ZONE_LABELS[zone])}
        </label>`).join("");
}

/* The ticked zones, in the fixed order — exactly the `risk_zones` a write sends. */
function checkedZones(prefix) {
  return ZONE_ORDER.filter((zone) => {
    const input = $(`#${prefix}-${zone}`);
    return Boolean(input && input.checked);
  });
}

/* Tap-to-open photo pair (start/end). Exercises without photos get no control,
 * so their row keeps exactly the layout it had before. The chip and the gallery
 * are separate renderers: a row that must keep its chips on one line places the
 * gallery after them, and `photoBlock()` keeps today's pairing everywhere else. */
function photoChip(exercise, panelId, options) {
  const opts = options || {};
  const frames = Draft.photoFrames(exercise);
  if (!frames) return "";
  const label = displayName(exercise);
  /* The detail actions row is a fixed set of short labels at 390 px, so its
   * Photo chip keeps one label: swapping in "Hide photo" would widen it and
   * wrap the row. Every other surface keeps the toggling label. */
  const fixed = opts.fixedLabel ? ' data-fixed-label="true"' : "";
  return `<button class="chip chip--photo" type="button" data-photos-toggle${fixed}
              aria-controls="${panelId}" aria-expanded="false"
              data-label-show="${esc(T("label.photoShow", { name: label }))}"
              data-label-hide="${esc(T("label.photoHide", { name: label }))}"
              aria-label="${esc(T("label.photoShow", { name: label }))}">${T("btn.photo")}</button>`;
}

function photoPanel(exercise, panelId) {
  const frames = Draft.photoFrames(exercise);
  if (!frames) return "";
  const label = displayName(exercise);
  /* Stored custom frames are served from `/api/` and loaded when the gallery
   * opens: `data-photo-url` without `src` keeps a closed row from fetching and
   * lets local mode route the pair through `transportFetch` into object URLs. */
  const custom = frames.custom === true;
  const startAttrs = custom ? `data-photo-url="${frames.start}"` : `src="${frames.start}"`;
  const endAttrs = custom ? `data-photo-url="${frames.end}"` : `src="${frames.end}"`;
  return `
      <div class="exercise__photos" id="${panelId}" hidden>
        <figure>
          <img ${startAttrs} alt="${esc(T("label.photoStartAlt", { name: label }))}"
               loading="lazy" decoding="async">
          <figcaption>${esc(T("label.photoStart"))}</figcaption>
        </figure>
        <figure>
          <img ${endAttrs} alt="${esc(T("label.photoEndAlt", { name: label }))}"
               loading="lazy" decoding="async">
          <figcaption>${esc(T("label.photoEnd"))}</figcaption>
        </figure>
      </div>`;
}

/* The row and card surfaces render the pair together: the wrapper dissolves so
 * the button sits with the other chips and the gallery spans the row beneath. */
function photoBlock(exercise, panelId, options) {
  const chip = photoChip(exercise, panelId, options);
  if (!chip) return "";
  return `
    <div class="exercise__photo-block">${chip}${photoPanel(exercise, panelId)}
    </div>`;
}

function togglePhotos(button) {
  const panel = document.getElementById(button.getAttribute("aria-controls"));
  if (!panel) return;
  const opening = panel.hidden;
  panel.hidden = !opening;
  /* The frames stay `loading="lazy"` while the gallery is closed, so a closed
   * row never fetches photos. A lazy frame inside a panel that was hidden when
   * the row was parsed does not reliably start loading on unhide, so the tap
   * that opens the gallery asks for the pair explicitly. */
  if (opening) {
    Array.from(panel.querySelectorAll('img[loading="lazy"]')).forEach((img) => {
      img.loading = "eager";
    });
    Array.from(panel.querySelectorAll("img[data-photo-url]")).forEach((img) => {
      loadPhotoFrame(img, img.getAttribute("data-photo-url") || "");
    });
  }
  button.setAttribute("aria-expanded", String(opening));
  if (button.dataset.fixedLabel !== "true") {
    button.textContent = opening ? T("btn.photoHide") : T("btn.photo");
  }
  button.setAttribute(
    "aria-label",
    opening ? button.dataset.labelHide : button.dataset.labelShow,
  );
}

/* Custom-photo frames (#119): Docker lets the <img> fetch the `/api/` URL
 * directly; local mode must go through `transportFetch` into an object URL,
 * cached per URL so reopening a gallery never refetches the same bytes. */
const photoObjectUrls = new Map();

/* Drop cached object URLs for one exercise that no longer match its current
 * `Draft.photoFrames()` pair (a replaced frame gets a new `?v=`, a removed
 * pair leaves nothing). Called whenever an updated payload is merged. */
function releaseStalePhotoUrls(exercise) {
  if (!exercise || exercise.id == null) return;
  const prefix = `/api/exercises/${encodeURIComponent(exercise.id)}/photos/`;
  const frames = Draft.photoFrames(exercise);
  const keep = frames ? new Set([frames.start, frames.end]) : new Set();
  Array.from(photoObjectUrls.keys()).forEach((url) => {
    if (url.indexOf(prefix) !== 0 || keep.has(url)) return;
    const objectUrl = photoObjectUrls.get(url);
    photoObjectUrls.delete(url);
    if (typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
      URL.revokeObjectURL(objectUrl);
    }
  });
}

/* Put one frame URL on an <img>, routing through the local runtime transport
 * when that mode is active. Failures leave the frame blank (no unhandled
 * rejection): a missing photo must never break the rest of the row. */
function loadPhotoFrame(img, url) {
  if (!img || !url) return Promise.resolve();
  if (isLocalOfflineMode()) {
    const cached = photoObjectUrls.get(url);
    if (cached) {
      img.src = cached;
      return Promise.resolve();
    }
    return transportFetch(url)
      .then((response) => {
        if (!response || !response.ok) throw new Error("photo fetch failed");
        return response.blob();
      })
      .then((blob) => {
        if (typeof URL === "undefined" || typeof URL.createObjectURL !== "function") {
          throw new Error("object URLs unavailable");
        }
        const objectUrl = URL.createObjectURL(blob);
        photoObjectUrls.set(url, objectUrl);
        img.src = objectUrl;
      })
      .catch(() => {});
  }
  img.src = url;
  return Promise.resolve();
}

/* Stored-config previews use the same loader as the galleries so local mode
 * works there too. Only the slot previews carry `.photo-slot__preview`, so the
 * scan never touches a closed gallery's lazy images. */
function loadStoredPhotoPreviews(root) {
  if (!root || typeof root.querySelectorAll !== "function") return;
  Array.from(root.querySelectorAll("img.photo-slot__preview[data-photo-url]")).forEach((img) => {
    loadPhotoFrame(img, img.getAttribute("data-photo-url") || "");
  });
}

/* Generic collapsible control: "How to perform" steps and the session coach use
 * the same aria-controls/hidden pattern as the photo pair. */
function togglePanel(button) {
  const panel = document.getElementById(button.getAttribute("aria-controls"));
  if (!panel) return;
  const opening = panel.hidden;
  panel.hidden = !opening;
  button.setAttribute("aria-expanded", String(opening));
}

/* ------------------------------------------------------------- AI coach */
/* The coach is one endpoint shared by both screens. Panels are keyed by scope
 * and exercise id, so an answer survives a session re-render; nothing is
 * persisted server-side — each request carries its own context. */
function coachKey(scope, exerciseId) {
  return `${scope}:${exerciseId}`;
}

function coachAnswerHtml(key) {
  const entry = state.coach.get(key);
  if (!entry) return "";
  if (entry.loading) return `<p class="muted">${esc(T("coach.loading"))}</p>`;
  const suggestions = entry.suggested.length
    ? `<div class="coach__suggestions">
         ${entry.suggested
           .map((item) => `<button class="chip" type="button" data-open-exercise="${item.id}">${esc(item.name)}</button>`)
           .join("")}
       </div>`
    : "";
  return `<p class="coach__answer-text">${esc(entry.answer)}</p>${suggestions}`;
}

/* The safety preset names the zones the user actually restricted, in the same
 * fixed order and with the same labels as the restriction chips:
 * "🛡️ Safety: Knee, Lower back", or the neutral "🛡️ Safety" when the stored
 * set is empty or not known yet. The mode sent is always `safety`. */
function coachSafetyLabel() {
  const stored = Array.isArray(state.restrictions) ? state.restrictions : [];
  const zones = ZONE_ORDER.filter((zone) => stored.includes(zone));
  return zones.length
    ? T("coach.safetyWithZones", { zones: riskZoneLabels(zones) })
    : T("btn.coachSafetyBase");
}

function coachPanel(exerciseId, scope, opts) {
  const options = opts || {};
  const withAi = options.withAi !== false;
  const key = coachKey(scope, exerciseId);
  const presetChips = withAi
    ? `
        <button class="chip" type="button" data-coach-mode="cues">${esc(T("btn.coachCues"))}</button>
        <button class="chip" type="button" data-coach-mode="safety">${esc(coachSafetyLabel())}</button>
        <button class="chip" type="button" data-coach-mode="alternatives">${esc(T("btn.coachAlternatives"))}</button>`
    : "";
  const stepsChip = options.stepsChip ? `\n        ${options.stepsChip}` : "";
  const ask = withAi
    ? `
      <div class="coach__ask">
        <input class="coach__input" type="text" maxlength="300" autocomplete="off"
               placeholder="${esc(T("coach.askPlaceholder"))}" aria-label="${esc(T("coach.askAria"))}">
        <button class="btn btn--ghost btn--small" type="button" data-coach-ask>${esc(T("btn.coachAsk"))}</button>
      </div>`
    : "";
  const answer = withAi
    ? `
      <div class="coach__answer" data-coach-answer role="status" aria-live="polite">${coachAnswerHtml(key)}</div>`
    : "";
  const stepsList = options.stepsList ? `\n      ${options.stepsList}` : "";
  return `
    <div class="coach" data-coach-panel data-coach-key="${esc(key)}" data-exercise-id="${exerciseId}">
      <div class="chips coach__chips" role="group" aria-label="${esc(T("coach.quickAria"))}">${stepsChip}${presetChips}
      </div>${ask}${answer}${stepsList}
    </div>`;
}

/* Rendered only when the boot-time status check reported AI enabled. On the
 * detail screen the section is a peer panel of the note editor and the settings
 * form: it stays mounted and the "Coach" chip flips `state.catalog.coachOpen`,
 * so an answer already on screen survives a collapse and a re-open. */
function coachSection(exercise) {
  if (!state.ai.enabled) return "";
  return `
    <section class="coach coach--detail" id="catalog-coach" aria-labelledby="coach-heading"${state.catalog.coachOpen ? "" : " hidden"}>
      <h3 id="coach-heading" class="coach__title">${esc(T("coach.title"))}</h3>
      ${coachPanel(exercise.id, "catalog")}
    </section>`;
}

async function loadExerciseIndex() {
  try {
    const all = await api("/api/exercises");
    state.exerciseIndex = new Map(all.map((exercise) => [exercise.id, exercise]));
  } catch (err) {
    state.exerciseIndex = new Map();
  }
}

/* Suggested ids are already validated server-side; this only resolves their
 * Ukrainian names for the tappable chips. */
async function resolveSuggestions(ids) {
  const list = Array.isArray(ids) ? ids : [];
  if (!list.length) return [];
  if (!state.exerciseIndex) await loadExerciseIndex();
  return list
    .map((id) => state.exerciseIndex.get(id))
    .filter(Boolean)
    .map((exercise) => ({ id: exercise.id, name: I18n.exerciseTitle(LANG, exercise) }));
}

/* A coach cache entry remembers its originating payload and exercise id, so a
 * language switch can re-ask exactly the same question (and only for answers
 * that were already on screen). The entry object itself is the identity guard:
 * a late reply from a superseded request/language never overwrites the cache. */
function newCoachEntry(payload, exerciseId) {
  return { loading: true, answer: "", suggested: [], request: payload, exerciseId };
}

function repaintCoachKey(key) {
  $$("[data-coach-panel]").forEach((panel) => {
    if (!panel.dataset || panel.dataset.coachKey !== key) return;
    const answerEl = $("[data-coach-answer]", panel);
    if (answerEl) answerEl.innerHTML = coachAnswerHtml(key);
  });
}

async function sendCoachRequest(key, exerciseId, payload, entry) {
  try {
    const data = await api("/api/ai/exercise-coach", {
      method: "POST",
      body: JSON.stringify({ exercise_id: exerciseId, ...payload }),
    });
    const suggested = await resolveSuggestions(data.suggested_exercise_ids);
    if (state.coach.get(key) !== entry) return;
    state.coach.set(key, {
      loading: false,
      answer: String(data.answer || ""),
      suggested,
      request: payload,
      exerciseId,
    });
  } catch (err) {
    if (state.coach.get(key) !== entry) return;
    state.coach.delete(key);
    toast(T("toast.coachFailed", { error: err.message }), true);
  }
  repaintCoachKey(key);
}

async function askCoach(panel, payload) {
  const key = panel.dataset.coachKey;
  if (!key) return;
  const exerciseId = Number(panel.dataset.exerciseId);
  const answerEl = $("[data-coach-answer]", panel);
  const request = { ...payload };
  const entry = newCoachEntry(request, exerciseId);
  state.coach.set(key, entry);
  if (answerEl) answerEl.innerHTML = coachAnswerHtml(key);
  await sendCoachRequest(key, exerciseId, request, entry);
  if (answerEl && answerEl.isConnected) answerEl.innerHTML = coachAnswerHtml(key);
}

/* Returns true when the click belonged to a coach panel (handled here). */
function handleCoachClick(event) {
  const panel = event.target.closest("[data-coach-panel]");
  if (!panel) return false;
  const modeButton = event.target.closest("[data-coach-mode]");
  if (modeButton) {
    askCoach(panel, { mode: modeButton.dataset.coachMode });
    return true;
  }
  if (event.target.closest("[data-coach-ask]")) {
    const input = $(".coach__input", panel);
    const question = (input ? input.value : "").trim();
    if (!question) {
      toast(T("toast.coachQuestionEmpty"), true);
      return true;
    }
    askCoach(panel, { question });
    return true;
  }
  return false;
}

async function loadAiStatus() {
  try {
    const status = await api("/api/ai/status");
    state.ai.enabled = Boolean(status && status.enabled === true);
    state.ai.detail = status && status.detail ? status.detail : null;
  } catch (err) {
    /* A failed check counts as disabled: never show a coach that cannot answer. */
    state.ai.enabled = false;
    state.ai.detail = null;
  }
  updateMenuSummaries();
  syncAppMenuRows();
}

/* --------------------------------------- local runtime shell (issue #91) */
/* Everything below is local-mode only: the Docker build never sets
 * window.__GYM_RUNTIME__ to "local", never loads the Pyodide worker, and must
 * keep the splash, install tip and BYOK card hidden. */
function isLocalOfflineMode() {
  return typeof window !== "undefined" && window.__GYM_RUNTIME__ === "local";
}

/* ---------------------------------------------------------- startup splash */
let splashOffProgress = null;

function splashPhasePercent(phase) {
  switch (phase) {
    case "loading-runtime": return 25;
    case "loading-packages": return 55;
    case "loading-backend": return 78;
    case "restoring-database": return 92;
    case "ready": return 100;
    default: return 10;
  }
}

function setSplashProgress(percent) {
  const value = Math.max(0, Math.min(100, Math.round(Number(percent) || 0)));
  const progress = $("#offline-splash-progress");
  const bar = $("#offline-splash-bar");
  const pct = $("#offline-splash-pct");
  if (progress) progress.setAttribute("aria-valuenow", String(value));
  if (bar && bar.style) bar.style.width = `${value}%`;
  if (pct) pct.textContent = `${value}%`;
}

function setSplashText(key, vars) {
  const status = $("#offline-splash-status");
  if (status) status.textContent = T(key, vars);
}

function hideLocalSplash() {
  const el = $("#offline-splash");
  if (el) el.hidden = true;
  if (splashOffProgress) {
    splashOffProgress();
    splashOffProgress = null;
  }
}

/* The first paint of the local splash must speak the user's language before
 * the worker has produced /api/settings: an explicit ?lang=en|uk wins, then the
 * persisted hint (or first-visit browser locale rule from local-runtime), then
 * the default. SQLite stays authoritative once settings load. */
function localSplashLanguage() {
  let hint = null;
  try {
    hint = localStorage.getItem(LANG_KEY);
  } catch (err) { /* storage unavailable */ }
  if (I18n.SUPPORTED.indexOf(hint) !== -1) return hint;
  const helpers = typeof window !== "undefined" ? window.GymLocalRuntimeHelpers : null;
  if (!helpers || typeof helpers.resolveFirstVisitLanguage !== "function") return null;
  const languages = typeof navigator !== "undefined" && Array.isArray(navigator.languages)
    ? navigator.languages.slice()
    : [];
  const language = typeof navigator !== "undefined" && typeof navigator.language === "string"
    ? navigator.language
    : "";
  return helpers.resolveFirstVisitLanguage({
    search: (typeof window !== "undefined" && window.location && window.location.search) || "",
    languages,
    language,
  });
}

/* Revealed synchronously the moment app.js runs in local mode; Docker keeps
 * the shell's default `hidden` attribute and never shows it. Progress events
 * from local-runtime drive the localized status and hide it when ready. */
function initLocalSplash() {
  if (!isLocalOfflineMode()) return;
  const splashLang = localSplashLanguage();
  if (splashLang && I18n.SUPPORTED.indexOf(splashLang) !== -1 && splashLang !== LANG) {
    LANG = splashLang;
    I18n.applyStaticTranslations(LANG, document);
  }
  const el = $("#offline-splash");
  if (!el) return;
  el.hidden = false;
  setSplashProgress(10);
  setSplashText("splash.loading");
  const runtime = window.GymLocalRuntime;
  if (!runtime) {
    const error = "local runtime is unavailable";
    el.classList.add("splash--error");
    setSplashText("splash.failed", { error });
    return;
  }
  if (typeof runtime.onProgress === "function") {
    splashOffProgress = runtime.onProgress((detail) => {
      const phase = detail && detail.phase ? detail.phase : "";
      setSplashProgress(splashPhasePercent(phase));
      if (phase === "ready") {
        setSplashText("splash.ready");
        hideLocalSplash();
        return;
      }
      setSplashText("splash.loading");
    });
  }
  if (runtime.ready && typeof runtime.ready.then === "function") {
    runtime.ready.then(() => {
      /* Fallback when a runtime variant does not emit a progress "ready". */
      if (!el.hidden) hideLocalSplash();
    }).catch((err) => {
      el.hidden = false;
      el.classList.add("splash--error");
      setSplashText("splash.failed", { error: (err && err.message) || String(err) });
      if (splashOffProgress) {
        splashOffProgress();
        splashOffProgress = null;
      }
    });
  }
}

/* ------------------------------------------- mobile "Add to Home Screen" */
function isIosDevice(nav) {
  const ua = String((nav && nav.userAgent) || "");
  if (/iPhone|iPad|iPod/i.test(ua)) return true;
  return /Macintosh/i.test(ua) && Number(nav && nav.maxTouchPoints) > 1;
}

function isStandaloneDisplay(win, nav) {
  if (nav && nav.standalone === true) return true;
  if (win && typeof win.matchMedia === "function") {
    try {
      if (win.matchMedia("(display-mode: standalone)").matches) return true;
    } catch (err) { /* matchMedia unavailable: not standalone */ }
  }
  return false;
}

function isMobileBrowser(win, nav) {
  const ua = String((nav && nav.userAgent) || "");
  if (/Android|iPhone|iPad|iPod|Mobile/i.test(ua)) return true;
  if (/Macintosh/i.test(ua) && Number(nav && nav.maxTouchPoints) > 1) return true;
  if (win && typeof win.matchMedia === "function") {
    try {
      if (win.matchMedia("(max-width: 820px)").matches) return true;
    } catch (err) { /* matchMedia unavailable */ }
  }
  return false;
}

/* ------------------------------------- tap deferral, focus & IME recovery */
/* A tap-driven reveal must wait until the click task has committed and a frame
 * has been painted: two animation frames, not a zero-delay timer (on a heavy
 * shell a 0 ms timer still lands before the frame commit and Chrome for
 * Android keeps the IME connection desynchronised). */
function deferAfterTap(fn) {
  const raf = typeof window !== "undefined" && typeof window.requestAnimationFrame === "function"
    ? window.requestAnimationFrame.bind(window)
    : null;
  if (!raf) {
    setTimeout(fn, 0);
    return;
  }
  raf(() => raf(() => fn()));
}

/* Programmatic focus after a reveal only exists for keyboard/mouse users; on a
 * touch screen the user's own tap must be what opens the keyboard. */
function canAutoFocus() {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
  try {
    return window.matchMedia("(hover: hover) and (pointer: fine)").matches;
  } catch (err) {
    return false;
  }
}

/* One-shot warmup armed by a `.tabbar__btn` click on Android Chrome: the first
 * text-entry tap after the switch focuses the field inside the gesture and
 * blurs it on the next frame so Blink schedules a healthy InputConnection
 * before its own native tap focus (issue #140). Consumed by that first
 * text-entry pointerdown; never cleared by `showView` (that runs two frames
 * after the click and would always empty it). */
let androidImeWarmupPending = false;

/* Chrome for Android: a field that was focused without opening Gboard holds a
 * degraded InputConnection (TYPE_NULL), so the next tap must blur + focus it
 * inside the gesture (issue #135). Only Android Chrome is affected. */
function isAndroidChrome(nav) {
  const source = nav || (typeof navigator !== "undefined" ? navigator : null);
  const ua = String((source && source.userAgent) || "");
  if (!/Android/i.test(ua)) return false;
  if (!/Chrome\/\d+/i.test(ua)) return false;
  if (/Firefox|OPR\/|Edg\/|SamsungBrowser/i.test(ua)) return false;
  return true;
}

const TEXT_ENTRY_TYPES = new Set(["text", "search", "email", "url", "tel", "password", "number"]);

function isTextEntry(el) {
  if (!el) return false;
  const tag = String(el.tagName || "").toUpperCase();
  if (tag === "TEXTAREA") return true;
  if (tag !== "INPUT") return false;
  let type = el.type;
  if (type === undefined || type === null || type === "") {
    type = typeof el.getAttribute === "function" ? el.getAttribute("type") : null;
  }
  type = String(type || "text").toLowerCase();
  return TEXT_ENTRY_TYPES.has(type);
}

/* The layout viewport shrinks when the soft keyboard opens
 * (`interactive-widget=resizes-content` in index.html). Remember the tallest
 * height seen while no text-entry control is focused, so an open keyboard is
 * distinguishable from browser chrome. */
let keyboardClosedHeight = 0;

function refreshKeyboardClosedHeight() {
  if (typeof window === "undefined") return;
  const active = typeof document !== "undefined" ? document.activeElement : null;
  if (isTextEntry(active)) return;
  const height = Number(window.innerHeight);
  if (!Number.isFinite(height) || height <= 0) return;
  if (height > keyboardClosedHeight) keyboardClosedHeight = height;
}

function keyboardLikelyOpen() {
  if (typeof window === "undefined" || !(keyboardClosedHeight > 0)) return false;
  const height = Number(window.innerHeight);
  if (!Number.isFinite(height)) return false;
  return height < keyboardClosedHeight - 120;
}

function installTipEligible(input) {
  const value = input || {};
  return Boolean(value.local && value.mobile && !value.standalone && !value.dismissed);
}

function renderInstallTip() {
  const banner = $("#install-tip");
  if (!banner) {
    syncAppMenuRows();
    return;
  }
  const local = isLocalOfflineMode();
  if (!local) {
    banner.hidden = true;
    syncAppMenuRows();
    return;
  }
  let dismissed = false;
  try {
    dismissed = localStorage.getItem(INSTALL_TIP_KEY) === INSTALL_TIP_DISMISSED;
  } catch (err) { /* storage unavailable: treat as not dismissed for this visit */ }
  /* Tapping «Install app» in the menu reveals this guidance for the session
   * even when the one-bit dismissal was set earlier. */
  const eligible = Boolean(state.installTipForced) || installTipEligible({
    local,
    mobile: isMobileBrowser(window, navigator),
    standalone: isStandaloneDisplay(window, navigator),
    dismissed,
  });
  if (!eligible) {
    banner.hidden = true;
    syncAppMenuRows();
    return;
  }
  const text = $("#install-tip-text");
  if (text) text.textContent = isIosDevice(navigator) ? T("install.tipIos") : T("install.tip");
  banner.hidden = false;
  syncAppMenuRows();
}

function revealInstallTip() {
  state.installTipForced = true;
  const banner = $("#install-tip");
  if (!banner) return;
  const text = $("#install-tip-text");
  if (text) text.textContent = isIosDevice(navigator) ? T("install.tipIos") : T("install.tip");
  banner.hidden = false;
}

function dismissInstallTip() {
  if (!isLocalOfflineMode()) return;
  state.installTipForced = false;
  const banner = $("#install-tip");
  if (banner) banner.hidden = true;
  try {
    localStorage.setItem(INSTALL_TIP_KEY, INSTALL_TIP_DISMISSED);
  } catch (err) { /* hidden for this visit even if persistence is unavailable */ }
}

/* ------------------------------------------------ Settings → BYOK AI coach */
function readAiConfig() {
  let raw = null;
  try {
    raw = localStorage.getItem(AI_CONFIG_KEY);
  } catch (err) {
    return null;
  }
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return null;
    const config = {};
    AI_CONFIG_FIELDS.forEach((field) => {
      config[field] = typeof parsed[field] === "string" ? parsed[field] : "";
    });
    return config;
  } catch (err) {
    return null;
  }
}

function fillAiFields(config) {
  const source = config || {};
  const values = {
    "#ai-provider": source.provider || "",
    "#ai-base-url": source.base_url || "",
    "#ai-model": source.model || "",
    "#ai-api-key": source.api_key || "",
  };
  Object.entries(values).forEach(([selector, value]) => {
    const el = $(selector);
    if (el) el.value = value;
  });
}

function readAiFields() {
  const config = {};
  const selectors = {
    provider: "#ai-provider",
    base_url: "#ai-base-url",
    model: "#ai-model",
    api_key: "#ai-api-key",
  };
  AI_CONFIG_FIELDS.forEach((field) => {
    config[field] = valueOf(selectors[field]).trim();
  });
  return config;
}

function aiConfigComplete(config) {
  return AI_CONFIG_FIELDS.every((field) => typeof config[field] === "string" && config[field].trim().length > 0);
}

function renderAiError() {
  const el = $("#ai-byok-error");
  if (!el) return;
  const entry = state.aiUi.error;
  const message = entry ? T(entry.key, entry.vars || undefined) : "";
  el.textContent = message;
  el.hidden = !message;
}

function showAiError(key, vars) {
  state.aiUi.error = key ? { key, vars: vars || null } : null;
  renderAiError();
}

function syncAiByokPanel() {
  const open = Boolean(state.aiUi.open);
  const button = $("#btn-ai-toggle");
  const panel = $("#ai-byok-panel");
  if (button) {
    button.setAttribute("aria-expanded", String(open));
    button.setAttribute("aria-pressed", String(open));
    button.classList.toggle("chip--on", open);
  }
  if (panel) panel.hidden = !open;
}

function toggleAiByokPanel() {
  if (!isLocalOfflineMode()) return;
  state.aiUi.open = !state.aiUi.open;
  syncAiByokPanel();
}

async function pushAiConfigToWorker(config) {
  const runtime = window.GymLocalRuntime;
  if (!runtime || typeof runtime.setAiConfig !== "function") {
    throw new Error("local runtime is unavailable");
  }
  await runtime.setAiConfig(config);
}

function syncAiDependentUi() {
  syncCatalogAiTrigger();
  renderSteering();
}

/* Boot: reveal the local-only card, prefill saved credentials and forward them
 * to the worker so /api/ai/status reflects the saved setup before loadAiStatus. */
async function initLocalByok() {
  const card = $("#ai-byok-card");
  if (!isLocalOfflineMode()) {
    if (card) card.hidden = true;
    syncAppMenuRows();
    return;
  }
  if (card) card.hidden = false;
  syncAiByokPanel();
  renderAiError();
  syncAppMenuRows();
  const config = readAiConfig();
  if (!config) return;
  fillAiFields(config);
  if (!aiConfigComplete(config)) return;
  try {
    await pushAiConfigToWorker(config);
  } catch (err) {
    showAiError("ai.syncFailed", { error: (err && err.message) || String(err) });
  }
}

async function saveAiByok() {
  if (!isLocalOfflineMode()) return;
  const config = readAiFields();
  if (!aiConfigComplete(config)) {
    showAiError("ai.incomplete");
    return;
  }
  try {
    localStorage.setItem(AI_CONFIG_KEY, JSON.stringify(config));
  } catch (err) {
    showAiError("ai.storageFailed", { error: (err && err.message) || String(err) });
    return;
  }
  showAiError(null);
  try {
    await pushAiConfigToWorker(config);
  } catch (err) {
    const message = (err && err.message) || String(err);
    showAiError("ai.syncFailed", { error: message });
    toast(T("ai.syncFailed", { error: message }), true);
    return;
  }
  await loadAiStatus();
  syncAiDependentUi();
  if (state.ai.enabled) {
    toast(T("ai.saved"));
    return;
  }
  if (state.ai.detail) {
    showAiError("ai.notEnabled", { error: state.ai.detail });
    toast(T("ai.notEnabled", { error: state.ai.detail }), true);
    return;
  }
  showAiError("ai.notEnabledUnknown");
  toast(T("ai.notEnabledUnknown"), true);
}

async function clearAiByok() {
  if (!isLocalOfflineMode()) return;
  try {
    localStorage.removeItem(AI_CONFIG_KEY);
  } catch (err) {
    showAiError("ai.storageFailed", { error: (err && err.message) || String(err) });
    return;
  }
  fillAiFields({});
  showAiError(null);
  try {
    await pushAiConfigToWorker({});
  } catch (err) {
    const message = (err && err.message) || String(err);
    showAiError("ai.syncFailed", { error: message });
    toast(T("ai.syncFailed", { error: message }), true);
    return;
  }
  await loadAiStatus();
  syncAiDependentUi();
  toast(T("ai.cleared"));
}

/* The single transport boundary: local offline mode (static `/app/` build,
 * marked by `window.__GYM_RUNTIME__ === "local"`) sends every API call to the
 * Pyodide Web Worker through `window.GymLocalRuntime.request`; Docker/HTTP
 * server mode keeps plain `fetch()` exactly as before. */
function transportFetch(path, options) {
  if (typeof window !== "undefined" && window.__GYM_RUNTIME__ === "local"
      && window.GymLocalRuntime && typeof window.GymLocalRuntime.request === "function") {
    return window.GymLocalRuntime.request(path, options);
  }
  return fetch(path, options);
}

async function api(path, options = {}) {
  const response = await transportFetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (body && body.detail) {
        detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      }
    } catch (err) { /* keep the status text */ }
    /* The status travels with the error: "no such workout" (404) and
     * "network unavailable" (0 / 5xx) must not be treated the same way. */
    const error = new Error(detail);
    error.status = response.status;
    throw error;
  }
  if (response.status === 204) return null;
  return response.json();
}

let toastTimer = null;
let catalogSearchTimer = null;
function toast(message, isError = false) {
  const el = $("#toast");
  if (!el) return;
  el.textContent = message;
  el.style.borderColor = isError ? "var(--danger)" : "var(--border)";
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, isError ? 4200 : 2200);
}

/* ----------------------------------------------------------- app menu */
/* The bottom-sheet menu hosts the former Workout-screen settings, the BYOK
 * AI card and the backup card, plus update/install actions, About and the
 * footer (version, live connection status, the only EN | UK switch). Opening,
 * closing and subpage navigation only toggle `hidden`/classes — they never
 * rerender, so an open draft, active session or running timer is untouched. */
function syncAppMenuUi() {
  const open = Boolean(state.appMenu && state.appMenu.open);
  const menu = $("#app-menu");
  if (menu) menu.hidden = !open;
  if (document.body && document.body.classList) {
    if (open) document.body.classList.add("is-app-menu-open");
    else document.body.classList.remove("is-app-menu-open");
  }
  const trigger = $("#app-menu-btn");
  if (trigger) trigger.setAttribute("aria-expanded", open ? "true" : "false");
  const panel = state.appMenu && state.appMenu.panel ? state.appMenu.panel : "main";
  const main = $("#app-menu-main");
  if (main) main.hidden = panel !== "main";
  ["training", "ai", "backup", "about"].forEach((name) => {
    const el = $(`#menu-panel-${name}`);
    if (el) el.hidden = panel !== name;
  });
}

const APP_MENU_PANELS = ["main", "training", "ai", "backup", "about"];

function openAppMenu() {
  const menu = $("#app-menu");
  if (!menu) return;
  state.appMenu.open = true;
  state.appMenu.panel = "main";
  state.appMenu.originRow = null;
  syncAppMenuUi();
  updateMenuConnection();
  updateMenuSummaries();
  syncAppMenuRows();
  const close = $("#app-menu-close");
  const sheet = $("#app-menu-sheet");
  const target = close || sheet;
  if (target && typeof target.focus === "function") target.focus();
}

function closeAppMenu() {
  const wasOpen = Boolean(state.appMenu && state.appMenu.open);
  state.appMenu.open = false;
  state.appMenu.panel = "main";
  state.appMenu.originRow = null;
  syncAppMenuUi();
  if (!wasOpen) return;
  const trigger = $("#app-menu-btn");
  if (trigger && typeof trigger.focus === "function") trigger.focus();
}

function showMenuPanel(name, { focus = true } = {}) {
  const panel = APP_MENU_PANELS.includes(name) ? name : "main";
  state.appMenu.panel = panel;
  syncAppMenuUi();
  if (!focus) return;
  if (panel === "main") {
    const origin = state.appMenu.originRow;
    state.appMenu.originRow = null;
    const row = origin ? $(`#${origin}`) : null;
    if (row && typeof row.focus === "function") row.focus();
    return;
  }
  const back = $(`#menu-back-${panel}`);
  const section = $(`#menu-panel-${panel}`);
  const target = back || section || $("#app-menu-sheet");
  if (target && typeof target.focus === "function") target.focus();
}

function openMenuSubpage(name, rowId) {
  state.appMenu.originRow = rowId || null;
  showMenuPanel(name);
}

/* Footer: version is filled by loadVersion(); this keeps the live connection
 * dot/label and the update row's hint in sync with navigator.onLine. */
function updateMenuConnection() {
  const online = typeof navigator === "undefined" || navigator.onLine !== false;
  const conn = $("#app-menu-conn");
  if (conn) {
    if (online) conn.classList.remove("app-menu__conn--offline");
    else conn.classList.add("app-menu__conn--offline");
  }
  const label = $("#app-menu-conn-label");
  if (label) label.textContent = T(online ? "menu.online" : "menu.offline");
  const hint = $("#menu-updates-hint");
  if (hint) hint.textContent = T(online ? "menu.updatesHint" : "menu.updatesHintOffline");
}

/* Training hint from the active settings (level + per-group count); AI hint
 * from state.ai.enabled. Repainted after settings/AI loads, saves and every
 * language switch. */
function updateMenuSummaries() {
  const settings = state.settings || {};
  const training = $("#menu-training-hint");
  if (training) {
    const level = levelLabel(LEVEL_ORDER.includes(settings.max_level) ? settings.max_level : "intermediate");
    const count = settings.per_group_count == null ? 3 : settings.per_group_count;
    training.textContent = T("menu.trainingHint", { level, count });
  }
  const ai = $("#menu-ai-hint");
  if (ai) {
    ai.textContent = T(state.ai && state.ai.enabled ? "menu.aiHintOn" : "menu.aiHintOff");
  }
}

/* The AI row follows the local-only BYOK card; Install is only offered by the
 * local offline runtime and never when the app already runs standalone. */
function syncAppMenuRows() {
  const aiRow = $("#menu-row-ai");
  const aiCard = $("#ai-byok-card");
  if (aiRow) aiRow.hidden = !aiCard || Boolean(aiCard.hidden);
  const installRow = $("#menu-row-install");
  if (installRow) {
    const ns = typeof navigator === "undefined" ? null : navigator;
    const win = typeof window === "undefined" ? null : window;
    installRow.hidden = !(isLocalOfflineMode() && !isStandaloneDisplay(win, ns));
  }
}

async function checkForUpdatesFromMenu() {
  if (typeof navigator !== "undefined" && navigator.onLine === false) {
    toast(T("menu.updateOffline"), true);
    return;
  }
  /* `/api/*` is never served from the shell cache: read the server's version
   * fresh. The comparison reference is the running shell's build version (the
   * JS actually executing), not the server answer loaded at boot; a blank dev
   * placeholder falls back to the boot value. */
  let latest;
  try {
    const data = await api("/api/version", { cache: "no-store" });
    latest = data && data.version;
    if (!latest) throw new Error("missing version");
  } catch (err) {
    toast(T("menu.updateUnavailable"), true);
    return;
  }
  state.latestVersion = latest;
  const reference = runningBuildVersion() || state.version || "";
  if (reference && latest !== reference) {
    applyUpdateStatus(latest);
    toast(T("menu.updateAvailable"));
    return;
  }
  applyUpdateStatus(latest);
  toast(T("menu.updateLatest"));
}

function handleBeforeInstallPrompt(event) {
  if (event && typeof event.preventDefault === "function") event.preventDefault();
  deferredInstallPrompt = event || null;
  syncAppMenuRows();
}

function initInstallPrompt() {
  if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
    window.addEventListener("beforeinstallprompt", handleBeforeInstallPrompt);
  }
}

async function handleInstallFromMenu() {
  syncAppMenuRows();
  if (deferredInstallPrompt && typeof deferredInstallPrompt.prompt === "function") {
    const promptEvent = deferredInstallPrompt;
    deferredInstallPrompt = null;
    try {
      await promptEvent.prompt();
    } catch (err) { /* the browser rejected the prompt: keep the row as is */ }
    return;
  }
  revealInstallTip();
}

/* ------------------------------------------------------------------ views */
function showView(name) {
  /* A tab bar button stays visible and focused across the view switch; drop
   * that focus before the view renders so the next tap on a field gets a
   * fresh InputConnection (issue #138). Direct callers keep the switch
   * synchronous. */
  const focused = document.activeElement;
  if (focused && typeof focused.blur === "function"
      && ((typeof focused.closest === "function" && focused.closest(".tabbar__btn"))
        || (focused.classList && focused.classList.contains("tabbar__btn")))) {
    focused.blur();
  }
  state.view = name;
  /* Leaving the read-only history detail drops its copy: a tab re-entry always
   * starts from the list, never a stale detail. */
  if (name !== "history-detail") state.historyDetail = null;
  $$(".view").forEach((section) => {
    section.hidden = section.id !== `view-${name}`;
  });
  /* The exercise detail and the new-exercise screen belong to the catalog tab
   * and the workout detail to the history tab: all keep their own tab lit in
   * the tab bar. */
  const tabOf = name === "catalog-detail" || name === "catalog-create" ? "catalog"
    : name === "history-detail" ? "history" : name;
  $$(".tabbar__btn").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.view === tabOf);
  });
  window.scrollTo({ top: 0 });
  /* The dock is scoped to the Session screen; entering it starts at the top
   * where the in-card workout timer is visible. */
  if (name === "session") state.workoutTimerInlineVisible = true;
  /* #36: the digest card paints collapsed; no digest request until a tap. */
  if (name === "history") renderHistoryDigest();
  if (name === "history") loadHistory();
  if (name === "session") loadSession();
  if (name === "catalog" && !state.catalog.groups.length) loadCatalog();
  /* The templates tab re-renders its list from state on every visit, so an
   * edit made elsewhere is never shown stale — and switching tabs touches
   * neither the draft nor its pins. */
  if (name === "templates") renderTemplatesScreen();
  renderTimerDock();
}

function setHeaderMeta(text) {
  const el = $("#header-meta");
  if (!el) return;
  el.textContent = text || "";
  el.hidden = !text;
}

/* --------------------------------------------------------------- settings */
/* The ceiling that governs the current plan. A one-off steering override wins
 * over the stored setting, exactly like the server resolves it, so the picker
 * and the summary never describe a plan by a ceiling it was not built with. */
function appliedCeiling() {
  const override = state.steering && state.steering.overrides
    ? state.steering.overrides.max_level
    : null;
  if (override) return override;
  const stored = state.settings ? state.settings.max_level : null;
  return LEVEL_ORDER.includes(stored) ? stored : "intermediate";
}

/* A row passes the ceiling when its tier rank is at or below it. A row without
 * a stored level passes too: it is unknown, not hard (same as the server). */
function withinLevelCeiling(exercise, ceiling) {
  const rank = LEVEL_ORDER.indexOf(exercise.level);
  const limit = LEVEL_ORDER.indexOf(ceiling);
  if (rank < 0 || limit < 0) return true;
  return rank <= limit;
}

/* --------------------------------------------------------------- language */
/* Switches the whole UI to `lang` without a reload: the static shell, the
 * active screen and every static label repaint from the live state, so an open
 * draft, pins, an active session and running timers are never touched. */
function syncLanguageControls() {
  $$(".lang-toggle__btn").forEach((btn) => {
    const active = btn.dataset.lang === LANG;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
}

function rerenderForLanguage() {
  renderRestrictions();
  renderWorkoutPicker();
  renderOwnDay();
  renderSteering();
  /* The visible screen repaints last, so its header meta is the one on screen:
   * the Workout tab keeps its draft summary, the Session tab its progress. */
  renderWorkout();
  renderLastSessionHint();
  if (state.view === "session") {
    renderSession();
    renderFeedback();
    renderDebrief();
  }
  renderRestTimer();
  renderWorkoutTimer();
  renderHistoryDigest();
  if (state.picker) renderPickerChrome();
  if (state.view === "history") loadHistory();
  /* An open read-only history detail repaints in the new language without
   * touching the active session or the stored `SESSION_KEY`. */
  if (state.view === "history-detail") renderHistoryDetail();
  /* The catalog and templates screens live in the DOM while hidden, so they
   * repaint on every switch — a tab shown later in the other language must not
   * be stale. */
  renderCatalogFilters();
  renderCatalog();
  renderCatalogIntent();
  renderTemplatesScreen();
  renderTemplateEditor();
  /* The backup preview's labels compare the two databases in the new language. */
  syncBackupState();
  /* Local-runtime shell copy repaints in the new language too: the install tip
   * text and the BYOK error alert. */
  renderInstallTip();
  renderAiError();
  /* The open menu (main list or subpage) repaints its dynamic hints and live
   * status in place; it is never closed or reset by a language switch. */
  updateMenuSummaries();
  updateMenuConnection();
  syncAppMenuRows();
  if (state.view === "catalog-detail") {
    /* The secondary-language toggle is language-relative: a switch resets it
     * to the primary list of the new language. */
    state.catalog.original = false;
    renderCatalogDetail();
  }
}

function settingsPayload(extra) {
  const s = state.settings || {};
  const payload = {
    per_group_count: s.per_group_count,
    compound_min: s.compound_min,
    rotation_window: s.rotation_window,
    allowed_repeats: s.allowed_repeats,
  };
  if (LEVEL_ORDER.includes(s.max_level)) payload.max_level = s.max_level;
  return Object.assign(payload, extra || {});
}

async function persistLanguage(lang) {
  try {
    const saved = await api("/api/settings", {
      method: "PUT",
      body: JSON.stringify(settingsPayload({ language: lang })),
    });
    state.settings = saved;
  } catch (err) {
    toast(T("toast.settingsSaveFailed", { error: err.message }), true);
  }
}

let settingsSyncInFlight = false;

function isSteeringLoading(text) {
  return I18n.SUPPORTED.some((code) => I18n.t(code, "steering.explaining") === text);
}

/* Called when the interface language changes: discard cached AI text and
 * capture what was already on screen so only those answers are re-requested
 * (and only after the new language is stored server-side). Nothing visible or
 * AI disabled produces an empty plan. */
function prepareAiRefresh() {
  const plan = { rationale: false, debrief: false, coach: [] };
  if (!state.ai.enabled) return plan;

  const rationale = state.steering.rationale;
  if (rationale) {
    const hadReal = !isSteeringLoading(rationale) && Boolean(state.workout);
    /* Clearing the token drops any late reply from the old language. */
    state.steering.rationaleToken = null;
    state.steering.rationale = "";
    if (hadReal) {
      plan.rationale = true;
      state.steering.rationale = T("steering.explaining");
    }
  }

  const session = state.session;
  const debriefEntry = session ? state.debrief.get(session.id) : null;
  const hadDebrief = Boolean(debriefEntry && !debriefEntry.loading && debriefEntry.text);
  if (state.debrief.size) state.debrief.clear();
  if (hadDebrief) {
    plan.debrief = true;
    state.debrief.set(session.id, { loading: true, text: "" });
  }

  const coaches = [];
  state.coach.forEach((entry, key) => {
    if (entry && !entry.loading && entry.request) {
      coaches.push({ key, exerciseId: entry.exerciseId, request: entry.request });
    }
  });
  if (state.coach.size) state.coach.clear();
  plan.coach = coaches.map((item) => {
    const entry = newCoachEntry(item.request, item.exerciseId);
    state.coach.set(item.key, entry);
    return Object.assign({ entry }, item);
  });
  return plan;
}

function runAiRefresh(plan) {
  if (!plan || !state.ai.enabled) return;
  if (plan.rationale) explainWorkout();
  if (plan.debrief) requestDebrief();
  plan.coach.forEach((item) => {
    sendCoachRequest(item.key, item.exerciseId, item.request, item.entry);
  });
}

/* Focus / visibility reconciliation: another client may have changed the stored
 * language. Re-read GET /api/settings with one in-flight guard; adopt a valid
 * different language without ever writing it back. Failures stay silent. */
async function reconcileStoredLanguage() {
  if (settingsSyncInFlight) return;
  settingsSyncInFlight = true;
  try {
    const stored = await api("/api/settings");
    if (!stored || I18n.SUPPORTED.indexOf(stored.language) === -1) return;
    if (stored.language === LANG) return;
    applyLanguage(stored.language, { persist: false });
  } catch (err) {
    /* A focus re-read must not spam toasts when the server is unreachable. */
  } finally {
    settingsSyncInFlight = false;
  }
}

function applyLanguage(lang, { persist = true, rerender = true } = {}) {
  if (I18n.SUPPORTED.indexOf(lang) === -1) {
    throw new Error("app: unsupported language: " + String(lang));
  }
  const changed = lang !== LANG;
  LANG = lang;
  try {
    localStorage.setItem(LANG_KEY, lang);
  } catch (err) { /* storage unavailable: the switch still applies in memory */ }
  if (state.settings) state.settings.language = lang;
  I18n.applyStaticTranslations(lang, document);
  syncLanguageControls();
  updateMenuSummaries();
  updateMenuConnection();
  /* Invalidate before the repaint so the old-language AI text is never shown
   * under the new language; the requests fire once the PUT is stored, because
   * the AI endpoints read the persisted language. */
  const aiPlan = changed ? prepareAiRefresh() : null;
  /* #36: the cached digest payload is language-bound. Clear it immediately so
   * the static digest copy repaints in the new language and the old payload
   * can never render; the refetch runs only when the digest is open and only
   * after persistLanguage() has stored the new language. */
  if (changed) {
    state.historyDigest.data = null;
    state.historyDigest.aiSummary = "";
    state.historyDigest.error = "";
    state.historyDigest.aiError = "";
    state.historyDigest.loading = false;
    historyDigestSeq += 1;
    historyDigestAiSeq += 1;
  }
  if (rerender) rerenderForLanguage();
  const reloadDigest = () => (changed && state.historyDigest.open ? loadHistoryDigest() : undefined);
  /* Settings load first: a tap before GET /api/settings resolves only moves the
   * first-paint hint, and the authoritative reconcile follows on boot. */
  if (persist && state.settings) {
    return persistLanguage(lang).then(() => {
      runAiRefresh(aiPlan);
      return reloadDigest();
    });
  }
  runAiRefresh(aiPlan);
  return reloadDigest();
}

async function loadSettings() {
  try {
    state.settings = await api("/api/settings");
    const s = state.settings;
    /* SQLite is authoritative for the active language: reconcile the first-paint
     * hint with the stored value and repaint in place if they disagree. */
    if (I18n.SUPPORTED.indexOf(s.language) === -1) {
      throw new Error("settings.language is missing or unsupported");
    }
    if (s.language !== LANG) {
      applyLanguage(s.language, { persist: false, rerender: false });
    } else {
      /* Remember the resolved language for the next first paint (splash copy)
       * even when the shell default already matched the stored value. */
      try {
        localStorage.setItem(LANG_KEY, LANG);
      } catch (err) { /* storage unavailable: settings stays authoritative */ }
      I18n.applyStaticTranslations(LANG, document);
      syncLanguageControls();
    }
    /* The active restriction set ships with the settings payload; it is the
     * same stored value the generator reads, so the bar cannot disagree. */
    state.restrictions = Array.isArray(s.active_restrictions) ? s.active_restrictions.slice() : null;
    const values = {
      "#set-count": s.per_group_count,
      "#set-compound-min": s.compound_min,
      "#set-rotation": s.rotation_window,
      "#set-repeats": s.allowed_repeats,
      /* A payload without the ceiling (a client older than the field) states
       * the default instead of leaving the select on whatever the markup says. */
      "#set-max-level": LEVEL_ORDER.includes(s.max_level) ? s.max_level : "intermediate",
    };
    Object.entries(values).forEach(([selector, value]) => {
      const el = $(selector);
      if (el) el.value = String(value);
    });
  } catch (err) {
    state.restrictions = null;
    toast(T("toast.settingsLoadFailed", { error: err.message }), true);
  }
  updateMenuSummaries();
  renderRestrictions();
}

async function saveSettings() {
  const payload = {
    per_group_count: Number(valueOf("#set-count")),
    compound_min: Number(valueOf("#set-compound-min")),
    rotation_window: Number(valueOf("#set-rotation")),
    allowed_repeats: Number(valueOf("#set-repeats")),
  };
  /* The field is optional on the wire: a shell without the select keeps the
   * stored ceiling instead of posting an empty tier. */
  const ceiling = valueOf("#set-max-level");
  if (LEVEL_ORDER.includes(ceiling)) payload.max_level = ceiling;
  try {
    state.settings = await api("/api/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    updateMenuSummaries();
    toast(T("toast.settingsSaved"));
  } catch (err) {
    toast(T("toast.settingsSaveFailed", { error: err.message }), true);
  }
}

/* ------------------------------------------- Settings: backup & restore */
/* The three raw-binary backup endpoints (`/api/backup/export`, `/inspect`,
 * `/import`) back this card. The picked file stays in memory as a Uint8Array
 * until the user confirms: inspect and import post the exact same bytes, and
 * Cancel never calls import. */
function backupFilename(header) {
  const match = /filename="([^"]+)"/i.exec(header || "");
  if (!match || !match[1].trim()) {
    throw new Error(T("backup.missingFilename"));
  }
  return match[1].trim();
}

function backupValueText(value) {
  if (value === null || value === undefined || value === "") return T("backup.noneYet");
  return String(value);
}

/* The preview compares the live database with the uploaded one, one metric per
 * row: label, current value, incoming value. Repainted from `state.backup` on
 * every language switch. */
function renderBackupPreview() {
  const panel = $("#backup-preview");
  const body = $("#backup-compare");
  const preview = state.backup.preview;
  if (!panel) return;
  if (!preview) {
    if (body) body.innerHTML = "";
    panel.hidden = true;
    return;
  }
  if (body) {
    const metrics = [
      ["sessions_count", "backup.sessions"],
      ["exercises_count", "backup.exercises"],
      ["templates_count", "backup.templates"],
      ["latest_session_date", "backup.latestSession"],
    ];
    const head = `<div class="backup__row backup__row--head">` +
      `<span class="backup__row-label" aria-hidden="true"></span>` +
      `<span class="backup__row-value">${esc(T("backup.currentLabel"))}</span>` +
      `<span class="backup__row-value">${esc(T("backup.incomingLabel"))}</span>` +
      `</div>`;
    const rows = metrics.map(([metric, key]) => {
      const current = backupValueText(preview.current[metric]);
      const incoming = backupValueText(preview.incoming[metric]);
      return `<div class="backup__row" data-backup-metric="${metric}">` +
        `<span class="backup__row-label">${esc(T(key))}</span>` +
        `<span class="backup__row-value" data-backup-side="current">${esc(current)}</span>` +
        `<span class="backup__row-value" data-backup-side="incoming">${esc(incoming)}</span>` +
        `</div>`;
    }).join("");
    body.innerHTML = head + rows;
  }
  panel.hidden = false;
}

/* One repaint for the whole card: the Import chip's pressed/open state (ARIA
 * plus the filled `.chip--on` tone), the inline error and the preview panel. */
function syncBackupState() {
  const open = Boolean(state.backup.preview);
  const button = $("#btn-backup-import");
  if (button) {
    button.setAttribute("aria-expanded", String(open));
    button.setAttribute("aria-pressed", String(open));
    button.classList.toggle("chip--on", open);
  }
  const error = $("#backup-error");
  if (error) {
    error.textContent = state.backup.error || "";
    error.hidden = !state.backup.error;
  }
  renderBackupPreview();
}

function closeBackupPreview() {
  state.backup.preview = null;
  state.backup.bytes = null;
  state.backup.error = "";
  syncBackupState();
}

async function backupErrorDetail(response) {
  let detail = `${response.status} ${response.statusText || ""}`.trim();
  try {
    const body = await response.json();
    if (body && typeof body.detail === "string") detail = body.detail;
  } catch (err) { /* keep the status line */ }
  return detail;
}

async function postBackup(path, bytes) {
  const response = await transportFetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream" },
    body: bytes,
  });
  if (!response.ok) {
    const error = new Error(await backupErrorDetail(response));
    error.status = response.status;
    throw error;
  }
  return response.json();
}

async function inspectBackupFile(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  state.backup.preview = null;
  state.backup.bytes = null;
  state.backup.error = "";
  syncBackupState();
  const preview = await postBackup("/api/backup/inspect", bytes);
  state.backup.bytes = bytes;
  state.backup.preview = preview;
  syncBackupState();
}

function handleBackupFileChange(event) {
  const input = event.target;
  const file = input && input.files ? input.files[0] : null;
  /* Clearing the value lets the same file be picked again after a cancel. */
  if (input) input.value = "";
  if (!file) return;
  inspectBackupFile(file).catch((err) => {
    state.backup.preview = null;
    state.backup.bytes = null;
    state.backup.error = err && err.message ? err.message : T("backup.readFailed");
    syncBackupState();
  });
}

function handleBackupImportClick() {
  /* An open preview is the Import chip's open state: a second tap closes it
   * and leaves the live data alone. Otherwise the chip opens the file picker. */
  if (state.backup.preview) {
    closeBackupPreview();
    return;
  }
  const input = $("#backup-file");
  if (input) input.click();
}

function clearStaleSessionStorage() {
  /* The imported database may hold different session ids: drop the stored
   * session pointer and every per-session workout timer before the reload so
   * the app never opens a session that no longer exists. */
  try {
    localStorage.removeItem(SESSION_KEY);
    Object.keys(localStorage).forEach((key) => {
      if (key.indexOf(WORKOUT_TIMER_PREFIX) === 0) localStorage.removeItem(key);
    });
  } catch (err) { /* storage unavailable: nothing stale can be stored */ }
}

async function confirmBackupImport() {
  if (!state.backup.bytes) return;
  const bytes = state.backup.bytes;
  const button = $("#btn-backup-confirm");
  if (button) button.disabled = true;
  try {
    await postBackup("/api/backup/import", bytes);
  } catch (err) {
    if (button) button.disabled = false;
    state.backup.preview = null;
    state.backup.bytes = null;
    state.backup.error = err && err.message ? err.message : T("backup.importFailed");
    syncBackupState();
    return;
  }
  clearStaleSessionStorage();
  /* #36: the restored database replaces every session the digest summarized. */
  invalidateHistoryDigest();
  if (state.historyDigest.open) await loadHistoryDigest();
  toast(T("backup.restored"));
  window.location.reload();
}

async function exportBackup() {
  try {
    const response = await transportFetch("/api/backup/export", { cache: "no-store" });
    if (!response.ok) throw new Error(await backupErrorDetail(response));
    const filename = backupFilename(response.headers.get("Content-Disposition"));
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.rel = "noopener";
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast(T("backup.exported"));
  } catch (err) {
    const detail = err && err.message ? err.message : T("backup.readFailed");
    toast(T("backup.exportFailed", { error: detail }), true);
  }
}

/* ------------------------------------------- draft guidance (#23) */
/* The "Workout" draft row carries the same two controls as the catalog
 * detail and the session row. Steps are deliberately NOT part of the generate
 * payload (`POST /api/workouts/generate` stays light), so they are fetched from
 * the detail endpoint on first expansion and cached on the exercise object:
 * every later render reuses them and no second request is made. */
function draftExerciseById(exerciseId) {
  if (!state.workout) return null;
  for (const group of state.workout.groups) {
    const found = group.exercises.find((exercise) => exercise.id === exerciseId);
    if (found) return found;
  }
  return null;
}

function draftHasSteps(exercise) {
  return Boolean(exercise) && exercise.has_steps === true && !exercise.stepsMissing;
}

/* The numbered list inside the open Tips panel: cached steps when the
 * lazy detail fetch has resolved, the loading row until then. */
function draftStepsItems(exercise) {
  if (!exercise.instructionsLoaded) {
    return `<li class="instructions__step muted">${esc(T("toast.stepsLoading"))}</li>`;
  }
  const steps = I18n.exerciseSteps(LANG, exercise);
  return steps.map((step) => `<li class="instructions__step">${esc(step)}</li>`).join("");
}

function draftStepsChip(exercise) {
  if (!draftHasSteps(exercise)) return "";
  const open = Boolean(exercise.stepsOpen);
  return `<button class="chip${open ? " chip--on" : ""}" type="button" data-draft-steps="${exercise.id}"
            aria-controls="steps-draft-${exercise.id}" aria-expanded="${open ? "true" : "false"}">${T("btn.steps")}</button>`;
}

function draftStepsList(exercise) {
  if (!draftHasSteps(exercise)) return "";
  return `<ol id="steps-draft-${exercise.id}" class="instructions__steps instructions__steps--compact"${exercise.stepsOpen ? "" : " hidden"}>
        ${draftStepsItems(exercise)}
      </ol>`;
}

/* Repaint the steps list and the chip in place after the lazy detail fetch:
 * the open Tips panel, the scroll position and any answer stay untouched. */
function repaintDraftSteps(exercise) {
  const list = document.getElementById(`steps-draft-${exercise.id}`);
  if (list) {
    list.innerHTML = draftStepsItems(exercise);
    list.hidden = !exercise.stepsOpen;
  }
  const chip = document.querySelector(`[data-draft-steps="${exercise.id}"]`);
  if (chip) {
    chip.setAttribute("aria-expanded", String(Boolean(exercise.stepsOpen)));
    if (chip.classList) chip.classList.toggle("chip--on", Boolean(exercise.stepsOpen));
  }
}

async function loadDraftSteps(exercise) {
  const exerciseId = exercise.id;
  try {
    const detail = await api(`/api/exercises/${exerciseId}`);
    /* The row may have been swapped or removed while the request was in
     * flight: only the draft's current object for this id may be painted. */
    const current = draftExerciseById(exerciseId);
    if (current !== exercise) return;
    const steps = Array.isArray(detail.instructions) ? detail.instructions : [];
    exercise.instructions = steps;
    exercise.instructions_en = Array.isArray(detail.instructions_en) ? detail.instructions_en : [];
    exercise.instructionsLoaded = true;
    if (!steps.length) {
      /* No stored steps: degrade silently to today's row, no control. */
      exercise.stepsMissing = true;
      exercise.stepsOpen = false;
      renderWorkout();
      return;
    }
    repaintDraftSteps(exercise);
  } catch (err) {
    exercise.stepsOpen = false;
    toast(T("toast.stepsLoadFailed", { error: err.message }), true);
    repaintDraftSteps(exercise);
  }
}

function toggleDraftSteps(button) {
  const exerciseId = button.dataset && button.dataset.draftSteps != null
    ? Number(button.dataset.draftSteps)
    : Number(button.getAttribute && button.getAttribute("data-draft-steps"));
  const exercise = draftExerciseById(exerciseId);
  if (!exercise || !draftHasSteps(exercise)) return;
  const opening = !exercise.stepsOpen;
  exercise.stepsOpen = opening;
  const list = document.getElementById(`steps-draft-${exercise.id}`);
  if (list) list.hidden = !opening;
  if (button.setAttribute) button.setAttribute("aria-expanded", String(opening));
  if (button.classList) button.classList.toggle("chip--on", opening);
  if (opening && !exercise.instructionsLoaded) {
    return loadDraftSteps(exercise);
  }
}

/* Tips renders when AI is enabled or the draft row has stored steps. */
function draftCoachToggle(exercise) {
  if (!(state.ai.enabled || draftHasSteps(exercise))) return "";
  return `<button class="chip" type="button" data-coach-toggle
                  aria-controls="coach-workout-${exercise.id}" aria-expanded="false">${T("btn.coach")}</button>`;
}

function draftCoachPanel(exercise) {
  const withAi = state.ai.enabled;
  if (!(withAi || draftHasSteps(exercise))) return "";
  /* Scope keyed by the draft row, so answers survive renderWorkout() and never
   * collide with the `catalog` or `session-*` panels. */
  return `
    <div class="exercise__coach" id="coach-workout-${exercise.id}" hidden>
      ${coachPanel(exercise.id, "workout-" + exercise.id, {
        stepsChip: draftStepsChip(exercise),
        stepsList: draftStepsList(exercise),
        withAi,
      })}
    </div>`;
}

/* ---------------------------------------------------------- exercise card */
/* One card for both workout screens ("Workout" and "Session"). This function
 * owns the skeleton — lead column with the drag handle and the number, name,
 * meta line, the chip row, the ⋯ menu, the steps disclosure, the coach panel
 * and, last, the note block — and nothing else.
 * The note closes the body on both screens (name → meta → chips → "How to
 * perform" → note), so it never pushes the working controls down.
 * The caller owns everything that may differ between the screens: the panel-id
 * namespace (`key`), the chips it is allowed to show (`leadingChips`,
 * `coachChip`), the completion toggle (`completeAttrs`), the row identity and
 * the drag handle (`rowAttrs`, `gripAttrs`) and the ⋯ menu's buttons (`tools`).
 * No data attribute is invented here, so a session card can never emit a pin
 * and a draft card can never emit a completion toggle. */
function attributes(value) {
  return value ? ` ${value}` : "";
}

/* One glyph per action, owned by the action and shared by both overflow menus:
 * the descriptor hands the icon in, so the session row and the draft row cannot
 * render different icons for the same action. Every glyph is an inline SVG drawn
 * with `stroke: currentColor`, so it inherits the item colour and the
 * destructive item's `--danger` tint without a second rule. Decorative only —
 * the label stays the accessible name. */
const MENU_ICONS = {
  up: '<svg class="ic__svg" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M8 13V3M4 7l4-4 4 4"/></svg>',
  down: '<svg class="ic__svg" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M8 3v10M4 9l4 4 4-4"/></svg>',
  swap: '<svg class="ic__svg" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M3 5h9M9.5 2.5 12 5 9.5 7.5M13 11H4M6.5 8.5 4 11l2.5 2.5"/></svg>',
  pick: '<svg class="ic__svg" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M6 4.5h7M6 8h7M6 11.5h7M2.8 4.5h.01M2.8 8h.01M2.8 11.5h.01"/></svg>',
  remove: '<svg class="ic__svg" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.7 4.5l.6 8.5h5.4l.6-8.5"/></svg>',
};

function exerciseMenuItems(tools) {
  return (tools || [])
    .map((tool) => {
      const disabled = tool.disabled ? ' disabled aria-disabled="true"' : "";
      const danger = tool.danger ? " sheet__item--danger" : "";
      const label = tool.ariaLabel ? ` aria-label="${esc(tool.ariaLabel)}"` : "";
      const icon = tool.icon ? `<span class="ic">${tool.icon}</span>` : "";
      const hint = tool.hint ? `<span class="sheet__sub">${esc(tool.hint)}</span>` : "";
      return `<button class="sheet__item${danger}" type="button"${attributes(tool.attrs)}`
        + `${disabled}${label}>${icon}<span class="sheet__text">${esc(tool.label)}${hint}</span></button>`;
    })
    .join("");
}

function exerciseCard(item, options) {
  const opts = options || {};
  const index = Number.isInteger(opts.index) ? opts.index : 0;
  const key = opts.key || `${index}-${item.id}`;
  const menuId = `menu-${key}`;
  const title = displayName(item);
  const grip = opts.gripAttrs
    ? `<button class="grip" type="button"${attributes(opts.gripAttrs)}`
      + ` aria-label="${esc(T("label.moveHandle", { name: title }))}">⠿</button>`
    : "";
  const check = opts.completeAttrs
    ? `<button class="exercise__check" type="button" aria-pressed="${item.completed ? "true" : "false"}"`
      + `${attributes(opts.completeAttrs)}`
      + ` aria-label="${esc(T("label.markDone", { name: title }))}">✓</button>`
    : "";
  const chips = [
    opts.leadingChips ? opts.leadingChips(item) : "",
    photoBlock(item, `photos-${key}`),
    opts.coachChip ? opts.coachChip(item) : "",
    `<button class="chip chip--icon" type="button" data-menu-toggle="${menuId}"`
      + ` aria-controls="${menuId}" aria-expanded="false"`
      + ` aria-label="${esc(T("label.rowMenu", { name: title }))}">⋯</button>`,
  ].filter(Boolean);
  /* The marker is per screen: a draft row names today's active zones, a session
   * row its own snapshot, a session without one nothing at all. */
  const marker = opts.marker ? opts.marker(item) : riskMarker(item);
  return `
    <div class="${opts.className || "exercise"}"${attributes(opts.rowAttrs)}>
      <div class="exercise__lead">
        ${grip}
        ${check}
        <span class="tag tag--index exercise__num">${index + 1}</span>
      </div>
      <div class="exercise__body">
        <p class="exercise__name">${marker}${esc(title)}</p>
        ${nameEnLine(item)}
        <div class="exercise__meta">${opts.meta || ""}</div>
        <div class="exercise__controls">${chips.join("")}</div>
        <div class="sheet exercise__menu" id="${menuId}" hidden>${exerciseMenuItems(opts.tools)}</div>
        ${opts.sets || ""}
        ${opts.steps || ""}
        ${opts.coachPanel || ""}
        ${opts.notes || ""}
      </div>
    </div>`;
}

/* The level closes a row's meta line, in the catalogue's own vocabulary, so the
 * draft and the logged session can never name a tier differently. A row without
 * a level (a hand-made exercise) renders no badge — never an empty pill, never
 * «undefined». */
function levelTag(level) {
  return level ? metaBadge("level", levelLabel(level), level) : "";
}

/* --------------------------------------------------------------- workout */
function draftRowMeta(exercise) {
  return [
    exercise.type ? metaBadge("type", typeLabel(exercise.type), exercise.type) : "",
    exercise.equipment ? metaBadge("equipment", equipmentLabel(exercise.equipment), exercise.equipment) : "",
    metaBadge("range", rangeBadgeLabel(exercise)),
    levelTag(exercise.level),
    metaBadge("rest", T("label.meta.rest", { seconds: exercise.rest_seconds })),
  ].filter(Boolean).join("");
}

/* "Pin" stays a visible chip on the draft: it is the one draft control
 * that must read as a decision at a glance. */
function draftPinChip(exercise) {
  const pinned = state.pinned.has(exercise.id);
  const pinLabel = pinned ? T("btn.pinned") : T("btn.pin");
  const name = displayName(exercise);
  const pinHint = pinned
    ? T("label.unpin", { name })
    : T("label.pinHint", { name });
  return `<button class="chip ${pinned ? "chip--pinned" : ""}" type="button"`
    + ` data-pin-id="${exercise.id}" data-pin-group="${esc(exercise.muscle_group_id)}"`
    + ` aria-pressed="${pinned ? "true" : "false"}"`
    + ` aria-label="${esc(pinHint)}">${pinLabel}</button>`;
}

/* The draft's ⋯ menu: the move pair says the order dies with the draft, and the
 * management actions keep their own draft handlers (`data-pick-id` etc.). */
function draftRowTools(exercise, index, total) {
  const group = esc(exercise.muscle_group_id);
  const last = index >= Number(total) - 1;
  const name = displayName(exercise);
  return [
    {
      label: T("menu.moveUp"),
      attrs: `data-draft-move="${exercise.id}" data-draft-move-group="${group}" data-move-dir="-1"`,
      disabled: index <= 0,
      hint: T("menu.hintDraftMove"),
      icon: MENU_ICONS.up,
    },
    {
      label: T("menu.moveDown"),
      attrs: `data-draft-move="${exercise.id}" data-draft-move-group="${group}" data-move-dir="1"`,
      disabled: last,
      icon: MENU_ICONS.down,
    },
    {
      label: T("menu.swapAuto"),
      attrs: `data-swap-id="${exercise.id}" data-swap-group="${group}"`,
      ariaLabel: T("menu.ariaSwap", { name }),
      hint: T("menu.hintSwapAuto"),
      icon: MENU_ICONS.swap,
    },
    {
      label: T("menu.pick"),
      attrs: `data-pick-id="${exercise.id}" data-pick-group="${group}"`,
      ariaLabel: T("menu.ariaPick", { name }),
      hint: T("menu.hintPick"),
      icon: MENU_ICONS.pick,
    },
    {
      label: T("menu.removeDraft"),
      attrs: `data-remove-id="${exercise.id}" data-remove-group="${group}"`,
      ariaLabel: T("menu.ariaRemove", { name }),
      danger: true,
      icon: MENU_ICONS.remove,
    },
  ];
}

function exerciseRow(exercise, index) {
  const group = state.workout ? Draft.findGroup(state.workout, exercise.muscle_group_id) : null;
  const total = group ? group.exercises.length : 1;
  const note = I18n.exerciseNotes(LANG, exercise).trim();
  return exerciseCard(exercise, {
    index,
    key: `draft-${exercise.id}`,
    rowAttrs: `data-exercise-id="${exercise.id}" data-exercise-group="${esc(exercise.muscle_group_id)}"`
      + ` data-exercise-index="${index}"`,
    gripAttrs: `data-drag-handle="draft" data-drag-id="${exercise.id}"`
      + ` data-drag-group="${esc(exercise.muscle_group_id)}" data-drag-index="${index}"`,
    meta: draftRowMeta(exercise),
    /* The draft names only the zones that are active today (#66): a plan built
     * with no restrictions carries no warning paint. An unknown set (before the
     * bar's answer arrives) is not "all zones" either — it renders nothing,
     * exactly like an empty one. The marker itself stays informational. */
    marker: (item) => riskMarker(item, activeZones() || []),
    notes: note
      ? `<div class="note-block">
      <span class="note-block__title">${esc(T("session.noteMine"))}</span>
      <p class="note-block__text">${esc(note)}</p>
    </div>`
      : "",
    leadingChips: draftPinChip,
    coachChip: draftCoachToggle,
    tools: draftRowTools(exercise, index, total),
    coachPanel: draftCoachPanel(exercise),
  });
}

function editorWarnings() {
  /* Soft conflicts of the current draft with the rotation rules. Recomputed on
   * every render so they disappear when the user undoes the conflicting pick. */
  return Draft.draftWarnings(state.workout, state.editContext, state.manualIds);
}

/* ------------------------------------------------------ pre-workout steering */
/* Issue #17: the request is parsed server-side into bounded overrides, then the
 * draft is regenerated exactly like "Generate" (manual edits discarded).
 * Nothing renders when the AI status check failed — that counts as disabled. */
function resetSteering() {
  state.steering.overrides = null;
  state.steering.request = null;
  state.steering.unachievable = [];
  state.steering.rationale = "";
  state.steering.rationaleToken = null;
}

function renderSteeringNotes() {
  const box = $("#steer-notes");
  if (!box) return;
  const notes = state.steering.unachievable;
  if (!notes.length) {
    box.innerHTML = "";
    box.hidden = true;
    return;
  }
  box.innerHTML = `<strong>${esc(T("steering.unachievableTitle"))}</strong><ul>${notes
    .map((note) => `<li>${esc(note)}</li>`)
    .join("")}</ul>`;
  box.hidden = false;
}

function renderRationale() {
  const block = $("#rationale");
  const text = $("#rationale-text");
  if (!block || !text) return;
  if (!state.ai.enabled || !state.steering.rationale) {
    block.hidden = true;
    text.textContent = "";
    return;
  }
  text.textContent = state.steering.rationale;
  block.hidden = false;
}

function renderSteering() {
  const bar = $("#steering");
  if (bar) bar.hidden = !state.ai.enabled;
  renderSteeringNotes();
  renderRationale();
}

function currentLineup() {
  if (!state.workout) return null;
  return state.workout.groups.map((group) => ({
    muscle_group_name: group.muscle_group_name,
    exercises: group.exercises.map((exercise) => ({
      name: exercise.name,
      type: exercise.type,
      equipment: exercise.equipment,
    })),
  }));
}

/* ------------------------------------------------ selection + templates */
/* One selection drives every request: a stored template (`template_id`) or the
 * ad-hoc "Custom day" group list (`groups`). The API refuses both at once, so
 * exactly one of the two shapes is ever sent. */

function groupName(groupId) {
  const group = state.muscleGroups.find((item) => item.id === groupId);
  return group ? I18n.groupName(LANG, group) : groupId;
}

/* Localized relative day label: today / yesterday / N days ago. */
function relativeDayLabel(dateIso, todayIso) {
  const days = Draft.daysBetween(dateIso, todayIso);
  if (days === null) return typeof dateIso === "string" ? dateIso : "";
  if (days === 0) return T("relative.today");
  if (days === 1) return T("relative.yesterday");
  return I18n.plural(LANG, days, {
    one: T("relative.one", { count: days }),
    few: T("relative.few", { count: days }),
    many: T("relative.many", { count: days }),
    other: T("relative.many", { count: days }),
  });
}

/* A workout/session exercise carries only its `muscle_group_id` slug and the
 * stored (usually Ukrainian) `muscle_group_name`; resolve the active-language
 * name from the loaded taxonomy first, then fall back to the row's own fields. */
function groupDisplayName(group) {
  if (!group) return "";
  const id = group.muscle_group_id || group.id;
  const row = state.muscleGroups.find((item) => item.id === id);
  if (row) return I18n.groupName(LANG, row);
  if (LANG === "en") {
    const byId = id && Object.prototype.hasOwnProperty.call(I18n.DICTS.en, "group." + id)
      ? I18n.DICTS.en["group." + id]
      : "";
    return group.name_en || byId || group.muscle_group_name || group.name || "";
  }
  return group.muscle_group_name || group.name || group.name_en || id || "";
}

/* Group label for an exercise row: unlike `groupDisplayName`, it never reads
 * the exercise's `name_en` (that is the exercise title, not a group name). */
function exerciseGroupLabel(exercise) {
  if (!exercise) return "";
  const id = exercise.muscle_group_id || "";
  const row = state.muscleGroups.find((item) => item.id === id);
  if (row) return I18n.groupName(LANG, row);
  const byId = id && Object.prototype.hasOwnProperty.call(I18n.DICTS[LANG], "group." + id)
    ? I18n.DICTS[LANG]["group." + id]
    : "";
  if (LANG === "en") return byId || exercise.muscle_group_name || id;
  return exercise.muscle_group_name || byId || id;
}

function hasSelection() {
  return state.selection.templateId != null || state.adHocGroups.length > 0;
}

/* `?template_id=3` or `?groups=back,chest` for the two GET routes. */
function selectionQuery() {
  if (state.selection.templateId != null) {
    return `template_id=${encodeURIComponent(state.selection.templateId)}`;
  }
  const ids = state.adHocGroups.map((group) => group.muscle_group_id);
  return `groups=${encodeURIComponent(ids.join(","))}`;
}

/* The POST body fragment: `{template_id}` or `{groups: [...]}`. */
function selectionBody() {
  if (state.selection.templateId != null) {
    return { template_id: state.selection.templateId };
  }
  return {
    groups: state.adHocGroups.map((group) => ({
      muscle_group_id: group.muscle_group_id,
      exercise_count: group.exercise_count == null ? null : group.exercise_count,
    })),
  };
}

function selectionLabel() {
  return I18n.templateDisplayName(LANG, state.selection.name || AD_HOC_NAME);
}

/* The four groups that open at one exercise instead of "Auto": the two the
 * fixed slots used to carry (abs, calves) and the two optional groups (forearms,
 * warmup) — spec «Optional groups default to one exercise». Every other group
 * takes its count from the generator's "Auto" pool. One list, used by both add
 * paths: the "Custom day" builder and the template editor. */
const DEFAULT_ONE_GROUPS = new Set(["abs", "calves", "forearms", "warmup"]);

function defaultCount(groupId) {
  return DEFAULT_ONE_GROUPS.has(groupId) ? 1 : null;
}

function countLabel(value) {
  return value == null ? T("ownDay.auto") : `${value}`;
}

/* `GET /api/templates` — the cycle order the picker and the templates screen
 * render. A failure keeps an empty list (the picker then offers "Custom day"
 * alone) and never blocks boot. */
async function loadTemplates() {
  try {
    const templates = await api("/api/templates");
    state.templates = Array.isArray(templates) ? templates : [];
  } catch (err) {
    state.templates = [];
    console.error("Failed to load templates:", err);
  }
  renderWorkoutPicker();
  renderTemplatesScreen();
  renderOwnDay();
  renderGenerateState();
}

async function loadMuscleGroups() {
  try {
    const groups = await api("/api/muscle-groups");
    state.muscleGroups = Array.isArray(groups) ? groups : [];
  } catch (err) {
    state.muscleGroups = [];
    console.error("Failed to load muscle groups:", err);
  }
  renderOwnDay();
  renderTemplateEditor();
}

/* The picker: one `<select>` listing every stored template in cycle order and,
 * last, one normal "🧩 Custom day" option. The ad-hoc builder is not a separate
 * mode to toggle — it is a choice in this list, so it is selectable like any
 * other and the control never lies about what is active. */
function renderWorkoutPicker() {
  const select = $("#template-select");
  if (!select) return;
  const activeId = state.selection.templateId;
  const known = activeId !== null && state.templates.some((template) => template.id === activeId);
  const options = state.templates
    .map((template) => `<option value="${template.id}">${esc(I18n.templateDisplayName(LANG, template.name))}</option>`);
  options.push(`<option value="${AD_HOC_VALUE}">🧩 ${esc(I18n.templateDisplayName(LANG, AD_HOC_NAME))}</option>`);
  select.innerHTML = options.join("");
  select.value = known ? String(activeId) : AD_HOC_VALUE;
  /* Never disabled: with no templates left the ad-hoc option is the whole
   * list, and generation still works from it. */
  select.disabled = false;
}

/* The "Custom day" builder: one chip per muscle group in taxonomy order, a count
 * selector for every selected group, and the save-as-template action. It is on
 * screen exactly while the picker's value is the ad-hoc option — there is no
 * separate open/closed flag to disagree with the control. */
function renderOwnDay() {
  const panel = $("#own-day");
  if (!panel) return;
  const open = state.selection.templateId === null;
  panel.hidden = !open;
  if (!open) return;

  const chips = $("#own-day-groups");
  if (chips) {
    const selected = new Set(state.adHocGroups.map((group) => group.muscle_group_id));
    chips.innerHTML = state.muscleGroups
      .map((group) => `
        <button class="chip${selected.has(group.id) ? " chip--on" : ""}" type="button"
                data-own-group="${esc(group.id)}" aria-pressed="${selected.has(group.id)}"
                >${esc(I18n.groupName(LANG, group))}</button>`)
      .join("");
  }

  const counts = $("#own-day-counts");
  if (counts) {
    counts.innerHTML = state.adHocGroups
      .map((group) => {
        const current = group.exercise_count == null ? "" : String(group.exercise_count);
        const options = ["", "1", "2", "3", "4"]
          .map((value) => `<option value="${value}"${value === current ? " selected" : ""}`
            + `>${value === "" ? esc(T("ownDay.auto")) : value}</option>`)
          .join("");
        return `
          <div class="own-day__row">
            <span class="own-day__name">${esc(groupName(group.muscle_group_id))}</span>
            <label class="own-day__count">${esc(T("ownDay.count"))}
              <select data-own-count="${esc(group.muscle_group_id)}">${options}</select>
            </label>
          </div>`;
      })
      .join("");
  }
  renderGenerateState();
}

/* The "✨ Generate" / "💾 Save as template" pair: both are disabled on an
 * empty ad-hoc selection and the reason is on screen, not in a tooltip only. */
function renderGenerateState() {
  const ready = hasSelection();
  const button = $("#btn-generate");
  if (button) {
    button.disabled = !ready;
    button.title = ready ? "" : T("ownDay.pickTemplateOrGroup");
  }
  const save = $("#btn-save-template");
  if (save) {
    const canSave = state.adHocGroups.length > 0;
    save.disabled = !canSave;
    save.title = canSave ? "" : T("ownDay.pickGroup");
  }
  const empty = $("#own-day-empty");
  if (empty) empty.hidden = state.adHocGroups.length > 0;
}

function templateSummary(template) {
  return template.groups
    .map((group) => `${groupDisplayName(group)} · ${countLabel(group.exercise_count)}`)
    .join(" · ");
}

/* The templates screen ("🗂 Templates" tab): every template in cycle order with
 * edit/delete/move and the create action. It reads `state.templates` and never
 * touches the draft or the pins. */
function renderTemplatesScreen() {
  const list = $("#templates-list");
  if (!list) return;
  if (!state.templates.length) {
    list.innerHTML = `<p class="empty">${esc(T("templates.empty"))}</p>`;
    return;
  }
  list.innerHTML = state.templates
    .map((template, index) => {
      const title = I18n.templateDisplayName(LANG, template.name);
      return `
      <div class="template-row">
        <div class="template-row__head">
          <strong>${esc(title)}</strong>
          <span class="pill pill--muted">${esc(T("templates.groupsCount", { count: template.groups.length }))}</span>
        </div>
        <p class="muted">${esc(templateSummary(template))}</p>
        <div class="template-row__actions">
          <button class="btn btn--ghost btn--small" type="button"
                  data-template-edit="${template.id}">${esc(T("btn.editTemplate"))}</button>
          <button class="btn btn--danger btn--small" type="button"
                  data-template-delete="${template.id}"
                  aria-label="${esc(T("templates.deleteAria", { name: title }))}">${esc(T("btn.deleteTemplate"))}</button>
          <button class="btn btn--ghost btn--small" type="button"
                  data-template-move="${template.id}" data-move-dir="-1"
                  ${index === 0 ? "disabled" : ""}>${esc(T("btn.moveUp"))}</button>
          <button class="btn btn--ghost btn--small" type="button"
                  data-template-move="${template.id}" data-move-dir="1"
                  ${index === state.templates.length - 1 ? "disabled" : ""}>${esc(T("btn.moveDown"))}</button>
        </div>
      </div>`;
    })
    .join("");
}

/* The inline template editor (create and edit share it). The server's Ukrainian
 * refusals land in `#template-error` and the editor stays open. */
function renderTemplateEditor() {
  const box = $("#template-editor");
  if (!box) return;
  const editor = state.templateEditor;
  box.hidden = !editor;
  if (!editor) {
    box.innerHTML = "";
    return;
  }
  const selected = new Map(editor.groups.map((group) => [group.muscle_group_id, group.exercise_count]));
  const chips = state.muscleGroups
    .map((group) => `
      <button class="chip${selected.has(group.id) ? " chip--on" : ""}" type="button"
              data-editor-group="${esc(group.id)}" aria-pressed="${selected.has(group.id)}"
              >${esc(I18n.groupName(LANG, group))}</button>`)
    .join("");
  const rows = editor.groups
    .map((group) => {
      const current = group.exercise_count == null ? "" : String(group.exercise_count);
      const options = ["", "1", "2", "3", "4"]
        .map((value) => `<option value="${value}"${value === current ? " selected" : ""}`
          + `>${value === "" ? esc(T("ownDay.auto")) : value}</option>`)
        .join("");
      return `
        <div class="own-day__row">
          <span class="own-day__name">${esc(groupName(group.muscle_group_id))}</span>
          <label class="own-day__count">${esc(T("ownDay.count"))}
            <select data-editor-count="${esc(group.muscle_group_id)}">${options}</select>
          </label>
        </div>`;
    })
    .join("");

  box.innerHTML = `
    <h3>${esc(editor.id == null ? T("templates.newTitle") : T("templates.editTitle"))}</h3>
    <label class="field">${esc(T("templates.nameLabel"))}
      <input id="template-name" type="text" maxlength="80" autocomplete="off"
             value="${esc(editor.name)}" placeholder="${esc(T("ownDay.namePlaceholder"))}">
    </label>
    <div class="chips chips--wrap" role="group" aria-label="${esc(T("templates.groupsAria"))}">${chips}</div>
    <div class="own-day__counts">${rows}</div>
    <p id="template-error" class="own-day__error" role="status" aria-live="polite" hidden></p>
    <div class="template-editor__actions">
      <button class="btn btn--primary btn--small" type="button" id="btn-template-save">${esc(T("btn.save"))}</button>
      <button class="btn btn--ghost btn--small" type="button" id="btn-template-cancel">${esc(T("btn.cancel"))}</button>
    </div>`;
}

/* Switching template (or "Custom day") is the old day switch: the unstarted
 * draft and every pin belonged to the previous selection and are cleared.
 * `keepDraft` exists for exactly one caller — deleting the active template from
 * the "Templates" tab must fall back without destroying work that is pending on
 * "Workout". */
function selectTemplate(templateId, { keepDraft = false } = {}) {
  if (state.busy) return;
  const template = templateId == null
    ? null
    : state.templates.find((item) => item.id === templateId) || null;
  const missing = templateId != null && !template;
  closePicker();
  if (!keepDraft) clearDraft();
  state.selection = {
    templateId: template ? template.id : null,
    name: template ? template.name : AD_HOC_NAME,
  };
  renderWorkoutPicker();
  renderOwnDay();
  renderTemplatesScreen();
  renderGenerateState();
  if (missing) toast(T("toast.templateMissing"), true);
}

/* The picker's "🧩 Custom day" option: open the builder. The group list is
 * exactly the one kept in `state.adHocGroups`, so leaving the ad-hoc mode for a
 * template and coming back shows the same chips and counts. The draft belonged
 * to the previous selection, so it goes. */
function chooseOwnDay() {
  if (state.busy) return;
  closePicker();
  clearDraft();
  state.selection = { templateId: null, name: AD_HOC_NAME };
  renderWorkoutPicker();
  renderOwnDay();
  renderGenerateState();
}

function toggleAdHocGroup(groupId) {
  const index = state.adHocGroups.findIndex((group) => group.muscle_group_id === groupId);
  if (index === -1) {
    state.adHocGroups.push({
      muscle_group_id: groupId,
      exercise_count: defaultCount(groupId),
    });
  } else {
    state.adHocGroups.splice(index, 1);
  }
  /* Every "Custom day" change is a selection change: the draft and its pins go. */
  clearDraft();
  state.selection = { templateId: null, name: AD_HOC_NAME };
  renderWorkoutPicker();
  renderOwnDay();
  renderGenerateState();
}

function setAdHocCount(groupId, value) {
  const group = state.adHocGroups.find((item) => item.muscle_group_id === groupId);
  if (!group) return;
  const count = value === "" ? null : Number(value);
  if (group.exercise_count === count) return;
  group.exercise_count = count;
  clearDraft();
  renderOwnDay();
}

/* Cyclic auto-selection: the template after the latest session's, else the
 * first. `-1` (no template at all) keeps "Custom day". */
function applyAutoSelection(index) {
  const template = index >= 0 ? state.templates[index] : null;
  closePicker();
  state.selection = {
    templateId: template ? template.id : null,
    name: template ? template.name : AD_HOC_NAME,
  };
  clearDraft();
  renderWorkoutPicker();
  renderOwnDay();
  renderTemplatesScreen();
  renderGenerateState();
}

async function saveOwnDayAsTemplate() {
  const input = $("#own-day-name");
  const name = input ? input.value.trim() : "";
  if (!state.adHocGroups.length) {
    toast(T("ownDay.pickGroup"), true);
    return;
  }
  if (!name) {
    toast(T("ownDay.nameRequired"), true);
    return;
  }
  try {
    const created = await api("/api/templates", {
      method: "POST",
      body: JSON.stringify({ name, groups: selectionBody().groups }),
    });
    if (input) input.value = "";
    await loadTemplates();
    selectTemplate(created.id);
    toast(T("toast.templateSaved", { name: created.name }));
  } catch (err) {
    toast(T("toast.notSaved", { error: err.message }), true);
  }
}

/* Read the open editor's name field into the state before it is re-rendered. */
function syncEditorName() {
  const input = $("#template-name");
  if (input && state.templateEditor) state.templateEditor.name = input.value;
}

function openTemplateEditor(templateId) {
  const template = templateId == null
    ? null
    : state.templates.find((item) => item.id === templateId) || null;
  state.templateEditor = {
    id: template ? template.id : null,
    name: template ? template.name : "",
    groups: template
      ? template.groups.map((group) => ({
        muscle_group_id: group.muscle_group_id,
        exercise_count: group.exercise_count,
      }))
      : [],
  };
  renderTemplateEditor();
}

function toggleEditorGroup(groupId) {
  const editor = state.templateEditor;
  if (!editor) return;
  syncEditorName();
  const index = editor.groups.findIndex((group) => group.muscle_group_id === groupId);
  if (index === -1) {
    editor.groups.push({ muscle_group_id: groupId, exercise_count: defaultCount(groupId) });
  } else {
    editor.groups.splice(index, 1);
  }
  renderTemplateEditor();
}

function setEditorCount(groupId, value) {
  const editor = state.templateEditor;
  if (!editor) return;
  const group = editor.groups.find((item) => item.muscle_group_id === groupId);
  if (!group) return;
  group.exercise_count = value === "" ? null : Number(value);
  renderTemplateEditor();
}

async function saveTemplateEditor() {
  const editor = state.templateEditor;
  if (!editor || state.busy) return;
  syncEditorName();
  const body = {
    name: editor.name.trim(),
    groups: editor.groups.map((group) => ({
      muscle_group_id: group.muscle_group_id,
      exercise_count: group.exercise_count,
    })),
  };
  state.busy = true;
  try {
    const saved = editor.id == null
      ? await api("/api/templates", { method: "POST", body: JSON.stringify(body) })
      : await api(`/api/templates/${editor.id}`, { method: "PATCH", body: JSON.stringify(body) });
    state.templateEditor = null;
    await loadTemplates();
    renderTemplateEditor();
    toast(editor.id == null
      ? T("toast.templateCreated", { name: saved.name })
      : T("toast.templateSaved", { name: saved.name }));
  } catch (err) {
    /* The refusal is the server's localized detail; the edit stays open with
     * every value the user typed still in the fields. */
    const errorBox = $("#template-error");
    if (errorBox) {
      errorBox.textContent = err.message;
      errorBox.hidden = false;
    }
    toast(T("toast.notSaved", { error: err.message }), true);
  } finally {
    state.busy = false;
  }
  /* Saving refreshes the list and the picker (`loadTemplates`) and deliberately
   * leaves the selection alone: the picker is the only control that changes what
   * is trained, and a cross-screen edit must not discard a pending draft. */
}

async function deleteTemplate(templateId) {
  const template = state.templates.find((item) => item.id === templateId);
  if (!template) return;
  const confirmed = window.confirm(T("templates.deleteConfirm", {
    name: I18n.templateDisplayName(LANG, template.name),
  }));
  if (!confirmed) return;
  try {
    await api(`/api/templates/${templateId}`, { method: "DELETE" });
    const wasActive = state.selection.templateId === templateId;
    state.templateEditor = state.templateEditor && state.templateEditor.id === templateId
      ? null
      : state.templateEditor;
    await loadTemplates();
    renderTemplateEditor();
    if (wasActive) {
      /* The first remaining template takes over; with none left the picker
       * holds "🧩 Custom day" alone. `keepDraft` is deliberate: managing
       * templates never discards a pending draft or its pins. */
      const fallback = state.templates[0] || null;
      selectTemplate(fallback ? fallback.id : null, { keepDraft: true });
      toast(T("toast.templateDeletedSelected", {
        name: I18n.templateDisplayName(LANG, template.name),
        fallback: fallback ? I18n.templateDisplayName(LANG, fallback.name) : I18n.templateDisplayName(LANG, AD_HOC_NAME),
      }));
      return;
    }
    toast(T("toast.templateDeleted", { name: I18n.templateDisplayName(LANG, template.name) }));
  } catch (err) {
    toast(T("toast.notDeleted", { error: err.message }), true);
  }
}

/* "⬆️ Up" / "⬇️ Down": reorder the cycle through the one reorder endpoint. */
async function moveTemplate(templateId, direction) {
  const ids = state.templates.map((template) => template.id);
  const from = ids.indexOf(templateId);
  const to = from + direction;
  if (from === -1 || to < 0 || to >= ids.length) return;
  const order = Draft.reorderedIds(ids, from, to);
  try {
    state.templates = await api("/api/templates/reorder", {
      method: "PUT",
      body: JSON.stringify({ order }),
    });
    renderWorkoutPicker();
    renderTemplatesScreen();
    toast(T("toast.templateOrderSaved"));
  } catch (err) {
    toast(T("toast.templateOrderNotSaved", { error: err.message }), true);
  }
}

async function explainWorkout() {
  /* "Why this today": grounded only in the draft that is on screen. A newer
   * generation makes the in-flight answer irrelevant, so stale replies are
   * dropped instead of overwriting the current plan's explanation. */
  if (!state.ai.enabled || !state.workout) return;
  const workout = state.workout;
  const lineup = currentLineup();
  if (!lineup) return;
  const token = {};
  state.steering.rationaleToken = token;
  state.steering.rationale = T("steering.explaining");
  renderRationale();
  try {
    const data = await api("/api/ai/workout-explain", {
      method: "POST",
      body: JSON.stringify({
        ...selectionBody(),
        template_name: selectionLabel(),
        lineup,
        overrides: state.steering.overrides || undefined,
        request: state.steering.request || undefined,
      }),
    });
    if (state.workout !== workout || state.steering.rationaleToken !== token) return;
    state.steering.rationale = data.rationale;
  } catch (err) {
    if (state.workout !== workout || state.steering.rationaleToken !== token) return;
    state.steering.rationale = "";
    toast(T("toast.planExplainFailed", { error: err.message }), true);
  }
  renderRationale();
}

async function applySteering() {
  if (state.busy) return;
  const input = $("#steer-request");
  const request = input ? input.value.trim() : "";
  if (!request) {
    toast(T("steering.empty"), true);
    return;
  }
  state.busy = true;
  const button = $("#btn-steer");
  if (button) {
    button.disabled = true;
    button.textContent = T("steering.applying");
  }
  try {
    const steering = await api("/api/ai/workout-steer", {
      method: "POST",
      body: JSON.stringify({
        ...selectionBody(),
        template_name: selectionLabel(),
        request,
      }),
    });
    /* No constraints are invented client-side: generate only with what the
     * server validated, and keep the previous draft if this call fails. The
     * pinned exercises are merged back exactly as "Generate" does. */
    const proposal = await api("/api/workouts/generate", {
      method: "POST",
      body: JSON.stringify({ ...selectionBody(), overrides: steering.overrides }),
    });
    state.manualIds = new Set();
    state.workout = applyPinned(proposal);
    /* A steered plan is a new plan, so the old acknowledgement does not apply. */
    resetStaleAcknowledged();
    state.steering.overrides = steering.overrides;
    state.steering.request = request;
    state.steering.unachievable = Array.isArray(steering.unachievable)
      ? steering.unachievable
      : [];
    state.steering.rationale = "";
    await loadEditorContext();
    renderWorkout();
    explainWorkout();
  } catch (err) {
    toast(T("toast.steerFailed", { error: err.message }), true);
  } finally {
    state.busy = false;
    if (button) {
      button.disabled = false;
      button.textContent = T("btn.applySteer");
    }
  }
}

/* ------------------------------------------------------ stale plan (#63) */
/* The plan is a proposal the active zones may have outgrown: a zone switched on
 * after generation (or a session repeated while it is on) leaves rows the
 * generator would no longer pick. Nothing is applied automatically and nothing
 * is stored — the answer is derived from the draft on every render. */
function refreshStale() {
  state.draftStale = Draft.staleRows(state.workout, activeZones());
  return state.draftStale;
}

/* The zones the stale rows hit, in the canonical order and in quotes:
 * "Knee", "Lower back". */
function staleZonePhrase(rows) {
  const hit = new Set();
  rows.forEach((row) => row.zones.forEach((zone) => hit.add(zone)));
  return ZONE_ORDER.filter((zone) => hit.has(zone))
    .map((zone) => T("stale.zoneQuote", { zone: I18n.zoneLabel(LANG, zone) }))
    .join(", ");
}

/* Up to three exercise names, then "and N more". The banner and the confirmation
 * share this sentence, so the two can never describe the same plan differently. */
function staleRowNames(rows) {
  const names = rows.slice(0, 3).map((row) => displayName(row));
  const rest = rows.length - names.length;
  return `${names.join(", ")}${rest > 0 ? T("stale.more", { count: rest }) : ""}`;
}

function staleSentence(rows) {
  return T("stale.sentence", {
    zones: staleZonePhrase(rows),
    names: staleRowNames(rows),
  });
}

/* "✕ Close" (#66): the tap is the acknowledgement, so the banner goes and
 * "Start workout" stops asking. In memory only — nothing is stored, nothing
 * is sent, and the plan itself is untouched (the banner is derived from it). */
function acknowledgeStale() {
  state.staleAcknowledged = true;
  renderStaleBanner(state.draftStale);
}

/* Every path that produces a new plan — or changes the set it is measured
 * against — clears the acknowledgement, so the banner asks again. */
function resetStaleAcknowledged() {
  state.staleAcknowledged = false;
}

/* A banner, not a wall: it names the conflict and offers the two actions —
 * "🔄 Regenerate" and "✕ Close". It lives only while the conflict does and
 * while the current draft has not been acknowledged. */
function renderStaleBanner(rows) {
  const banner = $("#stale-banner");
  const text = $("#stale-banner-text");
  if (!banner || !text) return;
  if (!rows.length || state.staleAcknowledged) {
    banner.hidden = true;
    text.textContent = "";
    return;
  }
  text.textContent = staleSentence(rows);
  banner.hidden = false;
}

/* Starting is always allowed: the confirmation names the conflict and posts the
 * unchanged draft on confirm, mutates nothing on cancel. */
function openStartConfirm(rows) {
  const dialog = $("#start-confirm");
  const text = $("#start-confirm-text");
  if (!dialog || !text) return;
  text.textContent = T("stale.startConfirm", { sentence: staleSentence(rows) });
  dialog.hidden = false;
  document.body.classList.add("is-modal");
  const ok = $("#btn-start-confirm-ok");
  if (ok && typeof ok.focus === "function") ok.focus();
}

function closeStartConfirm() {
  const dialog = $("#start-confirm");
  if (dialog) dialog.hidden = true;
  document.body.classList.remove("is-modal");
}

/* "🔄 Regenerate": replace only the offending rows, one swap per row through
 * the same endpoint the row menu uses. Order, the untouched ids, the pins and
 * the row count survive — a failed swap (409: the group has no free alternative
 * left for today's zones) keeps its row and is reported, never dropped. */
async function regenerateStale() {
  if (!state.workout || state.busy) return;
  /* Regeneration answers the question the acknowledgement answered: whatever
   * the new lineup turns out to be, it is measured afresh. */
  resetStaleAcknowledged();
  const rows = refreshStale();
  if (!rows.length) {
    renderWorkout();
    return;
  }
  state.busy = true;
  const button = $("#btn-regenerate-stale");
  if (button) {
    button.disabled = true;
    button.textContent = T("workout.regenerateBusy");
  }
  const failed = [];
  try {
    for (const row of rows) {
      const group = Draft.findGroup(state.workout, row.groupId);
      if (!group) continue;
      /* Every other row of the draft stays out of the candidate pool: a plan
       * never ends up holding the same exercise twice. */
      const keep = Draft.ids(state.workout).filter((id) => id !== row.exerciseId);
      try {
        const result = await api("/api/workouts/swap", {
          method: "POST",
          body: JSON.stringify({
            muscle_group_id: row.groupId,
            replace_exercise_id: row.exerciseId,
            keep_exercise_ids: keep,
          }),
        });
        const replacement = result.exercise;
        Draft.replace(state.workout, row.groupId, row.exerciseId, replacement);
        state.manualIds.add(replacement.id);
        /* The swapped row leaves the lineup: its pin goes with it, and the
         * replacement is not pinned behind the user's back. */
        state.pinned.delete(row.exerciseId);
      } catch (err) {
        failed.push({ name: row.name, group: group.muscle_group_name, message: err.message });
      }
    }
  } finally {
    state.busy = false;
    if (button) {
      button.disabled = false;
      button.textContent = T("btn.staleRegenerate");
    }
  }
  renderWorkout();
  if (state.picker) renderPicker();
  if (failed.length) {
    const names = failed.map((item) => `“${item.name}” (${item.group})`).join(", ");
    toast(T("toast.swapFailed", { names }), true);
    return;
  }
  toast(T("toast.planUpdated"));
}

function renderWorkout() {
  const output = $("#workout-output");
  const warnings = $("#warnings");
  const actions = $("#workout-actions");
  if (!output) return;
  renderSteering();
  /* "Reset changes" exists only while a draft does; the empty state hides the
   * sticky actions, so this also keeps the hidden control disabled. */
  const resetButton = $("#btn-reset-draft");
  if (resetButton) resetButton.disabled = !state.workout;

  if (!state.workout) {
    output.innerHTML = `
      <div class="empty">
        ${esc(T("workout.emptyLead"))}<strong>${esc(T("workout.emptyVerb"))}</strong>.<br>
        ${esc(T("workout.emptyDetail"))}
      </div>`;
    if (warnings) warnings.hidden = true;
    if (actions) actions.hidden = true;
    state.draftStale = [];
    renderStaleBanner(state.draftStale);
    setHeaderMeta("");
    return;
  }

  const workout = state.workout;
  output.innerHTML = workout.groups
    .map((group) => `
      <section class="group">
        <div class="group__head">
          <h3>${esc(groupDisplayName(group))}</h3>
          <div class="group__tools">
            <span class="pill pill--muted">${esc(T("label.exercisesCount", { count: group.exercises.length }))}</span>
            <button class="chip chip--add" type="button"
                    data-add-group="${esc(group.muscle_group_id)}"
                    aria-label="${esc(T("label.addExerciseToGroup", { group: groupDisplayName(group) }))}">${T("btn.catalogAdd")}</button>
          </div>
        </div>
        ${group.exercises.length
          ? group.exercises.map((exercise, index) => exerciseRow(exercise, index)).join("")
          : `<p class="group__empty">${esc(T("label.groupEmpty"))}</p>`}
      </section>`)
    .join("");

  const warningList = [...(workout.warnings || []), ...editorWarnings()];
  if (warnings) {
    if (warningList.length) {
      warnings.innerHTML = `<strong>${esc(T("label.warningsTitle"))}</strong><ul>${warningList
        .map((warning) => `<li>${esc(warning)}</li>`)
        .join("")}</ul>`;
      warnings.hidden = false;
    } else {
      warnings.hidden = true;
    }
  }

  if (actions) actions.hidden = false;
  /* The stale warning is derived from the plan on every paint, so a pick, a
   * removal, a new zone or a clean regeneration updates it without bookkeeping. */
  renderStaleBanner(refreshStale());
  const startButton = $("#btn-start-session");
  if (startButton) startButton.disabled = !Draft.canSave(workout);
  setHeaderMeta(workoutMeta(workout));
}

/* The plan's summary line: the exercise count, plus the difficulty ceiling when
 * it is not the default one. A default plan's text is therefore unchanged. */
function workoutMeta(workout) {
  const count = T("label.exercisesCount", { count: Draft.count(workout) });
  const ceiling = appliedCeiling();
  if (ceiling === "intermediate") return count;
  return T("workout.countLevel", { count, level: levelLabel(ceiling) });
}

async function loadEditorContext() {
  /* Rotation history for the soft warnings. If it is unavailable the draft is
   * still fully editable; only the extra warning lines are missing. An empty
   * ad-hoc selection has nothing to ask about, so the query is skipped. */
  if (!hasSelection()) {
    state.editContext = null;
    return;
  }
  try {
    state.editContext = await api(`/api/workouts/editor-context?${selectionQuery()}`);
  } catch (err) {
    state.editContext = null;
    console.error("Failed to load rotation history:", err);
  }
}

/* "Generate" and AI steering share one merge point (issue #40): start from a
 * private copy of the proposal, put the pinned rows back into their groups and
 * report the pins whose group the new plan dropped. The proposal is never
 * mutated, so an unpinned draft is replaced exactly as before. */
function applyPinned(proposal) {
  const merged = Draft.mergePinned(Draft.clone(proposal), Array.from(state.pinned.values()));
  merged.dropped.forEach((entry) => state.pinned.delete(entry.exercise.id));
  if (merged.dropped.length) {
    /* The user asked for this group to go: name the pins instead of quietly
     * keeping a group the new plan no longer has. */
    const names = merged.dropped.map((entry) => `“${displayName(entry.exercise)}”`).join(", ");
    toast(T("toast.pinnedDropped", { names }), true);
  }
  /* A surviving pin is a manual pick: the rotation warnings must say so. */
  const mergedIds = Draft.ids(merged.workout);
  state.pinned.forEach((entry, id) => {
    if (mergedIds.includes(id)) state.manualIds.add(id);
  });
  return merged.workout;
}

async function generateWorkout() {
  if (state.busy) return;
  if (!hasSelection()) {
    toast(T("ownDay.pickTemplateOrGroup"), true);
    return;
  }
  state.busy = true;
  const button = $("#btn-generate");
  if (button) {
    button.disabled = true;
    button.textContent = T("workout.generateBusy");
  }
  resetSteering();
  try {
    const proposal = await api("/api/workouts/generate", {
      method: "POST",
      body: JSON.stringify(selectionBody()),
    });
    /* The generated plan is a starting point, not a saved workout: the draft
     * lives in memory only and is cleared by "Reset changes" / a template
     * switch. Pins are merged back before anything renders, so the plan that is
     * shown and the plan that is explained are the same lineup. */
    state.manualIds = new Set();
    state.workout = applyPinned(proposal);
    /* A new plan has not been acknowledged by anyone (#66). */
    resetStaleAcknowledged();
    await loadEditorContext();
    renderWorkout();
    explainWorkout();
  } catch (err) {
    toast(T("toast.generateFailed", { error: err.message }), true);
  } finally {
    state.busy = false;
    if (button) {
      button.disabled = false;
      button.textContent = T("btn.generate");
    }
  }
}

/* One clear path for "Reset changes" and the day switch: both must return the
 * workout screen to its pre-generation state. Pins belong to the draft, so they
 * go with it. */
function clearDraft() {
  state.workout = null;
  state.editContext = null;
  state.manualIds = new Set();
  state.pinned.clear();
  /* "Reset changes" drops the plan the acknowledgement belonged to (#66). */
  resetStaleAcknowledged();
  resetSteering();
  const input = $("#steer-request");
  if (input) input.value = "";
  renderWorkout();
}

function resetDraft() {
  if (!state.workout) return;
  clearDraft();
  toast(T("toast.draftCleared"));
}

/* "Pin" / "Pinned": the row is remembered by id and re-inserted into
 * the next proposal. Pinning is a draft gesture, never a saved preference. */
function togglePin(groupId, exerciseId) {
  if (!state.workout) return;
  if (state.pinned.has(exerciseId)) {
    state.pinned.delete(exerciseId);
    renderWorkout();
    return;
  }
  const group = Draft.findGroup(state.workout, groupId);
  const exercise = group && group.exercises.find((item) => item.id === exerciseId);
  if (!exercise) return;
  state.pinned.set(exerciseId, { groupId, exercise });
  renderWorkout();
}

function removeExercise(groupId, exerciseId) {
  if (!state.workout) return;
  Draft.remove(state.workout, groupId, exerciseId);
  state.manualIds.delete(exerciseId);
  state.pinned.delete(exerciseId);
  renderWorkout();
}

async function swapExercise(groupId, exerciseId) {
  if (!state.workout || state.busy) return;
  const group = state.workout.groups.find((item) => item.muscle_group_id === groupId);
  if (!group) return;
  const keep = group.exercise_ids.filter((id) => id !== exerciseId);
  try {
    const result = await api("/api/workouts/swap", {
      method: "POST",
      body: JSON.stringify({
        muscle_group_id: groupId,
        replace_exercise_id: exerciseId,
        keep_exercise_ids: keep,
      }),
    });
    const replacement = result.exercise;
    Draft.replace(state.workout, groupId, exerciseId, replacement);
    state.manualIds.add(replacement.id);
    /* The swapped row is gone from the lineup: its pin goes with it, and the
     * replacement is not pinned behind the user's back. */
    state.pinned.delete(exerciseId);
    resetStaleAcknowledged();
    renderWorkout();
    toast(T("toast.swappedTo", { name: displayName(replacement) }));
  } catch (err) {
    toast(T("toast.swapExerciseFailed", { error: err.message }), true);
  }
}

/* ---------------------------------------------------------------- picker */
function renderPicker() {
  const list = $("#picker-list");
  const empty = $("#picker-empty");
  if (!list) return;

  const pick = state.picker;
  if (!pick) {
    list.innerHTML = "";
    if (empty) empty.hidden = true;
    return;
  }
  if (pick.loading) {
    list.innerHTML = `<li class="picker__status">${esc(T("picker.loading"))}</li>`;
    if (empty) empty.hidden = true;
    return;
  }

  const visible = Draft.filterPool(pick.pool, pick.query)
    .filter((item) => withinLevelCeiling(item, appliedCeiling()));
  const inTarget = (id) => pick.target === "session"
    ? Boolean(state.session) && state.session.exercises.some((row) => row.exercise_id === id)
    : Draft.wants(state.workout, id);
  list.innerHTML = visible
    .map((item) => {
      /* The picker names every zone the exercise is risky for, exactly like the
       * draft and the catalog: an inactive zone is still a fact about the row,
       * and the list must never imply the exercise is safe. */
      const risky = markerZones(item).length > 0;
      const current = pick.mode === "add"
        ? inTarget(item.id)
        : item.id === pick.exerciseId;
      const marker = risky ? `${riskMarker(item, null, "picker__risk")} ` : "";
      const meta = [typeLabel(item.type), equipmentLabel(item.equipment), rangeLabel(item, { bare: true })]
        .filter(Boolean)
        .map((part) => esc(part))
        .join(" · ");
      return `
        <li>
          <button class="picker__item ${risky ? "picker__item--risky" : ""} ${current ? "is-current" : ""}"
                  type="button" data-pick-exercise="${item.id}">
            <span class="picker__name">${marker}${esc(displayName(item))}${current ? ` <span class="pill pill--muted">${esc(T("picker.inPlan"))}</span>` : ""}</span>
            ${nameEnLine(item)}
            <span class="picker__meta">${meta}</span>
          </button>
        </li>`;
    })
    .join("");
  if (empty) empty.hidden = visible.length > 0;
}

/* One picker, three entry points. "Pick from list" replaces an existing row in
 * place, "Add exercise" appends a new row at the end of the group. The target
 * is explicit: the pre-save draft (`state.workout`) or the loaded session
 * (`state.session`), never inferred — a session must never be edited through
 * the draft's helpers and vice versa. */
async function openPicker(groupId, exerciseId, mode = "replace", target = "workout", sessionExerciseId = null) {
  let groupName = "";
  let current;
  if (target === "session") {
    const session = state.session;
    if (!session) return;
    const row = session.exercises.find((item) => item.muscle_group_id === groupId);
    const picked = sessionExerciseId == null
      ? null
      : session.exercises.find((item) => item.id === sessionExerciseId);
    if (!row || (mode === "replace" && !picked)) return;
    groupName = row.muscle_group_name;
    current = picked;
  } else {
    const workout = state.workout;
    const group = workout && workout.groups.find((item) => item.muscle_group_id === groupId);
    current = group && group.exercises.find((exercise) => exercise.id === exerciseId);
    if (!group || (mode === "replace" && !current)) return;
    groupName = group.muscle_group_name;
  }

  /* Same muscle group only — the server filter is the source of truth, so the
   * list can never drift across groups. */
  state.picker = {
    target,
    sessionExerciseId,
    groupId,
    exerciseId,
    mode,
    groupLabel: groupName,
    currentName: current ? displayName(current) : "",
    pool: [],
    query: "",
    loading: true,
  };
  const dialog = $("#picker");
  if (dialog) {
    dialog.hidden = false;
    document.body.classList.add("is-modal");
  }
  renderPickerChrome();
  const search = $("#picker-search");
  if (search) {
    search.value = "";
    if (canAutoFocus()) search.focus();
  }
  renderPicker();

  try {
    const pool = await api(`/api/exercises?group=${encodeURIComponent(groupId)}`);
    if (!state.picker || state.picker.groupId !== groupId) return;
    state.picker.pool = pool;
    state.picker.loading = false;
    renderPicker();
  } catch (err) {
    closePicker();
    toast(T("toast.pickerLoadFailed", { error: err.message }), true);
  }
}

/* The picker's own title/subtitle/scope bars, rebuilt on every language switch
 * while the dialog stays open on the same group and replacement row. */
function renderPickerChrome() {
  const pick = state.picker;
  if (!pick) return;
  if ($("#picker-title")) {
    $("#picker-title").textContent = pick.mode === "add"
      ? T("picker.titleAdd", { group: pick.groupLabel })
      : T("picker.titlePick", { group: pick.groupLabel });
  }
  if ($("#picker-subtitle")) {
    $("#picker-subtitle").textContent = pick.mode === "add"
      ? T("picker.subtitleAdd")
      : T("picker.subtitleReplace", { name: pick.currentName });
  }
  /* The list is the replaced row's muscle group only (the server filter is the
   * source of truth), so the header states that scope instead of leaving the
   * user to guess why a name from the catalog is missing. Text only: this is a
   * statement, not an action. */
  if ($("#picker-scope")) {
    $("#picker-scope").textContent = T("picker.scope", { group: pick.groupLabel });
  }
}

function closePicker() {
  state.picker = null;
  const dialog = $("#picker");
  if (dialog) dialog.hidden = true;
  document.body.classList.remove("is-modal");
}

function applyPick(exerciseId) {
  const pick = state.picker;
  if (!pick) return;
  const picked = pick.pool.find((exercise) => exercise.id === exerciseId);
  if (!picked) return;

  if (pick.target === "session") {
    applySessionPick(pick, picked);
    return;
  }
  if (!state.workout) return;

  if (pick.mode === "add") {
    /* Add mode always keeps the user's choice: the row lands at the end of the
     * group, the manual pick feeds the soft warnings, and there is no cap. */
    const already = Draft.wants(state.workout, picked.id);
    if (!already) {
      Draft.add(state.workout, pick.groupId, picked);
      state.manualIds.add(picked.id);
    }
    closePicker();
    resetStaleAcknowledged();
    renderWorkout();
    toast(already
      ? T("toast.alreadyInPlan")
      : T("toast.added", { name: displayName(picked) }), already);
    return;
  }

  const changed = picked.id !== pick.exerciseId;
  if (changed) {
    Draft.replace(state.workout, pick.groupId, pick.exerciseId, picked);
    state.manualIds.add(picked.id);
    /* Replacing a pinned row drops its pin; the replacement is not pinned. */
    state.pinned.delete(pick.exerciseId);
  }
  closePicker();
  resetStaleAcknowledged();
  renderWorkout();
  if (changed) toast(T("toast.picked", { name: displayName(picked) }));
}

/* "🏋️ Start workout": one confirmation, never a block. A plan that holds a
 * row risky for an active zone asks once — the sheet names the offending rows
 * and zones, confirm posts the unchanged draft, cancel leaves everything as it
 * was. A clean plan still starts on the first tap. */
async function startSession() {
  if (!state.workout) return;
  if (!Draft.canSave(state.workout)) {
    toast(T("toast.noExercisesInPlan"), true);
    return;
  }
  const stale = refreshStale();
  /* An acknowledged plan starts at once: the banner's close tap was the answer
   * to this very question (#66). A stale, unacknowledged plan still asks. */
  if (stale.length && !state.staleAcknowledged) {
    openStartConfirm(stale);
    return;
  }
  await createSession();
}

/* The save itself: exactly the edited draft, in its own order. */
async function createSession() {
  /* Saving persists exactly the edited draft — the same ids shown on screen. */
  const exerciseIds = Draft.ids(state.workout);
  try {
    const session = await api("/api/sessions", {
      method: "POST",
      body: JSON.stringify({
        ...(state.selection.templateId == null ? {} : { template_id: state.selection.templateId }),
        date: new Date().toISOString().slice(0, 10),
        exercises: exerciseIds.map((id) => ({ exercise_id: id })),
      }),
    });
    localStorage.setItem(SESSION_KEY, String(session.id));
    state.session = session;
    state.sessionError = null;
    /* The plan has become a saved session, so the draft is consumed: the
     * "Workout" screen returns to its empty state and the pins/manual picks
     * that belonged to the draft go with it. Only a resolved create clears
     * anything — the catch path leaves the plan, its order and its pins intact
     * so the user can retry. */
    clearDraft();
    state.pinned.clear();
    state.manualIds.clear();
    /* A rest from the previous session must not carry over. The new session
     * opens with its timer paused at 00:00 and waits for "Start". */
    stopRestTimer();
    restoreWorkoutTimer(session);
    state.feedback.discomfortTouched = false;
    state.feedback.notesDirty = false;
    state.feedback.notesComposing = false;
    await refreshBodyWeightPrefill();
    renderSession();
    showView("session");
    toast(T("toast.sessionStarted"));
    loadLastSessionHint();
  } catch (err) {
    toast(T("toast.sessionStartFailed", { error: err.message }), true);
  }
}

/* ------------------------------------------------------- continuity (#40) */
/* "Workout" stops forgetting: it opens on the template that follows the last
 * logged session in the cycle, says which session that was, and can be filled
 * from any past session without writing anything until "Start workout". */

/* Non-blocking on purpose: boot must never wait for (or fail because of) the
 * history request. No session, or a failed one, keeps the first template (or
 * "Custom day" when none is stored) and a hidden hint. */
function renderLastSessionHint() {
  const hint = $("#last-session-hint");
  if (!hint) return;
  const latest = state.lastSession;
  if (!latest) {
    hint.hidden = true;
    return;
  }
  /* The hint names the session's stored label: a deleted template still shows
   * the name the session was logged under. */
  const today = new Date().toISOString().slice(0, 10);
  hint.textContent = T("workout.lastSession", {
    name: I18n.templateDisplayName(LANG, latest.day_name),
    when: relativeDayLabel(latest.date, today),
  });
  hint.hidden = false;
}

async function loadLastSessionHint() {
  let latest = null;
  try {
    const sessions = await api("/api/sessions?limit=1");
    latest = Array.isArray(sessions) && sessions.length ? sessions[0] : null;
  } catch (err) {
    latest = null;
  }
  state.lastSession = latest;
  /* An explicit tap (or a draft already on screen) always wins. */
  if (!state.workout) {
    const lastTemplateId = latest && latest.template_id != null ? latest.template_id : null;
    applyAutoSelection(Draft.nextTemplateIndex(state.templates, lastTemplateId));
  }
  renderLastSessionHint();
}

/* Load a saved session into "Workout" as an editable draft. Read-only on the
 * API: the original keeps its date, exercises and duration, and nothing is
 * created until the user taps "Start workout". */
async function repeatSession(sessionId) {
  let session;
  try {
    session = await api(`/api/sessions/${sessionId}`);
  } catch (err) {
    toast(T("toast.sessionLoadFailed", { error: err.message }), true);
    return;
  }
  state.pinned.clear();
  state.manualIds = new Set();
  /* A repeated session builds a new draft: nothing is acknowledged yet (#66). */
  resetStaleAcknowledged();
  resetSteering();
  const input = $("#steer-request");
  if (input) input.value = "";
  closePicker();
  /* The session's own template, or — when it was ad-hoc or the template has
   * been deleted (`template_id` is NULL) — the selection rebuilt from its
   * exercises, so a later "Generate" reproduces the same shape. */
  const template = session.template_id == null
    ? null
    : state.templates.find((item) => item.id === session.template_id) || null;
  if (template) {
    state.selection = { templateId: template.id, name: template.name };
  } else {
    state.adHocGroups = Draft.adHocGroupsFromSession(session);
    state.selection = { templateId: null, name: AD_HOC_NAME };
  }
  state.workout = Draft.fromSession(session);
  await loadEditorContext();
  renderWorkoutPicker();
  renderOwnDay();
  renderTemplatesScreen();
  renderWorkout();
  showView("workout");
  toast(T("toast.draftLoadedFrom", { date: session.date }));
}

/* --------------------------------------------------------------- session */
/* Stored steps are always available and now live inside the Tips panel as
 * its first chip; on an AI-disabled deploy an exercise with steps still gets
 * that chip + panel, while an exercise without steps gets neither. */

function sessionHasSteps(item) {
  return I18n.exerciseSteps(LANG, item).length > 0;
}

function sessionStepsChip(item, steps) {
  const rowId = item.id;
  if (!steps.length) return "";
  return `<button class="chip" type="button" data-session-steps-toggle="${rowId}"
            aria-controls="steps-session-${rowId}" aria-expanded="false">${T("btn.steps")}</button>`;
}

function sessionStepsList(item, steps) {
  const rowId = item.id;
  if (!steps.length) return "";
  return `<ol id="steps-session-${rowId}" class="instructions__steps instructions__steps--compact" hidden>
        ${steps.map((step) => `<li class="instructions__step">${esc(step)}</li>`).join("")}
      </ol>`;
}

function sessionCoachChip(item) {
  if (!state.ai.enabled && !sessionHasSteps(item)) return "";
  return `<button class="chip" type="button" data-coach-toggle="${item.id}"
            aria-controls="coach-session-${item.id}" aria-expanded="false">${T("btn.coach")}</button>`;
}

function sessionCoachPanel(item) {
  const withAi = state.ai.enabled;
  if (!withAi && !sessionHasSteps(item)) return "";
  const steps = I18n.exerciseSteps(LANG, item);
  return `<div class="exercise__coach" id="coach-session-${item.id}" hidden>
         ${coachPanel(item.exercise_id, `session-${item.id}`, {
           stepsChip: sessionStepsChip(item, steps),
           stepsList: sessionStepsList(item, steps),
           withAi,
         })}
       </div>`;
}

/* The session's ⋯ menu: replace, pick and remove keep their session handlers;
 * the move pair is the drag-free path to the same PATCH. */
function sessionRowTools(item, index, total) {
  const last = index >= Number(total) - 1;
  const name = displayName(item);
  return [
    {
      label: T("menu.moveUp"),
      attrs: `data-session-move="${item.id}" data-move-dir="-1"`,
      disabled: index <= 0,
      hint: T("menu.hintSessionMove"),
      icon: MENU_ICONS.up,
    },
    {
      label: T("menu.moveDown"),
      attrs: `data-session-move="${item.id}" data-move-dir="1"`,
      disabled: last,
      icon: MENU_ICONS.down,
    },
    {
      label: T("menu.swapAuto"),
      attrs: `data-session-swap="${item.id}"`,
      ariaLabel: T("menu.ariaSwap", { name }),
      hint: T("menu.hintSwapAuto"),
      icon: MENU_ICONS.swap,
    },
    {
      label: T("menu.pick"),
      attrs: `data-session-pick="${item.id}" data-session-group="${esc(item.muscle_group_id)}"`,
      ariaLabel: T("menu.ariaPick", { name }),
      hint: T("menu.hintPick"),
      icon: MENU_ICONS.pick,
    },
    {
      label: T("menu.removeSession"),
      attrs: `data-session-remove="${item.id}"`,
      ariaLabel: T("menu.ariaRemove", { name }),
      danger: true,
      icon: MENU_ICONS.remove,
    },
  ];
}

function sessionRowMeta(item) {
  return [
    item.type ? metaBadge("type", typeLabel(item.type), item.type) : "",
    item.equipment ? metaBadge("equipment", equipmentLabel(item.equipment), item.equipment) : "",
    metaBadge("range", rangeBadgeLabel(item)),
    levelTag(item.level),
  ].filter(Boolean).join("");
}

/* ------------------------------------------------------ session note (#39) */
/* The setup cue travels with the exercise, so the session row renders it as the
 * last line of the body, after "How to perform" — a line, never a fifth chip: at
 * 390 px the fixed chip set (⏱, "Photo", "Coach", «⋯») already fills the row. */
function sessionItem(itemId) {
  return state.session
    ? state.session.exercises.find((row) => row.id === itemId)
    : null;
}

function sessionNoteBlock(item) {
  const note = typeof item.notes === "string" ? item.notes.trim() : "";
  const displayNote = I18n.exerciseNotes(LANG, item).trim();
  const id = `session-note-${item.id}`;
  if (state.sessionNoteEditor === item.id) {
    return `
      <div class="note-block note-block--session" id="${id}">
        <span class="note-block__title">${esc(T("session.noteMine"))}</span>
        <textarea class="note-block__input" rows="2" maxlength="1000"
                  data-session-note-input="${item.id}">${esc(displayNote || note)}</textarea>
        <div class="note-block__actions">
          <button class="btn btn--ghost btn--small" type="button" data-session-note-cancel="${item.id}">${esc(T("session.noteCancel"))}</button>
          <button class="btn btn--primary btn--small" type="button" data-session-note-save="${item.id}">${esc(T("session.noteSave"))}</button>
        </div>
      </div>`;
  }
  if (displayNote) {
    return `
      <div class="note-block note-block--session" id="${id}">
        <span class="note-block__title">${esc(T("session.noteMine"))}</span>
        <p class="note-block__text">${esc(displayNote)}</p>
        <button class="disclosure" type="button" data-session-note-edit="${item.id}">${T("btn.noteEdit")}</button>
      </div>`;
  }
  return `
    <div class="note-block note-block--session" id="${id}">
      <button class="disclosure" type="button" data-session-note-edit="${item.id}">${T("btn.noteAdd")}</button>
    </div>`;
}

/* Only the note block is replaced: a save must not reset the completion flag,
 * the rest trigger, an open panel or the row order. */
function repaintSessionNote(itemId) {
  const item = sessionItem(itemId);
  const block = document.getElementById(`session-note-${itemId}`);
  if (item && block) block.outerHTML = sessionNoteBlock(item);
}

function openSessionNoteEditor(itemId) {
  state.sessionNoteEditor = itemId;
  repaintSessionNote(itemId);
  const input = document.querySelector(`[data-session-note-input="${itemId}"]`);
  if (input && canAutoFocus()) input.focus();
}

function closeSessionNoteEditor(itemId) {
  if (state.sessionNoteEditor !== itemId) return;
  state.sessionNoteEditor = null;
  repaintSessionNote(itemId);
}

async function saveSessionNote(itemId) {
  const item = sessionItem(itemId);
  if (!item) return;
  if (state.busy) {
    toast(T("toast.sessionBusy"), true);
    return;
  }
  const input = document.querySelector(`[data-session-note-input="${itemId}"]`);
  const notes = (input ? input.value : "").trim();
  state.busy = true;
  try {
    /* One PATCH on the exercise, not on the session row: the cue follows the
     * exercise, so the next workout of the same exercise shows it too. */
    await patchExercise(item.exercise_id, { notes: notes || null });
    state.sessionNoteEditor = null;
    repaintSessionNote(itemId);
    if (state.catalog.detail && state.catalog.detail.id === item.exercise_id) renderNoteSlot();
    toast(T("toast.noteSaved"));
  } catch (err) {
    /* The editor stays open with the typed text: nothing is claimed as saved. */
    toast(T("toast.notSaved", { error: err.message }), true);
  } finally {
    state.busy = false;
  }
}

/* ------------------------------------------------- per-set logging (#120) */
/* One compact entry per set in the active language: weighted reps print
 * `57.5 kg x 10` (`57,5 kg x 10` in uk), a bodyweight set `BW x 8`, an added
 * weight `+10 kg x 8`, a timed hold `45 s`. The row preview, the last-time
 * line and the read-only History line share these helpers so the three
 * renderings cannot drift. */
function setNum(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return "";
  const text = String(Math.round(num * 100) / 100);
  return LANG === "uk" ? text.replace(".", ",") : text;
}

function isTimedExercise(item) {
  return Boolean(item) && item.measure === "seconds";
}

function isBodyweightExercise(item) {
  return Boolean(item) && item.equipment === "bodyweight";
}

function formatSetEntry(set, item) {
  if (!set) return "";
  const timed = isTimedExercise(item)
    || (set.duration_seconds != null && set.reps == null);
  if (timed) {
    if (set.duration_seconds == null || set.duration_seconds === "") return "";
    return T("sets.secondsEntry", { seconds: setNum(set.duration_seconds) });
  }
  const reps = set.reps == null ? "" : setNum(set.reps);
  if (isBodyweightExercise(item)) {
    if (set.weight_kg != null && Number(set.weight_kg) > 0) {
      return T("sets.addedEntry", { weight: setNum(set.weight_kg), reps });
    }
    return T("sets.bwEntry", { reps });
  }
  if (set.weight_kg == null || set.weight_kg === "") {
    return T("sets.repsEntry", { reps });
  }
  return T("sets.weightedEntry", { weight: setNum(set.weight_kg), reps });
}

/* The last-time benchmark groups consecutive sets that share a weight:
 * `55 kg x 10, 10` then `57.5 kg x 9`; timed and bodyweight sets list every
 * value once (`45 s, 45 s, 40 s`, `BW x 8, 8, 7`). */
function formatLastSets(sets, item) {
  const list = Array.isArray(sets) ? sets : [];
  if (!list.length) return "";
  if (isTimedExercise(item)) {
    return list.map((set) => formatSetEntry(set, item)).filter(Boolean).join(", ");
  }
  if (isBodyweightExercise(item)) {
    const reps = list
      .map((set) => (set.reps == null ? "" : setNum(set.reps)))
      .filter(Boolean);
    return reps.length ? T("sets.bwEntry", { reps: reps.join(", ") }) : "";
  }
  const groups = [];
  list.forEach((set) => {
    const reps = set.reps == null ? "" : setNum(set.reps);
    if (!reps) return;
    const weight = set.weight_kg == null || set.weight_kg === "" ? null : Number(set.weight_kg);
    const last = groups[groups.length - 1];
    if (last && last.weight === weight) {
      last.reps.push(reps);
      return;
    }
    groups.push({ weight, reps: [reps] });
  });
  return groups.map((group) => (
    group.weight == null
      ? T("sets.repsEntry", { reps: group.reps.join(", ") })
      : T("sets.weightedEntry", { weight: setNum(group.weight), reps: group.reps.join(", ") })
  )).join(" · ");
}

/* The optimistic list while a PUT is in flight, else the server's list. */
function sessionSetList(item) {
  if (!item) return [];
  const draft = state.sessionSetsDraft.get(item.id);
  return Array.isArray(draft) ? draft : (Array.isArray(item.sets) ? item.sets : []);
}

/* A different session starts collapsed with no stale optimistic values; the
 * same session keeps its open panels across every re-render. */
function syncSessionSetsScope(session) {
  const id = session ? session.id : null;
  if (state.sessionSetsScope === id) return;
  state.sessionSetsScope = id;
  state.sessionSetsOpen.clear();
  state.sessionSetsDraft.clear();
  state.sessionSetsSeq.clear();
}

function sessionSetRowsHtml(item, sets) {
  const rowId = item.id;
  const timed = isTimedExercise(item);
  const bodyweight = isBodyweightExercise(item);
  const weightLabel = bodyweight ? T("sets.weightBodyweight") : T("sets.weight");
  const weightPlaceholder = bodyweight ? T("sets.bwPlaceholder") : "";
  const secondLabel = timed ? T("sets.seconds") : T("sets.reps");
  const head = `
        <div class="session-sets__head" aria-hidden="true">
          <span></span>
          <span>${esc(weightLabel)}</span>
          <span>${esc(secondLabel)}</span>
          <span></span>
          <span></span>
        </div>`;
  const rows = sets.map((set, index) => {
    const number = index + 1;
    const weightValue = set.weight_kg == null ? "" : String(set.weight_kg);
    const secondValue = timed
      ? (set.duration_seconds == null ? "" : String(set.duration_seconds))
      : (set.reps == null ? "" : String(set.reps));
    const secondField = timed ? "duration" : "reps";
    return `
        <div class="session-sets__row" data-set-row="${number}">
          <span class="session-sets__num">${number}</span>
          <input class="session-sets__input" type="number" inputmode="decimal" step="0.5"
                 min="0" max="999.99" placeholder="${esc(weightPlaceholder)}"
                 aria-label="${esc(T("sets.weightAria", { n: number, unit: weightLabel }))}"
                 data-set-field="weight" data-set-index="${index}" value="${esc(weightValue)}">
          <input class="session-sets__input" type="number" inputmode="numeric" step="1" min="1"
                 aria-label="${esc(T("sets.secondAria", { n: number, label: secondLabel }))}"
                 data-set-field="${secondField}" data-set-index="${index}" value="${esc(secondValue)}">
          <button class="session-sets__tick" type="button" aria-pressed="${set.completed ? "true" : "false"}"
                  aria-label="${esc(T("sets.tickAria", { n: number }))}"
                  data-set-tick="${rowId}" data-set-index="${index}">✓</button>
          <button class="session-sets__remove" type="button"
                  aria-label="${esc(T("sets.removeAria", { n: number }))}"
                  data-set-remove="${rowId}" data-set-index="${index}">×</button>
        </div>`;
  }).join("");
  return `${head}${rows}`;
}

/* The always-visible bordered set-logging block: a full-width header button
 * with a caret under the chip row, the single last-time benchmark line, and a
 * hidden panel with one grid row per set. A row without sets offers the
 * one-tap copy of the previous session's sets. */
function sessionSetsBlock(item) {
  const rowId = item.id;
  const sets = sessionSetList(item);
  const lastSets = Array.isArray(item.last_sets) ? item.last_sets : [];
  const open = state.sessionSetsOpen.has(rowId);
  const panelId = `session-sets-${rowId}`;
  const done = sets.filter((set) => set.completed).length;
  const label = sets.length
    ? T("sets.triggerCount", { done, total: sets.length })
    : T("sets.triggerEmpty");
  const triggerClass = sets.length
    ? "session-sets__toggle session-sets__toggle--has"
    : "session-sets__toggle";
  const lastSummary = lastSets.length ? formatLastSets(lastSets, item) : "";
  const lastLine = lastSummary
    ? `<p class="session-sets__last">${esc(T("sets.last", { summary: lastSummary }))}</p>`
    : "";
  const copyChip = !sets.length && lastSets.length
    ? `<button class="chip chip--add" type="button" data-sets-copy="${rowId}">${esc(T("sets.copyLast"))}</button>`
    : "";
  return `
      <div class="session-sets-block" id="session-sets-block-${rowId}">
        <div class="session-sets">
          <button class="${triggerClass}" type="button" data-sets-toggle="${rowId}"
                  aria-controls="${panelId}" aria-expanded="${open ? "true" : "false"}">${esc(label)}</button>
          ${lastLine}
          <div class="session-sets__panel" id="${panelId}"${open ? "" : " hidden"}>
            ${sets.length ? sessionSetRowsHtml(item, sets) : ""}
            <div class="session-sets__foot">
              <div class="session-sets__actions">
                <button class="chip chip--add" type="button" data-sets-add="${rowId}">${esc(T("sets.add"))}</button>
                ${copyChip}
              </div>
            </div>
          </div>
        </div>
      </div>`;
}

/* Only the row's set block is replaced: a save never rebuilds the list, so the
 * focused input, an open note editor and the running timers are untouched. */
function repaintSessionSets(rowId) {
  const item = sessionItem(rowId);
  const block = document.getElementById(`session-sets-block-${rowId}`);
  if (!item || !block) return;
  const active = document.activeElement;
  let restore = null;
  if (active && active.dataset && active.dataset.setField
      && typeof block.contains === "function" && block.contains(active)) {
    restore = { field: active.dataset.setField, index: active.dataset.setIndex };
  }
  block.outerHTML = sessionSetsBlock(item);
  if (restore) {
    const input = document.querySelector(
      `[data-set-field="${restore.field}"][data-set-index="${restore.index}"]`,
    );
    if (input && typeof input.focus === "function") input.focus();
  }
}

function syncSessionSetsRow(rowId) {
  const item = sessionItem(rowId);
  if (!item) return;
  const row = document.querySelector(`[data-session-exercise-id="${rowId}"]`);
  if (!row) return;
  if (row.classList) row.classList.toggle("exercise--done", Boolean(item.completed));
  const check = row.querySelector("[data-toggle-exercise]");
  if (check) check.setAttribute("aria-pressed", item.completed ? "true" : "false");
}

/* The session header (progress, subtitle, badge, finish block) follows the
 * completion flag the set transition may have flipped, without a list rebuild. */
function syncSessionProgress() {
  const session = state.session;
  if (!session) return;
  if ($("#session-subtitle")) {
    $("#session-subtitle").textContent = T("session.completedProgress", {
      day: I18n.templateDisplayName(LANG, session.day_name),
      done: session.completed_count,
      total: session.exercise_count,
    });
  }
  const pct = session.exercise_count
    ? Math.round((session.completed_count / session.exercise_count) * 100)
    : 0;
  if ($("#session-progress")) $("#session-progress").style.width = `${pct}%`;
  const complete = Boolean(session.complete);
  const badge = $("#session-badge");
  if (badge) {
    badge.textContent = complete ? T("session.complete") : T("session.inProgress");
    badge.className = `pill ${complete ? "pill--good" : ""}`;
  }
  const finish = $("#session-finish");
  if (finish) finish.hidden = !complete;
}

function toggleSessionSets(rowId) {
  if (state.sessionSetsOpen.has(rowId)) state.sessionSetsOpen.delete(rowId);
  else state.sessionSetsOpen.add(rowId);
  repaintSessionSets(rowId);
  const trigger = document.querySelector(`[data-sets-toggle="${rowId}"]`);
  if (trigger && typeof trigger.focus === "function") trigger.focus();
}

/* The session steps chip lives inside the open Tips panel and toggles the
 * stored numbered list locally: ARIA + `.chip--on` fill, no request. */
function toggleSessionSteps(button) {
  const panel = document.getElementById(button.getAttribute("aria-controls"));
  if (!panel) return;
  const opening = panel.hidden;
  panel.hidden = !opening;
  button.setAttribute("aria-expanded", String(opening));
  if (button.classList) button.classList.toggle("chip--on", opening);
}

function parseSetInput(raw) {
  const text = String(raw == null ? "" : raw).trim().replace(",", ".");
  if (text === "") return null;
  const num = Number(text);
  return Number.isFinite(num) ? num : null;
}

function setPayloadItem(set) {
  return {
    weight_kg: set.weight_kg == null || set.weight_kg === "" ? null : Number(set.weight_kg),
    reps: set.reps == null || set.reps === "" ? null : Number(set.reps),
    duration_seconds: set.duration_seconds == null || set.duration_seconds === ""
      ? null
      : Number(set.duration_seconds),
    completed: Boolean(set.completed),
  };
}

/* Add set pre-fill: the previous set's weight and reps (or duration), else the
 * first last-time entry, else a blank unticked set. */
function addSetDraft(item, sets) {
  const last = Array.isArray(item.last_sets) && item.last_sets.length
    ? item.last_sets[0]
    : null;
  const source = sets.length ? sets[sets.length - 1] : last;
  const timed = isTimedExercise(item);
  return {
    weight_kg: source && source.weight_kg != null ? source.weight_kg : null,
    reps: timed ? null : (source && source.reps != null ? source.reps : null),
    duration_seconds: timed && source && source.duration_seconds != null
      ? source.duration_seconds
      : null,
    completed: false,
  };
}

function copyLastDraft(item) {
  const timed = isTimedExercise(item);
  return (Array.isArray(item.last_sets) ? item.last_sets : []).map((set) => ({
    weight_kg: set.weight_kg == null ? null : set.weight_kg,
    reps: timed || set.reps == null ? null : set.reps,
    duration_seconds: timed && set.duration_seconds != null ? set.duration_seconds : null,
    completed: false,
  }));
}

/* Every set change sends the whole list in one PUT. The row paints the
 * optimistic list at once; the response replaces `state.session` and repaints
 * only that row's block plus its completion state. A failure reverts to the
 * last server list and names the reason. */
async function saveSessionSets(rowId, nextSets) {
  const session = state.session;
  const item = sessionItem(rowId);
  if (!session || !item) return false;
  const seq = (state.sessionSetsSeq.get(rowId) || 0) + 1;
  state.sessionSetsSeq.set(rowId, seq);
  state.sessionSetsDraft.set(rowId, nextSets);
  repaintSessionSets(rowId);
  try {
    const payload = await api(`/api/sessions/${session.id}/exercises/${rowId}/sets`, {
      method: "PUT",
      body: JSON.stringify({ sets: nextSets.map(setPayloadItem) }),
    });
    if (state.sessionSetsSeq.get(rowId) !== seq) return false;
    if (!state.session || state.session.id !== session.id) return false;
    state.sessionSetsDraft.delete(rowId);
    state.session = payload;
    syncSessionSetsRow(rowId);
    repaintSessionSets(rowId);
    syncSessionProgress();
    return true;
  } catch (err) {
    if (state.sessionSetsSeq.get(rowId) !== seq) return false;
    state.sessionSetsDraft.delete(rowId);
    repaintSessionSets(rowId);
    toast(T("toast.setsNotSaved", { error: err.message }), true);
    return false;
  }
}

function tickSessionSet(rowId, index) {
  const item = sessionItem(rowId);
  if (!item) return;
  const sets = sessionSetList(item).map((set, i) => (
    i === index ? { ...set, completed: !set.completed } : { ...set }
  ));
  saveSessionSets(rowId, sets);
}

function removeSessionSet(rowId, index) {
  const item = sessionItem(rowId);
  if (!item) return;
  const sets = sessionSetList(item)
    .filter((_set, i) => i !== index)
    .map((set) => ({ ...set }));
  saveSessionSets(rowId, sets);
}

function addSessionSet(rowId) {
  const item = sessionItem(rowId);
  if (!item) return;
  const sets = sessionSetList(item).map((set) => ({ ...set }));
  sets.push(addSetDraft(item, sets));
  saveSessionSets(rowId, sets);
}

function copyLastSessionSets(rowId) {
  const item = sessionItem(rowId);
  if (!item) return;
  saveSessionSets(rowId, copyLastDraft(item));
}

function editSessionSetField(rowId, index, field, raw) {
  const item = sessionItem(rowId);
  if (!item) return;
  const timed = isTimedExercise(item);
  const current = sessionSetList(item)[index] || {};
  const value = parseSetInput(raw);
  if (field === "weight" && (current.weight_kg ?? null) === value) return;
  if (field === "reps" && (current.reps ?? null) === (value == null ? null : Math.trunc(value))) return;
  if (field === "duration" && (current.duration_seconds ?? null) === (value == null ? null : Math.trunc(value))) return;
  const sets = sessionSetList(item).map((set, i) => {
    if (i !== index) return { ...set };
    const next = { ...set };
    if (field === "weight") {
      next.weight_kg = value;
    } else if (field === "reps") {
      next.reps = value == null ? null : Math.trunc(value);
      if (!timed) next.duration_seconds = null;
    } else if (field === "duration") {
      next.duration_seconds = value == null ? null : Math.trunc(value);
      next.reps = null;
    }
    return next;
  });
  saveSessionSets(rowId, sets);
}

function sessionExerciseRow(item, index, total) {
  return exerciseCard(item, {
    index,
    key: `session-${item.id}`,
    className: item.completed ? "exercise exercise--done" : "exercise",
    rowAttrs: `data-session-exercise-id="${item.id}"`
      + ` data-exercise-group="${esc(item.muscle_group_id)}" data-exercise-index="${index}"`,
    gripAttrs: `data-drag-handle="session" data-drag-id="${item.id}"`
      + ` data-drag-group="${esc(item.muscle_group_id)}" data-drag-index="${index}"`,
    completeAttrs: `data-toggle-exercise="${item.id}"`,
    meta: sessionRowMeta(item),
    /* A session row names every risky zone of the exercise, independent of the
     * snapshot it was generated under (#66): `[]` means "nothing was restricted
     * that day", not "nothing is risky", and a pre-restriction session has no
     * snapshot at all. The snapshot stays in the API payload; it no longer
     * decides the marker. */
    marker: (exercise) => riskMarker(exercise, null),
    sets: sessionSetsBlock(item),
    notes: sessionNoteBlock(item),
    leadingChips: restChip,
    coachChip: sessionCoachChip,
    tools: sessionRowTools(item, index, total),
    coachPanel: sessionCoachPanel(item),
  });
}

/* Seeded rows have no photos: they must not gain an empty controls row. */
function photoControls(exercise, panelId) {
  const block = photoBlock(exercise, panelId);
  return block ? `<div class="exercise__controls">${block}</div>` : "";
}

/* ------------------------------------------------- detail actions (chips) */
/* The detail screen uses the same affordance as the workout and session rows
 * instead of muted disclosure lines. `Photo` comes from the shared photo pair and
 * the other three chips flip exactly one `state.catalog` panel flag, so the flags
 * stay the single source of truth for what is open. */
function detailActionChip(action, label, controlsId, open) {
  return `<button class="chip${open ? " chip--on" : ""}" type="button" data-detail-panel="${action}"`
    + ` aria-controls="${controlsId}" aria-expanded="${open ? "true" : "false"}"`
    + ` aria-pressed="${open ? "true" : "false"}">${label}</button>`;
}

/* The hide/restore chip is the last action in the row: the label names what the
 * tap does, so one slot reads `Hide` → `Restore` after a successful
 * write. Hiding is the server's soft delete (`active = 0`); no row is ever
 * removed. The pinned core default cannot be hidden, so its chip is disabled and
 * points at the explanation under the row instead of answering with a 400. */
function detailActiveChip(exercise) {
  const active = exercise.active !== false;
  const label = active ? T("btn.hide") : T("btn.restore");
  const tint = active ? "chip--danger" : "chip--add";
  const attrs = isPinnedCore(exercise)
    ? ' disabled aria-disabled="true" aria-describedby="catalog-hide-reason"'
    : "";
  return `<button class="chip ${tint}" type="button" data-exercise-active${attrs}>${esc(label)}</button>`;
}

function detailActions(exercise) {
  const chips = [
    photoChip(exercise, "photos-detail", { fixedLabel: true }),
    state.ai.enabled
      ? detailActionChip("coach", T("btn.coach"), "catalog-coach", state.catalog.coachOpen)
      : "",
    detailActionChip("note", T("btn.note"), "catalog-note-slot", state.catalog.noteEdit),
    detailActionChip("config", T("btn.configure"), "catalog-config-slot", state.catalog.configureOpen),
    detailActiveChip(exercise),
  ].filter(Boolean);
  /* The gallery is last in the row and spans it, so opening the pair never
   * reflows the chips above. The pinned-core reason sits under the row: a text
   * block inside it would break the flex line the chips wrap on. */
  const reason = isPinnedCore(exercise)
    ? '<p class="muted detail-actions__hint" id="catalog-hide-reason">'
      + `${esc(T("detail.pinnedCoreReason"))}</p>`
    : "";
  return `<div class="exercise__controls detail-actions">${chips.join("")}${photoPanel(exercise, "photos-detail")}</div>${reason}`;
}

/* ------------------------------------------------------ session timers (#38) */
/* Both bars derive their values from wall-clock timestamps through the pure
 * `Timer` helpers; the 500 ms tick only repaints while something runs. They
 * live outside `#session-output`, so every list re-render leaves them alone. */
const WORKOUT_TIMER_PREFIX = "gymTracker.workoutTimer.";

function workoutTimerKey(sessionId) {
  return `${WORKOUT_TIMER_PREFIX}${sessionId}`;
}

/* A missing or unreadable entry means "no timer yet": a corrupted value must
 * never break the screen, and the next write replaces it. */
function readWorkoutTimer(sessionId) {
  try {
    const raw = localStorage.getItem(workoutTimerKey(sessionId));
    if (!raw) return null;
    const stored = JSON.parse(raw);
    if (!stored || typeof stored !== "object") return null;
    return {
      startedAtMs: Number.isFinite(stored.startedAtMs) ? stored.startedAtMs : null,
      accumulatedMs: Number.isFinite(stored.accumulatedMs) ? stored.accumulatedMs : 0,
      paused: stored.paused === true,
    };
  } catch (err) {
    return null;
  }
}

function writeWorkoutTimer(sessionId, timer) {
  try {
    localStorage.setItem(workoutTimerKey(sessionId), JSON.stringify(timer));
  } catch (err) {
    /* Private mode or a full quota: the timer keeps running in memory. */
  }
}

function removeWorkoutTimer(sessionId) {
  try {
    localStorage.removeItem(workoutTimerKey(sessionId));
  } catch (err) { /* nothing stored to clean up */ }
}

/* ---------------------------------------------------- sticky timer dock (#115) */
function timerPrefersReducedMotion() {
  return typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/* The dock is out of flow (`position: absolute`), so the header box never
 * grows with it: measuring it gives a stable top rootMargin. */
function workoutTimerHeaderHeight() {
  const header = $(".app-header");
  if (!header || typeof header.getBoundingClientRect !== "function") return 0;
  return Math.ceil(header.getBoundingClientRect().height);
}

function observeWorkoutTimerVisibility() {
  const target = $("#workout-timer");
  if (!target || typeof window.IntersectionObserver !== "function") return;
  if (state.workoutTimerObserver) {
    state.workoutTimerObserver.disconnect();
    state.workoutTimerObserver = null;
  }
  const margin = workoutTimerHeaderHeight();
  const observer = new window.IntersectionObserver((entries) => {
    const entry = entries[entries.length - 1];
    if (!entry) return;
    state.workoutTimerInlineVisible = entry.isIntersecting;
    renderTimerDock();
  }, {
    root: null,
    rootMargin: `-${margin}px 0px 0px 0px`,
    threshold: 0,
  });
  observer.observe(target);
  state.workoutTimerObserver = observer;
}

function workoutTimerInViewport() {
  const target = $("#workout-timer");
  if (!target || typeof target.getBoundingClientRect !== "function") return true;
  const margin = workoutTimerHeaderHeight();
  const rect = target.getBoundingClientRect();
  return rect.bottom > margin && rect.top < window.innerHeight;
}

/* Minimal harnesses without IntersectionObserver fall back to a scroll check. */
function setupWorkoutTimerDockObserver() {
  if (typeof window.IntersectionObserver === "function") {
    observeWorkoutTimerVisibility();
    return;
  }
  window.addEventListener("scroll", () => {
    state.workoutTimerInlineVisible = workoutTimerInViewport();
    renderTimerDock();
  }, { passive: true });
}

function jumpToWorkoutTimer() {
  const target = $("#workout-timer");
  if (!target || typeof target.scrollIntoView !== "function") return;
  target.scrollIntoView({
    behavior: timerPrefersReducedMotion() ? "auto" : "smooth",
    block: "center",
  });
}

function syncWorkoutPauseState() {
  const paused = !state.workoutTimer
    || Boolean(state.workoutTimer.paused || state.workoutTimer.startedAtMs == null);
  const dockPause = $("#btn-workout-dock-pause");
  if (dockPause) {
    dockPause.textContent = paused ? T("btn.timerStart") : T("btn.timerPause");
    dockPause.setAttribute("aria-pressed", String(paused));
    dockPause.classList.toggle("chip--on", paused);
  }
  const dockLine = $("#workout-timer-dock");
  if (dockLine) dockLine.classList.toggle("timer-dock__workout--paused", paused);
}

/* Single owner of `#timer-dock` and both line `hidden` flags: a visible line
 * inside a hidden dock is impossible because every flag is recomputed here. */
function renderTimerDock() {
  const dock = $("#timer-dock");
  if (!dock) return;
  const lineWorkout = $("#workout-timer-dock");
  const restBar = $("#rest-timer");
  const isSessionView = state.view === "session";
  const hasSession = Boolean(state.session);
  const nowMs = Date.now();
  const showWorkout = Timer.shouldShowWorkoutDock({
    isSessionView,
    hasSession,
    workoutTimer: state.workoutTimer,
    inlineVisible: state.workoutTimerInlineVisible,
    nowMs,
  });
  const showRest = isSessionView && Boolean(state.rest);
  if (lineWorkout) lineWorkout.hidden = !showWorkout;
  if (restBar) restBar.hidden = !showRest;
  dock.hidden = !(showWorkout || showRest);
  if (showWorkout && state.workoutTimer) {
    const elapsed = $("#workout-timer-dock-elapsed");
    if (elapsed) elapsed.textContent = Timer.formatDuration(Timer.elapsedSeconds(state.workoutTimer, nowMs));
  }
  syncWorkoutPauseState();
}

/* One interval for both bars, created when the first timer starts and cleared
 * as soon as nothing runs — when both are idle there is no interval at all. */
function syncTimerTick() {
  const nowMs = Date.now();
  const restRunning = Boolean(state.rest && !state.rest.finished
    && Timer.remainingSeconds(state.rest.endsAtMs, nowMs) > 0);
  const workoutRunning = Boolean(state.workoutTimer && !state.workoutTimer.paused
    && state.workoutTimer.startedAtMs != null);
  const needed = restRunning || workoutRunning;
  if (needed && !state.timerTick) {
    state.timerTick = window.setInterval(() => {
      renderRestTimer();
      renderWorkoutTimer();
    }, 500);
  } else if (!needed && state.timerTick) {
    window.clearInterval(state.timerTick);
    state.timerTick = null;
  }
}

/* The rest bar lives in the sticky timer dock (#115): `renderTimerDock()`
 * owns its `hidden` flag, so the bar is never visible outside the Session
 * screen or inside a hidden dock. Its content survives every session-list
 * re-render because it sits outside `#session-output`. */
function renderRestTimer() {
  const bar = $("#rest-timer");
  if (!bar) return;
  if (!state.rest) {
    renderTimerDock();
    syncTimerTick();
    return;
  }
  const nowMs = Date.now();
  const remaining = Timer.remainingSeconds(state.rest.endsAtMs, nowMs);
  if (remaining <= 0 && !state.rest.finished) {
    finishRestTimer();
    return;
  }
  const name = $("#rest-timer-name");
  if (name) {
    const row = state.session
      ? state.session.exercises.find((item) => item.id === state.rest.itemId)
      : null;
    name.textContent = row ? displayName(row) : state.rest.name;
  }
  const clock = $("#rest-timer-remaining");
  if (clock) clock.textContent = Timer.formatDuration(state.rest.finished ? 0 : remaining);
  const running = $("#rest-timer-running");
  const done = $("#rest-timer-done");
  if (running) running.hidden = state.rest.finished;
  if (done) done.hidden = !state.rest.finished;
  bar.classList.toggle("rest-timer--done", Boolean(state.rest.finished));
  const progress = $("#rest-timer-bar");
  if (progress) {
    const ratio = Timer.restProgressRatio(state.rest.endsAtMs, state.rest.restSeconds, nowMs);
    progress.style.width = `${Math.round(ratio * 100)}%`;
  }
  renderTimerDock();
  syncTimerTick();
}

/* Best-effort cue: vibration and audio both live in try/catch, and the
 * AudioContext is created on the starting tap (a user gesture), so a browser
 * that blocks autoplay degrades to silence instead of throwing. */
function prepareRestCue() {
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    if (!state.restAudio) state.restAudio = new Ctx();
    if (state.restAudio.state === "suspended") {
      state.restAudio.resume().catch(() => {});
    }
  } catch (err) { /* audio is optional */ }
}

function playRestCue() {
  try {
    if (typeof navigator.vibrate === "function") navigator.vibrate(200);
  } catch (err) { /* vibration is optional */ }
  try {
    const ctx = state.restAudio;
    if (!ctx || ctx.state !== "running") return;
    const oscillator = ctx.createOscillator();
    const gain = ctx.createGain();
    oscillator.type = "sine";
    oscillator.frequency.value = 880;
    gain.gain.value = 0.15;
    oscillator.connect(gain);
    gain.connect(ctx.destination);
    const startAt = ctx.currentTime;
    oscillator.start(startAt);
    oscillator.stop(startAt + 0.35);
  } catch (err) { /* audio blocked or unavailable */ }
}

function startRestTimer(item) {
  const seconds = Number(item && item.rest_seconds);
  if (!Number.isFinite(seconds) || seconds <= 0) return;
  prepareRestCue();
  state.rest = {
    itemId: item.id,
    name: item.name,
    restSeconds: seconds,
    endsAtMs: Date.now() + seconds * 1000,
    finished: false,
  };
  renderRestTimer();
}

function finishRestTimer() {
  if (!state.rest || state.rest.finished) return;
  state.rest.finished = true;
  playRestCue();
  renderRestTimer();
}

function adjustRestTimer(deltaSeconds) {
  if (!state.rest) return;
  const nowMs = Date.now();
  state.rest.endsAtMs = Timer.adjustRestEndsAt(state.rest.endsAtMs, deltaSeconds, nowMs);
  if (state.rest.finished) {
    state.rest.finished = Timer.remainingSeconds(state.rest.endsAtMs, nowMs) <= 0;
  }
  renderRestTimer();
}

function repeatRestTimer() {
  if (!state.rest) return;
  state.rest.endsAtMs = Date.now() + state.rest.restSeconds * 1000;
  state.rest.finished = false;
  renderRestTimer();
}

function stopRestTimer() {
  if (!state.rest) return;
  state.rest = null;
  renderRestTimer();
}

function startRestTimerForRow(sessionExerciseId) {
  const session = state.session;
  if (!session) return;
  const item = session.exercises.find((row) => row.id === sessionExerciseId);
  if (!item) return;
  startRestTimer(item);
}

/* `⏱ {rest_seconds} s` chip in the row controls; rows without a rest value
 * render nothing at all, so their layout is unchanged. */
function restChip(item) {
  const seconds = Number(item && item.rest_seconds);
  if (!Number.isFinite(seconds) || seconds <= 0) return "";
  return `<button class="chip" type="button" data-rest-start="${item.id}"
            aria-label="${esc(T("rest.aria", { seconds, name: displayName(item) }))}">${esc(T("rest.chip", { seconds }))}</button>`;
}

function renderWorkoutTimer() {
  const bar = $("#workout-timer");
  if (!bar) return;
  if (!state.session || !state.workoutTimer) {
    bar.hidden = true;
    renderTimerDock();
    syncTimerTick();
    return;
  }
  bar.hidden = false;
  const seconds = Timer.elapsedSeconds(state.workoutTimer, Date.now());
  const elapsed = $("#workout-timer-elapsed");
  if (elapsed) elapsed.textContent = Timer.formatDuration(seconds);
  const pause = $("#btn-workout-pause");
  if (pause) {
    const paused = Boolean(state.workoutTimer.paused || state.workoutTimer.startedAtMs == null);
    pause.textContent = paused ? T("btn.timerStart") : T("btn.timerPause");
    pause.setAttribute("aria-pressed", String(paused));
    pause.classList.toggle("chip--on", paused);
  }
  const record = $("#btn-workout-record");
  if (record) {
    record.textContent = T("btn.timerRecord", { minutes: Timer.elapsedMinutes(seconds) });
  }
  const saved = $("#workout-timer-saved");
  if (saved) saved.hidden = !state.workoutSaved;
  renderTimerDock();
  syncTimerTick();
}

/* Restore the open session's timer. A stored entry wins even when the session
 * already carries `duration_minutes` or is on its completion summary step: the
 * duration is a metric, not the timer's lifetime, and one round trip through
 * "History" must not wipe a running count. The stored entry is removed only by
 * "Record", by finishing the session ("Finish workout") or by deleting the
 * session from History. There is no auto-start: a new session opens paused at
 * `00:00` and waits for the user's "Start". */
function restoreWorkoutTimer(session) {
  state.workoutSaved = false;
  if (!session) {
    state.workoutTimer = null;
    renderWorkoutTimer();
    return;
  }
  const stored = readWorkoutTimer(session.id);
  if (stored) {
    state.workoutTimer = stored;
    renderWorkoutTimer();
    return;
  }
  if (session.duration_minutes != null) {
    /* Already timed and nothing is running: open stopped at 00:00 rather than
     * overwriting the recorded duration with a fresh count. */
    state.workoutTimer = { startedAtMs: null, accumulatedMs: 0, paused: true };
    renderWorkoutTimer();
    return;
  }
  state.workoutTimer = { startedAtMs: null, accumulatedMs: 0, paused: true };
  renderWorkoutTimer();
}

function toggleWorkoutTimer() {
  if (!state.session || !state.workoutTimer) return;
  const nowMs = Date.now();
  if (state.workoutTimer.paused || state.workoutTimer.startedAtMs == null) {
    state.workoutTimer = Timer.resumeTimer(state.workoutTimer, nowMs);
  } else {
    state.workoutTimer = Timer.pauseTimer(state.workoutTimer, nowMs);
  }
  state.workoutSaved = false;
  writeWorkoutTimer(state.session.id, state.workoutTimer);
  renderWorkoutTimer();
}

function resetWorkoutTimer() {
  if (!state.session) return;
  state.workoutTimer = { startedAtMs: null, accumulatedMs: 0, paused: true };
  state.workoutSaved = false;
  writeWorkoutTimer(state.session.id, state.workoutTimer);
  renderWorkoutTimer();
}

/* One tap records the rounded minutes through the existing `saveMetrics()`
 * PATCH; the timer stops only after the server accepted the value. */
async function recordWorkoutDuration() {
  const session = state.session;
  if (!session || !state.workoutTimer) return;
  const minutes = Timer.elapsedMinutes(Timer.elapsedSeconds(state.workoutTimer, Date.now()));
  const field = $("#session-duration");
  if (field) field.value = String(minutes);
  const saved = await saveMetrics({
    message: T("timer.saved"),
    onSaved: () => {
      state.workoutTimer = { startedAtMs: null, accumulatedMs: 0, paused: true };
      removeWorkoutTimer(session.id);
      state.workoutSaved = true;
      renderWorkoutTimer();
    },
  });
  if (!saved && field) field.value = session.duration_minutes ?? "";
}

/* ------------------------------------------------------ session feedback */
/* The four chips, the "Discomfort" checkbox and the note are optional: a
 * session without them stays valid and keeps NULL for all three fields. */
function renderFeedback() {
  const block = $("#session-feedback");
  const session = state.session;
  if (!block) return;
  block.hidden = !session;
  if (!session) return;

  $$("[data-feel-rating]", block).forEach((chip) => {
    const active = Number(chip.dataset.feelRating) === session.feel_rating;
    chip.classList.toggle("chip--on", active);
    chip.setAttribute("aria-pressed", String(active));
  });
  const discomfort = $("#session-discomfort");
  if (discomfort) discomfort.checked = session.discomfort === true;
  const notes = $("#session-notes");
  const savedNote = session.user_notes || "";
  if (notes && !state.feedback.notesDirty && !state.feedback.notesComposing
      && notes.value !== savedNote) {
    notes.value = savedNote;
  }
}

function selectedFeelRating() {
  const chip = $('[data-feel-rating][aria-pressed="true"]');
  return chip ? Number(chip.dataset.feelRating) : null;
}

async function saveFeedback() {
  const session = state.session;
  if (!session) return;
  const notes = $("#session-notes");
  const noteValue = notes ? notes.value.trim() : "";
  if (noteValue.length > 1000) {
    toast(T("session.noteLength"), true);
    return;
  }
  const payload = {
    feel_rating: selectedFeelRating(),
    user_notes: noteValue === "" ? null : noteValue,
  };
  const discomfort = $("#session-discomfort");
  if (discomfort && (state.feedback.discomfortTouched || session.discomfort != null)) {
    payload.discomfort = discomfort.checked;
  }
  try {
    state.session = await api(`/api/sessions/${session.id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    state.feedback.discomfortTouched = false;
    /* Keep the field untouched (and dirty) if the user kept typing while the
     * PATCH was in flight or an IME composition is still open: assigning
     * `value` there would drop the composed Cyrillic letters. */
    if (notes && !state.feedback.notesComposing
        && notes.value.trim() === noteValue) {
      state.feedback.notesDirty = false;
    }
    /* Repaint the feedback block only: `renderSession()` would rebuild the
     * whole exercise list under the user's fingers for a note/feel change. */
    renderFeedback();
    renderDebrief();
  } catch (err) {
    toast(T("toast.feedbackNotSaved", { error: err.message }), true);
  }
}

function handleFeedbackClick(event) {
  const chip = event.target.closest("[data-feel-rating]");
  if (!chip) return;
  /* Tapping the active chip clears the rating: all three fields are optional. */
  const wasActive = chip.getAttribute("aria-pressed") === "true";
  $$("[data-feel-rating]").forEach((other) => {
    other.classList.toggle("chip--on", !wasActive && other === chip);
    other.setAttribute(
      "aria-pressed",
      String(!wasActive && other === chip),
    );
  });
  saveFeedback();
}

/* ------------------------------------------------------ session debrief AI */
/* The payload mirrors the API schema: it carries this session and up to five
 * earlier ones. Absent metrics travel as null and the prompt omits them. */
function debriefPayload(session) {
  return {
    date: session.date,
    day_name: session.day_name || null,
    template_name: session.template_name || null,
    duration_minutes: session.duration_minutes,
    calories: session.calories,
    body_weight: session.body_weight,
    feel_rating: session.feel_rating,
    discomfort: session.discomfort,
    user_notes: session.user_notes,
    complete: session.complete,
    exercises: (session.exercises || []).map((item) => ({
      name: item.name,
      muscle_group_name: item.muscle_group_name || null,
      completed: Boolean(item.completed),
    })),
  };
}

async function previousSessions(session) {
  const sessions = await api("/api/sessions?limit=200");
  return sessions
    .filter((item) => item.id !== session.id
      && (item.date < session.date || (item.date === session.date && item.id < session.id)))
    .slice(0, 5);
}

function renderDebrief() {
  const section = $("#session-debrief");
  if (!section) return;
  const session = state.session;
  const enabled = Boolean(state.ai.enabled && session && session.complete);
  section.hidden = !enabled;
  if (!enabled) return;
  const entry = state.debrief.get(session.id) || { loading: false, text: "" };
  const button = $("#btn-debrief");
  if (button) {
    button.disabled = entry.loading;
    button.textContent = entry.loading ? T("debrief.loading") : T("btn.debriefGet");
  }
  const text = $("#debrief-text");
  if (text) text.textContent = entry.text || "";
}

async function requestDebrief() {
  const session = state.session;
  if (!session || !state.ai.enabled) return;
  const key = session.id;
  const entry = { loading: true, text: "" };
  state.debrief.set(key, entry);
  renderDebrief();
  try {
    const previous = await previousSessions(session);
    /* A language switch while the history read was in flight already dropped
     * this entry; do not send a stale-language request. */
    if (state.debrief.get(key) !== entry) return;
    const data = await api("/api/ai/session-debrief", {
      method: "POST",
      body: JSON.stringify({
        session: debriefPayload(session),
        previous: previous.map(debriefPayload),
      }),
    });
    if (state.debrief.get(key) !== entry) return;
    state.debrief.set(key, { loading: false, text: data.debrief });
  } catch (err) {
    if (state.debrief.get(key) !== entry) return;
    state.debrief.delete(key);
    toast(T("toast.debriefFailed", { error: err.message }), true);
  }
  renderDebrief();
}

function renderSession() {
  const output = $("#session-output");
  const badge = $("#session-badge");
  const finish = $("#session-finish");
  const repeatRow = $(".session-repeat");
  const session = state.session;
  if (!output) return;
  /* Another session starts with every set panel collapsed; the same session
   * keeps its open panels and any in-flight optimistic list. */
  syncSessionSetsScope(session);

  if (!session) {
    output.hidden = false;
    if (finish) finish.hidden = true;
    if (repeatRow) repeatRow.hidden = true;
    output.innerHTML = state.sessionError
      ? `<div class="empty">${esc(T("session.loadError", { error: state.sessionError }))}<br>
           <button class="btn btn--ghost btn--small" type="button" data-session-retry>${esc(T("session.retry"))}</button></div>`
      : `<div class="empty">${esc(T("session.emptyLead"))}<br>${esc(T("session.emptyBody"))}<strong>${esc(T("btn.startSession"))}</strong>.</div>`;
    if ($("#session-subtitle")) $("#session-subtitle").textContent = "";
    if ($("#session-progress")) $("#session-progress").style.width = "0%";
    /* Nothing is loaded, so there is nothing to repeat. */
    if ($("#btn-repeat-session")) $("#btn-repeat-session").hidden = true;
    if (badge) {
      badge.textContent = T("session.none");
      badge.className = "pill pill--muted";
    }
    ["#session-date", "#session-duration", "#session-calories"].forEach((selector) => {
      const field = $(selector);
      if (field) field.value = "";
    });
    if ($("#session-weight")) $("#session-weight").value = state.prefillWeight ?? "";
    setHeaderMeta("");
    renderWorkoutTimer();
    renderFeedback();
    renderDebrief();
    return;
  }

  ["#session-date", "#session-duration", "#session-calories", "#session-weight"].forEach((selector) => {
    const field = $(selector);
    if (!field) return;
    if (selector === "#session-date") field.value = session.date || "";
    else if (selector === "#session-duration") field.value = session.duration_minutes ?? "";
    else if (selector === "#session-calories") field.value = session.calories ?? "";
    else field.value = session.body_weight ?? state.prefillWeight ?? "";
  });

  if ($("#session-subtitle")) {
    $("#session-subtitle").textContent = T("session.completedProgress", {
      day: I18n.templateDisplayName(LANG, session.day_name),
      done: session.completed_count,
      total: session.exercise_count,
    });
  }
  const pct = session.exercise_count
    ? Math.round((session.completed_count / session.exercise_count) * 100)
    : 0;
  if ($("#session-progress")) $("#session-progress").style.width = `${pct}%`;

  const complete = Boolean(session.complete);

  if (badge) {
    badge.textContent = complete ? T("session.complete") : T("session.inProgress");
    badge.className = `pill ${complete ? "pill--good" : ""}`;
  }

  /* Completion summary block (issue #68 F16, F18): the grouped exercise list
   * renders for a completed session exactly as for an in-progress one; the
   * summary step only adds the finish block below the debrief. */
  const groups = new Map();
  session.exercises.forEach((item) => {
    if (!groups.has(item.muscle_group_id)) {
      groups.set(item.muscle_group_id, {
        id: item.muscle_group_id,
        name: groupDisplayName(item),
        items: [],
      });
    }
    groups.get(item.muscle_group_id).items.push(item);
  });

  output.innerHTML = Array.from(groups.values())
    .map((group) => `
      <section class="group">
        <div class="group__head">
          <h3>${esc(group.name)}</h3>
          <div class="group__tools">
            <span class="pill pill--muted">${esc(T("label.exercisesCount", { count: group.items.length }))}</span>
            <button class="chip chip--add" type="button" data-session-add="${esc(group.id)}"
                    aria-label="${esc(T("label.addExerciseToGroupPlain", { group: group.name }))}">${T("btn.catalogAdd")}</button>
          </div>
        </div>
        ${group.items
          .map((item, index) => sessionExerciseRow(item, index, group.items.length))
          .join("")}
      </section>`)
    .join("");

  /* A stale screen is still usable, but the reason it is stale is named: the
   * retry re-runs the same load without dropping the stored id. */
  if (state.sessionError) {
    output.innerHTML = `<div class="empty">${esc(T("session.staleError", { error: state.sessionError }))}<br>
        <button class="btn btn--ghost btn--small" type="button" data-session-retry>${esc(T("session.retry"))}</button></div>`
      + output.innerHTML;
  }

  output.hidden = false;
  setHeaderMeta(complete ? T("session.completeMeta") : `${pct}%`);
  /* A loaded session can be reused as a fresh draft (issue #40) on every
   * state, the completion summary block included. */
  if (repeatRow) repeatRow.hidden = false;
  if ($("#btn-repeat-session")) $("#btn-repeat-session").hidden = false;
  if (finish) finish.hidden = !complete;
  renderWorkoutTimer();
  renderFeedback();
  renderDebrief();
}

async function refreshBodyWeightPrefill() {
  /* The latest recorded weight, used only as the form's starting value. The
   * session being viewed may have its own stored value, which wins in render. */
  try {
    const data = await api("/api/sessions/latest-body-weight");
    state.prefillWeight = data.body_weight;
  } catch (err) {
    state.prefillWeight = null;
  }
}

async function loadSession() {
  await refreshBodyWeightPrefill();
  const storedId = localStorage.getItem(SESSION_KEY);
  if (!storedId) {
    state.session = null;
    state.sessionError = null;
    renderSession();
    return;
  }
  if (state.session && String(state.session.id) !== String(storedId)) {
    /* A different session is stored than the one on screen: nothing of the old
     * one may be shown while the new one loads. */
    state.session = null;
  }
  try {
    state.session = await api(`/api/sessions/${storedId}`);
    state.sessionError = null;
    restoreWorkoutTimer(state.session);
  } catch (err) {
    if (err.status === 404) {
      /* The server says this session does not exist: only then is the stored
       * id dropped and the empty state shown. */
      localStorage.removeItem(SESSION_KEY);
      state.session = null;
      state.sessionError = null;
      restoreWorkoutTimer(null);
    } else {
      /* Offline or a flaky network: the id, the last rendered session and the
       * stored timer entry all stay, and the screen offers a retry. */
      state.sessionError = err.message || T("session.offline");
    }
  }
  state.feedback.discomfortTouched = false;
  state.feedback.notesDirty = false;
  state.feedback.notesComposing = false;
  renderSession();
}

/* Completion summary step (issue #68 F16): "✅ Finish workout" leaves the
 * session behind — the stored pointer, the loaded session and the timer entry
 * are local-only cleanup. Nothing is sent to the server: the finished session
 * stays in History exactly as saved. */
function finishSession() {
  const session = state.session;
  if (!session) return;
  localStorage.removeItem(SESSION_KEY);
  removeWorkoutTimer(session.id);
  stopRestTimer();
  state.session = null;
  state.sessionError = null;
  restoreWorkoutTimer(null);
  renderSession();
}

async function toggleExercise(sessionExerciseId) {
  const session = state.session;
  if (!session) return;
  const item = session.exercises.find((exercise) => exercise.id === sessionExerciseId);
  if (!item) return;
  try {
    state.session = await api(
      `/api/sessions/${session.id}/exercises/${sessionExerciseId}`,
      { method: "PATCH", body: JSON.stringify({ completed: !item.completed }) },
    );
    renderSession();
  } catch (err) {
    toast(T("toast.updateFailed", { error: err.message }), true);
  }
}

/* ------------------------------------------------- session composition (#24) */
/* Every session mutation returns the whole session payload: the local state is
 * replaced with it, never patched by hand, so the screen can never drift from
 * the server. A failure leaves `state.session` untouched (the other controls,
 * the completion toggle included, keep working), re-renders from that last
 * server payload — an order is never left optimistically on screen — and names
 * the reason. */
async function sessionMutate(run, successMessage) {
  const session = state.session;
  if (!session || state.busy) return null;
  state.busy = true;
  try {
    const payload = await run(session);
    if (!state.session || state.session.id !== session.id) return null;
    state.session = payload;
    renderSession();
    if (successMessage) toast(successMessage);
    return payload;
  } catch (err) {
    toast(T("toast.notChanged", { error: err.message }), true);
    renderSession();
    return null;
  } finally {
    state.busy = false;
  }
}

function replaceSessionExercise(sessionExerciseId, exerciseId, successMessage) {
  sessionMutate(
    (session) => api(`/api/sessions/${session.id}/exercises/${sessionExerciseId}`, {
      method: "PATCH",
      body: JSON.stringify({ exercise_id: exerciseId }),
    }),
    successMessage,
  );
}

function applySessionPick(pick, picked) {
  const session = state.session;
  if (!session) {
    closePicker();
    toast(T("toast.noActiveWorkout"), true);
    return;
  }
  if (pick.mode === "add") {
    const already = session.exercises.some((row) => row.exercise_id === picked.id);
    closePicker();
    if (already) {
      toast(T("toast.alreadyInSession"), true);
      return;
    }
    sessionMutate(
      (current) => api(`/api/sessions/${current.id}/exercises`, {
        method: "POST",
        body: JSON.stringify({ exercise_id: picked.id, muscle_group_id: pick.groupId }),
      }),
      T("toast.added", { name: displayName(picked) }),
    );
    return;
  }
  closePicker();
  if (picked.id === pick.exerciseId) {
    toast(T("toast.alreadyInRow"));
    return;
  }
  if (pick.sessionExerciseId == null) {
    toast(T("toast.rowNotFound"), true);
    return;
  }
  replaceSessionExercise(
    pick.sessionExerciseId,
    picked.id,
    T("toast.picked", { name: displayName(picked) }),
  );
}

async function swapSessionExercise(sessionExerciseId) {
  const session = state.session;
  if (!session || state.busy) return;
  const item = session.exercises.find((row) => row.id === sessionExerciseId);
  if (!item) return;
  const keep = session.exercises
    .map((row) => row.exercise_id)
    .filter((id) => id !== item.exercise_id);
  let replacement;
  try {
    /* The same rotation-aware replacement the draft's "Swap" uses; the row
     * itself is then replaced in place through the session endpoint. */
    const result = await api("/api/workouts/swap", {
      method: "POST",
      body: JSON.stringify({
        day: session.day,
        muscle_group_id: item.muscle_group_id,
        replace_exercise_id: item.exercise_id,
        keep_exercise_ids: keep,
      }),
    });
    replacement = result.exercise;
  } catch (err) {
    toast(T("toast.swapShortFailed", { error: err.message }), true);
    return;
  }
  replaceSessionExercise(
    sessionExerciseId,
    replacement.id,
    T("toast.swappedTo", { name: displayName(replacement) }),
  );
}

function removeSessionExercise(sessionExerciseId) {
  const session = state.session;
  if (!session) return;
  const item = session.exercises.find((row) => row.id === sessionExerciseId);
  if (!item) return;
  if (session.exercises.length <= 1) {
    toast(T("toast.oneExerciseMin"), true);
    return;
  }
  sessionMutate(
    (current) => api(`/api/sessions/${current.id}/exercises/${sessionExerciseId}`, {
      method: "DELETE",
    }),
    T("toast.removed", { name: displayName(item) }),
  );
}

/* ------------------------------------------------- in-group order (#43) */
/* Reordering never crosses a muscle group: an exercise keeps its group's slot,
 * so the drop target exists only on a row of the source group. The draft order
 * is a draft edit (local splice, discarded by the next "Generate"); the
 * session order is persisted through `PATCH /api/sessions/{id}/order`. */
/* Every menu on the current screen closes: the lists hold a handful of rows, so
 * a document-wide sweep is cheaper than tracking the open one. */
function closeExerciseMenus() {
  $$("[data-menu-toggle]").forEach((trigger) => {
    trigger.setAttribute("aria-expanded", "false");
    const menu = document.getElementById(trigger.getAttribute("aria-controls"));
    if (menu) menu.hidden = true;
  });
}

/* The ⋯ menu is a plain list inside the row: one open at a time, closed by the
 * trigger again and by any action that follows. */
function toggleExerciseMenu(trigger) {
  const menu = document.getElementById(trigger.getAttribute("aria-controls"));
  if (!menu) return;
  const opening = menu.hidden;
  closeExerciseMenus();
  trigger.setAttribute("aria-expanded", String(opening));
  menu.hidden = !opening;
}

/* Returns true when the click belonged to the menu machinery and the row's own
 * actions must not run. */
function handleExerciseMenuClick(event) {
  const trigger = event.target.closest("[data-menu-toggle]");
  if (trigger) {
    toggleExerciseMenu(trigger);
    return true;
  }
  /* Any menu action closes the menu, whichever action it is. */
  closeExerciseMenus();
  return false;
}

function moveDraftRow(groupId, from, to) {
  if (!state.workout) return;
  const moved = Draft.moveWithinGroup(state.workout, groupId, from, to);
  if (!moved) return;
  state.workout = moved;
  /* The group is renumbered by the render index: no local counter to keep. */
  renderWorkout();
}

function moveDraftExercise(exerciseId, groupId, delta) {
  const group = state.workout ? Draft.findGroup(state.workout, groupId) : null;
  if (!group) return;
  const from = group.exercises.findIndex((exercise) => exercise.id === exerciseId);
  if (from === -1) return;
  moveDraftRow(groupId, from, from + Number(delta));
}

function sessionGroupIds(muscleGroupId) {
  return (state.session ? state.session.exercises : [])
    .filter((row) => row.muscle_group_id === muscleGroupId)
    .map((row) => row.id);
}

function persistSessionOrder(muscleGroupId, orderedIds) {
  return sessionMutate(
    (session) => api(`/api/sessions/${session.id}/order`, {
      method: "PATCH",
      body: JSON.stringify({ muscle_group_id: muscleGroupId, ordered_ids: orderedIds }),
    }),
    T("toast.orderSaved"),
  );
}
function moveSessionRowToIndex(sessionExerciseId, targetIndex) {
  const session = state.session;
  if (!session || state.busy) return null;
  const item = session.exercises.find((row) => row.id === sessionExerciseId);
  if (!item) return null;
  const ids = sessionGroupIds(item.muscle_group_id);
  const from = ids.indexOf(sessionExerciseId);
  if (from === -1 || !Number.isInteger(targetIndex)) return null;
  if (targetIndex < 0 || targetIndex >= ids.length || targetIndex === from) return null;
  return persistSessionOrder(
    item.muscle_group_id,
    Draft.reorderedIds(ids, from, targetIndex),
  );
}

function moveSessionExercise(sessionExerciseId, delta) {
  const session = state.session;
  if (!session) return null;
  const item = session.exercises.find((row) => row.id === sessionExerciseId);
  if (!item) return null;
  const from = sessionGroupIds(item.muscle_group_id).indexOf(sessionExerciseId);
  if (from === -1) return null;
  return moveSessionRowToIndex(sessionExerciseId, from + Number(delta));
}

/* Reordering runs on Pointer Events, so one implementation serves a finger and
 * a mouse. It starts only from the handle (`touch-action: none` is on the handle
 * alone, so the card body keeps scrolling the page) and only a row of the same
 * muscle group is ever a drop target: another group's row gets no indicator and
 * its drop is refused before anything is written. */
const DRAG_ACTIVATION_PX = 6;

function startRowDrag(event) {
  if (state.drag) return;
  const handle = event.target.closest("[data-drag-handle]");
  if (!handle) return;
  /* Only the primary button drags a row; a right-click or a middle-click is not
   * a reorder. Touch and pen pointers carry `button === 0` on contact. */
  if (event.pointerType === "mouse" && event.button !== 0) return;
  const row = handle.closest(".exercise");
  if (!row) return;
  state.drag = {
    scope: handle.dataset.dragHandle,
    id: Number(handle.dataset.dragId),
    groupId: handle.dataset.dragGroup,
    index: Number(handle.dataset.dragIndex),
    pointerId: event.pointerId,
    /* The activation threshold keeps a tap on the handle from being read as a
     * drag: nothing is marked until the pointer has travelled far enough. */
    startX: event.clientX,
    startY: event.clientY,
    active: false,
    row,
    handle,
  };
  /* Capture routes every move and the release back to the handle itself, so a
   * fast finger that leaves the row mid-drag still ends the drag here. */
  try {
    handle.setPointerCapture(event.pointerId);
  } catch (error) {
    /* The pointer is already gone: this drag dies with the pointerdown. */
  }
}

/* Hit-testing, not `event.target`: pointer capture retargets every move to the
 * handle, so the row under the finger has to come from the document. */
function rowAtPoint(clientX, clientY) {
  const drag = state.drag;
  if (!drag) return null;
  const element = document.elementFromPoint(clientX, clientY);
  const row = element ? element.closest("[data-exercise-group]") : null;
  if (!row || row.dataset.exerciseGroup !== drag.groupId) return null;
  if (row.classList.contains("exercise--dragging")) return null;
  return row;
}

function clearDropIndicators() {
  $$(".exercise--ghost").forEach((row) => row.classList.remove("exercise--ghost"));
}

function overRowDrag(event) {
  const drag = state.drag;
  if (!drag || event.pointerId !== drag.pointerId) return;
  if (!drag.active) {
    const dx = event.clientX - drag.startX;
    const dy = event.clientY - drag.startY;
    if (Math.sqrt(dx * dx + dy * dy) < DRAG_ACTIVATION_PX) return;
    drag.active = true;
    if (drag.row && drag.row.isConnected) drag.row.classList.add("exercise--dragging");
  }
  event.preventDefault();
  /* Only a same-group row accepts the drop; every other target stays inert and
   * loses the indicator on the next move. */
  clearDropIndicators();
  const row = rowAtPoint(event.clientX, event.clientY);
  if (row) row.classList.add("exercise--ghost");
}

/* Commit on release, exactly like the old `drop` handler: the row under the
 * pointer decides the destination, and the whole group list is rebuilt through
 * the same `moveDraftRow` / `moveSessionRowToIndex` path as before. */
function dropRowDrag(event) {
  const drag = state.drag;
  if (!drag || event.pointerId !== drag.pointerId) return;
  const row = drag.active ? rowAtPoint(event.clientX, event.clientY) : null;
  const to = row ? Number(row.dataset.exerciseIndex) : null;
  const scope = drag.scope;
  const from = drag.index;
  const id = drag.id;
  const groupId = drag.groupId;
  endRowDrag();
  if (!row || !Number.isInteger(to) || to === from) return;
  if (scope === "draft") moveDraftRow(groupId, from, to);
  else moveSessionRowToIndex(id, to);
}

/* A cancelled pointer is not a drop: nothing was mutated optimistically, so
 * dropping the indicators restores the original order and no request is made. */
function cancelRowDrag(event) {
  const drag = state.drag;
  if (!drag) return;
  if (event && event.pointerId !== drag.pointerId) return;
  endRowDrag();
}

function endRowDrag() {
  const drag = state.drag;
  state.drag = null;
  if (drag && drag.handle && drag.handle.hasPointerCapture
    && drag.handle.hasPointerCapture(drag.pointerId)) {
    try {
      drag.handle.releasePointerCapture(drag.pointerId);
    } catch (error) {
      /* Already released by the browser. */
    }
  }
  $$(".exercise--dragging").forEach((row) => row.classList.remove("exercise--dragging"));
  clearDropIndicators();
}

async function saveMetrics(options = {}) {
  const session = state.session;
  if (!session) return false;
  const duration = valueOf("#session-duration");
  const calories = valueOf("#session-calories");
  const date = valueOf("#session-date");
  const weightRaw = valueOf("#session-weight");
  let weight = null;
  if (weightRaw !== "") {
    weight = Number(weightRaw);
    if (!Number.isFinite(weight) || weight <= 0 || weight > 999) {
      toast(T("toast.weightInvalid"), true);
      return false;
    }
  }
  const payload = {
    duration_minutes: duration === "" ? null : Number(duration),
    calories: calories === "" ? null : Number(calories),
    body_weight: weight,
  };
  if (date) payload.date = date;
  try {
    state.session = await api(`/api/sessions/${session.id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    renderSession();
    toast(options.message || T("toast.saved"));
    if (typeof options.onSaved === "function") options.onSaved();
    return true;
  } catch (err) {
    toast(T("toast.notSaved", { error: err.message }), true);
    return false;
  }
}

/* --------------------------------------------------------------- history */
/* The one metrics line the history card and the read-only history detail
 * share: duration, calories, exercise count, then the recorded weight, effort
 * rating and discomfort flag — unrecorded values are omitted exactly once. */
function historyMetricsTail(session) {
  const weight = session.body_weight == null ? "" : esc(T("history.weight", { value: Number(session.body_weight).toFixed(1) }));
  const feel = session.feel_rating == null ? "" : esc(T("history.feel", { value: feelLabel(session.feel_rating) }));
  const discomfort = session.discomfort === true ? esc(T("history.discomfort")) : "";
  return [
    session.duration_minutes == null ? "—" : esc(T("history.minutes", { value: session.duration_minutes })),
    session.calories == null ? "—" : esc(T("history.kcal", { value: session.calories })),
    esc(T("label.exercisesCount", { count: session.exercise_count })),
    weight,
    feel,
    discomfort,
  ].filter(Boolean).join(" · ");
}

function historyMetricsHtml(session) {
  return `${esc(I18n.templateDisplayName(LANG, session.day_name))} · ${historyMetricsTail(session)}`;
}

/* F11: a past session opens as a read-only detail inside the History tab. The
 * renderer is pure and built only from read-only helpers, so it can never carry
 * a write control: no add/remove/replace/move tools, no completion toggle, no
 * drag handle, no rest or workout timer, no coach, no debrief, no note editor,
 * no input and no photo. */
function historyExerciseHtml(item) {
  const noteText = I18n.exerciseNotes(LANG, item).trim();
  const steps = I18n.exerciseSteps(LANG, item);
  const panelId = `steps-history-${item.id}`;
  const status = item.completed
    ? `<span class="pill pill--good">${esc(T("history.done"))}</span>`
    : `<span class="pill pill--muted">${esc(T("history.notDone"))}</span>`;
  const setsLine = Array.isArray(item.sets) && item.sets.length
    ? `<p class="history-detail__sets">${esc(item.sets.map((set) => formatSetEntry(set, item)).join(" · "))}</p>`
    : "";
  const note = noteText
    ? `<div class="note-block note-block--session">
        <span class="note-block__title">${esc(T("session.noteMine"))}</span>
        <p class="note-block__text">${esc(noteText)}</p>
      </div>`
    : "";
  const stepsBlock = steps.length
    ? `<div class="exercise__steps">
        <button class="disclosure" type="button" data-steps-toggle
                aria-controls="${panelId}" aria-expanded="false">${T("btn.steps")}</button>
        <ol id="${panelId}" class="instructions__steps instructions__steps--compact" hidden>
          ${steps.map((step) => `<li class="instructions__step">${esc(step)}</li>`).join("")}
        </ol>
      </div>`
    : "";
  return `
    <div class="exercise${item.completed ? " exercise--done" : ""}">
      <div class="exercise__body">
        <div class="history-detail__head">
          <p class="exercise__name">${riskMarker(item, null)}${esc(displayName(item))}</p>
          <span class="history-detail__status">${status}</span>
        </div>
        ${nameEnLine(item)}
        <div class="exercise__meta">${sessionRowMeta(item)}</div>
        ${setsLine}
        ${note}
        ${stepsBlock}
      </div>
    </div>`;
}

function historyDetailHtml(session) {
  const day = I18n.templateDisplayName(LANG, session.day_name);
  const groups = new Map();
  (Array.isArray(session.exercises) ? session.exercises : []).forEach((item) => {
    if (!groups.has(item.muscle_group_id)) {
      groups.set(item.muscle_group_id, {
        id: item.muscle_group_id,
        name: groupDisplayName(item),
        items: [],
      });
    }
    groups.get(item.muscle_group_id).items.push(item);
  });
  const statusPill = session.complete
    ? `<span class="pill pill--good">${esc(T("session.complete"))}</span>`
    : `<span class="pill pill--muted">${esc(`${session.completed_count}/${session.exercise_count}`)}</span>`;
  const userNote = session.user_notes
    ? `<p class="history-item__note">${esc(session.user_notes)}</p>`
    : "";
  const groupHtml = Array.from(groups.values())
    .map((group) => `
      <section class="group">
        <div class="group__head">
          <h3>${esc(group.name)}</h3>
        </div>
        ${group.items.map((item) => historyExerciseHtml(item)).join("")}
      </section>`)
    .join("");
  return `
    <article class="card history-detail" aria-label="${esc(T("history.detailAria"))}">
      <div class="history-detail__head">
        <h2>${esc(session.date)}</h2>
        ${statusPill}
      </div>
      <p class="muted">${esc(T("session.completedProgress", {
        day,
        done: session.completed_count,
        total: session.exercise_count,
      }))}</p>
      <p class="history-item__metrics">${historyMetricsTail(session)}</p>
      ${userNote}
    </article>${groupHtml}`;
}

function renderHistoryDetail() {
  const output = $("#history-detail");
  if (!output) return;
  const session = state.historyDetail;
  output.innerHTML = session ? historyDetailHtml(session) : "";
}

/* --------------------------------------------------- history period digest */
/* #36: every visual is inline SVG / CSS built from the deterministic
 * `GET /api/history/digest` payload; no chart library, no CDN. The digest is
 * collapsed on History entry and only fetched on an explicit tap. */
const DIGEST_WINDOWS = [14, 30, 90];
let historyDigestSeq = 0;
let historyDigestAiSeq = 0;

function digestNum(value, digits = 1) {
  const num = Number(value);
  if (!Number.isFinite(num)) return "—";
  const fixed = num.toFixed(digits);
  if (fixed.indexOf(".") === -1) return fixed;
  return fixed.replace(/0+$/, "").replace(/\.$/, "");
}

function digestSigned(value, digits = 1) {
  const num = Number(value);
  const text = digestNum(num, digits);
  return num > 0 ? `+${text}` : text;
}

function digestFormatVolume(kg) {
  const num = Number(kg);
  if (!Number.isFinite(num)) return "—";
  if (num >= 1000) return `${(num / 1000).toFixed(1)} ${T("digest.unit.ton")}`;
  return `${Math.round(num)} ${T("digest.unit.kg")}`;
}

function digestDateLabel(iso) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
  if (!match) return String(iso || "");
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (month < 1 || month > 12) return String(iso);
  const name = T(`month.${month}`);
  return LANG === "uk" ? `${day} ${name}` : `${name} ${day}`;
}

function digestSparkline(values, { tone, fillTone, dotTone, withMean }) {
  const width = 310;
  const height = 56;
  const padX = 8;
  const padY = 8;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const coords = values.map((value, index) => ({
    x: padX + (index / (values.length - 1)) * (width - padX * 2),
    y: padY + (1 - (value - min) / span) * (height - padY * 2),
  }));
  const line = coords
    .map((point, index) => `${index === 0 ? "M" : "L"}${point.x.toFixed(1)} ${point.y.toFixed(1)}`)
    .join(" ");
  const first = coords[0];
  const last = coords[coords.length - 1];
  const area = `${line} L${last.x.toFixed(1)} ${height - 2} L${first.x.toFixed(1)} ${height - 2} Z`;
  let meanLine = "";
  if (withMean) {
    const mean = values.reduce((sum, value) => sum + value, 0) / values.length;
    const meanY = padY + (1 - (mean - min) / span) * (height - padY * 2);
    meanLine = `<line class="digest-stroke--muted" x1="${padX}" y1="${meanY.toFixed(1)}" x2="${width - padX}" y2="${meanY.toFixed(1)}" stroke-width="1" stroke-dasharray="3 3"></line>`;
  }
  return `<svg class="digest-chart digest-chart--spark" viewBox="0 0 ${width} ${height}" aria-hidden="true" focusable="false">
    ${meanLine}
    <path class="${fillTone}" d="${area}"></path>
    <path class="${tone}" d="${line}" fill="none" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"></path>
    <circle class="digest-dot-start ${tone}" cx="${first.x.toFixed(1)}" cy="${first.y.toFixed(1)}" r="3.2" stroke-width="2"></circle>
    <circle class="${dotTone}" cx="${last.x.toFixed(1)}" cy="${last.y.toFixed(1)}" r="3.8"></circle>
  </svg>`;
}

function digestControlsHtml() {
  const digest = state.historyDigest;
  const windows = DIGEST_WINDOWS.map((days) => {
    const active = digest.days === days;
    return `<button class="chip history-digest__window${active ? " chip--on" : ""}" type="button" data-digest-days="${days}" aria-pressed="${active ? "true" : "false"}">${esc(T("digest.days", { days }))}</button>`;
  }).join("");
  const label = digest.open ? T("digest.hide") : T("digest.show");
  const aria = digest.open ? T("digest.hideAria") : T("digest.showAria");
  return `<div class="history-digest__windows" role="group" aria-label="${esc(T("digest.windowGroup"))}">${windows}</div>
    <button class="chip history-digest__action${digest.open ? " chip--on" : ""}" type="button" data-digest-action aria-expanded="${digest.open ? "true" : "false"}" aria-controls="history-digest-body" aria-label="${esc(aria)}">${esc(label)}</button>`;
}

function digestCadenceHtml(data) {
  const weeks = data.weekly_cadence || [];
  let chart = "";
  if (weeks.length) {
    const maxCount = Math.max(...weeks.map((week) => Number(week.sessions_count) || 0), 3);
    const gap = weeks.length > 8 ? 3 : 5;
    const barWidth = Math.max(5, Math.floor((140 - gap * (weeks.length - 1)) / weeks.length));
    const totalWidth = weeks.length * barWidth + (weeks.length - 1) * gap;
    const startX = Math.floor((140 - totalWidth) / 2);
    const bars = weeks.map((week, index) => {
      const count = Number(week.sessions_count) || 0;
      const completed = Number(week.completed_sessions_count) || 0;
      const height = count === 0 ? 3 : Math.max(6, Math.round((count / maxCount) * 34));
      const x = startX + index * (barWidth + gap);
      const y = 40 - height;
      const tone = count === 0
        ? "digest-shape--muted"
        : completed === count
          ? "digest-shape--good"
          : "digest-shape--accent";
      return `<rect class="${tone}" x="${x}" y="${y}" width="${barWidth}" height="${height}" rx="${Math.min(3, barWidth / 2)}"></rect>`;
    }).join("");
    chart = `<svg class="digest-chart digest-chart--cadence" viewBox="0 0 140 40" aria-hidden="true" focusable="false">
      <line class="digest-stroke--muted" x1="0" y1="39" x2="140" y2="39" stroke-width="1"></line>
      ${bars}
    </svg>`;
  }
  const sub = [
    T("digest.tile.completed", { completed: data.completed_sessions_count, sessions: data.session_count }),
    data.avg_gap_days == null ? "" : T("digest.tile.gap", { gap: digestNum(data.avg_gap_days, 1) }),
  ].filter(Boolean).join(" · ");
  return `<section class="digest-tile digest-tile--sessions">
    <div>
      <div class="digest-tile__label"><span>${esc(T("digest.tile.sessions"))}</span><span class="meta-badge digest-badge--accent">${esc(T("digest.tile.perWeek", { value: digestNum(data.sessions_per_week, 1) }))}</span></div>
      <div class="digest-tile__value">${esc(String(data.session_count))}</div>
    </div>
    ${chart}
    <div class="digest-tile__sub">${esc(sub)}</div>
  </section>`;
}

function digestCompletionHtml(data) {
  if (data.completion_rate == null) return "";
  const rate = Number(data.completion_rate);
  const clamped = Math.max(0, Math.min(100, rate));
  const tone = rate >= 85 ? "digest-stroke--good" : rate >= 65 ? "digest-stroke--accent" : "digest-stroke--warn";
  const radius = 42;
  const cx = 56;
  const cy = 54;
  const circumference = Math.PI * radius;
  const dash = (clamped / 100) * circumference;
  const arcPath = `M ${cx - radius} ${cy} A ${radius} ${radius} 0 0 1 ${cx + radius} ${cy}`;
  return `<section class="digest-tile digest-tile--completion">
    <div class="digest-tile__label"><span>${esc(T("digest.tile.completion"))}</span></div>
    <svg class="digest-arc-gauge" viewBox="0 0 112 62" aria-hidden="true" focusable="false">
      <path class="digest-stroke--track" d="${arcPath}" fill="none" stroke-width="9" stroke-linecap="round"></path>
      <path class="${tone}" d="${arcPath}" fill="none" stroke-width="9" stroke-linecap="round" stroke-dasharray="${dash.toFixed(1)} ${circumference.toFixed(1)}"></path>
      <text class="digest-arc-gauge__text" x="${cx}" y="${cy - 6}" text-anchor="middle">${Math.round(rate)}%</text>
    </svg>
    <div class="digest-tile__sub" style="text-align: center;">${esc(T("digest.tile.exercises", { done: data.completed_exercises, total: data.total_exercises }))}</div>
  </section>`;
}

function digestHeroHtml(data) {
  const sessions = digestCadenceHtml(data);
  const completion = digestCompletionHtml(data);
  if (!completion) return sessions;
  return `<div class="digest-hero">${sessions}${completion}</div>`;
}

function digestVolumeHtml(data) {
  const sets = data.sets || {};
  const points = sets.volume_points || [];
  if (!points.length) return "";
  const values = points.map((point) => Number(point.volume_kg));
  const total = digestFormatVolume(sets.total_volume_kg);
  const completedSets = sets.completed_sets == null ? 0 : Number(sets.completed_sets);
  const setsText = T("digest.volume.sets", { count: completedSets });
  const multi = values.length >= 2;
  const first = values[0];
  const last = values[values.length - 1];
  const pct = multi && first > 0 ? Math.round(((last - first) / first) * 100) : 0;
  const deltaTone = pct >= 0 ? "digest-badge--good" : "digest-badge--warn";
  const deltaBadge = multi
    ? `<span class="meta-badge ${deltaTone}">${esc(T("digest.volume.delta", { value: `${pct > 0 ? "+" : ""}${pct}` }))}</span>`
    : "";
  const spark = multi
    ? digestSparkline(values, {
        tone: pct >= 0 ? "digest-stroke--accent" : "digest-stroke--warn",
        fillTone: pct >= 0 ? "digest-area--accent" : "digest-area--warn",
        dotTone: pct >= 0 ? "digest-shape--accent" : "digest-shape--warn",
        withMean: true,
      })
    : "";
  const avgValue = values.reduce((sum, value) => sum + value, 0) / values.length;
  const foot = multi
    ? `<div class="digest-chart-foot">
      <span>${esc(digestFormatVolume(first))} → ${esc(digestFormatVolume(last))}</span>
      <span>${esc(T("digest.volume.avg", { value: digestFormatVolume(avgValue) }))} · ${esc(setsText)}</span>
    </div>`
    : `<div class="digest-chart-foot"><span>${esc(setsText)}</span></div>`;
  return `<section class="digest-chart-card digest-chart-card--volume">
    <div class="digest-chart-head">
      <span class="digest-chart-title">${esc(T("digest.volume.title"))}</span>
      <span class="digest-chart-stat"><span class="digest-chart-big">${esc(total)}</span>${deltaBadge}</span>
    </div>
    ${spark}
    ${foot}
  </section>`;
}

function digestWeightHtml(data) {
  const weight = data.body_weight || {};
  const points = weight.points || [];
  if (!points.length) return "";
  const values = points.map((point) => Number(point.body_weight));
  const lastValue = digestNum(values[values.length - 1], 1);
  if (points.length === 1) {
    return `<section class="digest-chart-card digest-chart-card--weight">
      <div class="digest-chart-head">
        <span class="digest-chart-title">${esc(T("digest.weight.title"))}</span>
        <span class="digest-chart-stat"><span class="digest-chart-big">${esc(T("digest.weight.value", { value: lastValue }))}</span></span>
      </div>
      <div class="digest-chart-foot"><span>${esc(T("digest.weight.latest"))}</span></div>
    </section>`;
  }
  const firstValue = digestNum(values[0], 1);
  const delta = weight.delta;
  const deltaBadge = delta == null
    ? ""
    : `<span class="meta-badge digest-badge--good">${esc(T("digest.weight.delta", { value: digestSigned(delta, 1) }))}</span>`;
  const entries = weight.entries_count == null ? points.length : weight.entries_count;
  return `<section class="digest-chart-card digest-chart-card--weight">
    <div class="digest-chart-head">
      <span class="digest-chart-title">${esc(T("digest.weight.title"))}</span>
      <span class="digest-chart-stat"><span class="digest-chart-big">${esc(T("digest.weight.value", { value: lastValue }))}</span>${deltaBadge}</span>
    </div>
    ${digestSparkline(values, {
      tone: "digest-stroke--good",
      fillTone: "digest-area--good",
      dotTone: "digest-shape--good",
      withMean: false,
    })}
    <div class="digest-chart-foot">
      <span>${esc(T("digest.weight.value", { value: `${firstValue} → ${lastValue}` }))}</span>
      <span>${esc(T("digest.weight.entries", { count: entries }))}</span>
    </div>
  </section>`;
}

function digestStripHtml(data) {
  const parts = [];
  if (data.avg_duration_minutes != null) {
    parts.push(`<span>${esc(T("digest.duration", { value: digestNum(data.avg_duration_minutes, 0) }))}</span>`);
  }
  if (data.avg_calories != null) {
    parts.push(`<span>${esc(T("digest.calories", { value: digestNum(data.avg_calories, 0) }))}</span>`);
  }
  if (!parts.length) return "";
  return `<div class="digest-strip">${parts.join("")}</div>`;
}

function digestEffortHtml(data) {
  const feedback = data.feedback || {};
  if (!feedback.rated_count) return "";
  const distribution = feedback.distribution || {};
  const tones = {
    "1": "digest-surface--good",
    "2": "digest-surface--accent",
    "3": "digest-surface--warn",
    "4": "digest-surface--danger",
  };
  const total = Number(feedback.rated_count);
  const ratings = ["1", "2", "3", "4"];
  const segments = ratings.map((rating) => {
    const count = Number(distribution[rating] || 0);
    if (!count) return "";
    const width = ((count / total) * 100).toFixed(1);
    return `<span class="digest-spectrum__seg ${tones[rating]}" style="width:${width}%"></span>`;
  }).join("");
  const legend = ratings.map((rating) => {
    const count = Number(distribution[rating] || 0);
    if (!count) return "";
    return `<span class="digest-legend__item"><span class="digest-dot ${tones[rating]}"></span>${esc(T(`digest.effort.${rating}`))} ${count}</span>`;
  }).join("");
  const average = feedback.avg_feel_rating == null ? "—" : digestNum(feedback.avg_feel_rating, 1);
  const discomfort = Number(feedback.discomfort_count || 0);
  const danger = discomfort > 2 ? " digest-section__meta--danger" : "";
  const tag = discomfort > 0
    ? `<span class="digest-section__tag digest-section__tag--warn">${esc(T("digest.effort.discomfort", { count: discomfort }))}</span>`
    : `<span class="digest-section__tag">${esc(T("digest.effort.noDiscomfort"))}</span>`;
  return `<section class="digest-section digest-section--effort">
    <div class="digest-section__head">
      <p class="digest-section__title">${esc(T("digest.effort.title"))}</p>
      <span class="digest-section__meta${danger}">${esc(T("digest.effort.avg", { value: average }))} · ${tag}</span>
    </div>
    <div class="digest-spectrum">${segments}</div>
    <div class="digest-legend">${legend}</div>
  </section>`;
}

function digestBalanceHtml(data) {
  const balance = data.muscle_balance;
  const coverage = data.muscle_group_coverage || [];
  if (!balance && !coverage.length) return "";
  const segPart = (value, tone) => {
    const pct = Number(value || 0);
    if (pct <= 0) return "";
    return `<span class="digest-balance__seg ${tone}" style="width:${digestNum(pct, 2)}%"></span>`;
  };
  const bar = balance ? `<div class="digest-balance">
      ${segPart(balance.upper_pct, "digest-surface--accent")}
      ${segPart(balance.lower_pct, "digest-surface--good")}
      ${segPart(balance.core_pct, "digest-surface--violet")}
    </div>
    <div class="digest-legend">
      <span class="digest-legend__item"><span class="digest-dot digest-surface--accent"></span>${esc(T("digest.balance.upper"))} ${Number(balance.upper_pct)}%</span>
      <span class="digest-legend__item"><span class="digest-dot digest-surface--good"></span>${esc(T("digest.balance.lower"))} ${Number(balance.lower_pct)}%</span>
      <span class="digest-legend__item"><span class="digest-dot digest-surface--violet"></span>${esc(T("digest.balance.core"))} ${Number(balance.core_pct)}%</span>
    </div>` : "";
  const maxSessions = Math.max(1, ...coverage.map((item) => Number(item.sessions_count) || 0));
  const rows = coverage.map((item) => {
    const meta = item.sets_completed != null
      ? T("digest.groups.sets", { sessions: item.sessions_count, sets: item.sets_completed })
      : T("digest.groups.exercises", { sessions: item.sessions_count, exercises: item.exercises_completed });
    const width = Math.round((Number(item.sessions_count) / maxSessions) * 100);
    return `<div class="digest-bar-row">
      <span class="digest-bar-name">${esc(item.muscle_group_name)}</span>
      <span class="digest-bar-val">${esc(meta)}</span>
      <div class="digest-track"><div class="digest-fill digest-fill--good" style="width:${width}%"></div></div>
    </div>`;
  }).join("");
  return `<section class="digest-section digest-section--balance">
    <p class="digest-section__title">${esc(T("digest.balance.title"))}</p>
    ${bar}
    ${rows}
  </section>`;
}

function digestBreakdownHtml(data) {
  const items = data.workout_breakdown || [];
  if (!items.length) return "";
  const max = Math.max(1, ...items.map((item) => Number(item.count) || 0));
  const rows = items.map((item) => {
    const width = Math.round((Number(item.count) / max) * 100);
    return `<div class="digest-bar-row">
      <span class="digest-bar-name">${esc(item.label)}</span>
      <span class="digest-bar-val">${esc(T("digest.breakdown.count", { count: Number(item.count) }))}</span>
      <div class="digest-track"><div class="digest-fill" style="width:${width}%"></div></div>
    </div>`;
  }).join("");
  return `<section class="digest-section digest-section--split">
    <p class="digest-section__title">${esc(T("digest.breakdown.title"))}</p>
    ${rows}
  </section>`;
}

function digestProgressHtml(data) {
  const items = data.top_weight_progress || [];
  if (!items.length) return "";
  const rows = items.map((item) => {
    const seconds = item.measure === "seconds";
    const digits = seconds ? 0 : 1;
    const unit = T(seconds ? "digest.unit.sec" : "digest.unit.kg");
    const range = T("digest.progress.range", {
      from: `${digestNum(item.first_max, digits)} ${unit}`,
      to: `${digestNum(item.latest_max, digits)} ${unit}`,
    });
    const delta = T("digest.progress.delta", {
      value: digestSigned(item.delta, digits),
      unit,
    });
    return `<div class="digest-pr-row">
      <span class="digest-pr-name">${esc(item.name)}</span>
      <span class="digest-pr-val">${esc(range)} <span class="digest-pr-delta">${esc(delta)}</span></span>
    </div>`;
  }).join("");
  return `<section class="digest-section digest-section--progress">
    <p class="digest-section__title">${esc(T("digest.progress.title"))}</p>
    ${rows}
  </section>`;
}

function digestSkippedHtml(data) {
  const row = (items, nameOf) => {
    const list = (items || []).filter((item) => item && item.skipped > 0);
    if (!list.length) return "";
    const badges = list.map((item) => `<span class="meta-badge digest-badge--warn">${esc(T("digest.skipped.item", { name: nameOf(item) || item.muscle_group_name, count: item.skipped }))}</span>`).join("");
    return `<div class="digest-badges">${badges}</div>`;
  };
  const groups = row(data.most_skipped_groups, (item) => item.muscle_group_name || item.exercise_name || item.name);
  const exercises = row(data.most_skipped_exercises, (item) => item.name || item.exercise_name);
  if (!groups && !exercises) return "";
  return `<section class="digest-section digest-section--skipped">
    <p class="digest-section__title">${esc(T("digest.skipped.title"))}</p>
    ${groups}
    ${exercises}
  </section>`;
}

function digestDetailsHtml(data) {
  const blocks = [];
  if (data.compound_share_pct != null) {
    const compound = Math.round(Number(data.compound_share_pct));
    const isolation = 100 - compound;
    blocks.push(`<div class="digest-details__item">
      <div class="digest-balance digest-balance--thin">
        <span class="digest-balance__seg digest-surface--accent" style="width:${compound}%"></span>
        <span class="digest-balance__seg digest-surface--violet" style="width:${isolation}%"></span>
      </div>
      <div class="digest-legend">
        <span class="digest-legend__item"><span class="digest-dot digest-surface--accent"></span>${esc(T("digest.details.compound"))} ${compound}%</span>
        <span class="digest-legend__item"><span class="digest-dot digest-surface--violet"></span>${esc(T("digest.details.isolation"))} ${isolation}%</span>
      </div>
    </div>`);
  }
  const badges = [];
  if (data.unique_exercises_count != null) {
    badges.push(`<span class="meta-badge">${esc(T("digest.details.unique", { count: Number(data.unique_exercises_count) }))}</span>`);
  }
  if (data.avg_same_template_repeats != null) {
    badges.push(`<span class="meta-badge">${esc(T("digest.details.repeats", { value: digestNum(data.avg_same_template_repeats, 1) }))}</span>`);
  }
  (data.restrictions_sessions || []).forEach((item) => {
    badges.push(`<span class="meta-badge digest-badge--warn">${esc(T("digest.details.restriction", { label: item.label, count: item.sessions_count }))}</span>`);
  });
  if (data.settings) {
    (data.settings.active_restrictions || []).forEach((zone) => {
      badges.push(`<span class="meta-badge">${esc(ZONE_LABELS[zone] || zone)}</span>`);
    });
  }
  const badgeRow = badges.length ? `<div class="digest-badges">${badges.join("")}</div>` : "";
  let settingsLine = "";
  if (data.settings) {
    const settings = data.settings;
    settingsLine = `<p class="digest-settings-line">${esc(T("digest.settings.line", {
      count: settings.per_group_count,
      compound: settings.compound_min,
      rotation: settings.rotation_window,
      repeats: settings.allowed_repeats,
      level: levelLabel(settings.max_level),
    }))}</p>`;
  }
  return `<section class="digest-section digest-section--details">
    <button class="digest-disclosure" type="button" data-digest-details aria-expanded="false" aria-controls="history-digest-details">${esc(T("digest.details.title"))}</button>
    <div id="history-digest-details" class="digest-details" hidden>
      ${blocks.join("")}
      ${badgeRow}
      ${settingsLine}
    </div>
  </section>`;
}

function digestAiHtml(data) {
  if (!state.ai.enabled || data.session_count === 0) return "";
  const digest = state.historyDigest;
  if (digest.aiSummary && digest.aiSummary.trim()) {
    const bullets = digest.aiSummary.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
    return `<div class="digest-ai-box">
      <div class="digest-chart-head">
        <h3 class="digest-ai-box__title">✨ ${esc(T("digest.ai.title"))}</h3>
        <span class="pill">${esc(T("digest.ai.pill"))}</span>
      </div>
      <p class="digest-ai-box__hint">${esc(T("digest.ai.hint"))}</p>
      <ul class="digest-ai-bullets">${bullets.map((item) => `<li>${esc(item)}</li>`).join("")}</ul>
    </div>`;
  }
  const label = digest.aiLoading ? T("digest.ai.loading") : T("digest.ai.label");
  const disabled = digest.aiLoading ? " disabled" : "";
  const busy = digest.aiLoading ? ' aria-busy="true"' : "";
  return `<button class="btn btn--block" type="button" data-digest-ai aria-label="${esc(T("digest.ai.aria"))}"${disabled}${busy}>${esc(label)}</button>`;
}

function digestBodyHtml() {
  const digest = state.historyDigest;
  if (digest.loading) return `<p class="muted">${esc(T("digest.loading"))}</p>`;
  if (digest.error) return `<p class="muted">${esc(T("digest.loadFailed", { error: digest.error }))}</p>`;
  const data = digest.data;
  if (!data) return `<p class="muted">${esc(T("digest.loading"))}</p>`;
  if (data.session_count === 0) {
    return `<div class="digest-empty">${esc(T("digest.empty", { days: data.period_days || digest.days }))}</div>`;
  }
  return [
    digestHeroHtml(data),
    digestVolumeHtml(data),
    digestWeightHtml(data),
    digestStripHtml(data),
    digestEffortHtml(data),
    digestBalanceHtml(data),
    digestBreakdownHtml(data),
    digestProgressHtml(data),
    digestSkippedHtml(data),
    digestDetailsHtml(data),
    digestAiHtml(data),
  ].filter(Boolean).join("");
}

function renderHistoryDigest() {
  const digest = state.historyDigest;
  const card = $("#history-digest");
  if (!card) return;
  const title = $("#history-digest-title");
  if (title) title.textContent = T("digest.title");
  const range = $("#history-digest-range");
  if (range) {
    if (digest.data && digest.data.date_from && digest.data.date_to) {
      range.textContent = T("digest.range", {
        from: digestDateLabel(digest.data.date_from),
        to: digestDateLabel(digest.data.date_to),
      });
      range.hidden = false;
    } else {
      range.textContent = "";
      range.hidden = true;
    }
  }
  const windowPill = $("#history-digest-window");
  if (windowPill) windowPill.textContent = T("digest.daysPill", { days: digest.days });
  const controls = $("#history-digest-controls");
  if (controls) controls.innerHTML = digestControlsHtml();
  const body = $("#history-digest-body");
  if (!body) return;
  body.hidden = !digest.open;
  body.innerHTML = digest.open ? digestBodyHtml() : "";
}

async function loadHistoryDigest() {
  const digest = state.historyDigest;
  if (!digest.open) {
    renderHistoryDigest();
    return;
  }
  const seq = ++historyDigestSeq;
  digest.loading = true;
  digest.error = "";
  renderHistoryDigest();
  try {
    const data = await api(`/api/history/digest?days=${encodeURIComponent(digest.days)}`);
    if (seq !== historyDigestSeq) return;
    digest.data = data;
    digest.loading = false;
    renderHistoryDigest();
  } catch (err) {
    if (seq !== historyDigestSeq) return;
    digest.data = null;
    digest.loading = false;
    digest.error = err && err.message ? err.message : String(err);
    renderHistoryDigest();
  }
}

async function toggleHistoryDigest() {
  const digest = state.historyDigest;
  digest.open = !digest.open;
  if (digest.open && !digest.data && !digest.loading) {
    await loadHistoryDigest();
  } else {
    renderHistoryDigest();
  }
}

async function selectHistoryDigestDays(days) {
  if (DIGEST_WINDOWS.indexOf(days) === -1) return;
  const digest = state.historyDigest;
  digest.days = days;
  digest.open = true;
  digest.data = null;
  digest.error = "";
  digest.aiSummary = "";
  digest.aiError = "";
  digest.aiLoading = false;
  historyDigestAiSeq += 1;
  await loadHistoryDigest();
}

function invalidateHistoryDigest() {
  const digest = state.historyDigest;
  digest.data = null;
  digest.error = "";
  digest.aiSummary = "";
  digest.aiError = "";
  digest.aiLoading = false;
  digest.loading = false;
  historyDigestSeq += 1;
  historyDigestAiSeq += 1;
  renderHistoryDigest();
}

async function refreshHistoryDigest() {
  if (state.historyDigest.open) await loadHistoryDigest();
  else renderHistoryDigest();
}

async function requestHistoryDigestAi() {
  const digest = state.historyDigest;
  if (!state.ai.enabled || !digest.data || digest.data.session_count === 0 || digest.aiLoading) return;
  const seq = ++historyDigestAiSeq;
  digest.aiLoading = true;
  digest.aiError = "";
  renderHistoryDigest();
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), 60000) : null;
  try {
    const result = await api("/api/ai/history-digest", {
      method: "POST",
      body: JSON.stringify({ days: digest.days }),
      ...(controller ? { signal: controller.signal } : {}),
    });
    if (timer) clearTimeout(timer);
    if (seq !== historyDigestAiSeq) return;
    digest.aiLoading = false;
    digest.aiSummary = result && typeof result.summary === "string" ? result.summary : "";
    renderHistoryDigest();
  } catch (err) {
    if (timer) clearTimeout(timer);
    if (seq !== historyDigestAiSeq) return;
    digest.aiLoading = false;
    digest.aiError = err && err.message ? err.message : String(err);
    renderHistoryDigest();
    toast(T("digest.ai.error"), true);
  }
}

function toggleDigestDetails(button) {
  const panel = document.getElementById(button.getAttribute("aria-controls"));
  if (!panel) return;
  const opening = panel.hidden;
  panel.hidden = !opening;
  button.setAttribute("aria-expanded", String(opening));
  button.textContent = T(opening ? "digest.details.hide" : "digest.details.title");
}

function handleHistoryDigestClick(event) {
  const target = event.target;
  if (!target || typeof target.closest !== "function") return;
  const aiButton = target.closest("[data-digest-ai]");
  if (aiButton) {
    requestHistoryDigestAi().catch(() => toast(T("digest.ai.error"), true));
    return;
  }
  const actionButton = target.closest("[data-digest-action]");
  if (actionButton) {
    toggleHistoryDigest().catch((err) => toast(T("digest.loadFailed", { error: err.message }), true));
    return;
  }
  const windowButton = target.closest("[data-digest-days]");
  if (windowButton) {
    selectHistoryDigestDays(Number(windowButton.dataset.digestDays))
      .catch((err) => toast(T("digest.loadFailed", { error: err.message }), true));
    return;
  }
  const detailsButton = target.closest("[data-digest-details]");
  if (detailsButton) toggleDigestDetails(detailsButton);
}

async function loadHistory() {
  const output = $("#history-output");
  if (!output) return;
  output.innerHTML = `<div class="empty">${esc(T("label.loading"))}</div>`;
  try {
    const sessions = await api("/api/sessions?limit=50");
    if (!sessions.length) {
      output.innerHTML = `<div class="empty">${esc(T("history.empty"))}</div>`;
      return;
    }
    output.innerHTML = sessions
      .map((session) => `
        <article class="card history-item" data-open-session="${session.id}">
          <div class="history-item__row">
            <span class="history-item__date">${esc(session.date)}</span>
            <span class="history-item__actions">
              <span class="pill ${session.complete ? "pill--good" : "pill--muted"}">
                ${session.complete ? esc(T("session.complete")) : `${session.completed_count}/${session.exercise_count}`}
              </span>
              <button class="btn btn--ghost btn--small" type="button"
                data-repeat-session="${session.id}"
                aria-label="${esc(T("history.repeatAria", { date: session.date }))}">${esc(T("btn.repeat"))}</button>
              <button class="btn btn--danger btn--small" type="button"
                data-delete-session="${session.id}"
                aria-label="${esc(T("history.deleteAria", { date: session.date }))}">${esc(T("btn.delete"))}</button>
            </span>
          </div>
          <div class="history-item__metrics">${historyMetricsHtml(session)}</div>
          ${session.user_notes ? `<p class="history-item__note">${esc(session.user_notes)}</p>` : ""}
          <ul class="history-item__exercises">
            ${session.exercises.map((exercise) => `<li>${riskMarker(exercise, null)}${esc(displayName(exercise))}${nameEnLine(exercise)}</li>`).join("")}
          </ul>
        </article>`)
      .join("");
  } catch (err) {
    output.innerHTML = `<div class="empty">${esc(T("history.loadFailed", { error: err.message }))}</div>`;
  }
}

async function refreshHistory() {
  invalidateHistoryDigest();
  await loadHistory();
  await refreshHistoryDigest();
}

async function deleteSession(sessionId) {
  const confirmed = window.confirm(T("history.deleteConfirm"));
  if (!confirmed) return;
  try {
    await api(`/api/sessions/${sessionId}`, { method: "DELETE" });
    /* The stored elapsed-time entry belongs to this session only. */
    removeWorkoutTimer(sessionId);
    if (Number(localStorage.getItem(SESSION_KEY)) === sessionId) {
      localStorage.removeItem(SESSION_KEY);
      state.session = null;
      state.sessionError = null;
      state.workoutTimer = null;
      state.workoutSaved = false;
      stopRestTimer();
      renderSession();
    }
    toast(T("toast.sessionDeleted"));
    invalidateHistoryDigest();
    await loadHistory();
    await refreshHistoryDigest();
    /* The hint names the newest session — which may be the one just deleted. */
    loadLastSessionHint();
  } catch (err) {
    toast(T("toast.notDeleted", { error: err.message }), true);
  }
}

async function openSession(sessionId) {
  localStorage.setItem(SESSION_KEY, String(sessionId));
  /* Switching sessions stops a running rest cleanly instead of carrying it
   * over; the workout timer restores that session's own stored state. */
  stopRestTimer();
  state.sessionError = null;
  state.session = await api(`/api/sessions/${sessionId}`);
  restoreWorkoutTimer(state.session);
  state.feedback.discomfortTouched = false;
  state.feedback.notesDirty = false;
  state.feedback.notesComposing = false;
  renderSession();
  showView("session");
}

/* Opening a past session from History is read-only: one GET, its own
 * `state.historyDetail` copy, the detail view inside the History tab. It never
 * calls `openSession()`, reads or writes `SESSION_KEY` / any localStorage key,
 * assigns `state.session`, touches the timers or calls `renderSession()`. A
 * failure toasts and leaves the list exactly as it was. */
async function openHistoryDetail(sessionId) {
  let session;
  try {
    session = await api(`/api/sessions/${sessionId}`);
  } catch (err) {
    toast(T("toast.sessionOpenFailed", { error: err.message }), true);
    return;
  }
  state.historyDetail = session;
  renderHistoryDetail();
  showView("history-detail");
}

function closeHistoryDetail() {
  state.historyDetail = null;
  showView("history");
}

/* ---------------------------------------------------------------- catalog */
/* Fourth tab: the whole active library, filtered on the server. Cards reuse the
 * draft row conventions (⚠ marker, English caption, photo pair) and open a
 * separate detail screen instead of expanding in place. */
function catalogCard(exercise) {
  const meta = [
    exercise.type ? metaBadge("type", typeLabel(exercise.type), exercise.type) : "",
    exercise.equipment ? metaBadge("equipment", equipmentLabel(exercise.equipment), exercise.equipment) : "",
    exercise.level ? metaBadge("level", levelLabel(exercise.level), exercise.level) : "",
  ]
    .filter(Boolean)
    .join("");
  /* Retired rows are only in the list while "Show disabled" is on — pressed
   * means the list holds only the hidden rows: the pill and the muted card
   * are the only visual difference, so restoring stays easy to find. */
  const inactive = exercise.active === false;
  const title = displayName(exercise);
  return `
    <article class="catalog-card${inactive ? " catalog-card--inactive" : ""}" data-catalog-id="${exercise.id}">
      ${inactive ? `<span class="pill pill--muted catalog-card__state">${esc(T("catalog.inactiveBadge"))}</span>` : ""}
      <button class="catalog-card__open" type="button" data-open-exercise="${exercise.id}"
              aria-label="${esc(T("catalog.openAria", { name: title }))}">
        <span class="exercise__name">${catalogRiskMarker(exercise)}${esc(title)}</span>
        ${nameEnLine(exercise)}
        <span class="catalog-card__meta">${meta}</span>
      </button>
      ${photoControls(exercise, `photos-catalog-${exercise.id}`)}
    </article>`;
}

function renderCatalogFilters() {
  const container = $("#catalog-groups");
  if (!container) return;
  const chips = [{ id: "", name: T("catalog.all") }].concat(state.catalog.groups);
  container.innerHTML = chips
    .map((group) => {
      const active = state.catalog.filters.group === group.id;
      const label = group.id ? I18n.groupName(LANG, group) : group.name;
      return `
        <button class="chip${active ? " chip--on" : ""}" type="button"
                data-catalog-group="${esc(group.id)}" aria-pressed="${active}">${esc(label)}</button>`;
    })
    .join("");
  renderCatalogInactiveToggle();
}

/* "Show disabled": a pressed chip, not a second list — pressed means the list
 * holds only the hidden rows. Its state lives in `state.catalog.filters`, so a
 * filter change or a reload keeps it on until the user turns it off (or an
 * intent search resets the manual filters). */
function renderCatalogInactiveToggle() {
  const button = $("#catalog-inactive-toggle");
  if (!button) return;
  const on = state.catalog.filters.only_inactive === true;
  button.classList.toggle("chip--on", on);
  button.setAttribute("aria-pressed", String(on));
}

function renderCatalog() {
  const list = $("#catalog-list");
  if (!list) return;
  const empty = $("#catalog-empty");
  const count = $("#catalog-count");
  const pool = state.catalog.pool;
  list.innerHTML = pool.map(catalogCard).join("");
  if (empty) empty.hidden = pool.length > 0;
  if (count) count.textContent = pool.length ? T("label.exercisesCount", { count: pool.length }) : "";
  renderCatalogInactiveToggle();
}

async function loadCatalog() {
  const list = $("#catalog-list");
  if (!list) return;
  if (!state.catalog.groups.length) {
    try {
      state.catalog.groups = await api("/api/muscle-groups");
      renderCatalogFilters();
    } catch (err) {
      toast(T("toast.catalogGroupsFailed", { error: err.message }), true);
    }
  }
  if (!state.catalog.pool.length && !state.catalog.loading) {
    list.innerHTML = `<div class="empty">${esc(T("label.loading"))}</div>`;
  }
  state.catalog.loading = true;
  try {
    state.catalog.pool = await api(`/api/exercises${Draft.catalogQuery(state.catalog.filters)}`);
  } catch (err) {
    state.catalog.loading = false;
    list.innerHTML = `<div class="empty">${esc(T("catalog.loadFailed", { error: err.message }))}</div>`;
    return;
  }
  state.catalog.loading = false;
  renderCatalog();
}

async function applyCatalogFilters(patch) {
  exitCatalogIntent();
  Object.assign(state.catalog.filters, patch);
  renderCatalogFilters();
  await loadCatalog();
}

/* -------------------------------------------------------- catalog create */
/* "+ Add exercise" opens an inline panel, never a modal: a rejected write
 * leaves every typed value in place because the panel is only re-rendered when
 * the user opens or closes it. One line of "How to perform" is one step. */
function splitSteps(text) {
  return String(text || "")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

function optionList(labels, current) {
  return Object.entries(labels)
    .map(([value, label]) => {
      const selected = value === current ? " selected" : "";
      return `<option value="${esc(value)}"${selected}>${esc(label)}</option>`;
    })
    .join("");
}

/* ------------------------------------------------ custom photo upload (#119) */
/* Shared by both catalog forms: decode the chosen file in the browser, scale
 * to 560 px with the backend's even proportional height rule, encode WebP (or
 * JPEG when the engine ignores the request, e.g. iOS Safari) and hand the API
 * bare base64. The server still validates and re-encodes every frame. */
function photoTargetSize(width, height) {
  const w = Number(width) || 0;
  const h = Number(height) || 0;
  if (!w || !h) return null;
  if (w <= 560) return { width: Math.round(w), height: Math.round(h) };
  const scaled = 560;
  let outHeight = Math.max(2, Math.round((h * scaled) / w));
  if (outHeight % 2 === 1) outHeight += 1;
  return { width: scaled, height: outHeight };
}

function decodePhotoElement(file) {
  const objectUrl = URL.createObjectURL(file);
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve({
      source: img,
      width: img.naturalWidth || img.width,
      height: img.naturalHeight || img.height,
      cleanup: () => URL.revokeObjectURL(objectUrl),
    });
    img.onerror = () => {
      URL.revokeObjectURL(objectUrl);
      reject(new Error("unreadable image"));
    };
    img.src = objectUrl;
    if (typeof img.decode === "function") {
      Promise.resolve(img.decode()).catch(() => {});
    }
  });
}

function decodePhotoSource(file) {
  if (typeof createImageBitmap === "function") {
    return Promise.resolve()
      .then(() => createImageBitmap(file))
      .then((bitmap) => ({
        source: bitmap,
        width: bitmap.width,
        height: bitmap.height,
        cleanup: () => { if (typeof bitmap.close === "function") bitmap.close(); },
      }))
      .catch(() => decodePhotoElement(file));
  }
  return decodePhotoElement(file);
}

function canvasToPhotoBlob(canvas, type, quality) {
  return new Promise((resolve) => {
    if (!canvas || typeof canvas.toBlob !== "function") {
      resolve(null);
      return;
    }
    canvas.toBlob((blob) => resolve(blob || null), type, quality);
  });
}

async function encodePhotoBlob(canvas) {
  let blob = await canvasToPhotoBlob(canvas, "image/webp", 0.70);
  if (!blob || blob.type !== "image/webp") {
    blob = await canvasToPhotoBlob(canvas, "image/jpeg", 0.85);
  }
  return blob || null;
}

function blobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const value = String(reader.result || "");
      const comma = value.indexOf(",");
      resolve(comma === -1 ? value : value.slice(comma + 1));
    };
    reader.onerror = () => reject(new Error("unreadable image"));
    reader.readAsDataURL(blob);
  });
}

async function preparePhotoFile(file) {
  let decoded = null;
  try {
    decoded = await decodePhotoSource(file);
    const size = photoTargetSize(decoded.width, decoded.height);
    if (!size) throw new Error("unreadable image");
    const canvas = document.createElement("canvas");
    canvas.width = size.width;
    canvas.height = size.height;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(decoded.source, 0, 0, size.width, size.height);
    decoded.cleanup();
    decoded = null;
    const blob = await encodePhotoBlob(canvas);
    if (!blob) throw new Error("unreadable image");
    const base64 = await blobToBase64(blob);
    return { blob, previewUrl: URL.createObjectURL(blob), base64 };
  } catch (err) {
    if (decoded && decoded.cleanup) decoded.cleanup();
    return null;
  }
}

function revokePreviewUrl(url) {
  if (!url || typeof URL === "undefined" || typeof URL.revokeObjectURL !== "function") return;
  URL.revokeObjectURL(url);
}

function createPhotoState() {
  if (!state.catalog.createPhotos) state.catalog.createPhotos = { start: null, end: null };
  return state.catalog.createPhotos;
}

function resetCreatePhotos() {
  const photos = createPhotoState();
  ["start", "end"].forEach((frame) => {
    if (photos[frame] && photos[frame].previewUrl) revokePreviewUrl(photos[frame].previewUrl);
  });
  state.catalog.createPhotos = { start: null, end: null };
}

function clearCreatePhotoSlot(frame) {
  const photos = createPhotoState();
  if (photos[frame] && photos[frame].previewUrl) revokePreviewUrl(photos[frame].previewUrl);
  photos[frame] = null;
  syncPhotoSlotDom("create", frame);
}

function createPhotoPayload() {
  const photos = createPhotoState();
  const start = photos.start && photos.start.base64 ? photos.start.base64 : null;
  const end = photos.end && photos.end.base64 ? photos.end.base64 : null;
  if (!start && !end) return null;
  if (!start || !end) return "invalid";
  return { start, end };
}

function ensureConfigPhotos(exercise) {
  const id = exercise && exercise.id != null ? exercise.id : null;
  if (!state.catalog.configPhotos || state.catalog.configPhotos.exerciseId !== id) {
    discardConfigPhotos();
    state.catalog.configPhotos = {
      exerciseId: id,
      start: { mode: "keep", frame: null },
      end: { mode: "keep", frame: null },
    };
  }
  return state.catalog.configPhotos;
}

function discardConfigPhotos() {
  const photos = state.catalog.configPhotos;
  if (!photos) return;
  ["start", "end"].forEach((frame) => {
    const entry = photos[frame];
    if (entry && entry.frame && entry.frame.previewUrl) revokePreviewUrl(entry.frame.previewUrl);
  });
  state.catalog.configPhotos = null;
}

/* The slots of both forms share one visual model: whether a preview is shown,
 * where it comes from, and which of Choose/Replace/Remove is visible. */
function photoSlotVisual(prefix, frame, exercise) {
  const key = prefix === "create" ? frame : `${prefix}-${frame}`;
  const label = T(frame === "start" ? "catalog.form.photoStart" : "catalog.form.photoEnd");
  if (prefix === "create") {
    const entry = (state.catalog.createPhotos && state.catalog.createPhotos[frame]) || null;
    const hasPreview = Boolean(entry && entry.previewUrl);
    return {
      key, label, hasPreview,
      previewUrl: hasPreview ? entry.previewUrl : "",
      storedUrl: "",
      showChoose: !hasPreview, showReplace: hasPreview, showRemove: hasPreview,
    };
  }
  const photos = ensureConfigPhotos(exercise);
  const entry = photos[frame] || { mode: "keep", frame: null };
  if (entry.mode === "new" && entry.frame) {
    return {
      key, label, hasPreview: true, previewUrl: entry.frame.previewUrl, storedUrl: "",
      showChoose: false, showReplace: true, showRemove: true,
    };
  }
  const storedPair = Boolean(exercise && !exercise.source_id && exercise.has_custom_photos === true);
  if (entry.mode === "keep" && storedPair) {
    const frames = Draft.photoFrames(exercise) || {};
    return {
      key, label, hasPreview: true, previewUrl: "", storedUrl: frames[frame] || "",
      showChoose: false, showReplace: true, showRemove: true,
    };
  }
  return {
    key, label, hasPreview: false, previewUrl: "", storedUrl: "",
    showChoose: true, showReplace: false, showRemove: false,
  };
}

function photoSlotHtml(prefix, frame, exercise) {
  const visual = photoSlotVisual(prefix, frame, exercise);
  const hiddenAttr = (visible) => (visible ? "" : " hidden");
  const previewAttrs = [
    visual.previewUrl ? `src="${esc(visual.previewUrl)}"` : "",
    visual.storedUrl ? `data-photo-url="${esc(visual.storedUrl)}"` : "",
  ].filter(Boolean).join(" ");
  return `
        <div class="photo-slot" data-photo-slot="${visual.key}" id="photo-${visual.key}-slot">
          <span class="photo-slot__label">${esc(visual.label)}</span>
          <img class="photo-slot__preview" id="photo-${visual.key}-preview"
               data-photo-preview="${visual.key}" alt="${esc(visual.label)}"${previewAttrs ? " " + previewAttrs : ""}${hiddenAttr(visual.hasPreview)}>
          <input type="file" accept="image/*" data-photo-input="${visual.key}"
                 id="photo-${visual.key}-input" hidden>
          <div class="photo-slot__actions">
            <button type="button" class="btn btn--ghost btn--small"
                    id="photo-${visual.key}-choose" data-photo-choose="${visual.key}"
                    aria-label="${esc(T("label.photoChooseAria", { slot: visual.label }))}"${hiddenAttr(visual.showChoose)}>${esc(T("btn.photoChoose"))}</button>
            <button type="button" class="btn btn--ghost btn--small"
                    id="photo-${visual.key}-replace" data-photo-replace="${visual.key}"
                    aria-label="${esc(T("label.photoReplaceAria", { slot: visual.label }))}"${hiddenAttr(visual.showReplace)}>${esc(T("btn.photoReplace"))}</button>
            <button type="button" class="btn btn--ghost btn--small"
                    id="photo-${visual.key}-remove" data-photo-remove="${visual.key}"
                    aria-label="${esc(T("label.photoRemoveAria", { slot: visual.label }))}"${hiddenAttr(visual.showRemove)}>${esc(T("btn.photoRemove"))}</button>
          </div>
        </div>`;
}

function photoFieldsetHtml(prefix, exercise) {
  return `
      <fieldset class="catalog-form__photos">
        <legend>${esc(T("catalog.form.photosLegend"))}</legend>
        <p class="muted catalog-form__photos-hint">${esc(T("catalog.form.photosHint"))}</p>
        <div class="catalog-form__photos-grid">
          ${photoSlotHtml(prefix, "start", exercise)}
          ${photoSlotHtml(prefix, "end", exercise)}
        </div>
      </fieldset>`;
}

function syncPhotoSlotDom(prefix, frame, exercise) {
  const visual = photoSlotVisual(prefix, frame, exercise);
  const preview = document.getElementById(`photo-${visual.key}-preview`);
  if (preview) {
    preview.hidden = !visual.hasPreview;
    if (visual.previewUrl) preview.src = visual.previewUrl;
    else if (!visual.storedUrl && typeof preview.removeAttribute === "function") preview.removeAttribute("src");
    if (visual.storedUrl) {
      preview.setAttribute("data-photo-url", visual.storedUrl);
      loadPhotoFrame(preview, visual.storedUrl);
    } else if (typeof preview.removeAttribute === "function") {
      preview.removeAttribute("data-photo-url");
    }
  }
  const choose = document.getElementById(`photo-${visual.key}-choose`);
  if (choose) choose.hidden = !visual.showChoose;
  const replace = document.getElementById(`photo-${visual.key}-replace`);
  if (replace) replace.hidden = !visual.showReplace;
  const remove = document.getElementById(`photo-${visual.key}-remove`);
  if (remove) remove.hidden = !visual.showRemove;
  return visual;
}

function triggerPhotoInput(key) {
  const input = document.getElementById(`photo-${key}-input`);
  if (input && typeof input.click === "function") input.click();
}

async function applyCreatePhotoFile(frame, input) {
  const file = input && input.files && input.files[0];
  if (!file) return;
  const prepared = await preparePhotoFile(file);
  if (!prepared) {
    toast(T("catalog.photoUnreadable"), true);
    clearCreatePhotoSlot(frame);
    return;
  }
  const photos = createPhotoState();
  if (photos[frame] && photos[frame].previewUrl) revokePreviewUrl(photos[frame].previewUrl);
  photos[frame] = prepared;
  syncPhotoSlotDom("create", frame);
  try { input.value = ""; } catch (err) { /* some engines keep the file value */ }
}

function clearConfigPhotoSelection(frame) {
  const exercise = state.catalog.detail;
  const photos = ensureConfigPhotos(exercise);
  const entry = photos[frame];
  if (entry && entry.frame && entry.frame.previewUrl) revokePreviewUrl(entry.frame.previewUrl);
  photos[frame] = { mode: "keep", frame: null };
  syncPhotoSlotDom("config", frame, exercise);
}

async function applyConfigPhotoFile(frame, input) {
  const exercise = state.catalog.detail;
  if (!exercise) return;
  const file = input && input.files && input.files[0];
  if (!file) return;
  const prepared = await preparePhotoFile(file);
  if (!prepared) {
    toast(T("catalog.photoUnreadable"), true);
    clearConfigPhotoSelection(frame);
    return;
  }
  if (state.catalog.detail !== exercise || !state.catalog.configureOpen) {
    revokePreviewUrl(prepared.previewUrl);
    return;
  }
  const photos = ensureConfigPhotos(exercise);
  const entry = photos[frame];
  if (entry && entry.frame && entry.frame.previewUrl) revokePreviewUrl(entry.frame.previewUrl);
  photos[frame] = { mode: "new", frame: prepared };
  syncPhotoSlotDom("config", frame, exercise);
  try { input.value = ""; } catch (err) { /* some engines keep the file value */ }
}

function removeConfigPhoto(frame) {
  const exercise = state.catalog.detail;
  if (!exercise) return;
  const photos = ensureConfigPhotos(exercise);
  const storedPair = Boolean(!exercise.source_id && exercise.has_custom_photos === true);
  if (!storedPair) {
    clearConfigPhotoSelection(frame);
    return;
  }
  /* A stored pair is all-or-nothing: Remove on either slot clears both. */
  ["start", "end"].forEach((name) => {
    const entry = photos[name];
    if (entry && entry.frame && entry.frame.previewUrl) revokePreviewUrl(entry.frame.previewUrl);
    photos[name] = { mode: "removed", frame: null };
    syncPhotoSlotDom("config", name, exercise);
  });
}

/* Pair rule + request shape for the Configure panel's Save. `invalid` means a
 * single pending frame on an exercise that has no stored pair yet. */
function configPhotoPlan(exercise) {
  if (!exercise || !state.catalog.configureOpen || state.catalog.configPhotos == null) {
    return { action: "none" };
  }
  const photos = state.catalog.configPhotos;
  if (photos.exerciseId !== exercise.id) return { action: "none" };
  const storedPair = Boolean(!exercise.source_id && exercise.has_custom_photos === true);
  const start = photos.start || { mode: "keep", frame: null };
  const end = photos.end || { mode: "keep", frame: null };
  if (storedPair) {
    if (start.mode === "removed" || end.mode === "removed") return { action: "delete" };
    const body = {};
    if (start.mode === "new" && start.frame) body.start = start.frame.base64;
    if (end.mode === "new" && end.frame) body.end = end.frame.base64;
    if (body.start || body.end) return { action: "put", body };
    return { action: "none" };
  }
  const pending = ["start", "end"].filter((frame) => photos[frame]
    && photos[frame].mode === "new" && photos[frame].frame);
  if (pending.length === 1) return { action: "invalid" };
  if (pending.length === 2) {
    return {
      action: "put",
      body: { start: photos.start.frame.base64, end: photos.end.frame.base64 },
    };
  }
  return { action: "none" };
}

function renderCatalogCreate() {
  const panel = $("#catalog-create");
  if (!panel) return;
  if (!state.catalog.createOpen) {
    resetCreatePhotos();
    panel.innerHTML = "";
    return;
  }
  panel.innerHTML = `
    <form class="catalog-form" id="catalog-create-form" novalidate>
      <label>${esc(T("catalog.form.name"))}
        <input id="new-exercise-name" type="text" maxlength="120" autocomplete="off" required>
      </label>
      <label>${esc(T("catalog.form.group"))}
        <select id="new-exercise-group">
          ${state.catalog.groups
            .map((group) => `<option value="${esc(group.id)}">${esc(I18n.groupName(LANG, group))}</option>`)
            .join("")}
        </select>
      </label>
      <div class="catalog-form__grid">
        <label>${esc(T("catalog.form.type"))}
          <select id="new-exercise-type">
            <option value="compound">${esc(TYPE_LABELS.compound)}</option>
            <option value="isolation" selected>${esc(TYPE_LABELS.isolation)}</option>
          </select>
        </label>
        <label>${esc(T("catalog.form.equipment"))}
          <select id="new-exercise-equipment">
            ${optionList(EQUIPMENT_LABELS, "machine")}
          </select>
        </label>
        <label>${esc(T("catalog.form.reps"))}
          <input id="new-exercise-reps" type="text" maxlength="40" value="8-12" inputmode="numeric">
        </label>
        <label>${esc(T("catalog.form.rest"))}
          <input id="new-exercise-rest" type="number" min="1" max="600" value="90" inputmode="numeric">
        </label>
      </div>
      <fieldset class="catalog-form__zones">
        <legend>${esc(T("catalog.form.riskLegend"))}</legend>
        <div class="catalog-form__zones-grid">
          ${zoneCheckboxes("new-exercise-zone", [])}
        </div>
      </fieldset>${photoFieldsetHtml("create")}
      <label>${esc(T("catalog.form.steps"))}
        <textarea id="new-exercise-steps" rows="4" placeholder="${esc(T("catalog.form.stepsPlaceholder"))}"></textarea>
      </label>
      <label>${esc(T("catalog.form.notes"))}
        <textarea id="new-exercise-notes" rows="2" maxlength="1000"
                  placeholder="${esc(T("catalog.form.notesPlaceholder"))}"></textarea>
      </label>
      <div class="row">
        <button class="btn btn--ghost btn--small" type="button" data-create-cancel>${esc(T("btn.cancel"))}</button>
        <button class="btn btn--primary btn--small" type="submit">${esc(T("btn.catalogCreateSubmit"))}</button>
      </div>
    </form>`;
}

async function openCatalogCreate() {
  state.catalog.createOpen = true;
  /* The group select is built from `/api/muscle-groups`; opening the screen
   * is the one moment it must exist, so a very first tap cannot show it empty. */
  if (!state.catalog.groups.length) await loadCatalog();
  resetCreatePhotos();
  state.catalog.scrollY = window.scrollY;
  renderCatalogCreate();
  showView("catalog-create");
  const name = $("#new-exercise-name");
  if (name && canAutoFocus()) name.focus();
}

function closeCatalogCreate() {
  if (!state.catalog.createOpen) return;
  state.catalog.createOpen = false;
  renderCatalogCreate();
  showView("catalog");
  window.scrollTo({ top: state.catalog.scrollY });
}

async function submitCatalogCreate() {
  if (state.busy) {
    toast(T("toast.sessionBusy"), true);
    return;
  }
  const name = valueOf("#new-exercise-name").trim();
  const repRange = valueOf("#new-exercise-reps").trim();
  const group = valueOf("#new-exercise-group");
  const rest = Number(valueOf("#new-exercise-rest"));
  if (!name) {
    toast(T("catalog.nameRequired"), true);
    return;
  }
  if (!repRange) {
    toast(T("catalog.repsRequired"), true);
    return;
  }
  if (!group) {
    toast(T("catalog.groupRequired"), true);
    return;
  }
  if (!Number.isFinite(rest) || rest <= 0) {
    toast(T("catalog.restRequired"), true);
    return;
  }
  const photoPayload = createPhotoPayload();
  if (photoPayload === "invalid") {
    toast(T("catalog.photoPairRequired"), true);
    return;
  }
  const steps = splitSteps(valueOf("#new-exercise-steps"));
  const payload = {
    name,
    muscle_group_id: group,
    type: valueOf("#new-exercise-type"),
    equipment: valueOf("#new-exercise-equipment"),
    rep_range: repRange,
    rest_seconds: Math.round(rest),
    risk_zones: checkedZones("new-exercise-zone"),
    notes: valueOf("#new-exercise-notes").trim() || null,
    instructions: steps.length ? steps : null,
  };
  if (photoPayload) payload.photos = photoPayload;
  state.busy = true;
  try {
    const created = await api("/api/exercises", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    state.catalog.createOpen = false;
    renderCatalogCreate();
    /* The pool and the coach's id index must know the new row before its
     * detail screen opens, or a coach suggestion could resolve to nothing. */
    await loadCatalog();
    await loadExerciseIndex();
    openCatalogDetail(created.id);
    toast(T("toast.exerciseAdded", { name: created.name }));
  } catch (err) {
    /* The form is untouched on purpose: one more tap retries the same values. */
    const message = err.status === 409
      ? T("toast.exerciseDuplicate", { name })
      : T("toast.notCreated", { error: err.message });
    toast(message, true);
  } finally {
    state.busy = false;
  }
}

/* ------------------------------------------------------- catalog intent AI */
/* Intent mode (issue #35): the AI route translates one sentence into criteria
 * and the server returns the matching active rows. It is a second, explicit
 * mode on top of the ordinary name search, never a replacement: typing keeps
 * the 200 ms debounce, and only the "AI search" trigger or Enter submits. */
function syncCatalogAiTrigger() {
  const button = $("#catalog-search-ai");
  if (!button) return;
  button.hidden = !state.ai.enabled;
}

function renderCatalogIntent() {
  const banner = $("#catalog-intent-banner");
  if (!banner) return;
  const intent = state.catalog.intent;
  banner.hidden = !intent.active;
  const text = $("#catalog-intent-text");
  if (text) text.textContent = intent.explanation || "";
}

function setCatalogIntentLoading(loading) {
  const button = $("#catalog-search-ai");
  if (!button) return;
  button.disabled = loading;
  button.textContent = loading ? T("btn.catalogAiSearchBusy") : T("btn.catalogAiSearch");
}

/* Leaving intent mode: hide the banner and forget the interpretation so no
 * stale sentence can describe a list it did not produce. */
function exitCatalogIntent() {
  if (!state.catalog.intent.active) return;
  state.catalog.intent = { active: false, explanation: "", loading: false };
  renderCatalogIntent();
}

/* The manual filters are set back to "All" so the visible controls never
 * contradict the AI result set. */
function resetCatalogManualFilters() {
  state.catalog.filters = {
    group: "", q: "", equipment: "", level: "", only_inactive: false,
  };
  renderCatalogFilters();
  const equipment = $("#catalog-equipment");
  if (equipment) equipment.value = "";
  const level = $("#catalog-level");
  if (level) level.value = "";
}

async function submitCatalogIntent() {
  const input = $("#catalog-search");
  const query = (input ? input.value : "").trim();
  if (!state.ai.enabled) return;
  /* Enter cancels the pending debounce: exactly one request goes out. */
  clearTimeout(catalogSearchTimer);
  if (!query) {
    if (state.catalog.intent.active) await applyCatalogFilters({ q: "" });
    return;
  }
  state.catalog.intent.loading = true;
  setCatalogIntentLoading(true);
  try {
    const data = await api("/api/ai/catalog-search", {
      method: "POST",
      body: JSON.stringify({ query }),
    });
    resetCatalogManualFilters();
    state.catalog.pool = Array.isArray(data.exercises) ? data.exercises : [];
    state.catalog.intent = {
      active: true,
      explanation: String(data.explanation || ""),
      loading: false,
    };
    renderCatalog();
    renderCatalogIntent();
  } catch (err) {
    /* No silent empty list: leave intent mode and fall back to the ordinary
     * name search with the raw query and the current manual filters. */
    state.catalog.intent = { active: false, explanation: "", loading: false };
    renderCatalogIntent();
    toast(T("toast.intentSearchUnavailable"), true);
    await applyCatalogFilters({ q: query });
  } finally {
    setCatalogIntentLoading(false);
  }
}

/* "Reset": clears the search field, hides the banner and loads the ordinary
 * catalog list. applyCatalogFilters is the single exit point, so every exit
 * path ends in the same standard `GET /api/exercises` query. */
function resetCatalogIntent() {
  const input = $("#catalog-search");
  if (input) input.value = "";
  /* The intent reset also drops "Show disabled": the standard active list
   * is the one state every exit lands in. */
  applyCatalogFilters({ q: "", only_inactive: false });
}

/* ------------------------------------------------------- catalog detail */
/* The pinned core slot is the generator's contract, read from the same pair of
 * constants the backend guards on. The UI only uses it to disable the control;
 * the server still owns the refusal. */
const CORE_GROUP_ID = "abs";
const CORE_DEFAULT_SOURCE_ID = "Crunches";

function isPinnedCore(exercise) {
  return Boolean(exercise)
    && exercise.muscle_group_id === CORE_GROUP_ID
    && exercise.source_id === CORE_DEFAULT_SOURCE_ID;
}

/* One write leaves the four caches the app reads in sync — the catalog detail,
 * the pool, the coach's id index and any matching row already loaded on
 * "Workout" / "Session" — without a page reload. The PATCH response is
 * authoritative for every field it carries; the steps stay on the cached copy
 * because the list payload does not include them. */
const EXERCISE_ROW_FIELDS = [
  "name", "name_en", "source_id", "has_custom_photos", "photo_updated_at",
  "type", "equipment", "rep_range", "rest_seconds", "shoulder_safe",
  "risk_zones", "notes", "active",
];

/* A session row keeps its own `id` (the `session_exercises` row) next to
 * `exercise_id`, so the shared fields are copied one by one: a bulk assign of
 * the exercise payload would overwrite the row id the menu, the note block and
 * the completion toggle are keyed by. */
function applyExerciseFields(row, updated) {
  EXERCISE_ROW_FIELDS.forEach((key) => {
    if (key in updated) row[key] = updated[key];
  });
  if ("has_steps" in updated) row.has_steps = updated.has_steps;
  if ("instructions" in updated) {
    row.instructions = Array.isArray(updated.instructions) ? updated.instructions.slice() : [];
    row.instructionsLoaded = true;
    row.stepsMissing = row.instructions.length === 0;
    if (row.stepsMissing) row.stepsOpen = false;
  }
  if ("instructions_en" in updated) {
    row.instructions_en = Array.isArray(updated.instructions_en) ? updated.instructions_en.slice() : [];
  }
}

function mergeExerciseIntoState(updated) {
  const id = updated.id;
  if ("has_custom_photos" in updated || "photo_updated_at" in updated) {
    releaseStalePhotoUrls(updated);
  }
  if (state.catalog.detail && state.catalog.detail.id === id) {
    Object.assign(state.catalog.detail, updated);
  }
  const pooled = state.catalog.pool.find((row) => row.id === id);
  if (pooled) Object.assign(pooled, updated);
  if (state.exerciseIndex && state.exerciseIndex.has(id)) {
    state.exerciseIndex.set(id, { ...state.exerciseIndex.get(id), ...updated });
  }
  if (state.workout) {
    state.workout.groups.forEach((group) => {
      group.exercises.forEach((row) => {
        if (row.id === id) applyExerciseFields(row, updated);
      });
    });
  }
  if (state.session) {
    state.session.exercises.forEach((row) => {
      if (row.exercise_id === id) applyExerciseFields(row, updated);
    });
  }
}

async function patchExercise(exerciseId, fields) {
  const updated = await api(`/api/exercises/${exerciseId}`, {
    method: "PATCH",
    body: JSON.stringify(fields),
  });
  /* The exercise payload never carries the step lists, so written ones are
   * mirrored onto the response before the caches merge: the detail screen and
   * the rows then show the new steps (in the active language) without a second
   * request. `has_steps` tracks the canonical list only. */
  for (const key of ["instructions", "instructions_en"]) {
    if (!Object.prototype.hasOwnProperty.call(fields, key)) continue;
    const steps = Array.isArray(fields[key]) ? fields[key].slice() : [];
    updated[key] = steps;
    if (key === "instructions") updated.has_steps = steps.length > 0;
  }
  mergeExerciseIntoState(updated);
  return updated;
}

/* Hiding is the server's soft delete (`active = 0`): the response carries the row
 * with its history intact, so it only has to be merged like any other write. */
async function deleteExercise(exerciseId) {
  const updated = await api(`/api/exercises/${exerciseId}`, { method: "DELETE" });
  mergeExerciseIntoState(updated);
  return updated;
}

/* After a write: the server list is re-read (so a deactivated row leaves the
 * active pool), the id index is refreshed, and every screen that is already
 * built is repainted from the merged objects. */
async function refreshExerciseViews() {
  await loadCatalog();
  await loadExerciseIndex();
  if (state.catalog.detail) renderCatalogDetail();
  if (state.workout) renderWorkout();
  if (state.session) renderSession();
}

/* "My note" is content, not a control: the stored text (or a muted prompt
 * when empty) always renders in the meta area, and the "Note" chip opens the
 * editor in place. One trigger, like "Configure" — the block itself carries
 * no second disclosure. */
function detailNoteBlock(exercise) {
  const note = typeof exercise.notes === "string" ? exercise.notes.trim() : "";
  const displayNote = I18n.exerciseNotes(LANG, exercise);
  const head = `<h3 class="note-block__title">${esc(T("session.noteMine"))}</h3>`;
  if (state.catalog.noteEdit) {
    return `
      <section class="note-block" aria-label="${esc(T("session.noteMine"))}">
        ${head}
        <textarea id="detail-note-input" class="note-block__input" rows="3" maxlength="1000"
                  placeholder="${esc(T("catalog.notePlaceholder"))}">${esc(displayNote || note)}</textarea>
        <div class="note-block__actions">
          <button class="btn btn--ghost btn--small" type="button" data-note-cancel>${esc(T("btn.cancel"))}</button>
          <button class="btn btn--primary btn--small" type="button" data-note-save>${esc(T("btn.save"))}</button>
        </div>
      </section>`;
  }
  if (displayNote) {
    return `
      <section class="note-block" aria-label="${esc(T("session.noteMine"))}">
        ${head}
        <p class="note-block__text">${esc(displayNote)}</p>
      </section>`;
  }
  return `
    <section class="note-block note-block--empty" aria-label="${esc(T("session.noteMine"))}">
      ${head}
      <p class="note-block__prompt muted">${esc(T("catalog.notePrompt"))}</p>
    </section>`;
}

function renderNoteSlot() {
  const slot = $("#catalog-note-slot");
  if (slot && state.catalog.detail) slot.innerHTML = detailNoteBlock(state.catalog.detail);
}

/* The configure panel edits the active language: in `en` a row with a
 * translation edits `name_en` / `instructions_en`, while `uk` and custom rows
 * without translations stay on the canonical `name` / `instructions`. */
function configNameField(exercise) {
  if (LANG === "en" && exercise.name_en) return { field: "name_en", value: exercise.name_en };
  return { field: "name", value: exercise.name };
}

function configStepsField(exercise) {
  if (LANG === "en" && exercise.instructions_en && exercise.instructions_en.length) {
    return { field: "instructions_en", value: exercise.instructions_en };
  }
  return { field: "instructions", value: exercise.instructions || [] };
}

/* "Configure exercise": one disclosure, one PATCH. Every field is collected
 * locally and only the changed ones travel. Hiding and restoring belong to the
 * actions row chip alone, so the panel owns no visibility control and never
 * sends `active`. */
function catalogConfigPanel(exercise) {
  if (!exercise || !state.catalog.configureOpen) return "";
  const nameField = configNameField(exercise);
  const stepsField = configStepsField(exercise);
  const steps = stepsField.value.join("\n");
  /* A timed hold has no repetition count, so the range field is named for its
   * axis. Same input, same `rep_range` value — only the label differs. */
  const rangeFieldLabel = exercise.measure === "seconds" ? T("catalog.rangeSeconds") : T("catalog.form.reps");
  /* Custom photos are editable only for non-curated rows; a curated panel
   * renders exactly as before. */
  const photosField = exercise.source_id ? "" : photoFieldsetHtml("config", exercise);
  return `
    <section class="catalog-config" aria-labelledby="config-heading">
      <h3 id="config-heading" class="catalog-config__title">${esc(T("config.title"))}</h3>
      <div class="catalog-form__grid">
        <label>${esc(T("catalog.form.name"))}
          <input id="config-name" type="text" maxlength="120" value="${esc(nameField.value)}">
        </label>
        <label>${esc(T("catalog.form.type"))}
          <select id="config-type">${optionList(TYPE_LABELS, exercise.type)}</select>
        </label>
        <label>${esc(T("catalog.form.equipment"))}
          <select id="config-equipment">${optionList(EQUIPMENT_LABELS, exercise.equipment)}</select>
        </label>
        <label>${esc(rangeFieldLabel)}
          <input id="config-reps" type="text" maxlength="40" value="${esc(exercise.rep_range)}">
        </label>
        <label>${esc(T("catalog.form.rest"))}
          <input id="config-rest" type="number" min="1" max="600" value="${esc(exercise.rest_seconds)}">
        </label>
      </div>
      <fieldset class="catalog-form__zones">
        <legend>${esc(T("catalog.form.riskLegend"))}</legend>
        <div class="catalog-form__zones-grid">
          ${zoneCheckboxes("config-zone", exercise.risk_zones)}
        </div>
      </fieldset>
      <p class="muted">${esc(T("catalog.zonesHint"))}</p>
      ${photosField}
      <label>${esc(T("catalog.form.steps"))}
        <textarea id="config-steps" rows="4" placeholder="${esc(T("catalog.form.stepsPlaceholder"))}">${esc(steps)}</textarea>
      </label>
      <label>${esc(T("session.noteMine"))}
        <textarea id="config-notes" rows="2" maxlength="1000">${esc(I18n.exerciseNotes(LANG, exercise) || "")}</textarea>
      </label>
      <div class="row">
        <button class="btn btn--ghost btn--small" type="button" data-config-cancel>${esc(T("btn.cancel"))}</button>
        <button class="btn btn--primary btn--small" type="button" data-config-save>${esc(T("btn.save"))}</button>
      </div>
    </section>`;
}

function renderConfigSlot() {
  const panel = $("#catalog-config-slot");
  if (panel) {
    panel.innerHTML = catalogConfigPanel(state.catalog.detail);
    if (state.catalog.configureOpen) loadStoredPhotoPreviews(panel);
  }
}

/* The detail screen's three peer panels ("Coach", "Note", "Configure") open
 * one at a time: three stacked panels would push the note editor two screens
 * away from its chip. The `state.catalog` flags stay the single source of truth,
 * so a chip can never disagree with the panel under it. */
function catalogPanelOpen(panel) {
  if (panel === "note") return state.catalog.noteEdit;
  if (panel === "config") return state.catalog.configureOpen;
  return state.catalog.coachOpen;
}

function setCatalogPanel(panel) {
  const wasConfig = state.catalog.configureOpen;
  state.catalog.noteEdit = panel === "note";
  state.catalog.configureOpen = panel === "config";
  state.catalog.coachOpen = panel === "coach";
  if (!state.catalog.configureOpen) {
    if (wasConfig || state.catalog.configPhotos) discardConfigPhotos();
  } else if (!wasConfig) {
    ensureConfigPhotos(state.catalog.detail);
  }
}

function syncDetailActionChips() {
  $$("[data-detail-panel]").forEach((chip) => {
    const open = catalogPanelOpen(chip.dataset.detailPanel);
    chip.setAttribute("aria-expanded", String(open));
    chip.setAttribute("aria-pressed", String(open));
    chip.classList.toggle("chip--on", open);
  });
}

/* Every panel repaints from the flags: the note editor, the settings form, the
 * coach section (hidden/shown in place, so a stored answer is never rebuilt) and
 * the chips' own pressed state. */
function renderCatalogPanels() {
  renderNoteSlot();
  renderConfigSlot();
  renderCoachSlot();
  syncDetailActionChips();
}

function renderCoachSlot() {
  const slot = $("#catalog-coach");
  if (!slot) return;
  slot.hidden = !state.catalog.coachOpen;
}

/* Tapping the open chip closes it; tapping another chip closes the open one. */
async function toggleCatalogPanel(panel) {
  const exercise = state.catalog.detail;
  if (!exercise) return;
  const open = catalogPanelOpen(panel);
  /* The panel edits the step list, and the list arrives with the detail fetch:
   * a panel opened on that first tick waits for it instead of showing an empty
   * textarea that a save would then write back as «no steps». */
  if (panel === "config" && !open && !exercise.stepsLoaded && exercise.has_steps === true) {
    await loadInstructions(exercise);
  }
  setCatalogPanel(open ? null : panel);
  if (!open && panel === "config") ensureConfigPhotos(exercise);
  renderCatalogPanels();
  if (panel === "note" && state.catalog.noteEdit) {
    const input = $("#detail-note-input");
    if (input && canAutoFocus()) input.focus();
  }
}

/* Only changed fields travel: one PATCH carries them all, and an untouched form
 * sends nothing at all. A blank name/rep range is refused before the request. */
function collectConfigPatch(exercise) {
  const name = valueOf("#config-name").trim();
  const repRange = valueOf("#config-reps").trim();
  const rest = Number(valueOf("#config-rest"));
  if (!name) {
    toast(T("catalog.nameEmpty"), true);
    return null;
  }
  if (!repRange) {
    toast(T("catalog.repsEmpty"), true);
    return null;
  }
  if (!Number.isFinite(rest) || rest <= 0) {
    toast(T("catalog.restRequired"), true);
    return null;
  }
  const fields = {};
  const nameField = configNameField(exercise);
  if (name !== nameField.value) fields[nameField.field] = name;
  if (repRange !== exercise.rep_range) fields.rep_range = repRange;
  if (Math.round(rest) !== Number(exercise.rest_seconds)) fields.rest_seconds = Math.round(rest);
  const type = valueOf("#config-type");
  if (type && type !== exercise.type) fields.type = type;
  const equipment = valueOf("#config-equipment");
  if (equipment && equipment !== exercise.equipment) fields.equipment = equipment;
  /* The four zone checkboxes are the only risk control: a change sends the
   * complete `risk_zones` list, so the server synchronises the shoulder flag
   * and the other three columns from one answer. */
  const zones = checkedZones("config-zone");
  const currentZones = Array.isArray(exercise.risk_zones) ? exercise.risk_zones : [];
  if (zones.join(",") !== currentZones.join(",")) fields.risk_zones = zones;
  const stepsField = configStepsField(exercise);
  const steps = splitSteps(valueOf("#config-steps"));
  if (steps.join("\n") !== stepsField.value.join("\n")) fields[stepsField.field] = steps;
  const notes = valueOf("#config-notes").trim();
  /* The textarea shows the current language's note, so an untouched form
   * compares equal in `en` too; an edit still writes the canonical `notes`. */
  if (notes !== (I18n.exerciseNotes(LANG, exercise) || "")) fields.notes = notes || null;
  return fields;
}

async function saveCatalogConfig() {
  const exercise = state.catalog.detail;
  if (!exercise) return;
  if (state.busy) {
    toast(T("toast.sessionBusy"), true);
    return;
  }
  const fields = collectConfigPatch(exercise);
  if (fields === null) return;
  const photoPlan = configPhotoPlan(exercise);
  if (photoPlan.action === "invalid") {
    toast(T("catalog.photoPairRequired"), true);
    return;
  }
  const hasFields = Object.keys(fields).length > 0;
  if (photoPlan.action === "none" && !hasFields) {
    setCatalogPanel(null);
    renderCatalogPanels();
    toast(T("toast.noChanges"));
    return;
  }
  state.busy = true;
  try {
    /* Photos travel first: a refused upload stops the save before the field
     * PATCH, while a later PATCH failure leaves the applied photos in place. */
    if (photoPlan.action !== "none") {
      const options = { method: photoPlan.action === "delete" ? "DELETE" : "PUT" };
      if (photoPlan.action === "put") options.body = JSON.stringify(photoPlan.body);
      const updated = await api(`/api/exercises/${exercise.id}/photos`, options);
      mergeExerciseIntoState(updated);
    }
    if (hasFields) await patchExercise(exercise.id, fields);
    setCatalogPanel(null);
    await refreshExerciseViews();
    toast(T("toast.changesSaved"));
  } catch (err) {
    /* The panel keeps every typed value; the server detail is shown unchanged. */
    toast(T("toast.notSaved", { error: err.message }), true);
  } finally {
    state.busy = false;
  }
}

async function saveDetailNote() {
  const exercise = state.catalog.detail;
  if (!exercise) return;
  if (state.busy) {
    toast(T("toast.sessionBusy"), true);
    return;
  }
  const input = $("#detail-note-input");
  const notes = (input ? input.value : "").trim();
  state.busy = true;
  try {
    await patchExercise(exercise.id, { notes: notes || null });
    state.catalog.noteEdit = false;
    await refreshExerciseViews();
    toast(T("toast.noteSaved"));
  } catch (err) {
    toast(T("toast.notSaved", { error: err.message }), true);
  } finally {
    state.busy = false;
  }
}

/* The chip is the shortcut to the same reversible fact the "Configure" panel
 * edits: one tap, one request. `DELETE` hides (soft, `active = 0`), `PATCH
 * {active: true}` restores; the pinned core row never sends anything. The
 * detail screen stays open so the flipped label is the undo. */
async function toggleExerciseActive() {
  const exercise = state.catalog.detail;
  const button = $("[data-exercise-active]");
  if (!exercise || !button || button.disabled || isPinnedCore(exercise)) return;
  if (state.busy) {
    toast(T("toast.sessionBusy"), true);
    return;
  }
  const hiding = exercise.active !== false;
  state.busy = true;
  try {
    if (hiding) await deleteExercise(exercise.id);
    else await patchExercise(exercise.id, { active: true });
    await refreshExerciseViews();
    toast(hiding ? T("toast.exerciseHidden") : T("toast.exerciseRestored"));
  } catch (err) {
    /* Nothing is claimed as saved: the merged state never happened, so the
     * label still names the action that failed. */
    toast(hiding
      ? T("toast.hideFailed", { error: err.message })
      : T("toast.restoreFailed", { error: err.message }), true);
  } finally {
    state.busy = false;
  }
}

/* Metadata values render as oval badges. The base rule is the neutral tone;
 * level and type add per-value tints (unknown enums fall back to neutral). */
function metaBadge(field, value, raw) {
  const slug = String(raw || "").toLowerCase().replace(/[^a-z0-9_-]/g, "");
  const variant = slug ? ` meta-badge--${field}-${slug}` : "";
  return `<span class="meta-badge meta-badge--${field}${variant}">${esc(value)}</span>`;
}

function catalogDetailMeta(exercise) {
  const rows = [
    [T("catalog.meta.group"), exerciseGroupLabel(exercise), "group", exercise.muscle_group_id],
    [T("catalog.form.type"), exercise.type ? typeLabel(exercise.type) : "", "type", exercise.type],
    [T("catalog.form.equipment"), exercise.equipment ? equipmentLabel(exercise.equipment) : "", "equipment", exercise.equipment],
    [T("catalog.meta.level"), exercise.level ? levelLabel(exercise.level) : "", "level", exercise.level],
  ].filter((row) => row[1]);
  return rows
    .map(([label, value, field, raw]) => `
      <div class="catalog-meta__row">
        <span class="catalog-meta__label">${esc(label)}</span>
        ${metaBadge(field, value, raw)}
      </div>`)
    .join("");
}

/* Secondary muscles: mapped slugs are localized tags, unmapped ones keep the
 * muted English slug. Seed rows carry none, so the line is simply absent. */
function secondaryMusclesLine(exercise) {
  const slugs = Array.isArray(exercise.secondary_muscles) ? exercise.secondary_muscles : [];
  if (!slugs.length) return "";
  const items = slugs
    .map((slug) => (MUSCLE_LABELS[slug]
      ? `<span class="tag tag--index">${esc(MUSCLE_LABELS[slug])}</span>`
      : `<span class="exercise__name-en" lang="en">${esc(slug)}</span>`))
    .join("");
  return `
    <div class="catalog-meta__row">
      <span class="catalog-meta__label">${esc(T("catalog.meta.secondary"))}</span>
      <span class="catalog-meta__tags">${items}</span>
    </div>`;
}

/* Execution steps (issue #13): the detail payload carries both the Ukrainian
 * steps and the English originals. The active language picks the primary list
 * (`instructions_en` in `en`, `instructions` in `uk`) and the toggle only exists
 * when both lists exist; rows without steps render nothing at all. */
function instructionStepLists(exercise) {
  return {
    uk: Array.isArray(exercise.instructions) ? exercise.instructions : [],
    en: Array.isArray(exercise.instructions_en) ? exercise.instructions_en : [],
  };
}

function instructionStepsLang(exercise, secondary) {
  const lists = instructionStepLists(exercise);
  if (secondary && lists.uk.length && lists.en.length) {
    return LANG === "en" ? "uk" : "en";
  }
  if (LANG === "en") return lists.en.length ? "en" : "uk";
  return lists.uk.length ? "uk" : "en";
}

function instructionSteps(exercise, secondary) {
  const lists = instructionStepLists(exercise);
  const lang = instructionStepsLang(exercise, secondary);
  const steps = lang === "en" ? lists.en : lists.uk;
  if (!Array.isArray(steps) || !steps.length) return "";
  return steps
    .map((step) => `<li class="instructions__step">${esc(step)}</li>`)
    .join("");
}

/* Two-option language switch beside the heading, shown only when both step
 * lists exist. The option matching the displayed list is the active one. */
function instructionLangOption(exercise, langCode) {
  const active = instructionStepsLang(exercise, state.catalog.original) === langCode;
  const key = langCode === "en" ? "instructions.langOriginal" : "instructions.langUkrainian";
  return `<button class="instructions__lang-btn${active ? " is-active" : ""}" type="button"
                     data-instructions-lang="${langCode}"
                     aria-pressed="${active ? "true" : "false"}">${esc(T(key))}</button>`;
}

function instructionsLangSwitch(exercise) {
  const lists = instructionStepLists(exercise);
  if (!lists.uk.length || !lists.en.length) return "";
  return `
        <div class="instructions__lang" role="group">
          ${instructionLangOption(exercise, "en")}
          ${instructionLangOption(exercise, "uk")}
        </div>`;
}

function instructionsSection(exercise) {
  const lists = instructionStepLists(exercise);
  if (!lists.uk.length && !lists.en.length) {
    // A failed detail fetch names itself; an exercise that simply has no steps
    // (hand-seeded rows) renders nothing — no heading, no empty list.
    return exercise.instructionsError
      ? `<p class="muted">${esc(T("toast.stepsLoadFailed", { error: exercise.instructionsError }))}</p>`
      : "";
  }
  const toggle = instructionsLangSwitch(exercise);
  const open = state.catalog.stepsOpen === true;
  const stepsLang = instructionStepsLang(exercise, state.catalog.original);
  return `
    <section class="instructions" aria-labelledby="instructions-heading">
      <div class="instructions__head">
        <button class="disclosure" type="button" id="instructions-heading"
                data-catalog-steps-toggle aria-controls="instructions-steps"
                aria-expanded="${open ? "true" : "false"}">${esc(T("instructions.title"))}</button>${toggle}
      </div>
      <ol id="instructions-steps" class="instructions__steps"
          data-lang="${stepsLang}"${open ? "" : " hidden"}>
        ${instructionSteps(exercise, state.catalog.original)}
      </ol>
    </section>`;
}

function renderInstructionsSteps(exercise) {
  const list = $("#instructions-steps");
  if (!list) return;
  list.innerHTML = instructionSteps(exercise, state.catalog.original);
  list.dataset.lang = instructionStepsLang(exercise, state.catalog.original);
}

function syncInstructionsLangSwitch(exercise) {
  const current = instructionStepsLang(exercise, state.catalog.original);
  $$("[data-instructions-lang]").forEach((btn) => {
    const active = btn.dataset.instructionsLang === current;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
}

/* The article markup is pure so the screen can be rendered without a DOM (the
 * asset tests evaluate this function); `renderCatalogDetail()` only owns the
 * paint. Order: name → actions chips → meta → note → "How to perform" →
 * "Configure" panel → "Add to workout" → "Coach". */
function catalogDetailHtml(exercise) {
  return `
    <article class="card catalog-detail">
      <h2 class="exercise__name">${catalogRiskMarker(exercise)}${esc(displayName(exercise))}</h2>
      ${nameEnLine(exercise)}
      ${detailActions(exercise)}
      <div class="catalog-meta">
        ${catalogDetailMeta(exercise)}
        ${secondaryMusclesLine(exercise)}
      </div>
      <div id="catalog-note-slot">${detailNoteBlock(exercise)}</div>
      ${instructionsSection(exercise)}
      <div id="catalog-config-slot">${catalogConfigPanel(exercise)}</div>
      <div class="row">
        <button class="btn btn--primary btn--block" type="button" data-add-to-workout
                aria-expanded="${state.catalog.addOpen}">${esc(T("btn.addToWorkout"))}</button>
      </div>
      <div id="catalog-add" class="catalog-add" hidden></div>
      ${coachSection(exercise)}
    </article>`;
}

function renderCatalogDetail() {
  const output = $("#catalog-detail");
  if (!output) return;
  const exercise = state.catalog.detail;
  if (!exercise) {
    output.innerHTML = "";
    return;
  }
  output.innerHTML = catalogDetailHtml(exercise);
  if (state.catalog.configureOpen) loadStoredPhotoPreviews(output);
  renderCatalogAdd();
}

/* Add flow: the muscle group is the exercise's own, so the only question is
 * WHERE it lands — the loaded session, or the pre-save draft. The day and the
 * group are read-only hints; exactly one "Add" control commits, and no day
 * chip is an action any more. Nothing is ever generated here. */
function renderCatalogAdd() {
  const panel = $("#catalog-add");
  if (!panel) return;
  const exercise = state.catalog.detail;
  if (!exercise || !state.catalog.addOpen) {
    panel.hidden = true;
    panel.innerHTML = "";
    return;
  }
  panel.hidden = false;

  const session = state.session;
  const group = state.catalog.groups.find((item) => item.id === exercise.muscle_group_id);
  const muscle = exerciseGroupLabel(exercise) || (group && I18n.groupName(LANG, group))
    || exercise.muscle_group_id;

  if (session) {
    /* An active session is the only target: the draft is never touched while a
     * session runs. Any muscle group is accepted — a group the session does not
     * hold yet is stored as a new block at the end. */
    const already = session.exercises.some((row) => row.exercise_id === exercise.id);
    panel.innerHTML = `
      <p class="muted">${esc(T("catalog.add.workout"))}: <strong>${esc(I18n.templateDisplayName(LANG, session.day_name) || T("template.workout"))}</strong>
        · ${esc(T("catalog.add.group"))}: <strong>${esc(muscle)}</strong></p>
      <p class="muted">${esc(already
        ? T("catalog.add.alreadyInSession")
        : T("catalog.add.sessionHint"))}</p>
      <button class="btn btn--primary btn--block" type="button" data-catalog-add="session">${esc(T("catalog.add.commit"))}</button>`;
    return;
  }

  if (!state.workout) {
    panel.innerHTML = `
      <p class="muted">${esc(T("catalog.add.noDraft"))}</p>
      <button class="btn btn--ghost btn--block" type="button" data-goto-workout>${esc(T("catalog.add.gotoWorkout"))}</button>`;
    return;
  }

  const draftGroup = Draft.findGroup(state.workout, exercise.muscle_group_id);
  const hint = draftGroup
    ? T("catalog.add.draftGroupEnd")
    : T("catalog.add.draftNewBlock");
  panel.innerHTML = `
    <p class="muted">${esc(T("catalog.add.draft"))}: <strong>${esc(selectionLabel())}</strong>
      · ${esc(T("catalog.add.group"))}: <strong>${esc(muscle)}</strong></p>
    <p class="muted">${esc(hint)}</p>
    <button class="btn btn--primary btn--block" type="button" data-catalog-add="draft">${esc(T("catalog.add.commit"))}</button>`;
}

/* The catalog pool is whatever the current filter returned; coach suggestions
 * may name a same-group exercise outside it, so the cached full index is the
 * fallback row source. */
function findCatalogExercise(exerciseId) {
  const fromPool = state.catalog.pool.find((item) => item.id === exerciseId);
  if (fromPool) return fromPool;
  return state.exerciseIndex ? state.exerciseIndex.get(exerciseId) : undefined;
}

function openCatalogDetail(exerciseId) {
  const exercise = findCatalogExercise(exerciseId);
  if (!exercise) {
    toast(T("toast.exerciseUnavailable"), true);
    return;
  }
  state.catalog.detail = exercise;
  state.catalog.addOpen = false;
  state.catalog.original = false;
  state.catalog.stepsOpen = false;
  state.catalog.configureOpen = false;
  discardConfigPhotos();
  state.catalog.noteEdit = false;
  state.catalog.coachOpen = false;
  state.catalog.scrollY = window.scrollY;
  renderCatalogDetail();
  showView("catalog-detail");
  loadInstructions(exercise);
}

/* The list payload stays light (the picker reuses it), so the steps arrive with
 * the detail fetch. Until then the section is simply absent; a failure names
 * itself instead of showing an empty heading. */
async function loadInstructions(exercise) {
  try {
    const detail = await api(`/api/exercises/${exercise.id}`);
    if (!state.catalog.detail || state.catalog.detail.id !== exercise.id) return;
    exercise.instructions = Array.isArray(detail.instructions) ? detail.instructions : [];
    exercise.instructions_en = Array.isArray(detail.instructions_en) ? detail.instructions_en : [];
    exercise.stepsLoaded = true;
    renderCatalogDetail();
  } catch (err) {
    if (!state.catalog.detail || state.catalog.detail.id !== exercise.id) return;
    exercise.instructionsError = err.message;
    renderCatalogDetail();
  }
}

function closeCatalogDetail() {
  state.catalog.detail = null;
  state.catalog.addOpen = false;
  state.catalog.original = false;
  state.catalog.stepsOpen = false;
  state.catalog.configureOpen = false;
  discardConfigPhotos();
  state.catalog.noteEdit = false;
  state.catalog.coachOpen = false;
  showView("catalog");
  renderCatalog();
  window.scrollTo({ top: state.catalog.scrollY });
}

/* The explicit "Add" commit. Three targets, three outcomes — and every path
 * says out loud what happened: nothing here returns silently or claims success
 * for a write that never happened. */
async function commitCatalogAdd() {
  const exercise = state.catalog.detail;
  if (!exercise) {
    toast(T("toast.noExercisePicked"), true);
    return;
  }
  const groupId = exercise.muscle_group_id;
  const muscle = exerciseGroupLabel(exercise) || groupId;
  const session = state.session;

  if (session) {
    /* Any group is accepted: the row lands at the end of its block, and a group
     * the session does not hold yet becomes a new block at the end. */
    if (session.exercises.some((row) => row.exercise_id === exercise.id)) {
      toast(T("toast.alreadyInSession"), true);
      return;
    }
    if (state.busy) {
      toast(T("toast.sessionBusy"), true);
      return;
    }
    state.busy = true;
    try {
      const payload = await api(`/api/sessions/${session.id}/exercises`, {
        method: "POST",
        body: JSON.stringify({ exercise_id: exercise.id, muscle_group_id: groupId }),
      });
      /* Persisted server-side first, then shown: the row is visible on
       * "Session" immediately, not only reported by a toast. */
      state.session = payload;
      renderSession();
      closeCatalogDetail();
      showView("session");
      toast(T("toast.addedToSession", { name: displayName(exercise) }));
    } catch (err) {
      toast(T("toast.notAdded", { error: err.message }), true);
    } finally {
      state.busy = false;
    }
    return;
  }

  if (!state.workout) {
    toast(T("toast.generateFirstOrStart"), true);
    return;
  }

  const already = Draft.wants(state.workout, exercise.id);
  let appendedBlock = false;
  if (!already) {
    /* The editor's own append path: end of the group, a new trailing block when
     * the draft does not hold the group yet, no cap, and the manual pick feeds
     * the same soft rotation warning. */
    appendedBlock = !Draft.findGroup(state.workout, groupId);
    Draft.addToDraft(state.workout, exercise);
    state.manualIds.add(exercise.id);
  }
  renderWorkout();
  if (already) {
    toast(T("toast.alreadyInDraft"), true);
    return;
  }
  deferAfterTap(() => {
    closeCatalogDetail();
    showView("workout");
  });
  toast(appendedBlock
    ? T("toast.addedNewBlock", { group: muscle })
    : T("toast.addedToGroup", { group: muscle }));
}
/* ---------------------------------------------------------------- wiring */
function wireEvents() {
  /* One-tap EN | UK switch in the app menu footer: persists through
   * PUT /api/settings and repaints the open screen and menu in place. */
  $$(".lang-toggle__btn").forEach((btn) => {
    btn.addEventListener("click", () => applyLanguage(btn.dataset.lang));
  });

  /* Bottom-sheet app menu: trigger, close/scrim/Escape, subpages and Back,
   * the check-for-updates and install actions, and the live connection
   * status. Opening/closing never rerenders the active screen. */
  on("#app-menu-btn", "click", openAppMenu);
  on("#app-menu-close", "click", closeAppMenu);
  on("#app-menu-scrim", "click", closeAppMenu);
  on("#menu-row-training", "click", () => openMenuSubpage("training", "menu-row-training"));
  on("#menu-row-ai", "click", () => openMenuSubpage("ai", "menu-row-ai"));
  on("#menu-row-backup", "click", () => openMenuSubpage("backup", "menu-row-backup"));
  on("#menu-row-about", "click", () => openMenuSubpage("about", "menu-row-about"));
  ["training", "ai", "backup", "about"].forEach((name) => {
    on(`#menu-back-${name}`, "click", () => showMenuPanel("main"));
  });
  on("#menu-row-updates", "click", () => {
    checkForUpdatesFromMenu().catch(() => { /* the helper toasts its failure */ });
  });
  on("#menu-row-install", "click", () => {
    handleInstallFromMenu().catch(() => { /* a rejected prompt leaves the row usable */ });
  });
  window.addEventListener("online", updateMenuConnection);
  window.addEventListener("offline", updateMenuConnection);

  /* The picker is the only selection control: a template id leaves the ad-hoc
   * mode and clears the draft for it, the sentinel opens the builder. */
  on("#template-select", "change", (event) => {
    const value = event.target.value;
    if (value === AD_HOC_VALUE) {
      chooseOwnDay();
      return;
    }
    selectTemplate(Number(value));
  });

  on("#own-day", "click", (event) => {
    const chip = event.target.closest("[data-own-group]");
    if (!chip) return;
    toggleAdHocGroup(chip.dataset.ownGroup);
  });

  /* "Restrictions today": every tap writes the whole set; there is no save
   * control and no per-template copy of the state. */
  on("#restriction-chips", "click", (event) => {
    const chip = event.target.closest("[data-restriction]");
    if (!chip) return;
    toggleRestriction(chip.dataset.restriction)
      .catch((err) => toast(T("toast.restrictionsNotSaved", { error: err.message }), true));
  });

  on("#own-day", "change", (event) => {
    const select = event.target.closest("[data-own-count]");
    if (!select) return;
    setAdHocCount(select.dataset.ownCount, select.value);
  });

  on("#btn-save-template", "click", () => {
    saveOwnDayAsTemplate().catch((err) => toast(T("toast.notSaved", { error: err.message }), true));
  });

  on("#btn-new-template", "click", () => deferAfterTap(() => openTemplateEditor(null)));

  on("#templates-list", "click", (event) => {
    const edit = event.target.closest("[data-template-edit]");
    if (edit) {
      const templateId = Number(edit.dataset.templateEdit);
      deferAfterTap(() => openTemplateEditor(templateId));
      return;
    }
    const remove = event.target.closest("[data-template-delete]");
    if (remove) {
      deleteTemplate(Number(remove.dataset.templateDelete)).catch((err) =>
        toast(T("toast.notDeleted", { error: err.message }), true));
      return;
    }
    const move = event.target.closest("[data-template-move]");
    if (move) {
      moveTemplate(Number(move.dataset.templateMove), Number(move.dataset.moveDir)).catch((err) =>
        toast(T("toast.templateOrderNotSaved", { error: err.message }), true));
    }
  });

  on("#template-editor", "click", (event) => {
    const chip = event.target.closest("[data-editor-group]");
    if (chip) {
      toggleEditorGroup(chip.dataset.editorGroup);
      return;
    }
    if (event.target.closest("#btn-template-save")) {
      saveTemplateEditor().catch((err) => toast(T("toast.notSaved", { error: err.message }), true));
      return;
    }
    if (event.target.closest("#btn-template-cancel")) {
      state.templateEditor = null;
      renderTemplateEditor();
    }
  });

  on("#template-editor", "change", (event) => {
    const select = event.target.closest("[data-editor-count]");
    if (!select) return;
    setEditorCount(select.dataset.editorCount, select.value);
  });

  on("#btn-generate", "click", generateWorkout);
  on("#btn-steer", "click", applySteering);
  on("#steer-request", "keydown", (event) => {
    if (event.key !== "Enter") return;
    if (event.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    applySteering();
  });
  on("#btn-save-settings", "click", saveSettings);
  on("#btn-backup-export", "click", exportBackup);
  on("#btn-backup-import", "click", handleBackupImportClick);
  on("#backup-file", "change", handleBackupFileChange);
  on("#btn-backup-confirm", "click", confirmBackupImport);
  on("#btn-backup-cancel", "click", closeBackupPreview);
  /* Local-runtime shell controls: the install-tip dismiss and the BYOK AI
   * card. Every handler is a no-op outside local mode. */
  on("#btn-install-dismiss", "click", dismissInstallTip);
  on("#btn-ai-toggle", "click", () => deferAfterTap(toggleAiByokPanel));
  on("#btn-ai-save", "click", () => {
    saveAiByok().catch((err) => toast(T("ai.syncFailed", {
      error: (err && err.message) || String(err),
    }), true));
  });
  on("#btn-ai-clear", "click", () => {
    clearAiByok().catch((err) => toast(T("ai.syncFailed", {
      error: (err && err.message) || String(err),
    }), true));
  });
  on("#btn-start-session", "click", startSession);
  on("#btn-reset-draft", "click", resetDraft);
  /* The stale plan's controls: "🔄 Regenerate" swaps the offending rows,
   * "✕ Close" acknowledges the banner for this draft (#66) and stops its own
   * event there so the sibling re-generation never fires by accident, and the
   * confirmation's "✅ Start anyway" saves the unchanged draft while
   * "↩️ Cancel" only closes the sheet. */
  on("#btn-regenerate-stale", "click", () => {
    regenerateStale().catch((err) => toast(T("toast.regenerateFailed", { error: err.message }), true));
  });
  on("#btn-stale-close", "click", (event) => {
    event.stopPropagation();
    acknowledgeStale();
  });
  on("#btn-start-confirm-ok", "click", () => {
    closeStartConfirm();
    createSession().catch((err) => toast(T("toast.sessionStartFailed", { error: err.message }), true));
  });
  on("#btn-start-confirm-cancel", "click", closeStartConfirm);
  on("#btn-refresh-history", "click", refreshHistory);
  /* "Repeat as draft" on "Session": the same read-only load as the
   * history card's "Repeat". */
  on("#btn-repeat-session", "click", () => {
    if (!state.session) return;
    repeatSession(state.session.id).catch((err) =>
      toast(T("toast.repeatFailed", { error: err.message }), true));
  });
  on("#btn-picker-close", "click", closePicker);

  on("#workout-output", "click", (event) => {
    if (handleExerciseMenuClick(event)) return;
    const photosButton = event.target.closest("[data-photos-toggle]");
    if (photosButton) {
      togglePhotos(photosButton);
      return;
    }
    const stepsButton = event.target.closest("[data-draft-steps]");
    if (stepsButton) {
      toggleDraftSteps(stepsButton);
      return;
    }
    const coachButton = event.target.closest("[data-coach-toggle]");
    if (coachButton) {
      togglePanel(coachButton);
      return;
    }
    if (handleCoachClick(event)) return;
    const suggestion = event.target.closest("[data-open-exercise]");
    if (suggestion) {
      const exerciseId = Number(suggestion.dataset.openExercise);
      deferAfterTap(() => openCatalogDetail(exerciseId));
      return;
    }
    const draftMove = event.target.closest("[data-draft-move]");
    if (draftMove) {
      moveDraftExercise(
        Number(draftMove.dataset.draftMove),
        draftMove.dataset.draftMoveGroup,
        Number(draftMove.dataset.moveDir),
      );
      return;
    }
    const pinButton = event.target.closest("[data-pin-id]");
    if (pinButton) {
      togglePin(pinButton.dataset.pinGroup, Number(pinButton.dataset.pinId));
      return;
    }
    const addButton = event.target.closest("[data-add-group]");
    if (addButton) {
      const groupId = addButton.dataset.addGroup;
      deferAfterTap(() => {
        openPicker(groupId, null, "add");
      });
      return;
    }
    const swapButton = event.target.closest("[data-swap-id]");
    if (swapButton) {
      swapExercise(swapButton.dataset.swapGroup, Number(swapButton.dataset.swapId));
      return;
    }
    const pickButton = event.target.closest("[data-pick-id]");
    if (pickButton) {
      const groupId = pickButton.dataset.pickGroup;
      const exerciseId = Number(pickButton.dataset.pickId);
      deferAfterTap(() => {
        openPicker(groupId, exerciseId);
      });
      return;
    }
    const removeButton = event.target.closest("[data-remove-id]");
    if (removeButton) {
      removeExercise(removeButton.dataset.removeGroup, Number(removeButton.dataset.removeId));
    }
  });

  on("#picker-search", "input", (event) => {
    if (!state.picker) return;
    state.picker.query = event.target.value;
    renderPicker();
  });

  on("#picker-list", "click", (event) => {
    const item = event.target.closest("[data-pick-exercise]");
    if (!item) return;
    applyPick(Number(item.dataset.pickExercise));
  });

  on("#picker", "click", (event) => {
    if (event.target === $("#picker")) closePicker();
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && state.appMenu && state.appMenu.open) {
      closeAppMenu();
      return;
    }
    if (event.key === "Escape" && state.picker) closePicker();
  });

  on("#session-output", "click", (event) => {
    if (handleExerciseMenuClick(event)) return;
    if (event.target.closest("[data-session-retry]")) {
      loadSession();
      return;
    }
    const setsToggle = event.target.closest("[data-sets-toggle]");
    if (setsToggle) {
      const rowId = Number(setsToggle.dataset.setsToggle);
      deferAfterTap(() => toggleSessionSets(rowId));
      return;
    }
    const setTick = event.target.closest("[data-set-tick]");
    if (setTick) {
      tickSessionSet(Number(setTick.dataset.setTick), Number(setTick.dataset.setIndex));
      return;
    }
    const setRemove = event.target.closest("[data-set-remove]");
    if (setRemove) {
      removeSessionSet(Number(setRemove.dataset.setRemove), Number(setRemove.dataset.setIndex));
      return;
    }
    const setsAdd = event.target.closest("[data-sets-add]");
    if (setsAdd) {
      addSessionSet(Number(setsAdd.dataset.setsAdd));
      return;
    }
    const setsCopy = event.target.closest("[data-sets-copy]");
    if (setsCopy) {
      copyLastSessionSets(Number(setsCopy.dataset.setsCopy));
      return;
    }
    const noteEdit = event.target.closest("[data-session-note-edit]");
    if (noteEdit) {
      const itemId = Number(noteEdit.dataset.sessionNoteEdit);
      deferAfterTap(() => openSessionNoteEditor(itemId));
      return;
    }
    const noteCancel = event.target.closest("[data-session-note-cancel]");
    if (noteCancel) {
      closeSessionNoteEditor(Number(noteCancel.dataset.sessionNoteCancel));
      return;
    }
    const noteSave = event.target.closest("[data-session-note-save]");
    if (noteSave) {
      saveSessionNote(Number(noteSave.dataset.sessionNoteSave));
      return;
    }
    const restButton = event.target.closest("[data-rest-start]");
    if (restButton) {
      startRestTimerForRow(Number(restButton.dataset.restStart));
      return;
    }
    const photosButton = event.target.closest("[data-photos-toggle]");
    if (photosButton) {
      togglePhotos(photosButton);
      return;
    }
    const sessionStepsButton = event.target.closest("[data-session-steps-toggle]");
    if (sessionStepsButton) {
      toggleSessionSteps(sessionStepsButton);
      return;
    }
    const stepsButton = event.target.closest("[data-steps-toggle]");
    if (stepsButton) {
      togglePanel(stepsButton);
      return;
    }
    const coachButton = event.target.closest("[data-coach-toggle]");
    if (coachButton) {
      togglePanel(coachButton);
      return;
    }
    if (handleCoachClick(event)) return;
    const suggestion = event.target.closest("[data-open-exercise]");
    if (suggestion) {
      const exerciseId = Number(suggestion.dataset.openExercise);
      deferAfterTap(() => openCatalogDetail(exerciseId));
      return;
    }
    const addGroup = event.target.closest("[data-session-add]");
    if (addGroup) {
      const groupId = addGroup.dataset.sessionAdd;
      deferAfterTap(() => {
        openPicker(groupId, null, "add", "session");
      });
      return;
    }
    const sessionMove = event.target.closest("[data-session-move]");
    if (sessionMove) {
      moveSessionExercise(
        Number(sessionMove.dataset.sessionMove),
        Number(sessionMove.dataset.moveDir),
      );
      return;
    }
    const pickRow = event.target.closest("[data-session-pick]");
    if (pickRow) {
      const groupId = pickRow.dataset.sessionGroup;
      const sessionExerciseId = Number(pickRow.dataset.sessionPick);
      deferAfterTap(() => {
        openPicker(groupId, null, "replace", "session", sessionExerciseId);
      });
      return;
    }
    const swapRow = event.target.closest("[data-session-swap]");
    if (swapRow) {
      swapSessionExercise(Number(swapRow.dataset.sessionSwap));
      return;
    }
    const removeRow = event.target.closest("[data-session-remove]");
    if (removeRow) {
      removeSessionExercise(Number(removeRow.dataset.sessionRemove));
      return;
    }
    const button = event.target.closest("[data-toggle-exercise]");
    if (!button) return;
    toggleExercise(Number(button.dataset.toggleExercise));
  });

  /* Per-set numeric edits commit on `change` (which fires on blur and on
   * Enter) and again on `blur` as a safety net; the handler skips a value that
   * already matches the current set, so the pair never sends two requests. */
  const sessionSetEdit = (event) => {
    const input = event.target.closest("[data-set-field]");
    if (!input) return;
    const row = input.closest("[data-session-exercise-id]");
    if (!row) return;
    editSessionSetField(
      Number(row.dataset.sessionExerciseId),
      Number(input.dataset.setIndex),
      input.dataset.setField,
      input.value,
    );
  };
  on("#session-output", "change", sessionSetEdit);
  if ($("#session-output")) {
    $("#session-output").addEventListener("blur", sessionSetEdit, true);
  }

  /* Both screens reorder the same way, and through Pointer Events only: one
   * implementation covers a finger and a mouse (HTML5 drag-and-drop never fires
   * for touch). The listeners live on the two list containers, so a re-render
   * never leaves a stale directive behind; pointer capture keeps the moves and
   * the release coming back to the handle that started the drag. */
  ["#workout-output", "#session-output"].forEach((selector) => {
    on(selector, "pointerdown", startRowDrag);
    on(selector, "pointermove", overRowDrag);
    on(selector, "pointerup", dropRowDrag);
    on(selector, "pointercancel", cancelRowDrag);
    /* Capture can be lost without an up/cancel (a re-render replaces the row):
     * treat that as a cancel so the drag state can never stick. */
    on(selector, "lostpointercapture", cancelRowDrag);
  });

  /* A tap anywhere outside an open ⋯ menu closes it (the trigger and the menu
   * itself are handled by their own listener above). */
  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-menu-toggle]")) return;
    if (event.target.closest(".exercise__menu")) return;
    closeExerciseMenus();
  });

  ["#session-date", "#session-duration", "#session-calories", "#session-weight"].forEach((selector) => {
    on(selector, "change", () => saveMetrics());
  });

  /* Rest bar controls live outside `#session-output`, so they survive every
   * list re-render. */
  on("#rest-timer", "click", (event) => {
    const adjust = event.target.closest("[data-rest-adjust]");
    if (adjust) {
      adjustRestTimer(Number(adjust.dataset.restAdjust));
      return;
    }
    if (event.target.closest("[data-rest-stop]") || event.target.closest("[data-rest-close]")) {
      stopRestTimer();
      return;
    }
    if (event.target.closest("[data-rest-repeat]")) repeatRestTimer();
  });

  on("#btn-workout-pause", "click", toggleWorkoutTimer);
  on("#btn-workout-dock-pause", "click", toggleWorkoutTimer);
  on("#btn-workout-dock-jump", "click", jumpToWorkoutTimer);
  on("#btn-workout-reset", "click", resetWorkoutTimer);
  on("#btn-workout-record", "click", () => {
    recordWorkoutDuration().catch((err) => toast(T("toast.notSaved", { error: err.message }), true));
  });

  setupWorkoutTimerDockObserver();
  window.addEventListener("resize", () => {
    refreshKeyboardClosedHeight();
    observeWorkoutTimerVisibility();
    renderTimerDock();
  });

  /* Android Chrome only: the tap lands on a text-entry control that is already
   * focused while no keyboard is showing; blur only, so the browser's own tap
   * focus action re-focuses it with a fresh InputConnection (a synchronous
   * blur + focus is coalesced and never reaches InputMethodManager). Healthy
   * taps never match. After a tab bar switch an armed warmup first focuses an
   * unfocused field inside the gesture and blurs it on the next frame, before
   * the browser's own tap focus arrives (issue #140). */
  document.addEventListener("pointerdown", (event) => {
    if (!isAndroidChrome()) return;
    const el = event.target && event.target.closest ? event.target.closest("textarea, input") : null;
    if (!el || !isTextEntry(el)) return;
    const warmupPending = androidImeWarmupPending;
    androidImeWarmupPending = false;
    if (keyboardLikelyOpen()) return;
    if (document.activeElement === el) {
      el.blur();
      return;
    }
    if (!warmupPending) return;
    let released = false;
    let frame = 0;
    const release = () => {
      released = true;
      if (frame && typeof window.cancelAnimationFrame === "function") {
        window.cancelAnimationFrame(frame);
        frame = 0;
      }
      window.removeEventListener("pointerup", release, { capture: true });
      window.removeEventListener("pointercancel", release, { capture: true });
    };
    window.addEventListener("pointerup", release, { once: true, capture: true });
    window.addEventListener("pointercancel", release, { once: true, capture: true });
    el.focus({ preventScroll: true });
    frame = window.requestAnimationFrame(() => {
      frame = 0;
      window.removeEventListener("pointerup", release, { capture: true });
      window.removeEventListener("pointercancel", release, { capture: true });
      if (!released && document.activeElement === el && !keyboardLikelyOpen()) el.blur();
    });
  }, true);

  /* Both displays re-derive from their timestamps when the tab returns: a
   * throttled background interval cannot leave them behind. */
  document.addEventListener("visibilitychange", () => {
    renderRestTimer();
    renderWorkoutTimer();
    renderTimerDock();
    if (!document.hidden) {
      reconcileStoredLanguage();
      checkForServiceWorkerUpdate();
    }
  });
  window.addEventListener("focus", () => {
    renderRestTimer();
    renderWorkoutTimer();
    renderTimerDock();
    reconcileStoredLanguage();
    checkForServiceWorkerUpdate();
  });

  on("#session-feedback", "click", handleFeedbackClick);
  on("#session-discomfort", "change", () => {
    state.feedback.discomfortTouched = true;
    saveFeedback();
  });
  on("#session-notes", "input", () => {
    state.feedback.notesDirty = true;
  });
  on("#session-notes", "compositionstart", () => {
    state.feedback.notesComposing = true;
  });
  on("#session-notes", "compositionend", () => {
    state.feedback.notesComposing = false;
  });
  on("#session-notes", "change", saveFeedback);
  on("#btn-debrief", "click", requestDebrief);
  on("#btn-finish-session", "click", finishSession);

  on("#history-digest", "click", handleHistoryDigestClick);

  on("#history-output", "click", (event) => {
    /* "Repeat" must be handled before the card's own open handler and next
     * to "Delete": both are buttons inside the clickable card. */
    const repeatButton = event.target.closest("[data-repeat-session]");
    if (repeatButton) {
      repeatSession(Number(repeatButton.dataset.repeatSession)).catch((err) =>
        toast(T("toast.repeatFailed", { error: err.message }), true));
      return;
    }
    const deleteButton = event.target.closest("[data-delete-session]");
    if (deleteButton) {
      deleteSession(Number(deleteButton.dataset.deleteSession)).catch((err) =>
        toast(T("toast.notDeleted", { error: err.message }), true));
      return;
    }
    const card = event.target.closest("[data-open-session]");
    if (!card) return;
    /* F11: a past session opens read-only inside History — never `openSession()`,
     * which would replace the active workout on the Session tab. */
    openHistoryDetail(Number(card.dataset.openSession)).catch((err) =>
      toast(T("toast.sessionOpenFailed", { error: err.message }), true));
  });

  on("#btn-history-back", "click", () => deferAfterTap(closeHistoryDetail));
  on("#history-detail", "click", (event) => {
    /* The "How to perform" disclosure is the only interactive control inside the
     * read-only detail: a pure DOM toggle, no request and no write. */
    const stepsButton = event.target.closest("[data-steps-toggle]");
    if (stepsButton) togglePanel(stepsButton);
  });

  /* Catalog: every filter change is one server query, so the combinations are
   * evaluated by the same AND rules the API tests pin. */
  on("#catalog-groups", "click", (event) => {
    const chip = event.target.closest("[data-catalog-group]");
    if (!chip) return;
    applyCatalogFilters({ group: chip.dataset.catalogGroup });
  });

  on("#catalog-equipment", "change", (event) => {
    applyCatalogFilters({ equipment: event.target.value });
  });

  on("#catalog-level", "change", (event) => {
    applyCatalogFilters({ level: event.target.value });
  });

  on("#catalog-search", "input", (event) => {
    const value = event.target.value;
    clearTimeout(catalogSearchTimer);
    if (!value.trim() && state.catalog.intent.active) {
      /* An emptied field ends intent mode immediately: the banner must not
       * describe the whole catalog it is no longer showing. */
      applyCatalogFilters({ q: "" });
      return;
    }
    catalogSearchTimer = setTimeout(() => applyCatalogFilters({ q: value }), 200);
  });

  /* Enter submits the intent; typing never does (issue #35). */
  on("#catalog-search", "keydown", (event) => {
    if (event.key !== "Enter") return;
    if (event.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    submitCatalogIntent();
  });

  on("#catalog-search-ai", "click", () => {
    submitCatalogIntent();
  });

  on("#btn-catalog-intent-reset", "click", resetCatalogIntent);

  /* Catalog management: "Add exercise" opens its own screen (no modal), the
   * inactive toggle is one more filter, and both live in the catalog card. */
  on("#btn-catalog-create", "click", () => {
    deferAfterTap(() => {
      openCatalogCreate().catch((err) => toast(T("toast.createFormOpenFailed", { error: err.message }), true));
    });
  });

  on("#btn-catalog-create-back", "click", () => {
    deferAfterTap(closeCatalogCreate);
  });

  on("#catalog-inactive-toggle", "click", () => {
    applyCatalogFilters({
      only_inactive: state.catalog.filters.only_inactive !== true,
    });
  });

  on("#catalog-create", "submit", (event) => {
    event.preventDefault();
    submitCatalogCreate();
  });

  on("#catalog-create", "click", (event) => {
    if (event.target.closest("[data-create-cancel]")) {
      deferAfterTap(closeCatalogCreate);
      return;
    }
    const choose = event.target.closest("[data-photo-choose]");
    if (choose) {
      triggerPhotoInput(choose.dataset.photoChoose);
      return;
    }
    const replace = event.target.closest("[data-photo-replace]");
    if (replace) {
      triggerPhotoInput(replace.dataset.photoReplace);
      return;
    }
    const remove = event.target.closest("[data-photo-remove]");
    if (remove) clearCreatePhotoSlot(remove.dataset.photoRemove);
  });

  on("#catalog-create", "change", (event) => {
    const input = event.target.closest("[data-photo-input]");
    if (!input) return;
    const key = input.dataset.photoInput || "";
    if (key === "start" || key === "end") applyCreatePhotoFile(key, input);
  });

  on("#catalog-list", "click", (event) => {
    const photosButton = event.target.closest("[data-photos-toggle]");
    if (photosButton) {
      togglePhotos(photosButton);
      return;
    }
    const card = event.target.closest("[data-open-exercise]");
    if (!card) return;
    const exerciseId = Number(card.dataset.openExercise);
    deferAfterTap(() => openCatalogDetail(exerciseId));
  });

  on("#view-catalog-detail", "click", (event) => {
    const photosButton = event.target.closest("[data-photos-toggle]");
    if (photosButton) {
      togglePhotos(photosButton);
      return;
    }
    if (handleCoachClick(event)) return;
    /* The hide/restore chip owns its own request: it is an action, not a panel
     * toggle, so it must be read before the `[data-detail-panel]` branch. */
    if (event.target.closest("[data-exercise-active]")) {
      toggleExerciseActive();
      return;
    }
    /* One chip row, one open panel: "Coach" / "Note" / "Configure" are
     * peers, so the chip that opens one closes the other two. */
    const panelChip = event.target.closest("[data-detail-panel]");
    if (panelChip) {
      const panel = panelChip.dataset.detailPanel;
      deferAfterTap(() => toggleCatalogPanel(panel));
      return;
    }
    if (event.target.closest("[data-note-cancel]")) {
      setCatalogPanel(null);
      renderCatalogPanels();
      return;
    }
    if (event.target.closest("[data-note-save]")) {
      saveDetailNote();
      return;
    }
    if (event.target.closest("[data-config-save]")) {
      saveCatalogConfig();
      return;
    }
    if (event.target.closest("[data-config-cancel]")) {
      setCatalogPanel(null);
      renderCatalogPanels();
      return;
    }
    const photoChoose = event.target.closest("[data-photo-choose]");
    if (photoChoose && String(photoChoose.dataset.photoChoose || "").indexOf("config-") === 0) {
      triggerPhotoInput(photoChoose.dataset.photoChoose);
      return;
    }
    const photoReplace = event.target.closest("[data-photo-replace]");
    if (photoReplace && String(photoReplace.dataset.photoReplace || "").indexOf("config-") === 0) {
      triggerPhotoInput(photoReplace.dataset.photoReplace);
      return;
    }
    const photoRemove = event.target.closest("[data-photo-remove]");
    if (photoRemove && String(photoRemove.dataset.photoRemove || "").indexOf("config-") === 0) {
      removeConfigPhoto(String(photoRemove.dataset.photoRemove).slice("config-".length));
      return;
    }
    const suggestion = event.target.closest("[data-open-exercise]");
    if (suggestion) {
      const exerciseId = Number(suggestion.dataset.openExercise);
      deferAfterTap(() => openCatalogDetail(exerciseId));
      return;
    }
    if (event.target.closest("[data-catalog-steps-toggle]")) {
      /* Repaint through the detail path so the open state survives a language
       * switch; both step lists are already cached, so there is no refetch. */
      state.catalog.stepsOpen = !state.catalog.stepsOpen;
      renderCatalogDetail();
      return;
    }
    const langButton = event.target.closest("[data-instructions-lang]");
    if (langButton && state.catalog.detail) {
      /* Both step lists are already in the detail payload: the switch swaps the
       * list text in place, it never refetches. A tap on the displayed language
       * is a no-op. */
      const target = langButton.dataset.instructionsLang;
      const current = instructionStepsLang(state.catalog.detail, state.catalog.original);
      if (target && target !== current) {
        state.catalog.original = target !== LANG;
        renderInstructionsSteps(state.catalog.detail);
        syncInstructionsLangSwitch(state.catalog.detail);
      }
      return;
    }
    if (event.target.closest("#btn-catalog-back")) {
      deferAfterTap(closeCatalogDetail);
      return;
    }
    const addButton = event.target.closest("[data-add-to-workout]");
    if (addButton) {
      state.catalog.addOpen = !state.catalog.addOpen;
      addButton.setAttribute("aria-expanded", String(state.catalog.addOpen));
      renderCatalogAdd();
      return;
    }
    const commitButton = event.target.closest("[data-catalog-add]");
    if (commitButton) {
      commitCatalogAdd();
      return;
    }
    if (event.target.closest("[data-goto-workout]")) deferAfterTap(() => showView("workout"));
  });

  on("#view-catalog-detail", "change", (event) => {
    const input = event.target.closest("[data-photo-input]");
    if (!input) return;
    const key = input.dataset.photoInput || "";
    if (key.indexOf("config-") === 0) {
      applyConfigPhotoFile(key.slice("config-".length), input);
    }
  });

  $$(".tabbar__btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const view = btn.dataset.view;
      if (isAndroidChrome()) androidImeWarmupPending = true;
      if (typeof btn.blur === "function") btn.blur();
      deferAfterTap(() => showView(view));
    });
  });
}

/* ------------------------------------------------------- update prompt */
/* The shell's own release tag, baked into static/build-info.js by the build
 * (Dockerfile / scripts/build_static.py). The repository placeholder is empty,
 * so local dev runs fall back to /api/version and never fake an update prompt. */
function runningBuildVersion() {
  try {
    if (typeof window === "undefined" || !window) return "";
    return String(window.__GYM_BUILD_VERSION__ || "").trim();
  } catch (err) {
    return "";
  }
}

/* The update prompt is a version-mismatch verdict only: visible iff both the
 * server release and the running shell build version are known and differ.
 * Boot, foreground resume, the menu check and service-worker signals all use
 * this one helper. */
function applyUpdateStatus(latest) {
  const server = typeof latest === "string" ? latest.trim() : (latest ? String(latest) : "");
  const running = runningBuildVersion();
  const mismatch = Boolean(server && running && server !== running);
  const banner = $("#update-banner");
  if (banner) banner.hidden = !mismatch;
  return mismatch;
}

/* Re-read the server release and re-evaluate the prompt. Service-worker
 * lifecycle signals only trigger this check; failures stay silent. */
async function refreshServerVersion() {
  try {
    const data = await api("/api/version", { cache: "no-store" });
    const latest = data && data.version;
    if (!latest) return false;
    state.latestVersion = latest;
    return applyUpdateStatus(latest);
  } catch (err) {
    return false;
  }
}

/* Foreground resume asks the server for the current release and nudges the
 * browser to revalidate `/sw.js` at most once per five minutes. Missing
 * support, slow networks and offline errors are silent; the prompt only
 * appears when the server version differs from the running shell build
 * version and this path never reloads. */
function checkForServiceWorkerUpdate() {
  const now = Date.now();
  if (lastSwUpdateCheckAt !== null && now - lastSwUpdateCheckAt < SW_UPDATE_CHECK_INTERVAL_MS) return;
  lastSwUpdateCheckAt = now;
  const sw = typeof navigator !== "undefined" && navigator.serviceWorker
    ? navigator.serviceWorker
    : null;
  const registrationCheck = sw && typeof sw.getRegistration === "function"
    ? sw.getRegistration()
      .then((registration) => {
        if (!registration || typeof registration.update !== "function") return undefined;
        return registration.update();
      })
      .catch(() => { /* offline or unavailable: the app stays usable */ })
    : Promise.resolve();
  const serverCheck = refreshServerVersion();
  return Promise.all([registrationCheck, serverCheck])
    .then(() => undefined)
    .catch(() => { /* offline or unavailable: the app stays usable */ });
}

/* A new worker claiming or activating this page only triggers a version
 * re-check; the page reloads solely because the user tapped "Update" — an
 * auto-reload would discard a workout in progress and a first-install claim
 * with matching versions must never show a prompt. */
function initUpdatePrompt() {
  const banner = $("#update-banner");
  const button = $("#btn-update");
  if (button) button.addEventListener("click", () => window.location.reload());
  if (!banner || !("serviceWorker" in navigator)) return;
  if (typeof navigator.serviceWorker.addEventListener !== "function") return;

  navigator.serviceWorker.addEventListener("message", (event) => {
    if (!event.data || event.data.type !== "sw-updated") return;
    refreshServerVersion();
  });
  /* A new worker claiming this page during slow boot must still re-check the
   * versions; a fresh install with matching versions stays quiet. */
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    refreshServerVersion();
  });
}

/* Registered at the earliest synchronous startup point (before boot awaits
 * any fetch): a new worker activating during slow boot must not miss the
 * update prompt. The static `/app/` bundle registers its own `/app/sw.js`
 * relative to the page; Docker keeps the root-absolute `/sw.js` untouched. */
function registerServiceWorkerEarly() {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return;
  const swUrl = typeof window !== "undefined" && window.__GYM_RUNTIME__ === "local" ? "sw.js" : "/sw.js";
  navigator.serviceWorker.register(swUrl).catch(() => { /* offline support is optional */ });
}

async function loadVersion() {
  state.version = null;
  state.latestVersion = null;
  const el = $("#app-version");
  const running = runningBuildVersion();
  /* Offline boot still names the running shell build. */
  if (el) el.textContent = running;
  try {
    const data = await api("/api/version");
    if (!data || !data.version) throw new Error("missing version");
    state.version = data.version;
    state.latestVersion = data.version;
    if (el && !running) el.textContent = data.version;
    applyUpdateStatus(data.version);
  } catch (err) {
    // Never invent a version: if the endpoint fails the footer keeps the
    // shell build version when present and stays empty otherwise.
    state.version = null;
    state.latestVersion = null;
    if (el && !running) el.textContent = "";
    applyUpdateStatus(null);
    console.error("Failed to load app version:", err);
  }
}

async function boot() {
  refreshKeyboardClosedHeight();
  wireEvents();
  await loadVersion();
  await loadSettings();
  /* Local mode: show the install tip (after settings reconciled the stored
   * language) and apply saved BYOK credentials before the first
   * /api/ai/status read. Docker mode keeps both hidden/untouched. */
  renderInstallTip();
  await initLocalByok();
  await loadAiStatus();
  syncAppMenuRows();
  updateMenuSummaries();
  updateMenuConnection();
  syncCatalogAiTrigger();
  await loadTemplates();
  await loadMuscleGroups();
  renderWorkout();
  /* Deliberately not awaited: the last-session hint and its cyclic preselection
   * are a convenience, not a dependency of startup (a failure keeps the first
   * template and hides the hint). */
  loadLastSessionHint();
  await loadSession();
  showView("workout");
  syncLanguageControls();
  /* The splash is normally hidden by the worker's "ready" event; this covers
   * runtimes/stubs that complete the boot without emitting it. */
  hideLocalSplash();
}

/* Local mode: reveal the startup splash the moment app.js executes. Docker
 * mode leaves the shell's default hidden splash untouched. The update prompt
 * and service-worker registration run synchronously here, before the first
 * boot() await, so an early activation still shows the banner. */
initLocalSplash();
initUpdatePrompt();
initInstallPrompt();
registerServiceWorkerEarly();

document.addEventListener("DOMContentLoaded", boot);
