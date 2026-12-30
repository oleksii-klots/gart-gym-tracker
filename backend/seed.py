"""Static seed data: the muscle-group taxonomy and the starter exercise pool.

All display names are Ukrainian. Technical identifiers (`id` slugs, `type`,
`equipment`) stay English — they are contract-stable values referenced by the
schema, the API, and the frontend label maps.

Each row also carries its previous English seed name (`legacy_name`, plus
`legacy_notes` / `legacy_rep_range` where the text changed) so `db.migrate_names`
can rename rows in an already-seeded database without touching session data.

The first entries of each group mirror the user's finalized program; the rest are
standard variations that keep every group deep enough to rotate (>= 6 active).

`shoulder_safe` is False for movements with risky overhead/rotational/deep-dip
load, given the user's mild rotator-cuff pain. Those rows stay in the library
(visible, editable) but are never selected by the generator.

`knee_safe`, `lower_back_safe` and `elbow_wrist_safe` are the same kind of flag
for the three joint zones added by `2026-12-11-restriction-zones`. Their values
come from the approved `tagging-decisions.md` (see `RISK_ZONE_TAGS` below); a row
is only marked unsafe when that file says so — the report's broader "when in
doubt, flag" union is not applied.
"""

from __future__ import annotations

# User-facing languages persisted in `settings.language`; the first is the
# default for a brand-new database. Existing pre-bilingual databases are
# repaired to Ukrainian at startup (see `backend.db.init_db`).
LANGUAGES = ("en", "uk")
DEFAULT_LANGUAGE = "en"

MUSCLE_GROUPS = [
    {"id": "back", "name": "Спина", "legacy_name": "Back", "day": 1, "optional": False, "sort_order": 1},
    {"id": "chest", "name": "Груди", "legacy_name": "Chest", "day": 1, "optional": False, "sort_order": 2},
    {"id": "biceps", "name": "Біцепс", "legacy_name": "Biceps", "day": 1, "optional": False, "sort_order": 3},
    {"id": "triceps", "name": "Трицепс", "legacy_name": "Triceps", "day": 1, "optional": False, "sort_order": 4},
    {"id": "shoulders", "name": "Плечі", "legacy_name": "Shoulders", "day": 2, "optional": False, "sort_order": 5},
    {"id": "quads", "name": "Квадрицепс", "legacy_name": "Quads", "day": 2, "optional": False, "sort_order": 6},
    {
        "id": "hamstrings_glutes",
        "name": "Сідниці / задня поверхня стегна",
        "legacy_name": "Hamstrings / Glutes",
        "day": 2,
        "optional": False,
        "sort_order": 7,
    },
    {"id": "calves", "name": "Гомілки", "legacy_name": "Calves", "day": 2, "optional": True, "sort_order": 8},
    # Day-agnostic core group: `day = 0` keeps it out of both training days. Its
    # exercise pool arrives with the curated import; wiring it into workouts is a
    # separate change (issue #3).
    {"id": "abs", "name": "Прес", "legacy_name": "Abs", "day": 0, "optional": False, "sort_order": 9},
    # Two optional day-agnostic pools (`2026-12-13-exercise-library-expansion`
    # §2): grip work and mobility. They are never part of a shipped template —
    # the user adds them like `calves` — and both join `NO_COMPOUND_GROUPS`
    # because holds and stretches cannot meet a compound minimum.
    {"id": "forearms", "name": "Передпліччя / хват", "legacy_name": "Forearms", "day": 0, "optional": True, "sort_order": 10},
    {"id": "warmup", "name": "Розминка / Мобільність", "legacy_name": "Warm-up / Mobility", "day": 0, "optional": True, "sort_order": 11},
]

# English display name of every muscle group, keyed by its stable id slug. The
# taxonomy is a fixed 11-row seed so no schema column is needed.
MUSCLE_GROUP_NAMES_EN = {group["id"]: group["legacy_name"] for group in MUSCLE_GROUPS}

DAY_NAMES = {
    1: "День 1 — Спина / Груди / Біцепс / Трицепс",
    2: "День 2 — Плечі / Квадрицепс / Сідниці та задня поверхня стегна",
}

LEGACY_DAY_NAMES = {
    1: "Day 1 — Back / Chest / Biceps / Triceps",
    2: "Day 2 — Shoulders / Quads / Hamstrings-Glutes",
}

