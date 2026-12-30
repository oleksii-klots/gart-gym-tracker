/* Pure draft helpers for the pre-save workout editor.
 *
 * The generated workout is a proposal. Until the user taps «Почати тренування»
 * the plan only lives here, in the browser: these functions mutate that draft
 * and describe its conflicts with the rotation rules. No DOM, no network, no
 * persistence — so the behaviour can be unit-tested under plain node.
 *
 * Loaded before app.js as a classic script; also exported for node tests.
 */
(function (global) {
  "use strict";

  /* Curated photo frames are static files rewritten wholesale on a photo
   * refresh; the query value makes old browser/Service Worker entries miss.
   * Bump alongside CACHE_NAME whenever anything under static/exercises/
   * changes. */
  const PHOTO_ASSET_VERSION = "gym-tracker-v78";

  function clone(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function ids(workout) {
    if (!workout || !Array.isArray(workout.groups)) return [];
    return workout.groups.flatMap((group) => group.exercise_ids.slice());
  }

  function count(workout) {
    if (!workout || !Array.isArray(workout.groups)) return 0;
    return workout.groups.reduce((total, group) => total + group.exercises.length, 0);
  }

  function recount(workout) {
    workout.total_exercises = count(workout);
    return workout;
  }

  /* A session must contain at least one exercise: removing every entry leaves
   * nothing the save endpoint would accept, so the save button goes away. */
  function canSave(workout) {
    return count(workout) > 0;
  }

  function findGroup(workout, groupId) {
    if (!workout || !Array.isArray(workout.groups)) return null;
    return workout.groups.find((group) => group.muscle_group_id === groupId) || null;
  }

  function remove(workout, groupId, exerciseId) {
    const group = findGroup(workout, groupId);
    if (!group) return workout;
    group.exercises = group.exercises.filter((exercise) => exercise.id !== exerciseId);
    group.exercise_ids = group.exercises.map((exercise) => exercise.id);
    return recount(workout);
  }

  /* Replace in place: the picked exercise takes the exact slot of the one it
   * replaces, so the order of the rest of the draft is untouched. */
  function replace(workout, groupId, exerciseId, replacement) {
    const group = findGroup(workout, groupId);
    if (!group || !replacement) return workout;
    const position = group.exercises.findIndex((exercise) => exercise.id === exerciseId);
    if (position === -1) return workout;
    group.exercises[position] = replacement;
    group.exercise_ids[position] = replacement.id;
    return recount(workout);
  }

  /* Add mode appends to the end of a group instead of taking a slot: the group
   * holds as many exercises as the user wants (no cap). A duplicate is refused
   * because a saved session cannot contain the same exercise twice. */
  function add(workout, groupId, exercise) {
    const group = findGroup(workout, groupId);
    if (!group || !exercise) return workout;
    if (ids(workout).includes(exercise.id)) return workout;
    group.exercises.push(exercise);
    group.exercise_ids.push(exercise.id);
    return recount(workout);
  }

  function wants(workout, exerciseId) {
    return ids(workout).includes(exerciseId);
  }

  /* -------------------------------------------------- in-group order (#43) */
  /* A manual order is a draft edit like «Замінити» or «Прибрати»: it lives in
   * the draft object and dies with it, so a pin never has to be invented and
   * nothing is persisted here. Both steps are pure so the renumbering can be
   * unit-tested under node. */

  /* The same list with the item at `from` moved to `to`. An out-of-range index
   * is a no-op instead of a silent truncation. */
  function reorderedIds(list, from, to) {
    const next = Array.isArray(list) ? list.slice() : [];
    if (!Number.isInteger(from) || !Number.isInteger(to)) return next;
    if (from === to || from < 0 || from >= next.length) return next;
    if (to < 0 || to >= next.length) return next;
    const [moved] = next.splice(from, 1);
    next.splice(to, 0, moved);
    return next;
  }

  /* Move one row inside its own muscle group. Reordering across groups is not
   * a draft edit the screen offers, so the group is looked up by id and a
   * missing group changes nothing. */
  function moveWithinGroup(workout, groupId, from, to) {
    const group = findGroup(workout, groupId);
    if (!group) return null;
    const order = reorderedIds(group.exercises.map((exercise) => exercise.id), from, to);
    if (order.length !== group.exercises.length) return null;
    if (order.every((id, index) => id === group.exercises[index].id)) return workout;
    const byId = new Map(group.exercises.map((exercise) => [exercise.id, exercise]));
    group.exercises = order.map((id) => byId.get(id));
    group.exercise_ids = order.slice();
    return recount(workout);
  }

  function normalizeQuery(query) {
    return String(query == null ? "" : query).trim().toLowerCase();
  }

  /* Search covers the Ukrainian display name and the English original when the
   * library row carries one (`name_en` is null for hand-seeded exercises). */
  function matchesQuery(exercise, query) {
    const needle = normalizeQuery(query);
    if (!needle) return true;
    const haystack = [exercise.name, exercise.name_en]
      .filter((value) => typeof value === "string" && value)
      .join(" ")
      .toLowerCase();
    return haystack.includes(needle);
  }

  function filterPool(exercises, query) {
    if (!Array.isArray(exercises)) return [];
    return exercises.filter((exercise) => matchesQuery(exercise, query));
  }

  /* Server query for the catalog's combined filters. Only the filters the user
   * actually set become parameters, so «Усі» clears one filter (its parameter
   * disappears) while the others stay applied. `only_inactive` is the one
   * boolean: it is appended only while the «Показати вимкнені» toggle is on,
   * and the active list is the bare query without it. The API's active +
   * inactive view is never requested from the catalog. */
  function catalogQuery(filters) {
    const values = filters || {};
    const params = [];
    ["group", "q", "equipment", "level"].forEach((key) => {
      const raw = values[key];
      const text = typeof raw === "string" ? raw.trim() : "";
      if (text) params.push(`${key}=${encodeURIComponent(text)}`);
    });
    if (values.only_inactive === true) params.push("only_inactive=true");
    return params.length ? `?${params.join("&")}` : "";
  }

  /* Append an exercise to a draft of any composition. A group the draft does
   * not hold yet gets a new block at the end: there is no training-day
   * restriction any more, so the only question is where the row lands. The
   * caller keeps its own manual-pick bookkeeping; a duplicate changes nothing. */
  function addToDraft(workout, exercise) {
    if (!workout || !exercise) return workout;
    if (ids(workout).includes(exercise.id)) return workout;
    let group = findGroup(workout, exercise.muscle_group_id);
    if (!group) {
      group = {
        muscle_group_id: exercise.muscle_group_id,
        muscle_group_name: exercise.muscle_group_name || exercise.muscle_group_id,
        exercise_ids: [],
        exercises: [],
      };
      if (!Array.isArray(workout.groups)) workout.groups = [];
      workout.groups.push(group);
    }
    group.exercises.push(exercise);
    group.exercise_ids.push(exercise.id);
    return recount(workout);
  }

  function isRisky(exercise) {
    return Boolean(exercise) && exercise.shoulder_safe === false;
  }

  /* ------------------------------------------------- stale plan (#63) */
  /* The draft rows an active zone rules out, in draft order. Pure: the caller
   * keeps the answer in memory and decides what to do with it — nothing here
   * removes, replaces or persists anything. `zones` is the active set, so a row
   * risky only for an inactive zone is not returned; an empty or unknown set
   * (and a missing workout) is `[]`, never a throw. */
  function staleRows(workout, zones) {
    const active = Array.isArray(zones) ? zones : [];
    if (!active.length) return [];
    if (!workout || !Array.isArray(workout.groups)) return [];
    const rows = [];
    workout.groups.forEach((group) => {
      if (!group || !Array.isArray(group.exercises)) return;
      group.exercises.forEach((exercise) => {
        if (!exercise) return;
        const risky = Array.isArray(exercise.risk_zones) ? exercise.risk_zones : [];
        const hit = risky.filter((zone) => active.includes(zone));
        if (!hit.length) return;
        rows.push({
          exerciseId: exercise.id,
          groupId: group.muscle_group_id,
          name: exercise.name,
          zones: hit,
        });
      });
    });
    return rows;
  }

  /* The English original to show beneath the Ukrainian name, or null when the
   * row has none (seeded rows) — the UI then renders no subtitle at all. */
  function englishName(exercise) {
    const value = exercise && exercise.name_en;
    return typeof value === "string" && value.trim() ? value.trim() : null;
  }

  /* Photo pair checked in for curated exercises: `0.webp` is the start position,
   * `1.webp` the end. Seeded rows carry no `source_id` and therefore no photos —
   * the UI omits the control entirely rather than pointing at a missing file.
   *
   * Docker serves the app from `/`, so the historical root-absolute `/static/...`
   * URL stays byte-identical there. The static offline build is hosted under
   * `/app/`, where a root-absolute path would 404: local mode resolves the pair
   * relative to the document (`./static/exercises/...`). The optional `runtime`
   * argument lets node tests pin either mode without a browser window. */
  function assetBase(runtime) {
    const mode = runtime === undefined ? (global && global.__GYM_RUNTIME__) : runtime;
    return mode === "local" ? "./static" : "/static";
  }

  function photoFrames(exercise, runtime) {
    if (!exercise) return null;
    /* Stored custom pair (#119): the API serves the two frames under the
     * exercise id and `?v=` busts the browser cache after a replace. A session
     * row carries its own row id plus the referenced `exercise_id` (the comment
     * on `fromSession` says the same), so the catalog id wins there. The same
     * URL works in Docker and local mode because local mode loads it through
     * `transportFetch` rather than letting the <img> hit `/api/` directly. */
    const exerciseId = exercise.exercise_id != null ? exercise.exercise_id : exercise.id;
    if (exercise.has_custom_photos === true && exerciseId != null) {
      const stamp = encodeURIComponent(exercise.photo_updated_at || "");
      const base = `/api/exercises/${encodeURIComponent(exerciseId)}/photos`;
      const suffix = stamp ? `?v=${stamp}` : "";
      return { start: `${base}/0.webp${suffix}`, end: `${base}/1.webp${suffix}`, custom: true };
    }
    if (typeof exercise.source_id !== "string" || !exercise.source_id) {
      return null;
    }
    const base = `${assetBase(runtime)}/exercises/${encodeURIComponent(exercise.source_id)}`;
    const version = encodeURIComponent(PHOTO_ASSET_VERSION);
    return {
      start: `${base}/0.webp?v=${version}`,
      end: `${base}/1.webp?v=${version}`,
    };
  }

  /* ------------------------------------------------- continuity (issue #40) */
  /* The screen stops forgetting: the opposite day of the last session, its
   * relative date, an editable draft rebuilt from any saved session, and pins
   * that survive regeneration. All pure — the caller owns the state. */

  /* The cyclic template auto-selection: the index of the template that follows
   * the latest session's template, wrapping to the first. An ad-hoc session, a
   * deleted template, an unknown id or empty history all fall back to the first
   * stored template; no template at all is `-1` (the caller keeps «Свій день»). */
  function nextTemplateIndex(templates, lastTemplateId) {
    const list = Array.isArray(templates) ? templates : [];
    if (!list.length) return -1;
    if (lastTemplateId == null) return 0;
    const index = list.findIndex((template) => template && template.id === lastTemplateId);
    return index === -1 ? 0 : (index + 1) % list.length;
  }

  /* The ad-hoc selection a repeated session rebuilds when its template is gone:
   * one entry per muscle group in the order the session trained them, with the
   * count left to «Авто» so a group the user grew past four rows cannot make the
   * rebuilt selection ungeneratable. */
  function adHocGroupsFromSession(session) {
    const list = [];
    const seen = new Set();
    const items = session && Array.isArray(session.exercises) ? session.exercises : [];
    items.forEach((item) => {
      if (!item || !item.muscle_group_id || seen.has(item.muscle_group_id)) return;
      seen.add(item.muscle_group_id);
      list.push({ muscle_group_id: item.muscle_group_id, exercise_count: null });
    });
    return list;
  }

  /* Whole-day UTC stamp of a `YYYY-MM-DD` prefix, or null when the value is not
   * a date at all. Normalising both sides to UTC keeps the difference exact
   * across DST changes and time zones. */
  function isoDayStamp(value) {
    if (typeof value !== "string") return null;
    const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value.trim());
    if (!match) return null;
    const stamp = Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
    return Number.isFinite(stamp) ? stamp : null;
  }

  /* Ukrainian plural for a count of days: 1 день, 2–4 дні, 5+ днів, and the
   * 11–14 exception that also takes днів. */
  function dayWord(value) {
    const tens = Math.abs(value) % 100;
    const last = tens % 10;
    if (tens >= 11 && tens <= 14) return "днів";
    if (last === 1) return "день";
    if (last >= 2 && last <= 4) return "дні";
    return "днів";
  }

  /* Number of calendar days between two ISO dates (0 = today), or null when a
   * date is unparseable or in the future. Shared by the localized label
   * builders so the Ukrainian and English wording cannot drift apart. */
  function daysBetween(dateIso, todayIso) {
    const then = isoDayStamp(dateIso);
    const now = isoDayStamp(todayIso);
    if (then === null || now === null) return null;
    const days = Math.round((now - then) / 86400000);
    return days < 0 ? null : days;
  }

  /* «сьогодні» / «вчора» / «N днів тому». A future or unparseable date is not
   * guessed at: the raw ISO string is shown instead. */
  function formatRelativeDay(dateIso, todayIso) {
    const days = daysBetween(dateIso, todayIso);
    if (days === null) return typeof dateIso === "string" ? dateIso : "";
    if (days === 0) return "сьогодні";
    if (days === 1) return "вчора";
    return `${days} ${dayWord(days)} тому`;
  }

  /* A saved session -> a fresh editable draft. The catalog key of every row is
   * `exercise_id` (`id` on a session payload is `session_exercises.id`, which
   * would point at nothing after the draft is saved); group and exercise order
   * are the session's own. Steps travel with the payload, so «Як виконувати»
   * opens without a second request. */
  function fromSession(session) {
    const groups = [];
    const byGroup = new Map();
    const items = session && Array.isArray(session.exercises) ? session.exercises : [];

    items.forEach((item) => {
      const steps = Array.isArray(item.instructions) ? item.instructions.slice() : [];
      const exercise = {
        id: item.exercise_id,
        name: item.name,
        name_en: item.name_en,
        source_id: item.source_id,
        has_custom_photos: item.has_custom_photos === true,
        photo_updated_at: item.photo_updated_at || null,
        muscle_group_id: item.muscle_group_id,
        muscle_group_name: item.muscle_group_name,
        type: item.type,
        equipment: item.equipment,
        rep_range: item.rep_range,
        rest_seconds: item.rest_seconds,
        shoulder_safe: item.shoulder_safe,
        risk_zones: Array.isArray(item.risk_zones) ? item.risk_zones.slice() : [],
        has_steps: steps.length > 0,
        instructions: steps,
        instructionsLoaded: true,
      };
      if (item.notes != null) exercise.notes = item.notes;

      let group = byGroup.get(item.muscle_group_id);
      if (!group) {
        group = {
          muscle_group_id: item.muscle_group_id,
          muscle_group_name: item.muscle_group_name,
          exercise_ids: [],
          exercises: [],
        };
        byGroup.set(item.muscle_group_id, group);
        groups.push(group);
      }
      group.exercises.push(exercise);
      group.exercise_ids.push(exercise.id);
    });

    return recount({
      template_id: session ? session.template_id ?? null : null,
      template_name: session ? session.template_name || session.day_name || "" : "",
      total_exercises: 0,
      warnings: [],
      groups,
    });
  }

  /* Deterministic merge of the pinned exercises into a fresh proposal.
   *
   * Returns `{workout, dropped}`: with no pins `workout` IS the proposal object,
   * untouched, so regeneration behaves exactly as before. Otherwise every group
   * with pins places them first in pin order and fills the remaining slots from
   * the proposal's own exercises, never twice; the target count is the larger of
   * the proposal's count and the pin count, so pinning can add a row to a group
   * but never shrink another. A pin whose group the proposal no longer has (AI
   * `skip_groups`) is returned in `dropped` for the caller to unpin and name —
   * the skipped group is never resurrected. */
  function mergePinned(proposal, pinnedEntries) {
    const entries = Array.isArray(pinnedEntries) ? pinnedEntries : [];
    if (!entries.length) return { workout: proposal, dropped: [] };

    const groups = Array.isArray(proposal.groups) ? proposal.groups : [];
    const placed = new Set();
    const merged = groups.map((group) => {
      const pins = entries
        .filter((entry) => entry && entry.exercise && entry.groupId === group.muscle_group_id)
        .map((entry) => entry.exercise);
      const target = Math.max(group.exercises.length, pins.length);
      const exercises = [];
      pins.forEach((exercise) => {
        if (placed.has(exercise.id)) return;
        exercises.push(exercise);
        placed.add(exercise.id);
      });
      group.exercises.forEach((exercise) => {
        if (exercises.length >= target || placed.has(exercise.id)) return;
        exercises.push(exercise);
        placed.add(exercise.id);
      });
      return Object.assign({}, group, {
        exercises,
        exercise_ids: exercises.map((exercise) => exercise.id),
      });
    });

    const dropped = entries.filter(
      (entry) =>
        entry && entry.exercise && !groups.some((group) => group.muscle_group_id === entry.groupId)
    );

    return { workout: recount(Object.assign({}, proposal, { groups: merged })), dropped };
  }

  /* The API's editor context repeats the previous session's ids per muscle
   * group (`{group_id: [ids]}`); the older day-scoped shape was one flat list.
   * Both are accepted so the repeat budget is counted against every group the
   * workout touches, whatever shape arrived. */
  function previousIdsOf(context) {
    const value = context ? context.previous_exercise_ids : null;
    if (Array.isArray(value)) return new Set(value);
    const merged = new Set();
    if (value && typeof value === "object") {
      Object.values(value).forEach((list) => {
        if (Array.isArray(list)) list.forEach((id) => merged.add(id));
      });
    }
    return merged;
  }

  /* Soft, non-blocking conflicts between a manual choice and the generator's
   * rotation rules. Each message names the exercise/group or the repeat count,
   * so the banner is actionable; the caller keeps the user's choice regardless. */
  function draftWarnings(workout, context, manualIds) {
    if (!workout || !context) return [];
    const manual = manualIds instanceof Set ? manualIds : new Set(manualIds || []);
    const windowMap = context.window_exercise_ids || {};
    const windowSize = context.rotation_window;
    const warnings = [];

    workout.groups.forEach((group) => {
      const usedInWindow = windowMap[group.muscle_group_id] || [];
      group.exercises.forEach((exercise) => {
        if (!manual.has(exercise.id)) return;
        if (!usedInWindow.includes(exercise.id)) return;
        warnings.push(
          `«${exercise.name}» уже була в групі «${group.muscle_group_name}»`
          + ` серед останніх ${windowSize} тренувань — вікно ротації перевищено`
        );
      });
    });

    if (manual.size) {
      const previous = previousIdsOf(context);
      const repeats = ids(workout).filter((id) => previous.has(id)).length;
      if (repeats > context.allowed_repeats) {
        warnings.push(
          `Вправ із попереднього тренування: ${repeats}`
          + ` (дозволено ${context.allowed_repeats}) — повторів забагато`
        );
      }
    }

    return Array.from(new Set(warnings));
  }

  const Draft = {
    clone,
    ids,
    count,
    canSave,
    findGroup,
    remove,
    replace,
    add,
    wants,
    reorderedIds,
    moveWithinGroup,
    filterPool,
    normalizeQuery,
    catalogQuery,
    addToDraft,
    isRisky,
    staleRows,
    englishName,
    assetBase,
    PHOTO_ASSET_VERSION,
    photoFrames,
    nextTemplateIndex,
    adHocGroupsFromSession,
    formatRelativeDay,
    daysBetween,
    fromSession,
    mergePinned,
    draftWarnings,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = Draft;
  }
  if (global) {
    global.Draft = Draft;
  }
})(typeof window !== "undefined" ? window : null);
