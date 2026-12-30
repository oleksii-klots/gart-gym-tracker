/* Behavioural checks for in-group reordering (issue #43): the order is a draft
 * edit, so the arithmetic lives in the pure `Draft` helpers and is exercised
 * here rather than through the DOM.
 *
 * Run one case:   node tests/session_order.test.js <case>
 * Run all cases:  node tests/session_order.test.js
 *
 * tests/test_session_card_and_order.py runs each case from a pytest test named
 * after the contract, so a failure points at the broken rule, not at "some JS".
 */
"use strict";

const assert = require("node:assert/strict");
const Draft = require("../static/draft.js");

function ex(id, name, extra) {
  return Object.assign(
    {
      id,
      name,
      name_en: null,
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

/* Two groups: «Спина» with three rows, «Груди» with one. */
function draft() {
  return {
    day: 1,
    total_exercises: 4,
    warnings: [],
    groups: [
      {
        muscle_group_id: "back",
        muscle_group_name: "Спина",
        exercise_ids: [1, 2, 3],
        exercises: [ex(1, "Тяга верхнього блока"), ex(2, "Тяга нижнього блока"), ex(3, "Тяга гантелі")],
      },
      {
        muscle_group_id: "chest",
        muscle_group_name: "Груди",
        exercise_ids: [10],
        exercises: [ex(10, "Жим лежачи", { muscle_group_id: "chest" })],
      },
    ],
  };
}

const CASES = {
  /* Moving the middle row down by one and the last row up produce the same
   * list: the helper takes absolute indices, not a delta. */
  reorderedIds() {
    return {
      down: Draft.reorderedIds([1, 2, 3], 0, 1),
      up: Draft.reorderedIds([2, 1, 3], 1, 0),
    };
  },

  reorderedIdsEdges() {
    return {
      same: Draft.reorderedIds([1, 2, 3], 1, 1),
      beyondEnd: Draft.reorderedIds([1, 2, 3], 0, 3),
      negative: Draft.reorderedIds([1, 2, 3], -1, 0),
    };
  },

  moveWithinGroup() {
    const workout = Draft.moveWithinGroup(draft(), "back", 0, 2);
    const back = workout.groups.find((group) => group.muscle_group_id === "back");
    return {
      back: back.exercises.map((exercise) => exercise.id),
      exerciseIds: back.exercise_ids.slice(),
      chest: workout.groups
        .find((group) => group.muscle_group_id === "chest")
        .exercises.map((exercise) => exercise.id),
      total: workout.total_exercises,
    };
  },

  moveWithinGroupMissing() {
    return { result: Draft.moveWithinGroup(draft(), "calves", 0, 1) };
  },
};

if (require.main === module) {
  const requested = process.argv.slice(2);
  const names = requested.length ? requested : Object.keys(CASES);
  const out = {};
  names.forEach((name) => {
    assert.ok(CASES[name], `unknown case: ${name}`);
    out[name] = CASES[name]();
  });
  if (requested.length === 1) {
    process.stdout.write(JSON.stringify(out[requested[0]]));
  } else {
    process.stdout.write(JSON.stringify(out));
  }
}

module.exports = CASES;