# Key written to `settings` by the starter-template seeder. Its presence means
# "the starter templates were already offered once": a user who deletes them
# (all of them, or just one) keeps them deleted across restarts.
TEMPLATES_SEEDED_KEY = "templates_seeded"

# The shipped starter-template names in both languages. A fresh database seeds
# the English names (matching the default `language = "en"`); an existing
# database keeps whatever template rows it already stored.
STARTER_TEMPLATE_NAMES = {
    "en": ("🏋️ Day 1 · Back / Chest / Arms", "🦵 Day 2 · Shoulders / Legs"),
    "uk": ("🏋️ День 1 · Спина / Груди / Руки", "🦵 День 2 · Плечі / Ноги"),
}

# Neutral session labels that are not tied to a template.
NEUTRAL_LABELS = {
    "en": {"ad_hoc": "Custom day", "workout": "Workout"},
    "uk": {"ad_hoc": "Свій день", "workout": "Тренування"},
}

# Canonical bidirectional display map for the two shipped starter names and the
# two neutral session labels. Only these exact strings localize on display: a
# user-renamed template never matches and renders verbatim in both languages.
DISPLAY_NAMES_EN_UK = {
    STARTER_TEMPLATE_NAMES["uk"][0]: STARTER_TEMPLATE_NAMES["en"][0],
    STARTER_TEMPLATE_NAMES["uk"][1]: STARTER_TEMPLATE_NAMES["en"][1],
    NEUTRAL_LABELS["uk"]["ad_hoc"]: NEUTRAL_LABELS["en"]["ad_hoc"],
    NEUTRAL_LABELS["uk"]["workout"]: NEUTRAL_LABELS["en"]["workout"],
}
DISPLAY_NAMES_UK_EN = {en: uk for uk, en in DISPLAY_NAMES_EN_UK.items()}
DISPLAY_NAMES_BY_LANG = {"en": DISPLAY_NAMES_EN_UK, "uk": DISPLAY_NAMES_UK_EN}


def localize_display_name(name: str, lang: str) -> str:
    """Return the canonical localized label for `name`, or `name` verbatim.

    Unknown names (a user-renamed or user-created template) are deliberately
    returned unchanged: they are single-language user text.
    """
    if lang not in LANGUAGES:
        raise ValueError(f"unsupported language: {lang!r} (allowed: {list(LANGUAGES)})")
    return DISPLAY_NAMES_BY_LANG[lang].get(name, name)


# The two shipped lineups, as data. `day` is *not* a training day any more — it
# only labels the backfill: sessions logged before templates existed carry
# `day = 1/2`, and the matching starter is what they were.
# `exercise_count = None` is «Авто» (the global `per_group_count`).
STARTER_TEMPLATES = [
    {
        "day": 1,
        "name": STARTER_TEMPLATE_NAMES["en"][0],
        "sort_order": 0,
        "groups": [
            {"muscle_group_id": "back", "exercise_count": None},
            {"muscle_group_id": "chest", "exercise_count": None},
            {"muscle_group_id": "biceps", "exercise_count": None},
            {"muscle_group_id": "triceps", "exercise_count": None},
            {"muscle_group_id": "abs", "exercise_count": 1},
        ],
    },
    {
        "day": 2,
        "name": STARTER_TEMPLATE_NAMES["en"][1],
        "sort_order": 1,
        "groups": [
            {"muscle_group_id": "shoulders", "exercise_count": None},
            {"muscle_group_id": "quads", "exercise_count": None},
            {"muscle_group_id": "hamstrings_glutes", "exercise_count": None},
            {"muscle_group_id": "calves", "exercise_count": 1},
            {"muscle_group_id": "abs", "exercise_count": 1},
        ],
    },
]


def _ex(
    legacy_name,
    name,
    group,
    type_,
    equipment,
    reps,
    rest,
    safe=True,
    notes=None,
    active=True,
    legacy_reps=None,
    legacy_notes=None,
    knee_safe=True,
    lower_back_safe=True,
    elbow_wrist_safe=True,
    level=None,
    measure="reps",
):
    """Build one exercise row: Ukrainian display text + the previous English text.

    ``level`` is the difficulty tier the trainer assigned to the row. It is
    optional because the eighteen seed rows that also appear in the curated
    snapshot take the snapshot's own level at import time; the other 51 are
    levelled here.

    ``measure`` is the axis of the range in ``rep_range``: `reps` for a counting
    exercise (the default), `seconds` for a hold — the value the UI prints as
    «30-45 с» and the session payload reports as ``measure``.
    """
    return {
        "name": name,
        "legacy_name": legacy_name,
        "muscle_group_id": group,
        "type": type_,
        "equipment": equipment,
        "rep_range": reps,
        "measure": measure,
        "legacy_rep_range": legacy_reps,
        "rest_seconds": rest,
        "shoulder_safe": safe,
        "knee_safe": knee_safe,
        "lower_back_safe": lower_back_safe,
        "elbow_wrist_safe": elbow_wrist_safe,
        "active": active,
        "notes": notes,
        "legacy_notes": legacy_notes,
        "level": level,
    }


