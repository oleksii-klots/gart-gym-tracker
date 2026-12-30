"""FastAPI application: JSON API for the exercise library, generator, and sessions,
plus the mobile-first PWA frontend served from the same process.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable
from contextlib import asynccontextmanager
from datetime import date as date_cls, datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool, field_validator, model_validator

from . import ai, catalog_search, db, digest, i18n, photos
from .generator import (
    CORE_DEFAULT_SOURCE_ID,
    CORE_GROUP_ID,
    CoreExerciseMissing,
    generate_workout,
    rotation_context,
    serialize_exercise,
    stored_max_level,
    swap_exercise,
    validate_overrides,
)
from .seed import (
    DAY_NAMES,
    MAX_PER_GROUP_COUNT,
    MIN_PER_GROUP_COUNT,
    MUSCLE_GROUP_NAMES_EN,
    NEUTRAL_LABELS,
    RESTRICTION_ZONE_SAFE_COLUMNS,
    RESTRICTION_ZONES,
    localize_display_name,
)
from .zones import risk_zones

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = PROJECT_ROOT / "static"

# The four fixed restriction zones. A single source for the API models, so an
# unknown slug is a 422 from pydantic before any code runs.
RestrictionZone = Literal["shoulder", "knee", "lower_back", "elbow_wrist"]

# The three difficulty tiers, easiest first. Same contract: an unknown value is
# a 422 on the settings model, and never reaches the generator.
MaxLevel = Literal["beginner", "intermediate", "expert"]

# The two supported user-facing languages. A value outside this enum is a 422
# from pydantic before any code runs.
Language = Literal["en", "uk"]


# --------------------------------------------------------------------------- #
# Version
# --------------------------------------------------------------------------- #
def resolve_version() -> str:
    """Return the release version baked into the image at build time.

    The only source is the ``GYM_VERSION`` environment variable, which the
    Dockerfile sets from the ``GYM_VERSION`` build argument (the git tag). There
    is deliberately no fallback: a missing value means the image was built
    wrong, and reporting a placeholder would be a lie about what is deployed.
    """
    version = os.environ.get("GYM_VERSION", "").strip()
    if not version:
        raise RuntimeError(
            "GYM_VERSION is not set (or is blank). It must be supplied as the "
            "GYM_VERSION build argument at image build time so the running "
            "release can name itself; there is no fallback version. For a local "
            "run: export GYM_VERSION=v0.0.0-dev"
        )
    return version


APP_VERSION = resolve_version()

ExerciseType = Literal["compound", "isolation"]
Equipment = Literal["barbell", "dumbbell", "machine", "cable", "bodyweight"]

# A session's workout label is a snapshot, not a join: `template_name` is copied
# when the session is logged and never re-derived from the mutable template row.
# An ad-hoc session names itself; a row created before this change and never
# backfilled falls back to the shipped day name, then to this neutral label.
AD_HOC_SESSION_NAME = NEUTRAL_LABELS["uk"]["ad_hoc"]
NEUTRAL_SESSION_NAME = NEUTRAL_LABELS["uk"]["workout"]

# Body weight in kilograms: optional, positive, at most 999, never NaN/inf.
BodyWeight = Annotated[float, Field(gt=0, le=999, allow_inf_nan=False)]

# Session feedback (issue #18). The effort scale is fixed at four points and
# strictly an integer (a bool like `true` or a float is refused, not coerced);
# `discomfort` must be a real boolean (no "yes"/1 coercion), and the note is
# capped at 1000 characters.
FeelRating = Annotated[int, Field(ge=1, le=4, strict=True)]
MAX_NOTE_LENGTH = 1000
# Per-set tracking (issue #120): one session exercise row carries at most 50
# sets. Count and ranges mirror the SQLite CHECK constraints and are checked in
# the handler so the refusal speaks the stored language.
MAX_SET_COUNT = 50
MAX_SET_WEIGHT_KG = 999.99
MAX_SET_REPS = 999
MAX_SET_DURATION_SECONDS = 3600
# «Як виконувати» is a list of at most 20 steps of at most 500 characters each
# (exercise-management). The column already stores a JSON array, so the bounds
# are all this write path adds.
MAX_STEP_COUNT = 20
MAX_STEP_LENGTH = 500
# The pinned core slot cannot be deactivated: every workout of both days appends
# it, so hiding it would turn each later generation into a 500. The predicate is
# read from the generator's own constants rather than re-typed here.


def _clean_steps(value: list[str] | None) -> list[str] | None:
    """Strip every step and drop the empty ones.

    One normalizer for both write paths: the create and update payloads carry
    the same ordered list, and «strip each step, drop blanks» must not differ
    between them. A cleared list stays an empty list here; the endpoint turns it
    into SQL NULL, because that conversion is a storage concern. The published
    bounds are checked per request in :func:`_validate_steps_bounds` so the
    refusal can speak the stored language.
    """
    if value is None:
        return None
    steps = [str(step).strip() for step in value]
    return [step for step in steps if step]


def _validate_steps_bounds(steps: list[str] | None, lang: str) -> None:
    """Enforce the published «Як виконувати» bounds with a `422` in `lang`."""
    if steps is None:
        return
    if len(steps) > MAX_STEP_COUNT:
        raise HTTPException(
            status_code=422,
            detail=i18n.t(lang, "steps_max", max=MAX_STEP_COUNT),
        )
    for step in steps:
        if len(step) > MAX_STEP_LENGTH:
            raise HTTPException(
                status_code=422,
                detail=i18n.t(lang, "step_too_long", max=MAX_STEP_LENGTH),
            )


def _validate_sets_bounds(sets: list["SessionSetIn"], lang: str) -> None:
    """Enforce the published per-set bounds with a `422` in `lang`."""
    if len(sets) > MAX_SET_COUNT:
        raise HTTPException(
            status_code=422,
            detail=i18n.t(lang, "sets_max", max=MAX_SET_COUNT),
        )
    for item in sets:
        if item.weight_kg is not None and not (0 <= item.weight_kg <= MAX_SET_WEIGHT_KG):
            raise HTTPException(
                status_code=422,
                detail=i18n.t(lang, "set_weight_range", min=0, max=MAX_SET_WEIGHT_KG),
            )
        if item.reps is not None and not (1 <= item.reps <= MAX_SET_REPS):
            raise HTTPException(
                status_code=422,
                detail=i18n.t(lang, "set_reps_range", min=1, max=MAX_SET_REPS),
            )
        if item.duration_seconds is not None and not (
            1 <= item.duration_seconds <= MAX_SET_DURATION_SECONDS
        ):
            raise HTTPException(
                status_code=422,
                detail=i18n.t(
                    lang,
                    "set_duration_range",
                    min=1,
                    max=MAX_SET_DURATION_SECONDS,
                ),
            )


def _set_completion_transition(
    old_flags: list[bool],
    new_flags: list[bool],
    row_completed: bool,
    now: str,
) -> tuple[int, str | None] | None:
    """Completion change caused by replacing a row's sets, or None.

    Reaching the all-completed state from a non-all-completed state marks the
    row done and stamps `completed_at` only when the row was not already
    complete; losing a tick from an all-completed list unmarks it. Removing
    every set leaves no set unchecked, so the row stays as it was.
    """
    old_all = len(old_flags) > 0 and all(old_flags)
    new_all = len(new_flags) > 0 and all(new_flags)
    new_unchecked = any(not flag for flag in new_flags)
    if new_all and not old_all:
        if row_completed:
            return None
        return (1, now)
    if old_all and new_unchecked:
        return (0, None)
    return None


def _required_text(value: str | None, label: str, lang: str) -> str:
    """Strip a required text field and refuse a blank result with `422`."""
    text = (value or "").strip()
    if not text:
        raise HTTPException(
            status_code=422,
            detail=i18n.t(lang, "field_required", label=label),
        )
    return text


def _optional_note(value: str | None) -> str | None:
    """Trim an optional note and store a blank one as NULL, never as `""`."""
    if value is None:
        return None
    return value.strip() or None


def _is_pinned_core(row) -> bool:
    return (
        row["muscle_group_id"] == CORE_GROUP_ID
        and row["source_id"] == CORE_DEFAULT_SOURCE_ID
    )


# A write may carry the four zones as a list, as the legacy shoulder flag, or
# both. Both is fine while they agree; a disagreement is refused in the stored
# language by `_check_zone_contradiction`.


def _zone_flags(zones: Iterable[str]) -> dict[str, int]:
    """The four `*_safe` values of a risk-zone list (one row of the exercises table)."""
    chosen = set(zones)
    return {
        column: 0 if zone in chosen else 1
        for zone, column in RESTRICTION_ZONE_SAFE_COLUMNS.items()
    }


def _check_zone_contradiction(
    shoulder_safe: bool | None, zones: Iterable[str] | None, lang: str
) -> None:
    """Refuse a write whose two representations of the shoulder flag disagree.

    Pydantic owns the slug validation (`RestrictionZone`); this owns the one
    cross-field rule pydantic cannot express without seeing the stored row.
    """
    if shoulder_safe is None or zones is None:
        return
    if shoulder_safe != ("shoulder" not in zones):
        raise HTTPException(
            status_code=422,
            detail=i18n.t(lang, "zone_contradiction"),
        )


class ExercisePhotosIn(BaseModel):
    """A complete start/end photo pair sent with a new exercise."""

    start: str = Field(min_length=1)
    end: str = Field(min_length=1)


class ExercisePhotosPatch(BaseModel):
    """A photo write: both frames on the first pair, then one or both."""

    start: str | None = None
    end: str | None = None


class ExerciseIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    muscle_group_id: str
    type: ExerciseType
    equipment: Equipment
    rep_range: str = Field(min_length=1, max_length=40)
    rest_seconds: int = Field(gt=0, le=600)
    # Two representations of the same four flags. `risk_zones` is the complete
    # list the catalog form sends; a client that predates it may send the
    # shoulder flag alone. Sending both with disagreeing values is a 422.
    risk_zones: list[RestrictionZone] | None = None
    shoulder_safe: bool | None = None
    active: bool = True
    notes: str | None = Field(default=None, max_length=MAX_NOTE_LENGTH)
    instructions: list[str] | None = None
    # Optional start/end photo pair, bare base64 (or a data URL). Converted to
    # WebP before any INSERT so a bad frame creates nothing at all.
    photos: ExercisePhotosIn | None = None

    @field_validator("instructions")
    @classmethod
    def _validate_steps(cls, value: list[str] | None) -> list[str] | None:
        return _clean_steps(value)


class ExercisePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    name_en: str | None = Field(default=None, min_length=1, max_length=120)
    muscle_group_id: str | None = None
    type: ExerciseType | None = None
    equipment: Equipment | None = None
    rep_range: str | None = Field(default=None, min_length=1, max_length=40)
    rest_seconds: int | None = Field(default=None, gt=0, le=600)
    risk_zones: list[RestrictionZone] | None = None
    shoulder_safe: bool | None = None
    active: bool | None = None
    notes: str | None = Field(default=None, max_length=MAX_NOTE_LENGTH)
    instructions: list[str] | None = None
    instructions_en: list[str] | None = None

    @field_validator("instructions", "instructions_en")
    @classmethod
    def _validate_steps(cls, value: list[str] | None) -> list[str] | None:
        return _clean_steps(value)


class SelectionGroupIn(BaseModel):
    """One muscle group of an ad-hoc «Свій день» selection.

    ``exercise_count = None`` means «Авто» (the request/global
    `per_group_count`). An explicit 1–4 is validated by the endpoint so an
    out-of-range count is a Ukrainian `400`, not a schema `422`.
    """

    muscle_group_id: str
    exercise_count: int | None = None


class GenerateIn(BaseModel):
    """Exactly one selection: a stored `template_id` or an ad-hoc `groups` list."""

    template_id: int | None = None
    groups: list[SelectionGroupIn] | None = None
    per_group_count: int | None = Field(default=None, ge=MIN_PER_GROUP_COUNT, le=MAX_PER_GROUP_COUNT)
    seed: int | None = None
    # Steering overrides arrive as a plain object on purpose: the validator, not
    # pydantic, owns the clamping and the rejected-note contract.
    overrides: dict | None = None


class SwapIn(BaseModel):
    muscle_group_id: str
    replace_exercise_id: int
    keep_exercise_ids: list[int] = Field(default_factory=list)
    seed: int | None = None


class SettingsIn(BaseModel):
    language: Language | None = None
    # Every field is optional: `write_settings()` writes only the fields present
    # in the body (`exclude_none=True`), so a partial body (for example a
    # language-only `{"language": "uk"}`) keeps the stored values of the fields
    # it omits. Bounds still reject out-of-range values with HTTP 422.
    per_group_count: int | None = Field(
        default=None, ge=MIN_PER_GROUP_COUNT, le=MAX_PER_GROUP_COUNT
    )
    compound_min: int | None = Field(default=None, ge=0, le=4)
    rotation_window: int | None = Field(default=None, ge=0, le=10)
    allowed_repeats: int | None = Field(default=None, ge=0, le=20)
    # Optional so a client that predates restrictions keeps working unchanged;
    # when present it is the whole set, validated against the four zone slugs.
    active_restrictions: list[RestrictionZone] | None = None
    # Optional for the same reason: a client that predates the ceiling keeps the
    # stored one instead of resetting it.
    max_level: MaxLevel | None = None


class RestrictionsIn(BaseModel):
    """The complete active restriction set — the UI sends it on every toggle."""

    restrictions: list[RestrictionZone]


class SessionExerciseIn(BaseModel):
    exercise_id: int
    completed: bool = False


class SessionIn(BaseModel):
    """A session log: it carries a workout label, not a training day.

    `template_id` names the stored template it came from (its current name is
    snapshotted into `template_name` at creation); with no template the session
    is ad-hoc and labels itself «Свій день». `day` survives only as the nullable
    compatibility label a pre-template client may still send.
    """

    template_id: int | None = None
    day: int | None = Field(default=None, ge=1, le=2)
    date: date_cls | None = None
    duration_minutes: int | None = Field(default=None, ge=0, le=600)
    calories: int | None = Field(default=None, ge=0, le=5000)
    body_weight: BodyWeight | None = None
    feel_rating: FeelRating | None = None
    discomfort: StrictBool | None = None
    user_notes: str | None = Field(default=None, max_length=MAX_NOTE_LENGTH)
    exercises: list[SessionExerciseIn] = Field(min_length=1)


class SessionPatch(BaseModel):
    date: date_cls | None = None
    duration_minutes: int | None = Field(default=None, ge=0, le=600)
    calories: int | None = Field(default=None, ge=0, le=5000)
    body_weight: BodyWeight | None = None
    feel_rating: FeelRating | None = None
    discomfort: StrictBool | None = None
    user_notes: str | None = Field(default=None, max_length=MAX_NOTE_LENGTH)


class SessionExercisePatch(BaseModel):
    """One intent per request: toggle completion, or replace the row's exercise.

    Sending both (or neither) is a malformed body and is refused with 422, so a
    replace can never smuggle a stale completion flag through the same call.
    """

    completed: bool | None = None
    exercise_id: int | None = None

    @model_validator(mode="after")
    def _exactly_one_intent(self) -> SessionExercisePatch:
        if (self.completed is None) == (self.exercise_id is None):
            raise ValueError("send exactly one of completed or exercise_id")
        return self


class SessionExerciseAdd(BaseModel):
    """Append one exercise to a saved session's group."""

    exercise_id: int
    muscle_group_id: str = Field(min_length=1)


