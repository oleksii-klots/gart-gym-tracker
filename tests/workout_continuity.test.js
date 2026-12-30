/* Behavioural checks for workout continuity (issue #40): opposite-day default,
 * relative session dates, a draft rebuilt from a saved session, and pinned
 * exercises surviving regeneration.
 *
 * Run one case:   node tests/workout_continuity.test.js <case>
 * Run all cases:  node tests/workout_continuity.test.js
 *
 * tests/test_workout_continuity.py runs each case from a pytest test named
 * after the contract, so a failure points at the broken rule, not at "some JS".
 */
"use strict";

const assert = require("node:assert/strict");
const Draft = require("../static/draft.js");

function ex(id, name, nameEn, extra) {
  return Object.assign(
    {
      id,
      name,
      name_en: nameEn || null,
      source_id: null,
      muscle_group_id: "back",
      muscle_group_name: "Спина",
      type: "compound",
      equipment: "cable",
      rep_range: "8-12",
      rest_seconds: 90,
      shoulder_safe: true,
      active: true,
      notes: null,
    },
    extra || {}
  );
}

/* A generated proposal: back with three slots, calves with one. */
function proposal() {
  return {
    template_id: 1,
    template_name: "🏋️ День 1 · Спина / Груди / Руки",
    total_exercises: 4,
    warnings: [],
    groups: [
      {
        muscle_group_id: "back",
        muscle_group_name: "Спина",
        exercise_ids: [1, 2, 3],
        exercises: [
          ex(1, "Тяга верхнього блока", "Lat pulldown"),
          ex(2, "Тяга нижнього блока сидячи", "Seated cable row"),
          ex(3, "Тяга гантелі однією рукою", "One-arm dumbbell row"),
        ],
      },
      {
        muscle_group_id: "calves",
        muscle_group_name: "Гомілки",
        exercise_ids: [10],
        exercises: [ex(10, "Підйом на носки стоячи", "Standing calf raise", { muscle_group_id: "calves", muscle_group_name: "Гомілки" })],
      },
    ],
  };
}

/* A saved session payload: `id` is session_exercises.id, `exercise_id` the catalog id. */
function session() {
  return {
    id: 77,
    template_id: 2,
    template_name: "🦵 День 2 · Плечі / Ноги",
    date: "2026-12-07",
    complete: true,
    duration_minutes: 55,
    exercises: [
      {
        id: 501,
        exercise_id: 21,
        name: "Жим лежачи",
        name_en: "Bench press",
        source_id: "Barbell_Bench_Press",
        muscle_group_id: "chest",
        muscle_group_name: "Груди",
        type: "compound",
        equipment: "barbell",
        rep_range: "6-10",
        rest_seconds: 120,
        shoulder_safe: true,
        instructions: ["Ляжте на лаву", "Опустіть штангу до грудей"],
      },
      {
        id: 502,
        exercise_id: 22,
        name: "Розведення гантелей",
        name_en: "Dumbbell fly",
        source_id: null,
        muscle_group_id: "chest",
        muscle_group_name: "Груди",
        type: "isolation",
        equipment: "dumbbell",
        rep_range: "10-15",
        rest_seconds: 75,
        shoulder_safe: true,
        instructions: null,
      },
      {
        id: 503,
        exercise_id: 31,
        name: "Присідання",
        name_en: "Squat",
        source_id: null,
        muscle_group_id: "quadriceps",
        muscle_group_name: "Квадрицепс",
        type: "compound",
        equipment: "barbell",
        rep_range: "6-10",
        rest_seconds: 150,
        shoulder_safe: true,
        instructions: ["Поставте ноги на ширині плечей"],
        notes: "Коліно не виводити за носок",
      },
    ],
  };
}

