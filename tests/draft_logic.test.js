/* Behavioural checks for the pre-save editor's pure draft helpers.
 *
 * Run one case:   node tests/draft_logic.test.js <case>
 * Run all cases:  node tests/draft_logic.test.js
 *
 * tests/test_workout_editor.py runs each case from a pytest test named after
 * the contract, so a failure points at the broken rule, not at "some JS".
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
      muscle_group_id: "back",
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

function draft() {
  return {
    template_id: 1,
    template_name: "🏋️ День 1 · Спина / Груди / Руки",
    total_exercises: 4,
    warnings: [],
    groups: [
      {
        muscle_group_id: "back",
        muscle_group_name: "Спина",
        optional: false,
        exercise_ids: [1, 2, 3],
        exercises: [
          ex(1, "Тяга верхнього блока", "Lat pulldown"),
          ex(2, "Тяга нижнього блока сидячи", "Seated cable row"),
          ex(3, "Тяга гантелі однією рукою", "One-arm dumbbell row"),
        ],
      },
      {
        muscle_group_id: "chest",
        muscle_group_name: "Груди",
        optional: false,
        exercise_ids: [10],
        exercises: [ex(10, "Жим лежачи", "Bench press", { equipment: "barbell" })],
      },
    ],
  };
}

const cases = {
  /* Removing one exercise drops exactly that entry; nothing else moves. */
  remove() {
    const plan = draft();
    Draft.remove(plan, "back", 2);
    assert.deepEqual(Draft.ids(plan), [1, 3, 10]);
    assert.deepEqual(plan.groups[0].exercise_ids, [1, 3]);
    assert.equal(plan.groups[0].exercises.length, 2);
    assert.equal(Draft.count(plan), 3);
    assert.equal(plan.total_exercises, 3);
    assert.deepEqual(plan.groups[1].exercise_ids, [10]);
    return { ids: Draft.ids(plan) };
  },

  /* A pick takes the exact slot of the exercise it replaces. */
  replace() {
    const plan = draft();
    const picked = ex(99, "Підтягування", "Pull-up");
    Draft.replace(plan, "back", 2, picked);
    assert.deepEqual(Draft.ids(plan), [1, 99, 3, 10]);
    assert.equal(plan.groups[0].exercises[1].id, 99);
    assert.equal(plan.groups[0].exercises[1].name, "Підтягування");
    assert.equal(Draft.count(plan), 4);
    return { ids: Draft.ids(plan) };
  },

  /* Search covers the Ukrainian name and the English original. */
  filter() {
    const pool = [
      ex(1, "Тяга верхнього блока", "Lat pulldown"),
      ex(2, "Тяга штанги в нахилі", "Barbell bent-over row"),
      ex(3, "Підтягування", "Pull-up"),
      ex(4, "Тяга до підборіддя", null),
    ];
    const names = (query) => Draft.filterPool(pool, query).map((item) => item.id);
    assert.deepEqual(names("тяга"), [1, 2, 4]);
    assert.deepEqual(names("row"), [2]);
    assert.deepEqual(names("PULL-UP"), [3]);
    assert.deepEqual(names("  "), [1, 2, 3, 4]);
    assert.deepEqual(names("zzz"), []);
    return { uk: names("тяга"), en: names("row") };
  },

  /* A shoulder-risky pick stays in the draft, flag intact, and can be saved. */
  flagged() {
    const plan = draft();
    const risky = ex(77, "Жим штанги над головою", "Standing Military Press", {
      shoulder_safe: false,
    });
    Draft.replace(plan, "back", 1, risky);
    const kept = plan.groups[0].exercises[0];
    assert.equal(kept.id, 77);
    assert.equal(kept.shoulder_safe, false);
    assert.equal(Draft.isRisky(kept), true);
    assert.equal(Draft.canSave(plan), true);
    assert.deepEqual(Draft.draftWarnings(plan, null, [77]), []);
    return { ids: Draft.ids(plan), risky: Draft.isRisky(kept), canSave: Draft.canSave(plan) };
  },

  /* A manual pick inside the rotation window warns, names the conflict, and is
   * still kept: the warning never blocks saving. */
  rotationWarning() {
    const plan = draft();
    const context = {
      rotation_window: 3,
      allowed_repeats: 2,
      previous_exercise_ids: [],
      window_exercise_ids: { back: [1, 2] },
    };
    const warnings = Draft.draftWarnings(plan, context, [2]);
    assert.equal(warnings.length, 1);
    assert.match(warnings[0], /Тяга нижнього блока сидячи/);
    assert.match(warnings[0], /Спина/);
    assert.match(warnings[0], /3/);
    assert.ok(Draft.ids(plan).includes(2));
    assert.equal(Draft.canSave(plan), true);
    return { warnings, kept: Draft.ids(plan).includes(2) };
  },

  /* Generator selections in the window are not re-reported: only manual picks
   * produce the editor's warning. */
  noWarningForGeneratorPicks() {
    const plan = draft();
    const context = {
      rotation_window: 3,
      allowed_repeats: 2,
      previous_exercise_ids: [1, 2],
      window_exercise_ids: { back: [1, 2] },
    };
    assert.deepEqual(Draft.draftWarnings(plan, context, []), []);
    return { warnings: [] };
  },

  /* Exceeding the workout-wide repeat budget through a manual pick warns and
   * still allows saving. */
  repeatBudgetWarning() {
    const plan = draft();
    const context = {
      rotation_window: 0,
      allowed_repeats: 1,
      previous_exercise_ids: [1, 3, 10],
      window_exercise_ids: {},
    };
    const warnings = Draft.draftWarnings(plan, context, [10]);
    assert.equal(warnings.length, 1);
    assert.match(warnings[0], /Вправ із попереднього тренування: 3/);
    assert.match(warnings[0], /дозволено 1/);
    assert.equal(Draft.canSave(plan), true);
    return { warnings };
  },

  /* The live editor context keys the previous session's ids by muscle group
   * (`{group_id: [ids]}`): the repeat budget is counted across those groups and
   * never throws on the map shape the API actually serves. */
  repeatBudgetWarningFromPerGroupContext() {
    const plan = draft();
    const context = {
      rotation_window: 2,
      allowed_repeats: 0,
      previous_exercise_ids: { back: [1, 2], chest: [10] },
      window_exercise_ids: { back: [1], chest: [10] },
    };
    const warnings = Draft.draftWarnings(plan, context, [3]);
    assert.equal(warnings.length, 1);
    assert.match(warnings[0], /Вправ із попереднього тренування: 3/);
    assert.match(warnings[0], /дозволено 0/);
    /* A map with no previous sessions is simply empty, not a crash. */
    const empty = Draft.draftWarnings(plan, { rotation_window: 2, allowed_repeats: 0,
      previous_exercise_ids: {}, window_exercise_ids: {} }, [3]);
    assert.deepEqual(empty, []);
    return { warnings };
  },

  /* Add mode appends a row at the end of the group; nothing else moves. */
  add() {
    const plan = draft();
    const added = ex(20, "Тяга Т-грифа", "T-bar row");
    Draft.add(plan, "back", added);
    assert.deepEqual(Draft.ids(plan), [1, 2, 3, 20, 10]);
    assert.deepEqual(plan.groups[0].exercise_ids, [1, 2, 3, 20]);
    assert.equal(plan.groups[0].exercises[3].name, "Тяга Т-грифа");
    assert.equal(Draft.count(plan), 5);
    assert.equal(plan.total_exercises, 5);
    return { ids: Draft.ids(plan) };
  },

  /* The same exercise cannot appear twice in a saved session, so a duplicate
   * add is refused instead of producing an unsaveable draft. */
  addDuplicate() {
    const plan = draft();
    Draft.add(plan, "back", ex(2, "Тяга нижнього блока сидячи", "Seated cable row"));
    assert.deepEqual(Draft.ids(plan), [1, 2, 3, 10]);
    assert.equal(Draft.canSave(plan), true);
    return { ids: Draft.ids(plan) };
  },

  /* No cap: a group may hold five or more exercises. */
  addNoCap() {
    const plan = draft();
    for (let id = 40; id < 45; id += 1) {
      Draft.add(plan, "back", ex(id, `Вправа ${id}`, `Exercise ${id}`));
    }
    assert.equal(plan.groups[0].exercises.length, 8);
    assert.equal(Draft.count(plan), 9);
    assert.equal(Draft.canSave(plan), true);
    return { ids: Draft.ids(plan), size: plan.groups[0].exercises.length };
  },

  /* An added exercise inside the rotation window warns, names the conflict, and
   * is still kept and saveable. */
  addRotationWarning() {
    const plan = draft();
    const context = {
      rotation_window: 3,
      allowed_repeats: 2,
      previous_exercise_ids: [],
      window_exercise_ids: { back: [7] },
    };
    const added = ex(7, "Тяга штанги в нахилі", "Barbell bent-over row");
    Draft.add(plan, "back", added);
    const warnings = Draft.draftWarnings(plan, context, [7]);
    assert.equal(warnings.length, 1);
    assert.match(warnings[0], /Тяга штанги в нахилі/);
    assert.match(warnings[0], /Спина/);
    assert.ok(Draft.ids(plan).includes(7));
    assert.equal(Draft.canSave(plan), true);
    return { warnings, kept: Draft.ids(plan).includes(7) };
  },

  /* The core row is a normal draft row: it is removable and replaceable in its
   * own `abs` group, and `wants` reports what is already planned. */
  coreRow() {
    const plan = draft();
    plan.groups.push({
      muscle_group_id: "abs",
      muscle_group_name: "Прес",
      optional: false,
      exercise_ids: [50],
      exercises: [ex(50, "Скручування", "Crunches", { muscle_group_id: "abs", type: "isolation" })],
    });
    const absGroup = () => plan.groups.find((group) => group.muscle_group_id === "abs");
    assert.equal(Draft.wants(plan, 50), true);
    Draft.replace(plan, "abs", 50, ex(51, "Планка", "Plank", { muscle_group_id: "abs", type: "isolation" }));
    assert.deepEqual(absGroup().exercise_ids, [51]);
    assert.equal(Draft.wants(plan, 50), false);
    Draft.remove(plan, "abs", 51);
    assert.deepEqual(absGroup().exercises, []);
    assert.equal(Draft.count(plan), 4);
    return { ids: Draft.ids(plan), emptyCoreGroup: absGroup().exercises.length };
  },

  /* Removing every exercise leaves nothing to save, so the save action is off. */
  removeAll() {
    const plan = draft();
    Draft.remove(plan, "back", 1);
    Draft.remove(plan, "back", 2);
    Draft.remove(plan, "back", 3);
    Draft.remove(plan, "chest", 10);
    assert.deepEqual(Draft.ids(plan), []);
    assert.equal(Draft.count(plan), 0);
    assert.equal(Draft.canSave(plan), false);
    return { ids: [], canSave: false };
  },

  /* Curated rows carry a provenance id, so the photo pair resolves into the
   * static tree committed with the app. */
  photoFramesToStaticTree() {
    const frames = Draft.photoFrames(
      ex(7, "Станова тяга", "Deadlift", { source_id: "Barbell_Deadlift" })
    );
    assert.equal(Draft.PHOTO_ASSET_VERSION, "gym-tracker-v78");
    assert.deepEqual(frames, {
      start: "/static/exercises/Barbell_Deadlift/0.webp?v=gym-tracker-v78",
      end: "/static/exercises/Barbell_Deadlift/1.webp?v=gym-tracker-v78",
    });
    return frames;
  },

  /* The static `/app/` build lives under a subpath: local mode resolves the
   * same pair relative to the document instead of the server root. */
  photoFramesLocalAppBase() {
    const frames = Draft.photoFrames(
      ex(7, "Станова тяга", "Deadlift", { source_id: "Barbell_Deadlift" }),
      "local"
    );
    assert.deepEqual(frames, {
      start: "./static/exercises/Barbell_Deadlift/0.webp?v=gym-tracker-v78",
      end: "./static/exercises/Barbell_Deadlift/1.webp?v=gym-tracker-v78",
    });
    assert.equal(Draft.assetBase("local"), "./static");
    assert.equal(Draft.assetBase("docker"), "/static");
    return frames;
  },

  /* Seeded rows have no provenance and therefore no photo control at all. */
  seededRowHasNoPhotoFrames() {
    assert.equal(Draft.photoFrames(ex(9, "Присідання", null)), null);
    assert.equal(Draft.photoFrames(null), null);
    assert.equal(Draft.photoFrames(ex(10, "Планка", "Plank", { source_id: "" })), null);
    return { frames: null };
  },

  /* The subtitle is the stored English original, or nothing when it is absent. */
  englishSubtitleOnlyWhenStored() {
    assert.equal(Draft.englishName(ex(1, "Тяга", "Barbell Deadlift")), "Barbell Deadlift");
    assert.equal(Draft.englishName(ex(2, "Присідання", null)), null);
    assert.equal(Draft.englishName(ex(3, "Планка", "   ")), null);
    assert.equal(Draft.englishName(null), null);
    return { shown: Draft.englishName(ex(1, "Тяга", "Barbell Deadlift")) };
  },

  /* The catalog's server query carries only the filters the user set, so «Усі»
   * clears one parameter while the other filters stay applied. */
  catalogQueryCombinesFilters() {
    assert.equal(
      Draft.catalogQuery({ group: "back", q: " тяга ", equipment: "barbell", level: "beginner" }),
      `?group=back&q=${encodeURIComponent("тяга")}&equipment=barbell&level=beginner`
    );
    assert.equal(
      Draft.catalogQuery({ group: "chest", q: "", equipment: "", level: "" }),
      "?group=chest"
    );
    assert.equal(Draft.catalogQuery({}), "");
    assert.equal(Draft.catalogQuery(null), "");
    return { query: Draft.catalogQuery({ group: "chest", q: "жим" }) };
  },

  /* «Додати в тренування» accepts any muscle group: a group the draft does not
   * hold yet becomes a new block at the end, and the blocks it already had stay
   * where they were. A duplicate changes nothing. */
  catalogAppendsAForeignGroupAsATrailingBlock() {
    const plan = draft();
    const picked = ex(30, "Підйом на носки", "Calf raise", {
      muscle_group_id: "calves",
      muscle_group_name: "Гомілки",
    });
    assert.equal(Draft.findGroup(plan, "calves"), null);
    Draft.addToDraft(plan, picked);
    const calves = Draft.findGroup(plan, "calves");
    assert.deepEqual(calves.exercise_ids, [30]);
    assert.equal(calves.muscle_group_name, "Гомілки");
    assert.deepEqual(plan.groups.map((group) => group.muscle_group_id), ["back", "chest", "calves"]);
    assert.deepEqual(plan.groups[0].exercise_ids, [1, 2, 3]);
    assert.equal(plan.total_exercises, 5);
    /* The same exercise twice is a no-op, not a second row. */
    Draft.addToDraft(plan, picked);
    assert.deepEqual(Draft.findGroup(plan, "calves").exercise_ids, [30]);
    assert.equal(Draft.count(plan), 5);
    return { order: plan.groups.map((group) => group.muscle_group_id), ids: Draft.ids(plan) };
  },

  /* «Додати в тренування» appends through the editor path into the exercise's
   * own group; a group the draft does not hold is reported, never created. */
  catalogAppendToDraft() {
    const plan = draft();
    const picked = ex(30, "Станова тяга", "Barbell Deadlift");
    const group = Draft.findGroup(plan, picked.muscle_group_id);
    assert.equal(group.muscle_group_id, "back");
    Draft.add(plan, picked.muscle_group_id, picked);
    assert.deepEqual(plan.groups[0].exercise_ids, [1, 2, 3, 30]);
    assert.equal(plan.groups[0].exercises[3].name, "Станова тяга");
    assert.equal(Draft.findGroup(plan, "calves"), null);
    return { ids: Draft.ids(plan), missing: Draft.findGroup(plan, "calves") };
  },

  /* The stale-plan helper (#63): only rows an ACTIVE zone rules out, in draft
   * order, and nothing at all for an empty or unknown set. */
  staleRowsMatchOnlyActiveZones() {
    const plan = draft();
    plan.groups[0].exercises[1].risk_zones = ["knee"];
    plan.groups[1].exercises[0].risk_zones = ["lower_back"];
    return {
      emptyZones: Draft.staleRows(plan, []),
      nullZones: Draft.staleRows(plan, null),
      noWorkout: Draft.staleRows(null, ["knee"]),
      inactiveOnly: Draft.staleRows(plan, ["shoulder"]),
      singleMatch: Draft.staleRows(plan, ["knee"]),
    };
  },

  /* Draft order is preserved and a multi-zone row names every matching zone. */
  staleRowsKeepDraftOrder() {
    const plan = draft();
    plan.groups[0].exercises[0].risk_zones = ["knee", "lower_back"];
    plan.groups[1].exercises[0].risk_zones = ["knee"];
    return { rows: Draft.staleRows(plan, ["knee", "lower_back"]) };
  },

  /* «Показати вимкнені» is one more server filter: `only_inactive=true` is
   * appended while the toggle is on and disappears when it is off, without
   * touching the other filters. */
  catalogQueryInactiveToggle() {
    const on = Draft.catalogQuery({ group: "back", only_inactive: true });
    const off = Draft.catalogQuery({ group: "back", only_inactive: false });
    const unset = Draft.catalogQuery({ group: "back" });
    assert.equal(on, "?group=back&only_inactive=true");
    assert.equal(off, "?group=back");
    assert.equal(unset, "?group=back");
    return { on, off };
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