class SessionSetIn(BaseModel):
    """One performed set: nullable weight plus reps or duration, and a tick."""

    weight_kg: float | None = None
    reps: int | None = None
    duration_seconds: int | None = None
    completed: StrictBool = False


class SessionSetsIn(BaseModel):
    """Atomic replacement of one exercise row's set list; `[]` clears it."""

    sets: list[SessionSetIn]


class SessionOrderIn(BaseModel):
    """A new order for one muscle group's rows of a saved session.

    The list is a permutation of that group's ``session_exercises`` ids: the
    endpoint never adds, removes or re-parents a row, so a shorter list, an id
    from another group, an id from another session or a duplicate cannot move
    anything.
    """

    muscle_group_id: str = Field(min_length=1)
    ordered_ids: list[int] = Field(min_length=1)


class CoachIn(BaseModel):
    """One self-contained coaching request: exactly one of question/mode."""

    exercise_id: int
    question: str | None = Field(default=None, max_length=500)
    # `shoulder_safety` is the legacy name of `safety` and stays accepted so a
    # cached client keeps working; `ai.normalize_mode` is the one place that
    # folds the two together.
    mode: Literal["cues", "safety", "alternatives", "shoulder_safety"] | None = None


class SteerIn(BaseModel):
    """A pre-workout steering request for one active selection.

    The selection is exactly one of `template_id` or an ad-hoc `groups` list,
    both resolved server-side into the ordered group set; `template_name` is the
    label the prompt shows («Свій день» when omitted for an ad-hoc list).
    """

    template_id: int | None = None
    groups: list[SelectionGroupIn] | None = None
    template_name: str | None = Field(default=None, max_length=80)
    request: str = Field(min_length=1, max_length=500)


class CatalogSearchIn(BaseModel):
    """One plain-Ukrainian catalog intent query.

    The length bound is enforced by the route, not by pydantic, so a blank or
    overlong query is the documented 400 with a Ukrainian detail rather than a
    schema 422.
    """

    query: str


class LineupExerciseIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    name_en: str | None = Field(default=None, max_length=160)
    type: str | None = Field(default=None, max_length=20)
    equipment: str | None = Field(default=None, max_length=20)


class LineupGroupIn(BaseModel):
    muscle_group_id: str | None = Field(default=None, max_length=60)
    muscle_group_name: str = Field(min_length=1, max_length=160)
    exercises: list[LineupExerciseIn] = Field(default_factory=list, max_length=10)


class ExplainIn(BaseModel):
    """The generated lineup the rationale must stay grounded in.

    The same selection as generation: a stored `template_id` or an ad-hoc
    `groups` list, plus the label the prompt names; there is no training day.
    """

    template_id: int | None = None
    groups: list[SelectionGroupIn] | None = None
    template_name: str | None = Field(default=None, max_length=80)
    lineup: list[LineupGroupIn] = Field(min_length=1, max_length=12)
    overrides: dict | None = None
    request: str | None = Field(default=None, max_length=500)


class DebriefExerciseIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    name_en: str | None = Field(default=None, max_length=160)
    muscle_group_id: str | None = Field(default=None, max_length=60)
    muscle_group_name: str | None = Field(default=None, max_length=160)
    completed: bool = False


class DebriefSessionIn(BaseModel):
    """One session as the debrief prompt sees it: the same shape as the payload.

    Every metric is optional because a sparse history is a valid input: the
    prompt omits absent values instead of filling them in.
    """

    date: str = Field(min_length=1, max_length=40)
    day_name: str | None = Field(default=None, max_length=80)
    template_name: str | None = Field(default=None, max_length=80)
    duration_minutes: int | None = Field(default=None, ge=0, le=600)
    calories: int | None = Field(default=None, ge=0, le=5000)
    body_weight: BodyWeight | None = None
    feel_rating: FeelRating | None = None
    discomfort: StrictBool | None = None
    user_notes: str | None = Field(default=None, max_length=MAX_NOTE_LENGTH)
    complete: bool | None = None
    exercises: list[DebriefExerciseIn] = Field(default_factory=list, max_length=40)


class DebriefIn(BaseModel):
    """The target session plus at most five earlier ones; never more."""

    session: DebriefSessionIn
    previous: list[DebriefSessionIn] = Field(default_factory=list, max_length=5)


class HistoryDigestIn(BaseModel):
    """The AI overview window: integer days in 7..365, default 30."""

    days: int = Field(30, ge=7, le=365)


# Workout templates (workout-templates change). Pydantic only enforces the
# primitive types here; every semantic rule — a non-blank 1–80 character name, at
# least one group, no duplicate or unknown group, a count of 1–4 — is checked in
# the shared endpoint validators so the refusal is a `400` with a Ukrainian
# detail on both the create and the update path.
MAX_TEMPLATE_NAME_LENGTH = 80
MIN_TEMPLATE_EXERCISE_COUNT = 1
MAX_TEMPLATE_EXERCISE_COUNT = 4


class TemplateGroupIn(BaseModel):
    """One muscle group of a template; `exercise_count = None` means «Авто»."""

    muscle_group_id: str
    exercise_count: int | None = None


class TemplateIn(BaseModel):
    name: str
    groups: list[TemplateGroupIn]
    sort_order: int | None = None


class TemplatePatch(BaseModel):
    name: str | None = None
    groups: list[TemplateGroupIn] | None = None
    sort_order: int | None = None


class TemplateOrderIn(BaseModel):
    """A new cycle order: every stored template id exactly once."""

    order: list[int]


# --------------------------------------------------------------------------- #
# App
# --------------------------------------------------------------------------- #
@asynccontextmanager
async def lifespan(app: FastAPI):
    conn = db.connect()
    try:
        db.init_db(conn)
    finally:
        conn.close()
    yield


app = FastAPI(
    title="GART: Gym Tracker & Coach",
    description="Single-user strength workout generator and session log.",
    version=APP_VERSION,
    lifespan=lifespan,
)


def get_db():
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


def stored_language(conn: sqlite3.Connection) -> str:
    """The stored user-facing language, resolved from `settings.language`.

    `db.get_settings` supplies ``DEFAULT_LANGUAGE`` when the key is absent and
    raises on a corrupt stored value, so this is the one read every route and
    helper uses — never a silent Ukrainian fallback.
    """
    return i18n.resolve_language(db.get_settings(conn).get("language"))


@app.exception_handler(CoreExerciseMissing)
def core_exercise_missing(_request: Request, exc: CoreExerciseMissing) -> JSONResponse:
    """Report a library without the fixed core exercise instead of inventing one."""
    return JSONResponse(status_code=500, content={"detail": str(exc)})


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "gym-tracker", "version": APP_VERSION}


@app.get("/api/version")
def version() -> dict:
    """The release currently running, as baked into the image at build time."""
    return {"version": APP_VERSION}


@app.get("/api/ai/status")
def ai_status() -> dict:
    """Whether the optional technique coach is configured; never echoes secrets."""
    return ai.current_status()