const cases = {
  /* The cyclic auto-selection: the template after the latest session's, wrapping
   * to the first; an ad-hoc session, a deleted/unknown template or empty
   * history falls back to the first, and no template at all is -1. */
  nextTemplate() {
    const templates = [{ id: 1 }, { id: 2 }, { id: 3 }];
    assert.equal(Draft.nextTemplateIndex(templates, 1), 1);
    assert.equal(Draft.nextTemplateIndex(templates, 2), 2);
    assert.equal(Draft.nextTemplateIndex(templates, 3), 0);
    assert.equal(Draft.nextTemplateIndex(templates, null), 0);
    assert.equal(Draft.nextTemplateIndex(templates, 99), 0);
    assert.equal(Draft.nextTemplateIndex([], 1), -1);
    assert.equal(Draft.nextTemplateIndex(null, 1), -1);
    return { fromTwo: Draft.nextTemplateIndex(templates, 2), wraps: Draft.nextTemplateIndex(templates, 3) };
  },

  /* A session whose template is gone rebuilds the ad-hoc selection from its own
   * exercises: first appearance order, one entry per group, counts left «Авто». */
  adHocFromSession() {
    const groups = Draft.adHocGroupsFromSession(session());
    assert.deepEqual(groups.map((group) => group.muscle_group_id), ["chest", "quadriceps"]);
    assert.equal(groups[0].exercise_count, null);
    assert.deepEqual(Draft.adHocGroupsFromSession(null), []);
    assert.deepEqual(Draft.adHocGroupsFromSession({ exercises: [] }), []);
    return { groups: groups.map((group) => group.muscle_group_id) };
  },

  /* Ukrainian relative wording with the 1 / 2–4 / 5+ plural rule; a future or
   * unparseable date keeps the ISO string instead of guessing. */
  relativeDay() {
    const today = "2026-12-09";
    assert.equal(Draft.formatRelativeDay("2026-12-09", today), "сьогодні");
    assert.equal(Draft.formatRelativeDay("2026-12-08", today), "вчора");
    assert.equal(Draft.formatRelativeDay("2026-12-07", today), "2 дні тому");
    assert.equal(Draft.formatRelativeDay("2026-12-04", today), "5 днів тому");
    assert.equal(Draft.formatRelativeDay("2026-11-18", today), "21 день тому");
    assert.equal(Draft.formatRelativeDay("2026-11-22", today), "17 днів тому");
    assert.equal(Draft.formatRelativeDay("2026-12-12", today), "2026-12-12");
    assert.equal(Draft.formatRelativeDay("не дата", today), "не дата");
    assert.equal(Draft.formatRelativeDay(null, today), "");
    return {
      today: Draft.formatRelativeDay(today, today),
      yesterday: Draft.formatRelativeDay("2026-12-08", today),
      two: Draft.formatRelativeDay("2026-12-07", today),
      five: Draft.formatRelativeDay("2026-12-04", today),
      twentyOne: Draft.formatRelativeDay("2026-11-18", today),
    };
  },

  /* A saved session becomes a draft keyed by catalog ids: group order and
   * exercise order are the session's, the steps arrive already loaded, and the
   * total is recomputed from the rows. */
  fromSession() {
    const draft = Draft.fromSession(session());
    assert.equal(draft.template_id, 2);
    assert.equal(draft.template_name, "🦵 День 2 · Плечі / Ноги");
    assert.deepEqual(draft.warnings, []);
    assert.deepEqual(draft.groups.map((group) => group.muscle_group_id), ["chest", "quadriceps"]);
    assert.deepEqual(Draft.ids(draft), [21, 22, 31]);
    assert.deepEqual(draft.groups[0].exercise_ids, [21, 22]);
    /* exercise_id, never session_exercises.id */
    assert.equal(draft.groups[0].exercises[0].id, 21);
    assert.equal(draft.groups[0].exercises[0].id === 501, false);
    assert.equal(draft.total_exercises, 3);
    assert.equal(Draft.count(draft), 3);

    const [bench, fly] = draft.groups[0].exercises;
    assert.equal(bench.name, "Жим лежачи");
    assert.equal(bench.name_en, "Bench press");
    assert.equal(bench.source_id, "Barbell_Bench_Press");
    assert.equal(bench.muscle_group_id, "chest");
    assert.equal(bench.muscle_group_name, "Груди");
    assert.equal(bench.type, "compound");
    assert.equal(bench.equipment, "barbell");
    assert.equal(bench.rep_range, "6-10");
    assert.equal(bench.rest_seconds, 120);
    assert.equal(bench.shoulder_safe, true);
    assert.equal(bench.has_steps, true);
    assert.equal(bench.instructionsLoaded, true);
    assert.deepEqual(bench.instructions, ["Ляжте на лаву", "Опустіть штангу до грудей"]);

    /* An empty instruction list is a row without steps, not a pending fetch. */
    assert.equal(fly.has_steps, false);
    assert.deepEqual(fly.instructions, []);
    assert.equal(fly.instructionsLoaded, true);

    /* Notes travel only when the session carried them. */
    assert.equal(draft.groups[1].exercises[0].notes, "Коліно не виводити за носок");
    assert.equal(bench.notes, undefined);
    return { ids: Draft.ids(draft), total: draft.total_exercises };
  },

  /* One pinned exercise of a three-slot group stays first; the other two slots
   * are the freshly generated ones. */
  mergePinnedThreeSlots() {
    const plan = proposal();
    const pinned = { groupId: "back", exercise: ex(99, "Підтягування", "Pull-up") };
    const merged = Draft.mergePinned(Draft.clone(plan), [pinned]);
    const back = Draft.findGroup(merged.workout, "back");
    assert.deepEqual(back.exercise_ids, [99, 1, 2]);
    assert.equal(back.exercises.length, 3);
    assert.deepEqual(merged.dropped, []);
    assert.equal(merged.workout.total_exercises, 4);
    /* The proposal itself is never mutated. */
    assert.deepEqual(plan.groups[0].exercise_ids, [1, 2, 3]);
    return { ids: back.exercise_ids, total: merged.workout.total_exercises };
  },

  /* A fixed one-slot group (calves / core) keeps exactly the pinned row. */
  mergePinnedOneSlot() {
    const plan = proposal();
    const pinned = { groupId: "calves", exercise: ex(10, "Підйом на носки сидячи", "Seated calf raise", { muscle_group_id: "calves", muscle_group_name: "Гомілки" }) };
    const merged = Draft.mergePinned(Draft.clone(plan), [pinned]);
    const calves = Draft.findGroup(merged.workout, "calves");
    assert.deepEqual(calves.exercise_ids, [10]);
    assert.equal(calves.exercises.length, 1);
    /* The pinned row is the pinned object itself, not the proposal's row. */
    assert.equal(calves.exercises[0].name, "Підйом на носки сидячи");
    assert.deepEqual(Draft.findGroup(merged.workout, "back").exercise_ids, [1, 2, 3]);
    return { ids: calves.exercise_ids };
  },

  /* A pin the generator also picked appears once, in the pinned position, and
   * the group keeps its count. */
  mergePinnedDuplicate() {
    const plan = proposal();
    const pinned = { groupId: "back", exercise: plan.groups[0].exercises[1] };
    const merged = Draft.mergePinned(Draft.clone(plan), [pinned]);
    const back = Draft.findGroup(merged.workout, "back");
    assert.deepEqual(back.exercise_ids, [2, 1, 3]);
    assert.equal(new Set(Draft.ids(merged.workout)).size, Draft.ids(merged.workout).length);
    assert.equal(back.exercises.length, 3);
    assert.equal(merged.workout.total_exercises, 4);
    return { ids: back.exercise_ids };
  },

  /* More pins than the proposal had in that group grows the group to the pin
   * count instead of dropping the pins. */
  mergePinnedGrowsGroup() {
    const plan = proposal();
    const pins = [
      { groupId: "calves", exercise: ex(11, "Підйом на носки стоячи", "Calf raise", { muscle_group_id: "calves", muscle_group_name: "Гомілки" }) },
      { groupId: "calves", exercise: ex(12, "Підйом на носки в тренажері", "Machine calf raise", { muscle_group_id: "calves", muscle_group_name: "Гомілки" }) },
    ];
    const merged = Draft.mergePinned(Draft.clone(plan), pins);
    const calves = Draft.findGroup(merged.workout, "calves");
    assert.deepEqual(calves.exercise_ids, [11, 12]);
    assert.equal(merged.workout.total_exercises, 5);
    return { ids: calves.exercise_ids, total: merged.workout.total_exercises };
  },

  /* A group the new proposal dropped (AI steering) is never resurrected: the
   * pin is returned to the caller so it can be unpinned and named. */
  mergePinnedMissingGroup() {
    const plan = proposal();
    plan.groups = plan.groups.filter((group) => group.muscle_group_id !== "calves");
    const pinned = { groupId: "calves", exercise: ex(10, "Підйом на носки стоячи", "Calf raise", { muscle_group_id: "calves", muscle_group_name: "Гомілки" }) };
    const merged = Draft.mergePinned(Draft.clone(plan), [pinned]);
    assert.equal(Draft.findGroup(merged.workout, "calves"), null);
    assert.equal(merged.dropped.length, 1);
    assert.equal(merged.dropped[0].groupId, "calves");
    assert.equal(merged.dropped[0].exercise.id, 10);
    assert.deepEqual(Draft.ids(merged.workout), [1, 2, 3]);
    return { dropped: merged.dropped.length, ids: Draft.ids(merged.workout) };
  },

  /* No pins: the proposal comes back untouched, byte for byte. */
  mergePinnedNoPins() {
    const plan = proposal();
    const merged = Draft.mergePinned(plan, []);
    assert.equal(merged.workout, plan);
    assert.deepEqual(merged.dropped, []);
    assert.deepEqual(Draft.ids(merged.workout), [1, 2, 3, 10]);
    const alsoEmpty = Draft.mergePinned(plan, undefined);
    assert.equal(alsoEmpty.workout, plan);
    return { sameObject: merged.workout === plan, ids: Draft.ids(merged.workout) };
  },
};

const name = process.argv[2];
if (name) {
  if (!cases[name]) {
    console.error(`unknown case: ${name}`);
    process.exit(2);
  }
  process.stdout.write(JSON.stringify(cases[name]()));
} else {
  for (const [caseName, run] of Object.entries(cases)) {
    run();
    console.log(`ok ${caseName}`);
  }
}