EXERCISES = [
    # --- Спина (День 1)
    _ex("Lat pulldown", "Тяга верхнього блока", "back", "compound", "cable", "8-12", 90,
        level="beginner"),
    _ex("Seated cable row", "Тяга нижнього блока сидячи", "back", "compound", "cable", "8-12", 90,
        level="beginner"),
    _ex("One-arm dumbbell row", "Тяга гантелі однією рукою", "back", "compound", "dumbbell", "8-12", 90),
    _ex("Barbell bent-over row", "Тяга штанги в нахилі", "back", "compound", "barbell", "6-10", 120,
        lower_back_safe=False,
        notes="Нейтральний хребет, напружте кор; зупиніться, якщо поперек округлюється.",
        legacy_notes="Neutral spine, brace the core; stop if the lower back rounds.",
        level="intermediate"),
    _ex("T-bar row", "Тяга T-грифа", "back", "compound", "machine", "8-12", 120, lower_back_safe=False,
        level="intermediate"),
    _ex("Straight-arm pulldown", "Тяга блока прямими руками", "back", "isolation", "cable", "12-15", 60),
    _ex("Assisted pull-up", "Підтягування в гравітроні", "back", "compound", "machine", "6-10", 120,
        level="beginner"),
    _ex("Machine row", "Тяга в тренажері", "back", "compound", "machine", "10-12", 90,
        level="beginner"),
    # --- Груди (День 1)
    _ex("Flat dumbbell press", "Жим гантелей лежачи", "chest", "compound", "dumbbell", "8-12", 90,
        level="beginner"),
    _ex("Incline dumbbell press (30°)", "Жим гантелей на похилій лаві (30°)", "chest", "compound", "dumbbell", "8-12", 90,
        notes="Малий нахил (~30°); тримайте лікті під кутом ~45–60° до корпуса.",
        legacy_notes="Shallow incline (~30°); keep elbows ~45-60° from the torso.",
        level="intermediate"),
    _ex("Dumbbell fly", "Розведення гантелей лежачи", "chest", "isolation", "dumbbell", "10-15", 60,
        notes="Легка вага, широка амплітуда; зупиняйтесь на рівні плечей.",
        legacy_notes="Light weight, wide arc; stop at shoulder height.",
        level="beginner"),
    _ex("Cable fly", "Розведення на блоках", "chest", "isolation", "cable", "12-15", 60,
        level="beginner"),
    _ex("Barbell bench press", "Жим штанги лежачи", "chest", "compound", "barbell", "6-10", 120,
        level="intermediate"),
    _ex("Machine chest press", "Жим у тренажері (груди)", "chest", "compound", "machine", "10-12", 90,
        level="beginner"),
    _ex("Push-up", "Віджимання", "chest", "compound", "bodyweight", "10-20", 60, elbow_wrist_safe=False,
        level="beginner"),
    _ex("Cable crossover", "Кросовер на блоках", "chest", "isolation", "cable", "12-15", 60),
    _ex("Incline barbell press", "Жим штанги на похилій лаві", "chest", "compound", "barbell", "6-10", 120,
        level="intermediate"),
    # --- Біцепс (День 1)
    _ex("Standing dumbbell curl", "Згинання рук з гантелями стоячи", "biceps", "isolation", "dumbbell", "10-12", 60,
        level="beginner"),
    _ex("Hammer curl", "Молоткові згинання", "biceps", "isolation", "dumbbell", "10-12", 60,
        level="beginner"),
    _ex("EZ-bar curl", "Згинання рук з EZ-грифом", "biceps", "isolation", "barbell", "8-12", 60),
    _ex("Incline dumbbell curl", "Згинання рук з гантелями на похилій лаві", "biceps", "isolation", "dumbbell", "10-12", 60),
    _ex("Cable curl", "Згинання рук на блоці", "biceps", "isolation", "cable", "10-15", 60,
        level="beginner"),
    _ex("Preacher curl", "Згинання рук на лаві Скотта", "biceps", "isolation", "machine", "10-12", 60),
    _ex("Concentration curl", "Концентровані згинання", "biceps", "isolation", "dumbbell", "10-12", 60,
        level="beginner"),
    _ex("Assisted chin-up (underhand)", "Підтягування зворотним хватом у гравітроні", "biceps", "compound", "machine", "6-10", 120,
        notes="Базова вправа на біцепс; зворотний хват тримає плече в безпечній амплітуді.",
        legacy_notes="Compound biceps movement; underhand grip keeps the shoulder in a safe range.",
        level="beginner"),
    _ex("Negative chin-up", "Негативні підтягування", "biceps", "compound", "bodyweight", "4-6", 120,
        notes="Підстрибніть угору й опускайтесь 3–4 с; за потреби скористайтеся допомогою.",
        legacy_notes="Jump up, lower for 3-4s; scale with assistance if needed.",
        level="intermediate"),
    # --- Трицепс (День 1)
    _ex("Cable rope pushdown", "Розгинання рук на блоці з канатом", "triceps", "isolation", "cable", "10-15", 60,
        level="beginner"),
    _ex("Seated overhead dumbbell extension", "Розгинання гантелі з-за голови сидячи", "triceps", "isolation", "dumbbell", "10-12", 60,
        elbow_wrist_safe=False,
        notes="Легка вага; одразу замініть вправу, якщо плече защемлює над головою.",
        legacy_notes="Light weight; swap immediately if the shoulder pinches overhead.",
        level="beginner"),
    _ex("Dumbbell kickback", "Розгинання руки з гантеллю в нахилі", "triceps", "isolation", "dumbbell", "12-15", 45,
        notes="Легка вага, лікоть притиснутий до корпуса; затримка вгорі на секунду.",
        legacy_notes="Light weight, elbow pinned to the torso; hold at the top for a second.",
        level="beginner"),
    _ex("Cable bar pushdown", "Розгинання рук на блоці зі штангою", "triceps", "isolation", "cable", "10-15", 60,
        level="beginner"),
    _ex("Skull crusher (EZ bar)", "Французький жим з EZ-грифом", "triceps", "isolation", "barbell", "8-12", 60,
        elbow_wrist_safe=False,
        notes="Лікті трохи всередину; не випрямляйте руки повністю.",
        legacy_notes="Elbows slightly in; do not lock out fully.",
        level="beginner"),
    _ex("Close-grip bench press", "Жим штанги вузьким хватом", "triceps", "compound", "barbell", "8-10", 90,
        level="intermediate"),
    _ex("Bench dips", "Зворотні віджимання від лави", "triceps", "isolation", "bodyweight", "10-15", 60,
        safe=False, elbow_wrist_safe=False,
        notes="Глибоке розгинання плеча — виключено через біль у ротаторній манжеті.",
        legacy_notes="Deep shoulder extension — excluded for rotator-cuff pain."),
    # --- Плечі (День 2)
    _ex("Seated dumbbell press", "Жим гантелей сидячи", "shoulders", "compound", "dumbbell", "8-12", 90,
        notes="Обмежена амплітуда: зупиняйтесь, перш ніж лікті опустяться нижче лінії плечей.",
        legacy_notes="Limited range: stop before the elbows drop below shoulder line."),
    _ex("Lateral raise", "Розведення гантелей у сторони", "shoulders", "isolation", "dumbbell", "12-15", 60,
        notes="Ведіть ліктями, зупиняйтесь на рівні плечей, не піднімайте плечі.",
        legacy_notes="Lead with the elbows, stop at shoulder height, no shrugging.",
        level="beginner"),
    _ex("Rear-delt fly (reverse pec-deck)", "Розведення на задню дельту (reverse pec-deck)", "shoulders", "isolation", "machine", "12-15", 60,
        level="beginner"),
    _ex("Face pull", "Тяга до обличчя", "shoulders", "isolation", "cable", "12-15", 60,
        notes="Терапевтична вправа: високий блок, тягніть до чола, із зовнішньою ротацією.",
        legacy_notes="Therapeutic: high anchor, pull toward the forehead, externally rotate."),
    _ex("Machine shoulder press", "Жим у тренажері (плечі)", "shoulders", "compound", "machine", "8-12", 90,
        level="beginner"),
    _ex("Front raise", "Підйом гантелей перед собою", "shoulders", "isolation", "dumbbell", "12-15", 60,
        level="beginner"),
    _ex("Upright row", "Тяга штанги до підборіддя", "shoulders", "isolation", "barbell", "10-12", 60,
        safe=False, elbow_wrist_safe=False,
        notes="Ризик імпіджменту при внутрішній ротації — не генерується.",
        legacy_notes="Internal-rotation impingement risk — not generated.",
        level="intermediate"),
    _ex("Behind-the-neck press", "Жим штанги з-за голови", "shoulders", "compound", "barbell", "8-10", 90,
        safe=False, notes="Крайня зовнішня ротація плюс навантаження над головою — не генерується.",
        legacy_notes="Extreme external rotation + overhead — not generated.",
        level="intermediate"),
    # --- Квадрицепс (День 2)
    _ex("Barbell squat", "Присідання зі штангою", "quads", "compound", "barbell", "6-10", 150,
        knee_safe=False, lower_back_safe=False),
    _ex("Leg press", "Жим ногами", "quads", "compound", "machine", "8-12", 120),
    _ex("Walking lunges", "Випади з ходьбою", "quads", "compound", "dumbbell", "10-12 на ногу", 90,
        knee_safe=False, legacy_reps="10-12 per leg",
        level="intermediate"),
    _ex("Leg extension", "Розгинання ніг у тренажері", "quads", "isolation", "machine", "12-15", 60,
        knee_safe=False,
        level="beginner"),
    _ex("Goblet squat", "Присідання з гантеллю (goblet)", "quads", "compound", "dumbbell", "10-12", 90,
        knee_safe=False),
    _ex("Bulgarian split squat", "Болгарський випад", "quads", "compound", "dumbbell", "8-12 на ногу", 90,
        knee_safe=False, legacy_reps="8-12 per leg",
        level="intermediate"),
    _ex("Hack squat", "Гак-присідання", "quads", "compound", "machine", "8-12", 120, knee_safe=False),
    _ex("Step-ups", "Зашагування на платформу", "quads", "compound", "dumbbell", "10-12 на ногу", 60,
        knee_safe=False, legacy_reps="10-12 per leg",
        level="beginner"),
    # Added by 2026-12-11-restriction-zones §2: three safe quads rows so the group
    # keeps a rotation when «Коліно» is active (pool depth 6).
    _ex("Wall sit", "Присід біля стіни", "quads", "isolation", "bodyweight", "30-45 с", 60,
        notes="Ізометрія: коліно під статичним, а не динамічним навантаженням",
        legacy_notes="Isometry: knee under static rather than dynamic load",
        level="beginner"),
    _ex("Terminal knee extension", "Термінальна екстензія коліна", "quads", "isolation", "cable", "12-15", 45,
        notes="Реабілітаційна: коротка амплітуда, легкий опір",
        legacy_notes="Rehab: short range, light resistance",
        level="beginner"),
    _ex("Leg press, short range", "Жим ногами (укорочена амплітуда)", "quads", "compound", "machine", "10-12", 90,
        notes="Обмежена амплітуда: без глибокого згинання коліна",
        legacy_notes="Limited range: no deep knee bend",
        level="beginner"),
    # --- Сідниці / задня поверхня стегна (День 2)
    _ex("Romanian deadlift", "Румунська тяга", "hamstrings_glutes", "compound", "barbell", "8-10", 120,
        lower_back_safe=False,
        notes="Згинайтесь у кульшових суглобах; зупиніться, коли відчуєте натяг задньої поверхні стегна, спина рівна.",
        legacy_notes="Hinge at the hips; stop when the hamstrings stretch, keep the back flat."),
    _ex("Lying leg curl", "Згинання ніг лежачи", "hamstrings_glutes", "isolation", "machine", "10-15", 60,
        level="beginner"),
    _ex("Seated leg curl", "Згинання ніг сидячи", "hamstrings_glutes", "isolation", "machine", "10-15", 60),
    _ex("Glute bridge / hip thrust", "Сідничний міст / hip thrust", "hamstrings_glutes", "compound", "barbell", "8-12", 90,
        level="beginner"),
    _ex("Hyperextension", "Гіперекстензія", "hamstrings_glutes", "isolation", "bodyweight", "12-15", 60,
        lower_back_safe=False,
        level="beginner"),
    _ex("Good morning", "Нахили зі штангою (good morning)", "hamstrings_glutes", "compound", "barbell", "8-10", 120,
        lower_back_safe=False),
    _ex("Cable pull-through", "Тяга між ногами на блоці", "hamstrings_glutes", "compound", "cable", "12-15", 60,
        level="intermediate"),
    # --- Гомілки (День 2, опційно)
    _ex("Standing calf raise", "Підйом на носки стоячи", "calves", "isolation", "machine", "12-20", 45,
        level="beginner"),
    _ex("Seated calf raise", "Підйом на носки сидячи", "calves", "isolation", "machine", "15-20", 45),
    _ex("Leg-press calf press", "Підйом на носки в тренажері для жиму ногами", "calves", "isolation", "machine", "15-20", 45,
        level="beginner"),
    _ex("Standing dumbbell calf raise", "Підйом на носки з гантеллю", "calves", "isolation", "dumbbell", "12-20", 45),
    _ex("Single-leg calf raise", "Підйом на носок однією ногою", "calves", "isolation", "bodyweight", "12-20 на ногу", 45,
        legacy_reps="12-20 per leg",
        level="intermediate"),
    _ex("Donkey calf raise", "Підйом на носки в нахилі (donkey)", "calves", "isolation", "machine", "15-20", 45,
        level="beginner"),
    # --- Передпліччя / хват (день 0, опційно). Hand-seeded, so no `source_id` and
    # no curated provenance: the pinned rows of `2026-12-13-exercise-library-expansion`
    # D6. The group is compound-exempt, but the carry itself is honestly typed
    # compound — three of the four rows are holds.
    # The English `legacy_name` of each row is deliberately one the snapshot does
    # not carry: `_enrich_seed_rows` matches the whole dataset by that name, and a
    # collision would attach browsing metadata (`name_en`, `secondary_muscles`) to
    # a row that is meant to stay a plain hand-seeded row.
    _ex("Dead hang", "Вис на перекладині", "forearms", "isolation", "bodyweight", "20-40", 60,
        measure="seconds",
        level="beginner"),
    _ex("Farmer's carry", "Фермерська ходьба", "forearms", "compound", "dumbbell", "40-60", 90,
        measure="seconds",
        notes="Дистанційна форма інтервалу: 30–40 м з гантелями в опущених руках; корпус рівно, плечі назад.",
        legacy_notes="Distance form of the same interval: 30-40 m with dumbbells at your sides; torso upright, shoulders back.",
        level="beginner"),
    _ex("Plate pinch hold", "Щипкове утримання диска", "forearms", "isolation", "dumbbell", "20-40", 60,
        measure="seconds",
        level="beginner"),
    _ex("Reverse wrist curl", "Згинання зап'ястя (зворотний хват)", "forearms", "isolation", "dumbbell", "12-15", 60,
        elbow_wrist_safe=False,
        level="beginner"),
]