def _active_zones(conn: sqlite3.Connection) -> list[str]:
    """The stored active restriction set, clamped to the four real zone ids.

    One read per request and nothing cached: `settings.active_restrictions` is
    the same truth the restriction engine and the generator already use. An
    unknown or duplicated stored value is dropped, and the order is always the
    canonical `shoulder, knee, lower_back, elbow_wrist`.
    """
    stored = db.get_settings(conn).get("active_restrictions") or []
    chosen = {zone for zone in stored if isinstance(zone, str)}
    return [zone for zone in RESTRICTION_ZONES if zone in chosen]


@app.post("/api/ai/exercise-coach")
def exercise_coach(
    payload: CoachIn,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    """One grounded coaching answer, or an explicit error — never a fabricated one."""
    lang = stored_language(conn)
    question = (payload.question or "").strip() or None
    if (payload.mode is None) == (question is None):
        raise HTTPException(
            status_code=400,
            detail=i18n.t(lang, "coach_exactly_one"),
        )

    # The 404 must happen before any provider call: an unknown exercise has no
    # catalog data to ground an answer in.
    exercise = _exercise_detail(conn, payload.exercise_id)
    # One read of the stored set per request: it drives the alternative filter,
    # the prompt's injury sentence and the re-validation below alike.
    active_zones = _active_zones(conn)
    alternatives = _safe_alternatives(
        conn, exercise["muscle_group_id"], active_zones
    )
    allowed_ids = {row["id"] for row in alternatives}
    messages = ai.build_messages(
        exercise,
        alternatives,
        mode=ai.normalize_mode(payload.mode),
        question=question,
        active_zones=active_zones,
        lang=lang,
    )

    try:
        config = ai.get_config()
        result = ai.coach_answer(config, messages)
    except ai.AiError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    # Never trust model-returned ids: keep only the ids of the same-group,
    # active, zone-safe set, in order, without duplicates.
    suggested: list[int] = []
    for candidate in result["suggested_exercise_ids"]:
        if type(candidate) is int and candidate in allowed_ids and candidate not in suggested:
            suggested.append(candidate)
    return {"answer": result["answer"], "suggested_exercise_ids": suggested}


def _selection_label(
    conn: sqlite3.Connection,
    template_id: int | None,
    template_name: str | None,
    lang: str,
) -> str:
    """The workout label a prompt shows: the request's, the template's, or ad-hoc.

    The client may send the snapshot label it already renders; otherwise a
    template request reads the template's current name, and an ad-hoc selection
    names itself. Canonical shipped/neutral labels localize; user-authored names
    stay verbatim. `_resolve_selection` has already validated the template.
    """
    if template_name and template_name.strip():
        return localize_display_name(template_name.strip(), lang)
    if template_id is not None:
        return localize_display_name(
            _require_template(conn, template_id)["name"], lang
        )
    return NEUTRAL_LABELS[lang]["ad_hoc"]


def _prompt_groups(selection: list[dict]) -> list[dict]:
    """The resolved selection in the `id` / `name` shape the prompts print."""
    return [
        {"id": group["muscle_group_id"], "name": group["muscle_group_name"]}
        for group in selection
    ]


@app.post("/api/ai/workout-steer")
def workout_steer(
    payload: SteerIn,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    """Translate a plain-language request into clamped generator overrides.

    The model only names intent; the shared validator owns every bound, so a
    model mistake can never become an invented or unsafe constraint.
    """
    request = payload.request.strip()
    lang = stored_language(conn)
    if not request:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(lang, "steer_request_empty"),
        )

    selection = _resolve_selection(conn, payload.template_id, payload.groups)
    label = _selection_label(
        conn, payload.template_id, payload.template_name, lang
    )
    messages = ai.build_steer_messages(
        label, _prompt_groups(selection), request, lang=lang
    )
    try:
        config = ai.get_config()
        result = ai.steer_answer(config, messages)
    except ai.AiError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    clean, notes = validate_overrides(
        selection, result["overrides"], lang=lang
    )
    unachievable: list[str] = []
    for note in [*result["unachievable"], *notes]:
        if note not in unachievable:
            unachievable.append(note)
    return {"overrides": clean, "unachievable": unachievable}


@app.post("/api/ai/workout-explain")
def workout_explain(
    payload: ExplainIn,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    """2–3 sentences about a generated lineup in the active language, grounded in the payload."""
    lang = stored_language(conn)
    request = (payload.request or "").strip() or None
    selection = _resolve_selection(conn, payload.template_id, payload.groups)
    overrides, _notes = validate_overrides(
        selection, payload.overrides, lang=lang
    )
    label = _selection_label(
        conn, payload.template_id, payload.template_name, lang
    )
    messages = ai.build_explain_messages(
        label,
        [group.model_dump() for group in payload.lineup],
        overrides,
        request,
        lang=lang,
    )
    try:
        config = ai.get_config()
        result = ai.explain_answer(config, messages)
    except ai.AiError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"rationale": result["rationale"]}


@app.post("/api/ai/session-debrief")
def session_debrief(
    payload: DebriefIn,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    """A post-workout debrief in the active language, grounded in the payload and read-only.

    The request carries the session data itself; the only database read is the
    stored language, and recommendations are text, never a change. Missing
    metrics are simply absent from the prompt, so the model cannot quote them as
    if they had been measured.
    """
    messages = ai.build_debrief_messages(
        payload.session.model_dump(),
        [previous.model_dump() for previous in payload.previous],
        lang=stored_language(conn),
    )
    try:
        config = ai.get_config()
        result = ai.debrief_answer(config, messages)
    except ai.AiError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"debrief": result["debrief"]}


@app.post("/api/ai/history-digest")
def history_digest_overview(
    payload: HistoryDigestIn,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    """A periodic training overview grounded in the recomputed digest.

    The stats are recomputed server-side from the saved sessions, so the
    response and the prompt can never drift from `GET /api/history/digest`.
    An empty window is refused with a localized 400 before any provider call,
    any provider failure is an explicit 503, and nothing is ever written.
    """
    lang = stored_language(conn)
    stats = digest.build_digest(conn, payload.days)
    if stats["session_count"] == 0:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(lang, "digest_empty"),
        )
    messages = ai.build_history_digest_messages(stats, lang=lang)
    try:
        config = ai.get_config()
        result = ai.history_digest_answer(config, messages)
    except ai.AiError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"stats": stats, "summary": result["summary"]}


MAX_CATALOG_QUERY_LENGTH = 300


@app.post("/api/ai/catalog-search")
def catalog_search_route(
    payload: CatalogSearchIn,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    """Translate one plain-language query into clamped criteria, then query.

    The model never names an exercise: it returns filter criteria only, every
    field is clamped against the real vocabularies, and one deterministic query
    runs over `active = 1` rows. A provider failure is an explicit 503, never a
    guessed list; a blank or overlong query is a 400 before any provider call.
    """
    request = payload.query.strip()
    lang = stored_language(conn)
    if not request:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(lang, "catalog_query_empty"),
        )
    if len(request) > MAX_CATALOG_QUERY_LENGTH:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(
                lang,
                "catalog_query_too_long",
                max=MAX_CATALOG_QUERY_LENGTH,
            ),
        )

    groups = [
        dict(row)
        for row in conn.execute("SELECT * FROM muscle_groups ORDER BY sort_order").fetchall()
    ]
    messages = ai.build_catalog_search_messages(groups, request, lang=lang)
    try:
        config = ai.get_config()
        result = ai.catalog_search_answer(config, messages)
    except ai.AiError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    criteria = catalog_search.validate_criteria(result["criteria"], groups)
    # The model's zones are intent; the stored set is a declared restriction. A
    # restriction is not something the user has to re-type into a search box, so
    # the effective set is the union, reported back so the explanation matches
    # what was actually filtered.
    effective = set(criteria["safe_zones"]) | set(_active_zones(conn))
    criteria["safe_zones"] = [
        zone for zone in RESTRICTION_ZONES if zone in effective
    ]
    exercises = catalog_search.query_exercises(conn, criteria)
    return {
        "exercises": exercises,
        "criteria": criteria,
        "explanation": result["explanation"],
    }


@app.get("/api/muscle-groups")
def list_muscle_groups(conn: sqlite3.Connection = Depends(get_db)) -> list[dict]:
    """The taxonomy in display order — one list for every screen.

    There is no `day` filter any more: training composition lives in the stored
    templates (`/api/templates`) or in an ad-hoc group list, not in a muscle
    group's historical day. `optional` stays for the catalog screen's
    «необов'язкова» marker.
    """
    rows = conn.execute("SELECT * FROM muscle_groups ORDER BY sort_order").fetchall()
    return [
        {
            **dict(row),
            "name_en": MUSCLE_GROUP_NAMES_EN.get(row["id"], row["name"]),
            "optional": bool(row["optional"]),
        }
        for row in rows
    ]


def _clean_template_name(value: str | None, lang: str) -> str:
    """Strip a template name and enforce the published 1–80 character rule."""
    name = (value or "").strip()
    if not name:
        raise HTTPException(
            status_code=400, detail=i18n.t(lang, "template_name_empty")
        )
    if len(name) > MAX_TEMPLATE_NAME_LENGTH:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(
                lang,
                "template_name_too_long",
                max=MAX_TEMPLATE_NAME_LENGTH,
            ),
        )
    return name


def _clean_template_groups(
    conn: sqlite3.Connection, groups: list[TemplateGroupIn]
) -> list[dict]:
    """Validate one ordered group list and return the rows to store.

    Every refusal is a `400` with a detail in the stored language: an empty
    list, a blank, duplicate or unknown group, and a per-group count outside
    1–4 are semantic errors, not malformed JSON. The order of the input list is
    the stored order.
    """
    lang = stored_language(conn)
    if not groups:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(lang, "template_groups_required"),
        )
    cleaned: list[dict] = []
    seen: set[str] = set()
    for group in groups:
        group_id = group.muscle_group_id.strip()
        if not group_id:
            raise HTTPException(
                status_code=400,
                detail=i18n.t(lang, "muscle_group_empty"),
            )
        if group_id in seen:
            raise HTTPException(
                status_code=400,
                detail=i18n.t(
                    lang, "template_group_duplicate", group_id=group_id
                ),
            )
        exists = conn.execute(
            "SELECT 1 FROM muscle_groups WHERE id = ?", (group_id,)
        ).fetchone()
        if exists is None:
            raise HTTPException(
                status_code=400,
                detail=i18n.t(lang, "unknown_muscle_group", group_id=group_id),
            )
        count = group.exercise_count
        if count is not None and not (
            MIN_TEMPLATE_EXERCISE_COUNT <= count <= MAX_TEMPLATE_EXERCISE_COUNT
        ):
            raise HTTPException(
                status_code=400,
                detail=i18n.t(
                    lang,
                    "template_group_count_range",
                    min=MIN_TEMPLATE_EXERCISE_COUNT,
                    max=MAX_TEMPLATE_EXERCISE_COUNT,
                ),
            )
        seen.add(group_id)
        cleaned.append({"muscle_group_id": group_id, "exercise_count": count})
    return cleaned


def _write_template_groups(
    conn: sqlite3.Connection, template_id: int, groups: list[dict]
) -> None:
    """Replace a template's group list; the list order becomes `position`."""
    conn.execute("DELETE FROM workout_template_groups WHERE template_id = ?", (template_id,))
    for position, group in enumerate(groups):
        conn.execute(
            "INSERT INTO workout_template_groups"
            " (template_id, muscle_group_id, position, exercise_count)"
            " VALUES (?, ?, ?, ?)",
            (template_id, group["muscle_group_id"], position, group["exercise_count"]),
        )


