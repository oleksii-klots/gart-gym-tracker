/* Pure time arithmetic for the session timers (issue #38).
 *
 * The rest countdown and the elapsed workout timer both derive their values
 * from wall-clock timestamps, never from counting interval ticks: mobile
 * browsers throttle background timers, so the 500 ms tick in app.js only
 * re-renders text while something is running.
 *
 * Every helper is pure: no DOM, no network, no clock read of its own — the
 * caller passes the current time. Loaded before app.js as a classic script
 * and also exported for the node tests, mirroring static/draft.js.
 */
(function (global) {
  "use strict";

  function wholeSeconds(value) {
    const number = Number(value);
    if (!Number.isFinite(number)) return 0;
    return Math.max(0, Math.floor(number));
  }

  function pad2(value) {
    return String(value).padStart(2, "0");
  }

  /* `MM:SS` under an hour, `H:MM:SS` from 3600 s; negative input reads 00:00. */
  function formatDuration(totalSeconds) {
    const total = wholeSeconds(totalSeconds);
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const seconds = total % 60;
    if (hours > 0) return `${hours}:${pad2(minutes)}:${pad2(seconds)}`;
    return `${pad2(minutes)}:${pad2(seconds)}`;
  }

  /* Whole seconds left, rounded up so a countdown shows 00:01 until it is done. */
  function remainingSeconds(endsAtMs, nowMs) {
    const left = (Number(endsAtMs) - Number(nowMs)) / 1000;
    if (!Number.isFinite(left)) return 0;
    return Math.max(0, Math.ceil(left));
  }

  /* Shift the rest end by ±seconds. A finished countdown restarts from `nowMs`
   * instead of shifting a timestamp in the past, so the remainder never goes
   * negative and `+15` on a finished timer gives a fresh 15 s. */
  function adjustRestEndsAt(endsAtMs, deltaSeconds, nowMs) {
    const end = Number(endsAtMs);
    const now = Number(nowMs);
    const delta = Number(deltaSeconds);
    const base = end > now ? end : now;
    const shifted = base + (Number.isFinite(delta) ? delta : 0) * 1000;
    return shifted;
  }

  /* Milliseconds accumulated so far: stored total plus the running stretch. */
  function elapsedMs(timer, nowMs) {
    if (!timer) return 0;
    const accumulated = Number.isFinite(timer.accumulatedMs) ? timer.accumulatedMs : 0;
    if (timer.paused || timer.startedAtMs == null) return Math.max(0, accumulated);
    const running = Number(nowMs) - Number(timer.startedAtMs);
    if (!Number.isFinite(running)) return Math.max(0, accumulated);
    return Math.max(0, accumulated + running);
  }

  function elapsedSeconds(timer, nowMs) {
    return Math.floor(elapsedMs(timer, nowMs) / 1000);
  }

  /* The docked workout line shows only on the Session screen with a session,
   * while the in-card timer (`#workout-timer`) is scrolled out of view, and
   * only when the timer is running or has already accumulated time — a fresh
   * or reset `00:00` paused timer stays hidden. */
  function shouldShowWorkoutDock(options) {
    const opts = options || {};
    if (!opts.isSessionView || !opts.hasSession || opts.inlineVisible) return false;
    if (!opts.workoutTimer) return false;
    const running = !opts.workoutTimer.paused && opts.workoutTimer.startedAtMs != null;
    return running || elapsedSeconds(opts.workoutTimer, opts.nowMs) > 0;
  }

  /* Remaining fraction of the original rest duration, clamped to [0, 1]; the
   * denominator is the stored `restSeconds`, so `+15 s` past it pins at 1 until
   * remaining time drops below the original duration. Finished or invalid
   * durations read 0. */
  function restProgressRatio(endsAtMs, restSeconds, nowMs) {
    const total = Number(restSeconds);
    if (!Number.isFinite(total) || total <= 0) return 0;
    const left = remainingSeconds(endsAtMs, nowMs);
    if (left <= 0) return 0;
    return Math.min(1, Math.max(0, left / total));
  }

  /* Nearest minute, clamped to the duration input's own 0..600 range. */
  function elapsedMinutes(totalSeconds) {
    const seconds = Number(totalSeconds);
    if (!Number.isFinite(seconds)) return 0;
    return Math.min(600, Math.max(0, Math.round(seconds / 60)));
  }

  function pauseTimer(timer, nowMs) {
    return { startedAtMs: null, accumulatedMs: elapsedMs(timer, nowMs), paused: true };
  }

  function resumeTimer(timer, nowMs) {
    const accumulated = timer && Number.isFinite(timer.accumulatedMs) ? timer.accumulatedMs : 0;
    return { startedAtMs: Number(nowMs), accumulatedMs: accumulated, paused: false };
  }

  /* No auto-start helper exists on purpose: the workout timer starts only when
   * the user taps «Старт», so a stored running entry is restored verbatim and a
   * fresh session opens paused at 00:00. */

  const Timer = {
    formatDuration,
    remainingSeconds,
    adjustRestEndsAt,
    elapsedSeconds,
    shouldShowWorkoutDock,
    restProgressRatio,
    elapsedMinutes,
    pauseTimer,
    resumeTimer,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = Timer;
  }
  if (global) {
    global.Timer = Timer;
  }
})(typeof globalThis !== "undefined" ? globalThis : null);
