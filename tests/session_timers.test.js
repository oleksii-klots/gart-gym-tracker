/* Behavioural checks for the pure session-timer helpers (issue #38).
 *
 * Run one case:   node tests/session_timers.test.js <case>
 * Run all cases:  node tests/session_timers.test.js
 *
 * tests/test_session_timers.py runs each case from a pytest test named after
 * the contract, so a failure points at the broken rule, not at "some JS".
 */
"use strict";

const assert = require("node:assert/strict");
const Timer = require("../static/timer.js");

const MINUTE = 60 * 1000;

function running(startedAtMs, accumulatedMs) {
  return { startedAtMs, accumulatedMs: accumulatedMs || 0, paused: false };
}

const cases = {
  /* MM:SS under an hour, H:MM:SS from 3600 s, and a negative input reads 00:00. */
  formatDuration() {
    assert.equal(Timer.formatDuration(0), "00:00");
    assert.equal(Timer.formatDuration(9), "00:09");
    assert.equal(Timer.formatDuration(59), "00:59");
    assert.equal(Timer.formatDuration(90), "01:30");
    assert.equal(Timer.formatDuration(3599), "59:59");
    assert.equal(Timer.formatDuration(3600), "1:00:00");
    assert.equal(Timer.formatDuration(3661), "1:01:01");
    assert.equal(Timer.formatDuration(7325), "2:02:05");
    assert.equal(Timer.formatDuration(-5), "00:00");
    assert.equal(Timer.formatDuration("nope"), "00:00");
    return { ninty: Timer.formatDuration(90), hour: Timer.formatDuration(3600) };
  },

  /* The remainder rounds up and never goes below zero. */
  remainingSeconds() {
    assert.equal(Timer.remainingSeconds(90 * 1000, 0), 90);
    assert.equal(Timer.remainingSeconds(90 * 1000, 1000), 89);
    assert.equal(Timer.remainingSeconds(90 * 1000, 999), 90);
    assert.equal(Timer.remainingSeconds(1000, 1000), 0);
    assert.equal(Timer.remainingSeconds(1000, 5000), 0);
    return { start: Timer.remainingSeconds(90 * 1000, 0), done: Timer.remainingSeconds(1000, 5000) };
  },

  /* ±15 shifts the end; a finished countdown restarts from now, never negative. */
  adjustRestEndsAt() {
    const now = 1_000_000;
    const endsAt = now + 90 * 1000;
    assert.equal(Timer.remainingSeconds(Timer.adjustRestEndsAt(endsAt, 15, now), now), 105);
    assert.equal(Timer.remainingSeconds(Timer.adjustRestEndsAt(endsAt, -15, now), now), 75);
    assert.equal(
      Timer.remainingSeconds(Timer.adjustRestEndsAt(Timer.adjustRestEndsAt(endsAt, -15, now), -15, now), now),
      60
    );
    /* Already at 00:00: +15 gives a fresh 15 s, −15 stays at zero. */
    const finished = now - 5_000;
    assert.equal(Timer.remainingSeconds(Timer.adjustRestEndsAt(finished, 15, now), now), 15);
    assert.equal(Timer.remainingSeconds(Timer.adjustRestEndsAt(finished, -15, now), now), 0);
    return { plus: Timer.remainingSeconds(Timer.adjustRestEndsAt(finished, 15, now), now) };
  },

  /* Elapsed time accumulates across pause and resume, floored to seconds. */
  elapsedAcrossPauseResume() {
    let timer = running(1_000, 0);
    assert.equal(Timer.elapsedSeconds(timer, 61_000), 60);
    assert.equal(Timer.elapsedSeconds(timer, 61_999), 60);

    timer = Timer.pauseTimer(timer, 61_000);
    assert.deepEqual(timer, { startedAtMs: null, accumulatedMs: 60_000, paused: true });
    assert.equal(Timer.elapsedSeconds(timer, 301_000), 60);

    timer = Timer.resumeTimer(timer, 301_000);
    assert.equal(timer.startedAtMs, 301_000);
    assert.equal(timer.accumulatedMs, 60_000);
    assert.equal(Timer.elapsedSeconds(timer, 331_000), 90);
    return { paused: 60, resumed: Timer.elapsedSeconds(timer, 331_000) };
  },

  /* Dock visibility: only on the Session screen with a session, scrolled past
   * the in-card timer, and only while running or with elapsed time. */
  shouldShowWorkoutDock() {
    const now = 100_000;
    const fresh = { startedAtMs: null, accumulatedMs: 0, paused: true };
    const running = { startedAtMs: now, accumulatedMs: 0, paused: false };
    const pausedElapsed = { startedAtMs: null, accumulatedMs: 12_000, paused: true };
    const base = { isSessionView: true, hasSession: true, inlineVisible: false, nowMs: now };
    // Fresh 00:00 paused: hidden before start and after Reset or Record.
    assert.equal(Timer.shouldShowWorkoutDock(Object.assign({}, base, { workoutTimer: fresh })), false);
    // Just started (elapsed 00:00) while running: shown once scrolled past.
    assert.equal(Timer.shouldShowWorkoutDock(Object.assign({}, base, { workoutTimer: running })), true);
    // Paused with accumulated time stays docked.
    assert.equal(Timer.shouldShowWorkoutDock(Object.assign({}, base, { workoutTimer: pausedElapsed })), true);
    // Inline timer visible (scrolled back to top): never duplicate.
    assert.equal(Timer.shouldShowWorkoutDock(Object.assign({}, base, { inlineVisible: true, workoutTimer: pausedElapsed })), false);
    assert.equal(Timer.shouldShowWorkoutDock(Object.assign({}, base, { inlineVisible: true, workoutTimer: running })), false);
    // Another tab and a missing session never show the dock.
    assert.equal(Timer.shouldShowWorkoutDock(Object.assign({}, base, { isSessionView: false, workoutTimer: running })), false);
    assert.equal(Timer.shouldShowWorkoutDock(Object.assign({}, base, { hasSession: false, workoutTimer: running })), false);
    assert.equal(Timer.shouldShowWorkoutDock(Object.assign({}, base, { workoutTimer: null })), false);
    return { fresh: false, running: true, paused: true, hiddenInline: false, otherTab: false };
  },

  /* Rest progress fraction: 1 at full duration, fractional while running,
   * clamped to [0, 1], 0 when finished or invalid; denominator is restSeconds. */
  restProgressRatio() {
    const now = 100_000;
    const restSeconds = 90;
    assert.equal(Timer.restProgressRatio(now + 90_000, restSeconds, now), 1);
    assert.equal(Timer.restProgressRatio(now + 45_000, restSeconds, now), 0.5);
    assert.equal(Timer.restProgressRatio(now + 15_000, restSeconds, now), 15 / 90);
    // `+15 s` past the original duration pins at 1 until remaining drops below it.
    assert.equal(Timer.restProgressRatio(now + 105_000, restSeconds, now), 1);
    // Lower clamp: finished and long past both read 0.
    assert.equal(Timer.restProgressRatio(now, restSeconds, now), 0);
    assert.equal(Timer.restProgressRatio(now - 5_000, restSeconds, now), 0);
    // Invalid durations read 0, never NaN or negative.
    assert.equal(Timer.restProgressRatio(now + 45_000, 0, now), 0);
    assert.equal(Timer.restProgressRatio(now + 45_000, -15, now), 0);
    assert.equal(Timer.restProgressRatio(now + 45_000, "nope", now), 0);
    return { atStart: 1, half: 0.5, overDuration: 1, done: 0, invalid: 0 };
  },

  /* Minutes round to the nearest minute and clamp to 0..600. */
  elapsedMinutes() {
    assert.equal(Timer.elapsedMinutes(0), 0);
    assert.equal(Timer.elapsedMinutes(29), 0);
    assert.equal(Timer.elapsedMinutes(30), 1);
    assert.equal(Timer.elapsedMinutes(59), 1);
    assert.equal(Timer.elapsedMinutes(89), 1);
    assert.equal(Timer.elapsedMinutes(90), 2);
    assert.equal(Timer.elapsedMinutes(600 * 60), 600);
    assert.equal(Timer.elapsedMinutes(601 * 60), 600);
    assert.equal(Timer.elapsedMinutes(-30), 0);
    assert.equal(Timer.elapsedMinutes(MINUTE / 1000), 1);
    return { rounded: Timer.elapsedMinutes(90), clamped: Timer.elapsedMinutes(601 * 60) };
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
