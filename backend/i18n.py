"""Backend localized copy: label maps, warning/error templates and manifest metadata.

One module owns every user-facing string the backend emits outside the AI
prompts: restriction-zone labels, difficulty labels, muscle-group names,
starter-template / neutral session labels, generator/override warning
templates, HTTP `detail` templates and PWA manifest metadata.

Every template exists in both supported languages (`en` and `uk`) with the same
key set and a non-empty value — `tests/test_i18n.py` asserts that parity. The
Ukrainian copy is the original v0.1.x wording, preserved verbatim so an
upgraded database keeps its existing voice; English is the fresh-install
default. Technical identifiers (`muscle_group_id` slugs, `type`/`equipment`
enums) stay English in both languages.
"""

from __future__ import annotations

from .seed import (
    DEFAULT_LANGUAGE,
    LANGUAGES,
    LEVEL_NAMES,
    LEVELS,
    MUSCLE_GROUP_NAMES_EN,
    MUSCLE_GROUPS,
    NEUTRAL_LABELS,
    RESTRICTION_ZONE_NAMES,
    RESTRICTION_ZONES,
    STARTER_TEMPLATE_NAMES,
)

# The active language is a closed enum validated by `db.get_settings`; these
# aliases keep one import site for callers that only need localization.
LANGUAGES = tuple(LANGUAGES)
DEFAULT_LANGUAGE = DEFAULT_LANGUAGE

RESTRICTION_ZONE_NAMES_BY_LANG = {
    "en": {
        "shoulder": "Shoulder",
        "knee": "Knee",
        "lower_back": "Lower back",
        "elbow_wrist": "Elbow / wrist",
    },
    "uk": {zone: RESTRICTION_ZONE_NAMES[zone] for zone in RESTRICTION_ZONES},
}

LEVEL_NAMES_BY_LANG = {
    "en": {
        "beginner": "Beginner",
        "intermediate": "Intermediate",
        "expert": "Expert",
    },
    "uk": {level: LEVEL_NAMES[level] for level in LEVELS},
}

MUSCLE_GROUP_NAMES_BY_LANG = {
    "en": dict(MUSCLE_GROUP_NAMES_EN),
    "uk": {group["id"]: group["name"] for group in MUSCLE_GROUPS},
}

STARTER_TEMPLATE_NAMES_BY_LANG = {
    lang: list(STARTER_TEMPLATE_NAMES[lang]) for lang in LANGUAGES
}

NEUTRAL_LABELS_BY_LANG = {
    lang: dict(NEUTRAL_LABELS[lang]) for lang in LANGUAGES
}

MANIFEST_METADATA = {
    "en": {
        "name": "GART: Gym Tracker & Coach",
        "short_name": "GART",
        "description": "Adaptive strength workout generator & session log — with an optional AI coach.",
    },
    "uk": {
        "name": "GART: Трекер і тренер",
        "short_name": "GART",
        "description": "Генератор силових тренувань і щоденник занять — із ШІ-тренером за бажанням.",
    },
}