# English -> Ukrainian renames used by the startup migration. Built from the seed
# rows above so the two can never drift apart.
MUSCLE_GROUP_RENAMES = {group["legacy_name"]: group["name"] for group in MUSCLE_GROUPS}

EXERCISE_RENAMES = {
    ex["legacy_name"]: {
        "name": ex["name"],
        "notes": ex["notes"],
        "rep_range": ex["rep_range"],
    }
    for ex in EXERCISES
}

# The applied risk-zone tagging from the approved `tagging-decisions.md`
# (2026-12-11-restriction-zones §2), keyed by the Ukrainian display name that
# `exercises.name` stores. It is the single source for the one-time backfill and
# must agree with the `*_safe` flags in `EXERCISES` above and with the
# `knee_risk` / `lower_back_risk` / `elbow_wrist_risk` flags of the import
# manifest (`scripts/fedb/import_manifest.json`). `shoulder` is not listed here:
# it keeps its own curated `shoulder_safe` truth.
#
# Zones are recorded as risk membership: a name listed here gets that zone's
# `*_safe` column set to 0. A row that is not listed stays safe (1).
RISK_ZONE_TAGS: dict[str, tuple[str, ...]] = {
    "Болгарський випад": ("knee",),
    "Бічний спліт-присід зі штангою": ("knee",),
    "Випади з гантелями": ("knee",),
    "Випади з ходьбою": ("knee",),
    "Випади зі штангою": ("knee",),
    "Віджимання": ("elbow_wrist",),
    "Віджимання з переходом у бічну планку": ("elbow_wrist",),
    "Віджимання на брусах у тренажері": ("elbow_wrist",),
    "Гак-присідання": ("knee",),
    "Гак-присідання вузькою постановкою": ("knee",),
    "Гіперекстензія": ("lower_back",),
    "Драг-згинання": ("elbow_wrist",),
    "Жим вузькою штангою до підборіддя лежачи": ("elbow_wrist",),
    "Жим на трицепс лежачи": ("elbow_wrist",),
    "Задні випади з гантелями": ("knee",),
    "Задні випади з підйомом": ("knee",),
    "Зашагування з підйомом коліна": ("knee",),
    "Зашагування на платформу": ("knee",),
    "Зашагування на платформу зі штангою": ("knee",),
    "Зворотна гіперекстензія": ("lower_back",),
    "Зворотні віджимання від лави": ("elbow_wrist",),
    "Згинання зап'ястя (зворотний хват)": ("elbow_wrist",),
    "Згинання рук «павук»": ("elbow_wrist",),
    "Згинання рук зі штангою": ("elbow_wrist",),
    "Згинання рук зі штангою зворотним хватом": ("elbow_wrist",),
    "Згинання рук зі штангою зворотним хватом на лаві Скотта": ("elbow_wrist",),
    "Згинання рук зі штангою лежачи на високій лаві": ("elbow_wrist",),
    "Згинання рук зі штангою лежачи на похилій лаві": ("elbow_wrist",),
    "Згинання рук зі штангою стоячи вузьким хватом": ("elbow_wrist",),
    "Коло кистю": ("elbow_wrist",),
    "Концентровані згинання зі штангою сидячи": ("elbow_wrist",),
    "Нахили зі штангою (good morning)": ("lower_back",),
    "Пліє-присідання з гантелями": ("knee",),
    "Присідання в горизонтальному тренажері": ("knee",),
    "Присідання вузькою постановкою": ("knee", "lower_back"),
    "Присідання з гантеллю (goblet)": ("knee",),
    "Присідання з гантелями": ("knee",),
    "Присідання з гантелями на лаву": ("knee",),
    "Присідання зі штангою": ("knee", "lower_back"),
    "Присідання зі штангою широкою постановкою": ("knee", "lower_back"),
    "Присідання у Сміті": ("knee",),
    "Підйом корпусу": ("lower_back",),
    "Підйом корпусу «жабка»": ("lower_back",),
    "Підйом корпусу Джанди": ("lower_back",),
    "Підйом корпусу на 3/4": ("lower_back",),
    "Підйом корпусу складанням": ("lower_back",),
    "Підйом ніг лежачи на лаві": ("lower_back",),
    "Підйом ніг у висі": ("lower_back",),
    "Розгинання гантелі з-за голови сидячи": ("elbow_wrist",),
    "Розгинання ніг по одній": ("knee",),
    "Розгинання ніг у тренажері": ("knee",),
    "Розгинання попереку лежачи": ("lower_back",),
    "Розгинання рук з гантелей лежачи": ("elbow_wrist",),
    "Розгинання рук зі штангою лежачи за голову": ("elbow_wrist",),
    "Розгинання рук зі штангою над головою": ("elbow_wrist",),
    "Розгинання рук на блоці з канатом над головою": ("elbow_wrist",),
    "Розгинання рук на блоці лежачи": ("elbow_wrist",),
    "Рол-аут зі штангою з колін": ("lower_back",),
    "Румунська тяга": ("lower_back",),
    "Спліт-присід з гантелями": ("knee",),
    "Спліт-присід по одній нозі у Сміті": ("knee",),
    "«Супермен»": ("lower_back",),
    "Станова тяга": ("lower_back",),
    "Станова тяга на блоці": ("lower_back",),
    "Станова тяга у важелевому тренажері": ("lower_back",),
    "Тяга T-грифа": ("lower_back",),
    "Тяга гантелей до підборіддя стоячи": ("elbow_wrist",),
    "Тяга двох гантелей в нахилі": ("lower_back",),
    "Тяга двох гантелей в нахилі (долоні всередину)": ("lower_back",),
    "Тяга до підборіддя однією рукою у Сміті": ("elbow_wrist",),
    "Тяга довгим грифом двома руками в нахилі": ("lower_back",),
    "Тяга довгим грифом однією рукою": ("lower_back",),
    "Тяга на прямих ногах з гантелями": ("lower_back",),
    "Тяга на прямих ногах зі штангою": ("lower_back",),
    "Тяга на прямих ногах у Сміті": ("lower_back",),
    "Тяга нижнього блока до підборіддя": ("elbow_wrist",),
    "Тяга однієї гантелі до підборіддя": ("elbow_wrist",),
    "Тяга штанги в нахилі": ("lower_back",),
    "Тяга штанги в нахилі зворотним хватом": ("lower_back",),
    "Тяга штанги в нахилі у Сміті": ("lower_back",),
    "Тяга штанги до підборіддя": ("elbow_wrist",),
    "Французький жим з EZ-грифом": ("elbow_wrist",),
    "Фронтальні присідання (хват для чистого підйому)": ("knee", "lower_back"),
    "Фронтальні присідання зі штангою": ("knee", "lower_back"),
}