def _template_payloads(conn: sqlite3.Connection) -> list[dict]:
    """Every stored template in cycle order, its groups in position order."""
    templates = {
        row["id"]: {
            "id": row["id"],
            "name": row["name"],
            "sort_order": row["sort_order"],
            "groups": [],
        }
        for row in conn.execute(
            "SELECT id, name, sort_order FROM workout_templates ORDER BY sort_order, id"
        )
    }
    for row in conn.execute(
        "SELECT g.template_id, g.muscle_group_id, m.name AS muscle_group_name,"
        " g.position, g.exercise_count"
        " FROM workout_template_groups g"
        " JOIN muscle_groups m ON m.id = g.muscle_group_id"
        " ORDER BY g.template_id, g.position"
    ):
        template = templates.get(row["template_id"])
        if template is None:
            continue
        template["groups"].append(
            {
                "muscle_group_id": row["muscle_group_id"],
                "muscle_group_name": row["muscle_group_name"],
                "position": row["position"],
                "exercise_count": row["exercise_count"],
            }
        )
    return list(templates.values())


def _template_payload(conn: sqlite3.Connection, template_id: int) -> dict:
    for template in _template_payloads(conn):
        if template["id"] == template_id:
            return template
    raise HTTPException(
        status_code=404,
        detail=i18n.t(stored_language(conn), "template_not_found"),
    )


def _require_template(conn: sqlite3.Connection, template_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT id, name, sort_order FROM workout_templates WHERE id = ?", (template_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=i18n.t(stored_language(conn), "template_not_found"),
        )
    return row


@app.get("/api/templates")
def list_workout_templates(conn: sqlite3.Connection = Depends(get_db)) -> list[dict]:
    """Every stored template ordered by `sort_order, id`, groups by `position`."""
    return _template_payloads(conn)


@app.post("/api/templates", status_code=201)
def create_workout_template(
    payload: TemplateIn, conn: sqlite3.Connection = Depends(get_db)
) -> dict:
    """Create a template; a new one goes to the end of the cycle by default."""
    name = _clean_template_name(payload.name, stored_language(conn))
    groups = _clean_template_groups(conn, payload.groups)
    sort_order = payload.sort_order
    if sort_order is None:
        row = conn.execute(
            "SELECT COALESCE(MAX(sort_order), -1) FROM workout_templates"
        ).fetchone()
        sort_order = int(row[0]) + 1
    try:
        cursor = conn.execute(
            "INSERT INTO workout_templates (name, sort_order) VALUES (?, ?)",
            (name, sort_order),
        )
        template_id = cursor.lastrowid
        assert template_id is not None
        _write_template_groups(conn, template_id, groups)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return _template_payload(conn, template_id)


@app.patch("/api/templates/{template_id}")
def update_workout_template(
    template_id: int, payload: TemplatePatch, conn: sqlite3.Connection = Depends(get_db)
) -> dict:
    """Update `name`, `groups` and/or `sort_order`; untouched fields keep their value."""
    _require_template(conn, template_id)
    lang = stored_language(conn)
    fields = payload.model_dump(exclude_unset=True)
    assignments: dict = {}
    if "name" in fields:
        assignments["name"] = _clean_template_name(fields["name"], lang)
    if "sort_order" in fields:
        if fields["sort_order"] is None:
            raise HTTPException(
                status_code=400,
                detail=i18n.t(lang, "template_position_empty"),
            )
        assignments["sort_order"] = fields["sort_order"]
    groups: list[dict] | None = None
    if "groups" in fields:
        if fields["groups"] is None:
            raise HTTPException(
                status_code=400,
                detail=i18n.t(lang, "template_groups_required"),
            )
        groups = _clean_template_groups(conn, payload.groups or [])
    try:
        if assignments:
            columns = ", ".join(f"{key} = ?" for key in assignments)
            conn.execute(
                f"UPDATE workout_templates SET {columns} WHERE id = ?",
                [*assignments.values(), template_id],
            )
        if groups is not None:
            _write_template_groups(conn, template_id, groups)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return _template_payload(conn, template_id)