# Flat message dictionaries keyed identically in both languages. Templates use
# `{name}` placeholders and are rendered through `t()`; a missing key raises
# `KeyError` instead of falling back to another language.
MESSAGES = {
    "en": {
        # ------------------------------------------------- generator / overrides
        "overrides_not_object": "Overrides must be an object — ignored",
        "unknown_overrides": "Unknown overrides ignored: {keys}",
        "per_group_clamped": (
            "Exercises per group clamped to {clamped}"
            " (allowed {min}–{max})"
        ),
        "per_group_not_int": (
            "Exercises per group must be an integer — value ignored"
        ),
        "unknown_equipment": "Unknown equipment ignored: {values}",
        "equipment_not_list": "Excluded equipment must be a list — ignored",
        "groups_not_list": "Focus or skip groups must be a list — ignored",
        "group_name_invalid": "Group name «{value}» is invalid — ignored",
        "group_not_in_selection": (
            "Group «{name}» is not part of this workout — ignored"
        ),
        "group_focus_and_skip": (
            "Group «{name}» cannot be both focused and skipped"
            " — both directives cancelled"
        ),
        "skip_all_groups": (
            "Cannot skip every group of the workout — skip cancelled"
        ),
        "shoulder_caution_not_bool": (
            "Shoulder caution must be true or false — value ignored"
        ),
        "unknown_level": (
            "Difficulty level «{value}» is unknown — value ignored,"
            " stored level applies (allowed: {levels})"
        ),
        "compound_shortfall": (
            "{group}: only {available} compound exercises available,"
            " {requested} requested"
        ),
        "shallow_pool": (
            "{group}: {available} {exercises} available{zone_note}"
            "{ceiling_note}, requested {requested}"
        ),
        "core_group_dropped": (
            "{group}: no active exercise passes the restrictions ({zones})"
            "{ceiling_note} — group skipped"
        ),
        "repeats_exceeded": (
            "Exercises repeating the previous workout: {repeats}"
            " (allowed {allowed}) — pool too small for the rotation window"
        ),
        "shoulder_caution_warning": (
            "Shoulder: extra caution today — only shoulder-safe exercises"
            " in the plan"
        ),
        "zone_note": " with restrictions ({zones})",
        "ceiling_note": ", level ≤ {level}",
        # ------------------------------------------------------ HTTP details
        "field_required": 'Field "{label}" cannot be empty',
        "field_name": "Name",
        "field_name_en": "English name",
        "field_rep_range": "Rep range",
        "steps_max": "At most {max} steps",
        "step_too_long": "A step cannot be longer than {max} characters",
        "sets_max": "At most {max} sets",
        "set_weight_range": "Weight must be between {min} and {max} kg",
        "set_reps_range": "Reps must be between {min} and {max}",
        "set_duration_range": "Duration must be between {min} and {max} seconds",
        "zone_contradiction": (
            "Risk flags contradict each other: shoulder_safe does not match"
            ' the presence of "shoulder" in risk_zones'
        ),
        "template_name_empty": "Template name cannot be empty",
        "template_name_too_long": (
            "Template name cannot be longer than {max} characters"
        ),
        "template_groups_required": (
            "Template must contain at least one muscle group"
        ),
        "muscle_group_empty": "Muscle group cannot be empty",
        "template_group_duplicate": (
            "Group «{group_id}» is repeated in the template"
        ),
        "unknown_muscle_group": "Unknown muscle group: {group_id}",
        "template_group_count_range": (
            "Exercise count per group must be between {min} and {max}"
        ),
        "template_not_found": "Template not found",
        "template_position_empty": "Template position cannot be empty",
        "template_order_permutation": (
            "Order must contain every template exactly once"
        ),
        "exercise_already_exists": "Exercise already exists: {exc}",
        "exercise_not_found": "Exercise not found",
        "pinned_core": "Pinned generator slot — cannot be disabled",
        "coach_exactly_one": "Provide exactly one of question or mode",
        "steer_request_empty": "Enter a short workout request",
        "catalog_query_empty": "Enter what you are looking for in the catalogue",
        "catalog_query_too_long": (
            "Query too long: at most {max} characters"
        ),
        "selection_template_or_groups": (
            "Choose either a template or a custom group list — not both"
        ),
        "selection_groups_required": (
            "Selection must contain at least one muscle group"
        ),
        "selection_group_duplicate": (
            "Group «{group_id}» is repeated in the selection"
        ),
        "selection_group_count_range": (
            "Exercise count per group must be between {min} and {max}"
        ),
        "no_alternative_exercise": (
            "No alternative exercise available for this muscle group"
        ),
        "duplicate_session_exercise": "Duplicate exercise in session",
        "exercise_wrong_group": (
            "Exercise belongs to a different muscle group"
        ),
        "cannot_remove_last_exercise": (
            "Cannot remove the last exercise of the session"
        ),
        "session_not_found": "Session not found",
        "digest_empty": "No workouts in this period — nothing to summarize",
        "session_exercise_not_found": "Session exercise not found",
        "unknown_exercise_id": "Unknown exercise id: {exercise_id}",
        "exercise_not_active": "Exercise is not active: {exercise_id}",
        "session_group_no_exercises": (
            "Muscle group has no exercises in this session: {group_id}"
        ),
        "session_order_duplicate_ids": (
            "Duplicate session exercise ids in order"
        ),
        "session_order_foreign_ids": (
            "Not a session exercise of this muscle group: {ids}"
        ),
        "session_order_incomplete": (
            "ordered_ids must list every exercise of the muscle group"
            " exactly once"
        ),
        "unknown_exercise_ids": "Unknown exercise id(s): {ids}",
        # ------------------------------------------------------ backup / restore
        "backup_empty": "The uploaded file is empty",
        "backup_too_large": (
            "The uploaded file exceeds the {max_mb} MB backup limit"
        ),
        "backup_invalid_format": "The uploaded file is not a SQLite database",
        "backup_corrupt": (
            "The backup database is damaged and failed its integrity check"
        ),
        "backup_incompatible_schema": (
            "The backup database is missing required tables: {tables}"
        ),
        "backup_import_failed": (
            "The backup could not be imported; the current data was kept intact"
        ),
        # ------------------------------------------------- custom exercise photos
        "photos_pair_required": "Start and end photos must be sent together",
        "photos_none_provided": "No photo frame was provided",
        "photos_invalid_image": "Unsupported or corrupt image",
        "photos_too_large": "Photo is too large (max {max_mb} MB)",
        "photos_too_many_pixels": "Photo dimensions are too large",
        "photos_curated_locked": "Photos of library exercises cannot be changed",
        "photo_not_found": "Photo not found",
    },
    "uk": {
        # ------------------------------------------------- generator / overrides
        "overrides_not_object": (
            "Обмеження мають бути об'єктом — їх проігноровано"
        ),
        "unknown_overrides": (
            "Невідомі обмеження проігноровано: {keys}"
        ),
        "per_group_clamped": (
            "Кількість вправ на групу обмежено до {clamped}"
            " (дозволено {min}–{max})"
        ),
        "per_group_not_int": (
            "Кількість вправ на групу має бути цілим числом"
            " — значення проігноровано"
        ),
        "unknown_equipment": (
            "Невідоме обладнання проігноровано: {values}"
        ),
        "equipment_not_list": (
            "Виключене обладнання має бути списком — його проігноровано"
        ),
        "groups_not_list": (
            "Групи для фокусу чи пропуску мають бути списком"
            " — їх проігноровано"
        ),
        "group_name_invalid": (
            "Назва групи «{value}» некоректна — її проігноровано"
        ),
        "group_not_in_selection": (
            "Група «{name}» не входить у це тренування — її проігноровано"
        ),
        "group_focus_and_skip": (
            "Група «{name}» не може бути одночасно"
            " в фокусі й пропущеною — обидві вказівки скасовано"
        ),
        "skip_all_groups": (
            "Не можна пропустити всі групи тренування — пропуск скасовано"
        ),
        "shoulder_caution_not_bool": (
            "Обережність для плеча має бути true або false — значення"
            " проігноровано"
        ),
        "unknown_level": (
            "Рівень складності «{value}» невідомий — значення проігноровано,"
            " діє збережений рівень (дозволено: {levels})"
        ),
        "compound_shortfall": (
            "{group}: доступно лише {available} базових вправ,"
            " запитано {requested}"
        ),
        "shallow_pool": (
            "{group}: доступно {available} {exercises}{zone_note}"
            "{ceiling_note}, запитано {requested}"
        ),
        "core_group_dropped": (
            "{group}: немає жодної активної вправи з урахуванням обмежень"
            " ({zones}){ceiling_note} — групу пропущено"
        ),
        "repeats_exceeded": (
            "Вправ, що повторюють попереднє тренування: {repeats}"
            " (дозволено {allowed}) — пул вправ замалий для вікна ротації"
        ),
        "shoulder_caution_warning": (
            "Плече: сьогодні підвищена обережність — у плані лише вправи,"
            " безпечні для плечей"
        ),
        "zone_note": " з урахуванням обмежень ({zones})",
        "ceiling_note": ", рівень ≤ {level}",
        # ------------------------------------------------------ HTTP details
        "field_required": "Поле «{label}» не може бути порожнім",
        "field_name": "Назва",
        "field_name_en": "Англійська назва",
        "field_rep_range": "Повторення",
        "steps_max": "Максимум {max} кроків",
        "step_too_long": (
            "Крок не може бути довшим за {max} символів"
        ),
        "sets_max": "Максимум {max} підходів",
        "set_weight_range": "Вага має бути від {min} до {max} кг",
        "set_reps_range": "Повторення мають бути від {min} до {max}",
        "set_duration_range": "Тривалість має бути від {min} до {max} с",
        "zone_contradiction": (
            "Позначки ризику суперечать одна одній: shoulder_safe не збігається"
            " з наявністю «shoulder» у risk_zones"
        ),
        "template_name_empty": "Назва шаблону не може бути порожньою",
        "template_name_too_long": (
            "Назва шаблону не може бути довшою за {max} символів"
        ),
        "template_groups_required": (
            "Шаблон має містити хоча б одну групу м'язів"
        ),
        "muscle_group_empty": "Група м'язів не може бути порожньою",
        "template_group_duplicate": (
            "Група «{group_id}» повторюється у шаблоні"
        ),
        "unknown_muscle_group": "Невідома група м'язів: {group_id}",
        "template_group_count_range": (
            "Кількість вправ у групі має бути від {min} до {max}"
        ),
        "template_not_found": "Шаблон не знайдено",
        "template_position_empty": "Позиція шаблону не може бути порожньою",
        "template_order_permutation": (
            "Порядок має містити кожен шаблон рівно один раз"
        ),
        "exercise_already_exists": "Вправа вже існує: {exc}",
        "exercise_not_found": "Вправу не знайдено",
        "pinned_core": "Фіксований слот генератора — вимкнути не можна",
        "coach_exactly_one": "Вкажіть рівно одне: question або mode",
        "steer_request_empty": "Впишіть короткий запит до тренування",
        "catalog_query_empty": "Впишіть, що ви шукаєте в каталозі",
        "catalog_query_too_long": (
            "Запит задовгий: не більше {max} символів"
        ),
        "selection_template_or_groups": (
            "Оберіть або шаблон, або власний набір груп — не обидва"
        ),
        "selection_groups_required": (
            "Вибірка має містити хоча б одну групу м'язів"
        ),
        "selection_group_duplicate": (
            "Група «{group_id}» повторюється у виборі"
        ),
        "selection_group_count_range": (
            "Кількість вправ у групі має бути від {min} до {max}"
        ),
        "no_alternative_exercise": (
            "Немає альтернативної вправи для цієї групи м'язів"
        ),
        "duplicate_session_exercise": "Вправа повторюється в занятті",
        "exercise_wrong_group": (
            "Вправа належить до іншої групи м'язів"
        ),
        "cannot_remove_last_exercise": (
            "Не можна видалити останню вправу заняття"
        ),
        "session_not_found": "Заняття не знайдено",
        "digest_empty": "За цей період немає тренувань — немає що підсумовувати",
        "session_exercise_not_found": "Вправу заняття не знайдено",
        "unknown_exercise_id": "Невідома вправа: {exercise_id}",
        "exercise_not_active": "Вправа неактивна: {exercise_id}",
        "session_group_no_exercises": (
            "У цій групі м'язів немає вправ у занятті: {group_id}"
        ),
        "session_order_duplicate_ids": (
            "Ідентифікатори вправ у порядку повторюються"
        ),
        "session_order_foreign_ids": (
            "Не є вправою цієї групи м'язів у занятті: {ids}"
        ),
        "session_order_incomplete": (
            "ordered_ids має містити кожну вправу групи рівно один раз"
        ),
        "unknown_exercise_ids": "Невідомі вправи: {ids}",
        # ------------------------------------------------------ backup / restore
        "backup_empty": "Завантажений файл порожній",
        "backup_too_large": (
            "Завантажений файл перевищує ліміт резервної копії {max_mb} МБ"
        ),
        "backup_invalid_format": "Завантажений файл не є базою даних SQLite",
        "backup_corrupt": (
            "База даних резервної копії пошкоджена і не пройшла перевірку"
            " цілісності"
        ),
        "backup_incompatible_schema": (
            "У базі даних резервної копії бракує обов'язкових таблиць: {tables}"
        ),
        "backup_import_failed": (
            "Не вдалося імпортувати резервну копію; поточні дані залишилися"
            " без змін"
        ),
        # ------------------------------------------------- custom exercise photos
        "photos_pair_required": (
            "Початкове й кінцеве фото потрібно надіслати разом"
        ),
        "photos_none_provided": "Жодного кадру фото не надіслано",
        "photos_invalid_image": "Зображення не підтримується або пошкоджене",
        "photos_too_large": (
            "Фото завелике (максимум {max_mb} МБ)"
        ),
        "photos_too_many_pixels": "Розміри фото завеликі",
        "photos_curated_locked": (
            "Фото вправ із бібліотеки змінювати не можна"
        ),
        "photo_not_found": "Фото не знайдено",
    },
}


def resolve_language(lang: str | None) -> str:
    """Return a supported language code; `None` resolves to the default `en`.

    An unknown non-null value raises instead of silently falling back to
    Ukrainian, so a corrupt caller can never masquerade as a language choice.
    """
    if lang is None:
        return DEFAULT_LANGUAGE
    if lang not in LANGUAGES:
        raise ValueError(
            f"unsupported language: {lang!r} (allowed: {list(LANGUAGES)})"
        )
    return lang


def t(lang: str | None, key: str, **values) -> str:
    """Render the template `key` for `lang` with `{name}` interpolation."""
    resolved = resolve_language(lang)
    template = MESSAGES[resolved][key]
    return template.format(**values) if values else template


def exercises_plural(lang: str | None, count: int) -> str:
    """Plural phrase for an available-exercise count in the active language."""
    resolved = resolve_language(lang)
    if resolved == "uk":
        if count % 10 == 1 and count % 100 != 11:
            return "активна вправа"
        if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
            return "активні вправи"
        return "активних вправ"
    return "active exercise" if count == 1 else "active exercises"