# Key written to `settings` by the one-time risk-zone backfill. Its presence
# means "the curated zone tags were already applied once": a user who clears a
# flag by hand keeps that edit across restarts.
RISK_ZONES_BACKFILLED_KEY = "risk_zones_backfilled"

# The four fixed restriction zones, in the canonical order every payload and
# every stored snapshot uses. They are the only zones the API accepts: a client
# toggles these slugs, and each one maps to the `exercises` column that stores
# its truth (`shoulder` keeps `shoulder_safe`, the others arrived with
# 2026-12-11-restriction-zones).
RESTRICTION_ZONES = ("shoulder", "knee", "lower_back", "elbow_wrist")

# Ukrainian label of each zone, for warnings and (later) the UI bar.
RESTRICTION_ZONE_NAMES = {
    "shoulder": "Плече",
    "knee": "Коліно",
    "lower_back": "Поперек",
    "elbow_wrist": "Лікоть / зап'ястя",
}

# Zone slug -> the `exercises` column holding its 0/1 flag. This is the filter
# the generator applies: one clause per active zone, never derived from names.
RESTRICTION_ZONE_SAFE_COLUMNS = {
    "shoulder": "shoulder_safe",
    "knee": "knee_safe",
    "lower_back": "lower_back_safe",
    "elbow_wrist": "elbow_wrist_safe",
}