@app.put("/api/templates/reorder")
def reorder_workout_templates(
    payload: TemplateOrderIn, conn: sqlite3.Connection = Depends(get_db)
) -> list[dict]:
    """Persist the cycle order; a list that is not a permutation of the ids is a 400."""
    stored = [
        row["id"]
        for row in conn.execute("SELECT id FROM workout_templates ORDER BY sort_order, id")
    ]
    if sorted(payload.order) != sorted(stored):
        raise HTTPException(
            status_code=400,
            detail=i18n.t(stored_language(conn), "template_order_permutation"),
        )
    try:
        for position, template_id in enumerate(payload.order):
            conn.execute(
                "UPDATE workout_templates SET sort_order = ? WHERE id = ?",
                (position, template_id),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return _template_payloads(conn)


@app.delete("/api/templates/{template_id}", status_code=204)
def delete_workout_template(
    template_id: int, conn: sqlite3.Connection = Depends(get_db)
) -> None:
    """Delete a template; its sessions keep `template_name` and lose `template_id`.

    The `UPDATE` runs in the same transaction as the row delete, so the history
    never depends on the foreign-key pragma being on for this connection.
    """
    _require_template(conn, template_id)
    try:
        conn.execute(
            "UPDATE sessions SET template_id = NULL WHERE template_id = ?", (template_id,)
        )
        conn.execute("DELETE FROM workout_templates WHERE id = ?", (template_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise


@app.get("/api/exercises")
def list_exercises(
    group: str | None = None,
    q: str | None = None,
    equipment: str | None = None,
    level: str | None = None,
    include_inactive: bool = False,
    only_inactive: bool = False,
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict]:
    """The library list, also the payload behind the catalog's detail screen.

    `group`, `equipment` and `level` filter in SQL and combine with AND. The name
    search runs in Python because SQLite's `LIKE`/`lower()` only fold ASCII: a
    Ukrainian query would otherwise be case-sensitive for the uppercase letters
    the library actually uses.

    `only_inactive` restricts the list to the hidden rows (`e.active = 0`) and
    wins when both flags are sent; `include_inactive` keeps its shipped
    "active + inactive" meaning.
    """
    sql = "SELECT e.*, g.name AS muscle_group_name," \
          " (SELECT MAX(p.updated_at) FROM exercise_photos p" \
          "  WHERE p.exercise_id = e.id) AS photo_updated_at" \
          " FROM exercises e" \
          " JOIN muscle_groups g ON g.id = e.muscle_group_id"
    clauses: list[str] = []
    params: list = []
    if group:
        clauses.append("e.muscle_group_id = ?")
        params.append(group)
    if equipment:
        clauses.append("e.equipment = ?")
        params.append(equipment)
    if level:
        clauses.append("e.level = ?")
        params.append(level)
    if only_inactive:
        clauses.append("e.active = 0")
    elif not include_inactive:
        clauses.append("e.active = 1")
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY g.sort_order, e.id"
    rows = conn.execute(sql, params).fetchall()
    needle = _name_needle(q)
    return [
        {**serialize_exercise(dict(r)), "muscle_group_name": r["muscle_group_name"]}
        for r in rows
        if _name_matches(r["name"], r["name_en"], needle)
    ]


@app.get("/api/exercises/{exercise_id}")
def get_exercise_detail(exercise_id: int, conn: sqlite3.Connection = Depends(get_db)) -> dict:
    """The catalog detail payload: one exercise plus its execution steps.

    Steps are served only here. The library list feeds the picker and the
    workout draft, which stay light — no instruction text travels with them.
    """
    return _exercise_detail(conn, exercise_id)


@app.post("/api/exercises", status_code=201)
def create_exercise(
    payload: ExerciseIn, conn: sqlite3.Connection = Depends(get_db)
) -> dict:
    lang = stored_language(conn)
    name = _required_text(payload.name, i18n.t(lang, "field_name"), lang)
    rep_range = _required_text(payload.rep_range, i18n.t(lang, "field_rep_range"), lang)
    _validate_steps_bounds(payload.instructions, lang)
    _require_group(conn, payload.muscle_group_id)
    _check_zone_contradiction(payload.shoulder_safe, payload.risk_zones, lang)
    # Convert both photo frames before any INSERT so a bad frame leaves no row.
    photo_blobs: list[tuple[int, bytes]] = []
    photo_stamp = _photo_stamp()
    if payload.photos is not None:
        try:
            photo_blobs = [
                (0, _convert_photo(payload.photos.start)),
                (1, _convert_photo(payload.photos.end)),
            ]
        except photos.PhotoError as exc:
            raise _photo_http_error(lang, exc) from exc
    # `risk_zones` is the complete four-flag answer; the legacy shoulder flag
    # alone only speaks for its own zone and leaves the other three safe.
    if payload.risk_zones is not None:
        zone_flags = _zone_flags(payload.risk_zones)
    elif payload.shoulder_safe is False:
        # A client that predates `risk_zones` names only the shoulder flag; the
        # other three zones have nothing to say and stay safe.
        zone_flags = _zone_flags(["shoulder"])
    else:
        zone_flags = _zone_flags([])
    # User-authored steps are Ukrainian only: `instructions_en` stays NULL, and
    # the detail screen then renders no «Оригінал» toggle. An empty list is a
    # cleared field, stored as NULL so `has_steps` can never be true for `[]`.
    steps = payload.instructions
    try:
        cur = conn.execute(
            "INSERT INTO exercises"
            " (name, muscle_group_id, type, equipment, rep_range, rest_seconds,"
            "  shoulder_safe, knee_safe, lower_back_safe, elbow_wrist_safe,"
            "  active, notes, instructions)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                name,
                payload.muscle_group_id,
                payload.type,
                payload.equipment,
                rep_range,
                payload.rest_seconds,
                zone_flags["shoulder_safe"],
                zone_flags["knee_safe"],
                zone_flags["lower_back_safe"],
                zone_flags["elbow_wrist_safe"],
                1 if payload.active else 0,
                _optional_note(payload.notes),
                json.dumps(steps, ensure_ascii=False) if steps else None,
            ),
        )
        exercise_id = cur.lastrowid
        assert exercise_id is not None
        if photo_blobs:
            conn.executemany(
                "INSERT INTO exercise_photos (exercise_id, frame, data, updated_at)"
                " VALUES (?, ?, ?, ?)",
                [
                    (exercise_id, frame, blob, photo_stamp)
                    for frame, blob in photo_blobs
                ],
            )
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise HTTPException(
            status_code=409,
            detail=i18n.t(lang, "exercise_already_exists", exc=exc),
        ) from exc
    conn.commit()
    return _exercise_by_id(conn, exercise_id)


@app.put("/api/exercises/{exercise_id}/photos")
def put_exercise_photos(
    exercise_id: int,
    payload: ExercisePhotosPatch,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    """Replace one or both custom photo frames, keeping the pair invariant.

    A photo-less exercise must receive both frames; an existing pair accepts
    one frame (the other row is kept byte-identically) or both. Every frame is
    converted before any write so a refused upload leaves the pair untouched.
    """
    lang = stored_language(conn)
    row = conn.execute(
        "SELECT source_id FROM exercises WHERE id = ?", (exercise_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404, detail=i18n.t(lang, "exercise_not_found")
        )
    if isinstance(row["source_id"], str) and row["source_id"]:
        raise HTTPException(
            status_code=400, detail=i18n.t(lang, "photos_curated_locked")
        )
    existing = conn.execute(
        "SELECT COUNT(*) AS n FROM exercise_photos WHERE exercise_id = ?",
        (exercise_id,),
    ).fetchone()["n"]
    if existing < 2:
        if payload.start is None or payload.end is None:
            raise HTTPException(
                status_code=422, detail=i18n.t(lang, "photos_pair_required")
            )
    elif payload.start is None and payload.end is None:
        raise HTTPException(
            status_code=422, detail=i18n.t(lang, "photos_none_provided")
        )
    supplied = [
        (frame, value)
        for frame, value in ((0, payload.start), (1, payload.end))
        if value is not None
    ]
    try:
        blobs = [
            (frame, _convert_photo(value)) for frame, value in supplied
        ]
    except photos.PhotoError as exc:
        raise _photo_http_error(lang, exc) from exc
    stamp = _photo_stamp()
    conn.executemany(
        "INSERT INTO exercise_photos (exercise_id, frame, data, updated_at)"
        " VALUES (?, ?, ?, ?)"
        " ON CONFLICT(exercise_id, frame) DO UPDATE SET"
        " data = excluded.data, updated_at = excluded.updated_at",
        [(exercise_id, frame, blob, stamp) for frame, blob in blobs],
    )
    conn.commit()
    return _exercise_by_id(conn, exercise_id)


@app.delete("/api/exercises/{exercise_id}/photos")
def delete_exercise_photos(
    exercise_id: int, conn: sqlite3.Connection = Depends(get_db)
) -> dict:
    lang = stored_language(conn)
    row = conn.execute(
        "SELECT source_id FROM exercises WHERE id = ?", (exercise_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404, detail=i18n.t(lang, "exercise_not_found")
        )
    if isinstance(row["source_id"], str) and row["source_id"]:
        raise HTTPException(
            status_code=400, detail=i18n.t(lang, "photos_curated_locked")
        )
    conn.execute(
        "DELETE FROM exercise_photos WHERE exercise_id = ?", (exercise_id,)
    )
    conn.commit()
    return _exercise_by_id(conn, exercise_id)


@app.get("/api/exercises/{exercise_id}/photos/{frame}.webp")
def get_exercise_photo(
    exercise_id: int, frame: int, conn: sqlite3.Connection = Depends(get_db)
) -> Response:
    lang = stored_language(conn)
    if frame not in (0, 1):
        raise HTTPException(
            status_code=404, detail=i18n.t(lang, "photo_not_found")
        )
    row = conn.execute(
        "SELECT data FROM exercise_photos WHERE exercise_id = ? AND frame = ?",
        (exercise_id, frame),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404, detail=i18n.t(lang, "photo_not_found")
        )
    return Response(
        content=bytes(row["data"]),
        media_type="image/webp",
        headers={"Cache-Control": "private, max-age=3600"},
    )


def _photo_stamp() -> str:
    """Microsecond UTC stamp so a same-second replace changes `?v=`."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _convert_photo(value: str) -> bytes:
    """Decode one base64 frame and normalize it to canonical WebP."""
    return photos.convert_to_webp(photos.decode_base64(value))


def _photo_http_error(lang: str, exc: photos.PhotoError) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail=i18n.t(lang, exc.message_key, **exc.params),
    )


@app.patch("/api/exercises/{exercise_id}")
def update_exercise(
    exercise_id: int, payload: ExercisePatch, conn: sqlite3.Connection = Depends(get_db)
) -> dict:
    lang = stored_language(conn)
    current = conn.execute("SELECT * FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
    if current is None:
        raise HTTPException(
            status_code=404,
            detail=i18n.t(lang, "exercise_not_found"),
        )
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        return _exercise_by_id(conn, exercise_id)
    # The pinned core slot is the generator's contract: refuse to hide it here so
    # no later generation can fail with a missing core exercise.
    if fields.get("active") is False and _is_pinned_core(current):
        raise HTTPException(
            status_code=400,
            detail=i18n.t(lang, "pinned_core"),
        )
    for key, label_key in (
        ("name", "field_name"),
        ("rep_range", "field_rep_range"),
    ):
        if key in fields:
            fields[key] = _required_text(
                fields[key], i18n.t(lang, label_key), lang
            )
    # `name_en` is an optional translation: an explicit null clears it to NULL,
    # while a present string is trimmed and a blank one rejected like `name`.
    if "name_en" in fields and fields["name_en"] is not None:
        fields["name_en"] = _required_text(
            fields["name_en"], i18n.t(lang, "field_name_en"), lang
        )
    if "notes" in fields:
        fields["notes"] = _optional_note(fields["notes"])
        # The user's edited note is user text: drop the seed English translation
        # so it renders verbatim in both languages instead of a stale copy.
        fields["notes_en"] = None
    for key in ("instructions", "instructions_en"):
        if key in fields:
            steps = fields[key]
            _validate_steps_bounds(steps, lang)
            fields[key] = (
                json.dumps(steps, ensure_ascii=False) if steps else None
            )
    if "muscle_group_id" in fields and fields["muscle_group_id"] is not None:
        _require_group(conn, fields["muscle_group_id"])
    # Zone writes: `risk_zones` is the whole answer (all four columns), the
    # legacy shoulder flag alone touches its own column, and sending both with
    # disagreeing values is refused before anything is written.
    zones = fields.pop("risk_zones", None)
    shoulder_safe = fields.get("shoulder_safe")
    if zones is not None:
        _check_zone_contradiction(shoulder_safe, zones, lang)
        fields.pop("shoulder_safe", None)
        fields.update(_zone_flags(zones))
    elif shoulder_safe is not None:
        fields["shoulder_safe"] = 1 if shoulder_safe else 0
    else:
        fields.pop("shoulder_safe", None)
    if "active" in fields and fields["active"] is not None:
        fields["active"] = 1 if fields["active"] else 0
    if not fields:
        return _exercise_by_id(conn, exercise_id)
    assignments = ", ".join(f"{key} = ?" for key in fields)
    values = list(fields.values()) + [exercise_id]
    try:
        conn.execute(f"UPDATE exercises SET {assignments} WHERE id = ?", values)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail=i18n.t(lang, "exercise_already_exists", exc=exc),
        ) from exc
    conn.commit()
    return _exercise_by_id(conn, exercise_id)


@app.delete("/api/exercises/{exercise_id}")
def deactivate_exercise(
    exercise_id: int, conn: sqlite3.Connection = Depends(get_db)
) -> dict:
    lang = stored_language(conn)
    row = conn.execute(
        "SELECT id, muscle_group_id, source_id FROM exercises WHERE id = ?", (exercise_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=i18n.t(lang, "exercise_not_found"),
        )
    if _is_pinned_core(row):
        raise HTTPException(
            status_code=400,
            detail=i18n.t(lang, "pinned_core"),
        )
    conn.execute("UPDATE exercises SET active = 0 WHERE id = ?", (exercise_id,))
    conn.commit()
    return _exercise_by_id(conn, exercise_id)


def _settings(conn: sqlite3.Connection) -> dict:
    """The stored settings plus the difficulty ceiling the generator will read.

    `db.get_settings` validates the string-enum `language` strictly; the ceiling
    is overlaid from its own row and clamped to the three tiers, so an edited
    database reads back as the default instead of breaking the panel or widening
    the pool.
    """
    settings = db.get_settings(conn)
    settings["max_level"] = stored_max_level(conn)
    return settings


@app.get("/api/settings")
def read_settings(conn: sqlite3.Connection = Depends(get_db)) -> dict:
    return _settings(conn)


@app.put("/api/settings")
def write_settings(
    payload: SettingsIn, conn: sqlite3.Connection = Depends(get_db)
) -> dict:
    try:
        db.save_settings(conn, payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _settings(conn)


async def _backup_upload(request: Request) -> bytes:
    """Read a raw binary backup upload, rejecting anything over the limit.

    `requirements.txt` deliberately ships no `python-multipart`, so inspect and
    import take the SQLite bytes as the raw request body (`await
    request.body()` equivalent, streamed to cap memory at the size limit).
    """
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > db.BACKUP_MAX_BYTES:
            raise db.BackupError("backup_too_large", max_mb=db.BACKUP_MAX_MB)
        chunks.append(chunk)
    return b"".join(chunks)


@app.get("/api/backup/export")
def backup_export() -> Response:
    """Download a consistent, self-contained SQLite snapshot of the live DB."""
    payload = db.export_database()
    filename = f"gym-tracker-backup-{date_cls.today().isoformat()}.db"
    return Response(
        content=payload,
        media_type="application/x-sqlite3",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@app.post("/api/backup/inspect")
async def backup_inspect(
    request: Request, conn: sqlite3.Connection = Depends(get_db)
) -> dict:
    """Validate an uploaded backup in isolation and preview both summaries."""
    lang = stored_language(conn)
    try:
        payload = await _backup_upload(request)
        incoming = db.inspect_backup(payload)
        return {"current": db.backup_summary(conn), "incoming": incoming}
    except db.BackupError as exc:
        raise HTTPException(
            status_code=400, detail=i18n.t(lang, exc.message_key, **exc.params)
        ) from exc


@app.post("/api/backup/import")
async def backup_import(
    request: Request, conn: sqlite3.Connection = Depends(get_db)
) -> dict:
    """Validate, migrate and atomically replace the live DB with the upload."""
    lang = stored_language(conn)
    try:
        payload = await _backup_upload(request)
        restored = db.restore_backup(payload, conn)
    except db.BackupError as exc:
        raise HTTPException(
            status_code=400, detail=i18n.t(lang, exc.message_key, **exc.params)
        ) from exc
    return {"restored": restored}


@app.put("/api/restrictions")
def write_restrictions(
    payload: RestrictionsIn, conn: sqlite3.Connection = Depends(get_db)
) -> dict:
    """Replace the active restriction set in one call.

    The whole set arrives on every toggle; it is stored (deduplicated and in the
    canonical zone order) and returned. An unknown slug is a 422 from the model.
    """
    stored = db.save_settings(
        conn, {"active_restrictions": list(payload.restrictions)}
    )
    return {"restrictions": stored["active_restrictions"]}


MIN_SELECTION_EXERCISE_COUNT = 1
MAX_SELECTION_EXERCISE_COUNT = MAX_TEMPLATE_EXERCISE_COUNT


def _parse_groups_query(groups: str | None) -> list[SelectionGroupIn] | None:
    """Turn a comma-separated `groups=` query into the ad-hoc selection shape.

    The GET form carries ids only; per-group counts are a body concern. An empty
    or blank value is an empty selection and is refused by `_resolve_selection`.
    """
    if groups is None:
        return None
    return [
        SelectionGroupIn(muscle_group_id=chunk)
        for chunk in (part.strip() for part in groups.split(","))
        if chunk
    ]


def _resolve_selection(
    conn: sqlite3.Connection,
    template_id: int | None,
    groups: list[SelectionGroupIn] | None,
) -> list[dict]:
    """Resolve the request's selection into the generator's ordered group list.

    Returns ``[{muscle_group_id, muscle_group_name, optional, exercise_count}]``
    in rendered order. A stored template and an ad-hoc list are both refused when
    absent or sent together; an unknown template is `404`, every semantic problem
    with the ad-hoc list is a `400` in the stored language. Nothing downstream
    knows which form arrived.
    """
    lang = stored_language(conn)
    taxonomy = {
        row["id"]: row
        for row in conn.execute("SELECT id, name, optional FROM muscle_groups")
    }
    if template_id is not None and groups is not None:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(lang, "selection_template_or_groups"),
        )
    if template_id is not None:
        template = _template_payload(conn, template_id)
        resolved: list[dict] = []
        for group in template["groups"]:
            group_id = group["muscle_group_id"]
            row = taxonomy[group_id]
            resolved.append(
                {
                    "muscle_group_id": group_id,
                    "muscle_group_name": row["name"],
                    "optional": bool(row["optional"]),
                    "exercise_count": group["exercise_count"],
                }
            )
        return resolved

    if not groups:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(lang, "selection_groups_required"),
        )
    resolved = []
    seen: set[str] = set()
    for group in groups:
        group_id = group.muscle_group_id.strip()
        if not group_id:
            raise HTTPException(
                status_code=400,
                detail=i18n.t(lang, "muscle_group_empty"),
            )
        if group_id in seen:
            raise HTTPException(
                status_code=400,
                detail=i18n.t(
                    lang, "selection_group_duplicate", group_id=group_id
                ),
            )
        row = taxonomy.get(group_id)
        if row is None:
            raise HTTPException(
                status_code=400,
                detail=i18n.t(lang, "unknown_muscle_group", group_id=group_id),
            )
        count = group.exercise_count
        if count is not None and not (
            MIN_SELECTION_EXERCISE_COUNT <= count <= MAX_SELECTION_EXERCISE_COUNT
        ):
            raise HTTPException(
                status_code=400,
                detail=i18n.t(
                    lang,
                    "selection_group_count_range",
                    min=MIN_SELECTION_EXERCISE_COUNT,
                    max=MAX_SELECTION_EXERCISE_COUNT,
                ),
            )
        seen.add(group_id)
        resolved.append(
            {
                "muscle_group_id": group_id,
                "muscle_group_name": row["name"],
                "optional": bool(row["optional"]),
                "exercise_count": count,
            }
        )
    return resolved


@app.get("/api/workouts/generate")
def generate_get(
    template_id: int | None = None,
    groups: str | None = None,
    per_group_count: int | None = Query(default=None, ge=MIN_PER_GROUP_COUNT, le=MAX_PER_GROUP_COUNT),
    seed: int | None = None,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    selection = _resolve_selection(conn, template_id, _parse_groups_query(groups))
    settings = _settings(conn)
    return generate_workout(
        conn,
        selection,
        settings,
        per_group_count=per_group_count,
        seed=seed,
        max_level=settings["max_level"],
        lang=settings["language"],
    )


@app.post("/api/workouts/generate")
def generate_post(payload: GenerateIn, conn: sqlite3.Connection = Depends(get_db)) -> dict:
    settings = _settings(conn)
    lang = settings["language"]
    selection = _resolve_selection(conn, payload.template_id, payload.groups)
    overrides: dict = {}
    notes: list[str] = []
    if payload.overrides is not None:
        # Defence in depth: a caller that never touched the steer route still
        # gets the same clamping, bounded by this selection's groups.
        overrides, notes = validate_overrides(
            selection, payload.overrides, lang=lang
        )
    workout = generate_workout(
        conn,
        selection,
        settings,
        per_group_count=payload.per_group_count,
        seed=payload.seed,
        overrides=overrides,
        max_level=settings["max_level"],
        lang=lang,
    )
    if payload.overrides is not None:
        workout["applied_overrides"] = overrides
        if notes:
            workout["rejected_overrides"] = notes
    return workout


@app.get("/api/workouts/editor-context")
def editor_context(
    template_id: int | None = None,
    groups: str | None = None,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    """Per-group rotation history for the pre-save editor's soft warnings.

    Accepts the same selection as generation: a stored `template_id` or a
    comma-separated ad-hoc `groups` list. Read-only: the draft itself lives in
    the browser until the user saves it.
    """
    selection = _resolve_selection(conn, template_id, _parse_groups_query(groups))
    return rotation_context(conn, selection, _settings(conn))


@app.post("/api/workouts/swap")
def swap(payload: SwapIn, conn: sqlite3.Connection = Depends(get_db)) -> dict:
    _require_group(conn, payload.muscle_group_id)
    settings = _settings(conn)
    replacement = swap_exercise(
        conn,
        payload.muscle_group_id,
        payload.replace_exercise_id,
        payload.keep_exercise_ids,
        settings,
        seed=payload.seed,
        max_level=settings["max_level"],
    )
    if replacement is None:
        raise HTTPException(
            status_code=409,
            detail=i18n.t(
                stored_language(conn),
                "no_alternative_exercise",
            ),
        )
    return {"exercise": replacement}


@app.get("/api/history/digest")
def history_digest(
    days: int = Query(30, ge=7, le=365),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    """Deterministic aggregates for the inclusive window ending today.

    No AI on this path, no 50-session cap, no writes; the digest module owns
    every field, localization and `null` rule.
    """
    return digest.build_digest(conn, days)


@app.post("/api/sessions", status_code=201)
def create_session(payload: SessionIn, conn: sqlite3.Connection = Depends(get_db)) -> dict:
    """Persist one session together with the workout label it came from.

    The label is a snapshot: a template's current name is copied into
    `template_name` and survives a later rename or delete; a session with no
    template is ad-hoc and names itself «Свій день». The active restriction set
    is snapshotted the same way, so toggling zones later never rewrites what a
    saved session was trained under.
    """
    ids = [item.exercise_id for item in payload.exercises]
    if len(ids) != len(set(ids)):
        raise HTTPException(
            status_code=400,
            detail=i18n.t(
                stored_language(conn), "duplicate_session_exercise"
            ),
        )
    rows = _load_exercises(conn, ids)
    # Fail fast before the first write: an unknown template is a 404.
    template_name = AD_HOC_SESSION_NAME
    if payload.template_id is not None:
        template_name = _template_payload(conn, payload.template_id)["name"]
    restrictions = json.dumps(db.get_settings(conn)["active_restrictions"])

    cur = conn.execute(
        "INSERT INTO sessions"
        " (day, date, duration_minutes, calories, body_weight,"
        "  feel_rating, discomfort, user_notes, template_id, template_name, restrictions)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            payload.day,
            (payload.date or date_cls.today()).isoformat(),
            payload.duration_minutes,
            payload.calories,
            payload.body_weight,
            payload.feel_rating,
            None if payload.discomfort is None else (1 if payload.discomfort else 0),
            payload.user_notes,
            payload.template_id,
            template_name,
            restrictions,
        ),
    )
    session_id = cur.lastrowid
    assert session_id is not None
    for position, item in enumerate(payload.exercises):
        exercise = rows[item.exercise_id]
        conn.execute(
            "INSERT INTO session_exercises"
            " (session_id, exercise_id, muscle_group_id, position, completed, completed_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                session_id,
                item.exercise_id,
                exercise["muscle_group_id"],
                position,
                1 if item.completed else 0,
                _now() if item.completed else None,
            ),
        )
    conn.commit()
    return _session_payload(conn, session_id)


@app.get("/api/sessions")
def list_sessions(
    day: int | None = Query(default=None, ge=1, le=2),
    limit: int = Query(default=50, ge=1, le=200),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict]:
    sql = "SELECT id FROM sessions"
    params: list = []
    if day is not None:
        sql += " WHERE day = ?"
        params.append(day)
    sql += " ORDER BY date DESC, id DESC LIMIT ?"
    params.append(limit)
    ids = [row["id"] for row in conn.execute(sql, params).fetchall()]
    return [_session_payload(conn, session_id, include_last_sets=False) for session_id in ids]


@app.get("/api/sessions/latest-body-weight")
def latest_body_weight(conn: sqlite3.Connection = Depends(get_db)) -> dict:
    """Most recently recorded body weight, for the session form's pre-fill.

    Ordered like history (latest date, then id), skipping sessions that never
    recorded a weight. Returns ``{"body_weight": null}`` when none exists.
    Declared before the ``/api/sessions/{session_id}`` route so the static
    path is not captured as a session id.
    """
    row = conn.execute(
        "SELECT body_weight FROM sessions WHERE body_weight IS NOT NULL"
        " ORDER BY date DESC, id DESC LIMIT 1"
    ).fetchone()
    return {"body_weight": row["body_weight"] if row is not None else None}


@app.get("/api/sessions/{session_id}")
def get_session(session_id: int, conn: sqlite3.Connection = Depends(get_db)) -> dict:
    return _session_payload(conn, session_id)


@app.patch("/api/sessions/{session_id}")
def update_session(
    session_id: int, payload: SessionPatch, conn: sqlite3.Connection = Depends(get_db)
) -> dict:
    _require_session(conn, session_id)
    fields = payload.model_dump(exclude_unset=True)
    if fields:
        if fields.get("date") is not None:
            fields["date"] = fields["date"].isoformat()
        assignments = ", ".join(f"{key} = ?" for key in fields)
        conn.execute(
            f"UPDATE sessions SET {assignments} WHERE id = ?",
            list(fields.values()) + [session_id],
        )
        conn.commit()
    return _session_payload(conn, session_id)


@app.delete("/api/sessions/{session_id}", status_code=204)
def delete_session(session_id: int, conn: sqlite3.Connection = Depends(get_db)) -> None:
    """Remove a session and its exercise rows (via ON DELETE CASCADE)."""
    _require_session(conn, session_id)
    conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
    conn.commit()


@app.post("/api/sessions/{session_id}/exercises", status_code=201)
def add_session_exercise(
    session_id: int, payload: SessionExerciseAdd, conn: sqlite3.Connection = Depends(get_db)
) -> dict:
    """Append one exercise to its muscle group, or start a new group block.

    Any active exercise of any group is accepted: there is no training-day
    restriction. When the session already holds the group the row lands at the
    end of that group; otherwise a new block is appended after the last row.
    Everything is validated before the first write, so a violation stores
    nothing. The row starts incomplete and every other row keeps its completion
    state; positions are renormalised to a contiguous run in one transaction.
    """
    _require_session(conn, session_id)
    _require_group(conn, payload.muscle_group_id)
    exercise = _require_active_exercise(conn, payload.exercise_id)
    if exercise["muscle_group_id"] != payload.muscle_group_id:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(
                stored_language(conn), "exercise_wrong_group"
            ),
        )

    rows = _session_exercise_rows(conn, session_id)
    if any(row["exercise_id"] == payload.exercise_id for row in rows):
        raise HTTPException(
            status_code=400,
            detail=i18n.t(
                stored_language(conn), "duplicate_session_exercise"
            ),
        )

    ordered = [row["id"] for row in rows]
    in_group = [row["id"] for row in rows if row["muscle_group_id"] == payload.muscle_group_id]
    insert_at = ordered.index(in_group[-1]) + 1 if in_group else len(ordered)

    cur = conn.execute(
        "INSERT INTO session_exercises"
        " (session_id, exercise_id, muscle_group_id, position, completed, completed_at)"
        " VALUES (?, ?, ?, ?, 0, NULL)",
        (session_id, payload.exercise_id, payload.muscle_group_id, len(ordered)),
    )
    assert cur.lastrowid is not None
    ordered.insert(insert_at, cur.lastrowid)
    _renormalise_positions(conn, ordered)
    conn.commit()
    return _session_payload(conn, session_id)


@app.patch("/api/sessions/{session_id}/exercises/{session_exercise_id}")
def set_exercise_completed(
    session_id: int,
    session_exercise_id: int,
    payload: SessionExercisePatch,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    """Toggle completion, or replace the row's exercise in place.

    A replace keeps the row's muscle group and position and resets its
    completion state; the new exercise must exist, be active, belong to the
    same group and not already sit elsewhere in this session.
    """
    _require_session(conn, session_id)
    row = _require_session_exercise_row(conn, session_id, session_exercise_id)

    if payload.exercise_id is not None:
        exercise = _require_active_exercise(conn, payload.exercise_id)
        if exercise["muscle_group_id"] != row["muscle_group_id"]:
            raise HTTPException(
                status_code=400,
                detail=i18n.t(
                    stored_language(conn), "exercise_wrong_group"
                ),
            )
        duplicate = conn.execute(
            "SELECT id FROM session_exercises"
            " WHERE session_id = ? AND exercise_id = ? AND id != ?",
            (session_id, payload.exercise_id, session_exercise_id),
        ).fetchone()
        if duplicate is not None:
            raise HTTPException(
                status_code=400,
                detail=i18n.t(
                    stored_language(conn), "duplicate_session_exercise"
                ),
            )
        conn.execute(
            "DELETE FROM session_exercise_sets WHERE session_exercise_id = ?",
            (session_exercise_id,),
        )
        conn.execute(
            "UPDATE session_exercises SET exercise_id = ?, completed = 0, completed_at = NULL"
            " WHERE id = ?",
            (payload.exercise_id, session_exercise_id),
        )
        _renormalise_positions(conn, [item["id"] for item in _session_exercise_rows(conn, session_id)])
        conn.commit()
        return _session_payload(conn, session_id)

    conn.execute(
        "UPDATE session_exercises SET completed = ?, completed_at = ? WHERE id = ?",
        (1 if payload.completed else 0, _now() if payload.completed else None, session_exercise_id),
    )
    conn.commit()
    return _session_payload(conn, session_id)


@app.put("/api/sessions/{session_id}/exercises/{session_exercise_id}/sets")
def replace_session_sets(
    session_id: int,
    session_exercise_id: int,
    payload: SessionSetsIn,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    """Replace one row's set list atomically and apply the completion transition.

    Count and range validation run before the first write, so a refused request
    stores nothing. The delete, the contiguous `set_number` 1..N inserts and the
    completion update share one transaction.
    """
    _require_session(conn, session_id)
    row = _require_session_exercise_row(conn, session_id, session_exercise_id)
    lang = stored_language(conn)
    _validate_sets_bounds(payload.sets, lang)

    old_flags = [
        bool(item["completed"])
        for item in conn.execute(
            "SELECT completed FROM session_exercise_sets"
            " WHERE session_exercise_id = ? ORDER BY set_number, id",
            (session_exercise_id,),
        ).fetchall()
    ]
    new_flags = [bool(item.completed) for item in payload.sets]
    transition = _set_completion_transition(
        old_flags, new_flags, bool(row["completed"]), _now()
    )

    conn.execute(
        "DELETE FROM session_exercise_sets WHERE session_exercise_id = ?",
        (session_exercise_id,),
    )
    for set_number, item in enumerate(payload.sets, start=1):
        conn.execute(
            "INSERT INTO session_exercise_sets"
            " (session_exercise_id, set_number, weight_kg, reps,"
            "  duration_seconds, completed)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                session_exercise_id,
                set_number,
                item.weight_kg,
                item.reps,
                item.duration_seconds,
                1 if item.completed else 0,
            ),
        )
    if transition is not None:
        conn.execute(
            "UPDATE session_exercises SET completed = ?, completed_at = ? WHERE id = ?",
            (transition[0], transition[1], session_exercise_id),
        )
    conn.commit()
    return _session_payload(conn, session_id)


@app.delete("/api/sessions/{session_id}/exercises/{session_exercise_id}")
def remove_session_exercise(
    session_id: int, session_exercise_id: int, conn: sqlite3.Connection = Depends(get_db)
) -> dict:
    """Remove one row, refusing to empty the session entirely."""
    _require_session(conn, session_id)
    _require_session_exercise_row(conn, session_id, session_exercise_id)
    rows = _session_exercise_rows(conn, session_id)
    if len(rows) <= 1:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(
                stored_language(conn), "cannot_remove_last_exercise"
            ),
        )
    conn.execute("DELETE FROM session_exercises WHERE id = ?", (session_exercise_id,))
    _renormalise_positions(conn, [row["id"] for row in rows if row["id"] != session_exercise_id])
    conn.commit()
    return _session_payload(conn, session_id)


@app.patch("/api/sessions/{session_id}/order")
def reorder_session_exercises(
    session_id: int, payload: SessionOrderIn, conn: sqlite3.Connection = Depends(get_db)
) -> dict:
    """Reorder one muscle group's rows inside a saved session.

    The body is that group's row ids in their new display order. Everything is
    validated before the first write, so a rejected request stores nothing; on
    success ``position`` is rewritten as one contiguous 0..N-1 run with every
    other group keeping its existing slots, and only the position column is
    touched (``completed`` / ``completed_at`` survive byte-for-byte).

    The route is ``/order`` rather than ``/exercises/order``: a static segment
    in the ``{session_exercise_id}`` position is parsed as an int and would
    answer 422 instead of reaching a handler.
    """
    _require_session(conn, session_id)
    rows = _session_exercise_rows(conn, session_id)
    ordered = _reordered_session_ids(
        rows, payload.muscle_group_id, payload.ordered_ids, stored_language(conn)
    )
    _renormalise_positions(conn, ordered)
    conn.commit()
    return _session_payload(conn, session_id)



# --------------------------------------------------------------------------- #
# Frontend
# --------------------------------------------------------------------------- #
class NoCacheStaticFiles(StaticFiles):
    """Static shell assets are always revalidated by the browser.

    StaticFiles alone sends only ETag/Last-Modified, which lets a browser reuse
    a heuristically fresh copy of ``/static/app.js`` without asking the server.
    An installed PWA then keeps running an old script after a deploy, so every
    shell asset carries ``Cache-Control: no-cache`` and must be revalidated.
    """

    def file_response(self, full_path, stat_result, scope, status_code: int = 200):
        response = super().file_response(full_path, stat_result, scope, status_code)
        response.headers["Cache-Control"] = "no-cache"
        if str(full_path).lower().endswith(".webp"):
            # Starlette resolves the media type through ``mimetypes.guess_type``,
            # which reads the container's mime database; python:3.12-slim ships
            # no ``/etc/mime.types`` and Python 3.12's builtin map has no
            # ``.webp`` entry, so frames would be sent as
            # ``application/octet-stream``. Pin the type here instead (#90).
            response.headers["Content-Type"] = "image/webp"
        return response


if STATIC_DIR.is_dir():
    app.mount("/static", NoCacheStaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index() -> HTMLResponse:
    """Render the shell template with the running release as the asset query.

    Shell asset URLs carry ``?v=<release>`` so a cached shell entry from an
    earlier release can never answer the freshly served markup (#143). The
    placeholder must never survive into a response.
    """
    template = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    html = template.replace("{{GYM_VERSION}}", APP_VERSION)
    if "{{GYM_VERSION}}" in html:
        raise RuntimeError("index.html still carries the {{GYM_VERSION}} placeholder")
    return HTMLResponse(content=html, headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest(conn: sqlite3.Connection = Depends(get_db)) -> JSONResponse:
    """The PWA manifest in the stored language, revalidated on every fetch.

    `static/manifest.webmanifest` is the base template; `lang`, `name`,
    `short_name` and `description` follow `settings.language` so an installed
    PWA is named in the active language and picks up a switch immediately.
    """
    template = json.loads(
        (STATIC_DIR / "manifest.webmanifest").read_text(encoding="utf-8")
    )
    lang = stored_language(conn)
    payload = {
        **template,
        **i18n.MANIFEST_METADATA[lang],
        "lang": lang,
    }
    return JSONResponse(
        content=payload,
        media_type="application/manifest+json",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/sw.js", include_in_schema=False)
def service_worker() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="text/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(STATIC_DIR / "icons" / "icon-192.png", media_type="image/png")


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _name_needle(q: str | None) -> str:
    return (q or "").strip().casefold()


def _name_matches(name: str, name_en: str | None, needle: str) -> bool:
    """Case-insensitive substring match over the Ukrainian and English names."""
    if not needle:
        return True
    return any(
        needle in value.casefold()
        for value in (name, name_en)
        if isinstance(value, str) and value
    )


def _require_group(conn: sqlite3.Connection, group_id: str) -> None:
    row = conn.execute("SELECT id FROM muscle_groups WHERE id = ?", (group_id,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(
                stored_language(conn),
                "unknown_muscle_group",
                group_id=group_id,
            ),
        )


def _require_session(conn: sqlite3.Connection, session_id: int) -> None:
    row = conn.execute("SELECT id FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=i18n.t(stored_language(conn), "session_not_found"),
        )


def _session_exercise_rows(conn: sqlite3.Connection, session_id: int) -> list[sqlite3.Row]:
    """Every row of one session in display order (position, then insertion)."""
    return conn.execute(
        "SELECT id, exercise_id, muscle_group_id, position, completed, completed_at"
        " FROM session_exercises WHERE session_id = ? ORDER BY position, id",
        (session_id,),
    ).fetchall()


def _require_session_exercise_row(
    conn: sqlite3.Connection, session_id: int, session_exercise_id: int
) -> sqlite3.Row:
    row = conn.execute(
        "SELECT id, exercise_id, muscle_group_id, position, completed, completed_at"
        " FROM session_exercises WHERE id = ? AND session_id = ?",
        (session_exercise_id, session_id),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=i18n.t(
                stored_language(conn), "session_exercise_not_found"
            ),
        )
    return row


def _require_active_exercise(conn: sqlite3.Connection, exercise_id: int) -> sqlite3.Row:
    """An exercise a session may hold: it exists and is in the active library."""
    row = conn.execute(
        "SELECT id, muscle_group_id, active FROM exercises WHERE id = ?", (exercise_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(
                stored_language(conn),
                "unknown_exercise_id",
                exercise_id=exercise_id,
            ),
        )
    if not row["active"]:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(
                stored_language(conn),
                "exercise_not_active",
                exercise_id=exercise_id,
            ),
        )
    return row


def _renormalise_positions(conn: sqlite3.Connection, ordered_ids: list[int]) -> None:
    """Rewrite `position` to a contiguous 0..N-1 run in the given order.

    Only the position column is touched, so completion state and
    `completed_at` of every row survive byte-for-byte.
    """
    for position, row_id in enumerate(ordered_ids):
        conn.execute(
            "UPDATE session_exercises SET position = ? WHERE id = ?", (position, row_id)
        )


def _reordered_session_ids(
    rows: list[sqlite3.Row],
    muscle_group_id: str,
    ordered_ids: list[int],
    lang: str,
) -> list[int]:
    """The session's new display order after reordering one muscle group.

    `ordered_ids` must be a permutation of exactly that group's current rows:
    the reorder never adds, removes or re-parents a row, so an id from another
    group or another session, a duplicate, or a list that omits a row of the
    group is refused. Every other group keeps the slot it already had, which
    keeps the whole session a single 0..N-1 run across groups.
    """
    group_ids = [row["id"] for row in rows if row["muscle_group_id"] == muscle_group_id]
    if not group_ids:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(
                lang, "session_group_no_exercises", group_id=muscle_group_id
            ),
        )
    if len(ordered_ids) != len(set(ordered_ids)):
        raise HTTPException(
            status_code=400,
            detail=i18n.t(lang, "session_order_duplicate_ids"),
        )
    unknown = [item for item in ordered_ids if item not in group_ids]
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(lang, "session_order_foreign_ids", ids=unknown),
        )
    if len(ordered_ids) != len(group_ids):
        raise HTTPException(
            status_code=400,
            detail=i18n.t(lang, "session_order_incomplete"),
        )

    pending = list(ordered_ids)
    ordered: list[int] = []
    for row in rows:
        if row["muscle_group_id"] == muscle_group_id:
            ordered.append(pending.pop(0))
        else:
            ordered.append(row["id"])
    return ordered


def _exercise_by_id(conn: sqlite3.Connection, exercise_id: int) -> dict:
    row = conn.execute(
        "SELECT e.*, g.name AS muscle_group_name,"
        " (SELECT MAX(p.updated_at) FROM exercise_photos p"
        "  WHERE p.exercise_id = e.id) AS photo_updated_at"
        " FROM exercises e"
        " JOIN muscle_groups g ON g.id = e.muscle_group_id WHERE e.id = ?",
        (exercise_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=i18n.t(stored_language(conn), "exercise_not_found"),
        )
    return {**serialize_exercise(dict(row)), "muscle_group_name": row["muscle_group_name"]}


def _exercise_detail(conn: sqlite3.Connection, exercise_id: int) -> dict:
    """The detail payload: the library row plus its ordered execution steps.

    `instructions` / `instructions_en` are NULL for hand-seeded exercises, which
    have no snapshot provenance; the detail screen then renders no section.
    """
    row = conn.execute(
        "SELECT e.*, g.name AS muscle_group_name,"
        " (SELECT MAX(p.updated_at) FROM exercise_photos p"
        "  WHERE p.exercise_id = e.id) AS photo_updated_at"
        " FROM exercises e"
        " JOIN muscle_groups g ON g.id = e.muscle_group_id WHERE e.id = ?",
        (exercise_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=i18n.t(stored_language(conn), "exercise_not_found"),
        )
    return {
        **serialize_exercise(dict(row)),
        "muscle_group_name": row["muscle_group_name"],
        "instructions": _stored_steps(row["instructions"]),
        "instructions_en": _stored_steps(row["instructions_en"]),
    }


def _stored_steps(value: str | None) -> list[str] | None:
    """Decode the execution steps stored as a JSON array (NULL stays NULL)."""
    if value is None:
        return None
    return json.loads(value)


def _safe_alternatives(
    conn: sqlite3.Connection, muscle_group_id: str, active_zones: Iterable[str]
) -> list[dict]:
    """The only exercises the coach may name: same group, active, zone-safe.

    One `*_safe = 1` predicate per active zone and none when the set is empty —
    with no restriction declared, risk zones do not exclude anything.
    """
    clauses = ["muscle_group_id = ?", "active = 1"]
    params: list[str] = [muscle_group_id]
    for zone in active_zones:
        # The column name comes from the fixed zone map, never from a request.
        clauses.append(f"{RESTRICTION_ZONE_SAFE_COLUMNS[zone]} = 1")
    rows = conn.execute(
        "SELECT id, name, name_en, equipment FROM exercises WHERE "
        + " AND ".join(clauses)
        + " ORDER BY name",
        params,
    ).fetchall()
    return [dict(row) for row in rows]


def _load_exercises(conn: sqlite3.Connection, ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    placeholders = ",".join("?" for _ in ids)
    rows = conn.execute(
        f"SELECT * FROM exercises WHERE id IN ({placeholders})", ids
    ).fetchall()
    found = {row["id"]: dict(row) for row in rows}
    missing = [exercise_id for exercise_id in ids if exercise_id not in found]
    if missing:
        raise HTTPException(
            status_code=400,
            detail=i18n.t(
                stored_language(conn), "unknown_exercise_ids", ids=missing
            ),
        )
    return found


def _session_label(session: sqlite3.Row) -> str:
    """The one label a session shows: snapshot, then shipped day name, then neutral.

    `template_name` is the snapshot and always wins. A row created before this
    change and never backfilled has no snapshot, so its stored (legacy) `day`
    supplies the shipped name; a row with neither is labelled neutrally rather
    than inventing a day.
    """
    if session["template_name"]:
        return session["template_name"]
    shipped = DAY_NAMES.get(session["day"]) if session["day"] is not None else None
    return shipped or NEUTRAL_SESSION_NAME


def _session_sets_by_row(
    conn: sqlite3.Connection, row_ids: list[int]
) -> dict[int, list[dict]]:
    """Every stored set of the given session-exercise rows, keyed by row id."""
    grouped: dict[int, list[dict]] = {row_id: [] for row_id in row_ids}
    if not row_ids:
        return grouped
    placeholders = ", ".join("?" for _ in row_ids)
    for item in conn.execute(
        "SELECT id, session_exercise_id, set_number, weight_kg, reps,"
        " duration_seconds, completed"
        " FROM session_exercise_sets"
        f" WHERE session_exercise_id IN ({placeholders})"
        " ORDER BY set_number, id",
        row_ids,
    ).fetchall():
        grouped[item["session_exercise_id"]].append(
            {
                "id": item["id"],
                "set_number": item["set_number"],
                "weight_kg": item["weight_kg"],
                "reps": item["reps"],
                "duration_seconds": item["duration_seconds"],
                "completed": bool(item["completed"]),
            }
        )
    return grouped


def _last_sets_by_exercise(
    conn: sqlite3.Connection, session_id: int, exercise_ids: list[int]
) -> dict[int, list[dict]]:
    """Sets from the most recent OTHER session that logged sets per exercise.

    One query per distinct exercise (never per row or per set): the subquery
    picks the latest `s.date DESC, s.id DESC` session other than the current
    one holding at least one set for that exercise, skipping sessions without
    sets. `[]` when no other session logged sets for it.
    """
    latest_other = (
        "SELECT s2.id FROM sessions s2"
        " JOIN session_exercises se2 ON se2.session_id = s2.id"
        " JOIN session_exercise_sets ses2 ON ses2.session_exercise_id = se2.id"
        " WHERE se2.exercise_id = ? AND s2.id != ?"
        " ORDER BY s2.date DESC, s2.id DESC LIMIT 1"
    )
    result: dict[int, list[dict]] = {}
    for exercise_id in dict.fromkeys(exercise_ids):
        result[exercise_id] = [
            {
                "set_number": item["set_number"],
                "weight_kg": item["weight_kg"],
                "reps": item["reps"],
                "duration_seconds": item["duration_seconds"],
            }
            for item in conn.execute(
                "SELECT ses.set_number, ses.weight_kg, ses.reps, ses.duration_seconds"
                " FROM session_exercise_sets ses"
                " JOIN session_exercises se ON se.id = ses.session_exercise_id"
                " WHERE se.exercise_id = ? AND se.session_id = ("
                + latest_other
                + ")"
                " ORDER BY ses.set_number, ses.id",
                (exercise_id, exercise_id, session_id),
            ).fetchall()
        ]
    return result


def _session_payload(
    conn: sqlite3.Connection, session_id: int, *, include_last_sets: bool = True
) -> dict:
    session = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if session is None:
        raise HTTPException(
            status_code=404,
            detail=i18n.t(stored_language(conn), "session_not_found"),
        )

    rows = conn.execute(
        "SELECT se.id, se.exercise_id, se.muscle_group_id, se.position, se.completed,"
        " se.completed_at, e.name, e.name_en, e.source_id, e.type, e.equipment, e.level,"
        " e.rep_range, e.measure, e.rest_seconds,"
        " e.shoulder_safe, e.knee_safe, e.lower_back_safe, e.elbow_wrist_safe,"
        " e.notes, e.notes_en, g.name AS muscle_group_name, e.instructions,"
        " e.instructions_en,"
        " (SELECT MAX(p.updated_at) FROM exercise_photos p"
        "  WHERE p.exercise_id = e.id) AS photo_updated_at"
        " FROM session_exercises se"
        " JOIN exercises e ON e.id = se.exercise_id"
        " JOIN muscle_groups g ON g.id = se.muscle_group_id"
        " WHERE se.session_id = ? ORDER BY se.position, se.id",
        (session_id,),
    ).fetchall()

    sets_by_row = _session_sets_by_row(conn, [row["id"] for row in rows])
    last_by_exercise = (
        _last_sets_by_exercise(conn, session_id, [row["exercise_id"] for row in rows])
        if include_last_sets
        else {}
    )

    exercises = []
    for row in rows:
        item = {
            "id": row["id"],
            "exercise_id": row["exercise_id"],
            "name": row["name"],
            "name_en": row["name_en"],
            "source_id": row["source_id"],
            "has_custom_photos": row["photo_updated_at"] is not None,
            "photo_updated_at": row["photo_updated_at"],
            "muscle_group_id": row["muscle_group_id"],
            "muscle_group_name": row["muscle_group_name"],
            "type": row["type"],
            "equipment": row["equipment"],
            # The stored tier, verbatim — `NULL` stays `None` (a hand-made row),
            # never `""` and never a guessed default.
            "level": row["level"],
            "rep_range": row["rep_range"],
            "measure": row["measure"],
            "rest_seconds": row["rest_seconds"],
            "shoulder_safe": bool(row["shoulder_safe"]),
            # Same derivation as the catalog payload: a session row is an
            # exercise payload like any other and names every risky zone.
            "risk_zones": risk_zones(row),
            "notes": row["notes"],
            "notes_en": row["notes_en"],
            "instructions": _stored_steps(row["instructions"]),
            "instructions_en": _stored_steps(row["instructions_en"]),
            "position": row["position"],
            "completed": bool(row["completed"]),
            "completed_at": row["completed_at"],
            "sets": sets_by_row[row["id"]],
        }
        if include_last_sets:
            item["last_sets"] = last_by_exercise.get(row["exercise_id"], [])
        exercises.append(item)
    completed_count = sum(1 for item in exercises if item["completed"])
    return {
        "id": session["id"],
        "day": session["day"],
        "day_name": _session_label(session),
        "template_id": session["template_id"],
        "template_name": session["template_name"],
        # A null snapshot means the set was never recorded (a session logged
        # before restrictions existed); it is never rendered as an empty set.
        "restrictions": (
            None
            if session["restrictions"] is None
            else json.loads(session["restrictions"])
        ),
        "date": session["date"],
        "duration_minutes": session["duration_minutes"],
        "calories": session["calories"],
        "body_weight": session["body_weight"],
        "feel_rating": session["feel_rating"],
        "discomfort": None if session["discomfort"] is None else bool(session["discomfort"]),
        "user_notes": session["user_notes"],
        "created_at": session["created_at"],
        "exercise_count": len(exercises),
        "completed_count": completed_count,
        "complete": bool(exercises) and completed_count == len(exercises),
        "exercises": exercises,
    }