# Difficulty tiers, easiest first. `max_level` is a ceiling: the generator admits
# a row when its rank is at or below the ceiling's rank, so the order of this
# tuple IS the ranking. `expert` is selectable but no library row carries it yet
# (issue #70 owns those rows), so choosing it today admits every row.
LEVELS = ("beginner", "intermediate", "expert")

# Ukrainian label of each tier, for warnings and the summary line.
LEVEL_NAMES = {
    "beginner": "Початківець",
    "intermediate": "Середній",
    "expert": "Досвідчений",
}

# The ceiling used when nothing else says otherwise. Every row of the shipped
# library is beginner or intermediate, so this default changes nothing.
DEFAULT_MAX_LEVEL = "intermediate"

DEFAULT_SETTINGS = {
    # Active UI/backend language; fresh databases open in English, upgraded
    # pre-bilingual databases are repaired to `uk` before seed() runs.
    "language": DEFAULT_LANGUAGE,
    "per_group_count": 3,
    "compound_min": 1,
    "rotation_window": 3,
    "allowed_repeats": 2,
    # A database upgraded from v0.1.34 starts with today's single protection,
    # so nothing about the shipped behaviour changes until the user toggles a
    # zone. Stored as a JSON array; the empty array means "no restrictions".
    "active_restrictions": ["shoulder"],
    # The difficulty ceiling of a generated plan (see LEVELS above).
    "max_level": DEFAULT_MAX_LEVEL,
}

# Prescription templates for imported exercises. The source dataset carries no rep
# range or rest time, so imported rows take these instead of inventing values.
# Both entries are the modal (rep_range, rest_seconds) of the seeded pool for their
# type; `tests/test_import_exercises.py` asserts they still match it.
IMPORT_TEMPLATES = {
    "compound": {"rep_range": "8-12", "rest_seconds": 90},
    "isolation": {"rep_range": "12-15", "rest_seconds": 60},
}

MIN_PER_GROUP_COUNT = 2
MAX_PER_GROUP_COUNT = 4
