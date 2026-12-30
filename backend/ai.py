"""One OpenAI-compatible chat client for the optional AI technique coach.

Every LLM call lives here. The client speaks the OpenAI chat-completions shape
(`POST {base_url}/chat/completions`), which Azure OpenAI, llama.cpp server and
Ollama all expose, so `GYM_AI_PROVIDER` is a deployment label for the status
payload — not a driver switch. There is exactly one client on purpose.

Configuration is strict: a complete environment enables the coach, an absent one
disables it, and a partial one reports which variables are missing instead of
guessing defaults (AGENTS.md: no silent fallbacks). Nothing here persists
conversation state; every request is self-contained.
"""

from __future__ import annotations

import inspect
import json
import math
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from .catalog_search import SECONDARY_MUSCLE_SLUGS
from .generator import EQUIPMENT_VALUES
from .i18n import (
    DEFAULT_LANGUAGE,
    LEVEL_NAMES_BY_LANG,
    MUSCLE_GROUP_NAMES_BY_LANG,
    RESTRICTION_ZONE_NAMES_BY_LANG,
    resolve_language,
)
from .seed import NEUTRAL_LABELS, RESTRICTION_ZONES, localize_display_name

PROVIDER_VAR = "GYM_AI_PROVIDER"
BASE_URL_VAR = "GYM_AI_BASE_URL"
MODEL_VAR = "GYM_AI_MODEL"
API_KEY_VAR = "GYM_AI_API_KEY"
TIMEOUT_VAR = "GYM_AI_TIMEOUT_S"
# Optional, and unset by default: newer models (gpt-5.5) reject any explicit
# temperature except the provider default, so the key is omitted unless pinned.
TEMPERATURE_VAR = "GYM_AI_TEMPERATURE"

# A 10–15 s default is too tight for LAN-hosted models; 30 s covers cloud and
# local providers alike. The value is still deployment configuration.
DEFAULT_TIMEOUT_S = 30.0

REQUIRED_VARS = (PROVIDER_VAR, BASE_URL_VAR, MODEL_VAR, API_KEY_VAR)
# The presets the coach offers. `shoulder_safety` is the pre-`ai-active-zones`
# name of the zone-aware preset: a cached client may still send it, so it stays
# accepted there and is normalized to `safety` here — in exactly one place.
MODES = ("cues", "safety", "alternatives")
MODE_ALIASES = {"shoulder_safety": "safety"}


def normalize_mode(mode: str | None) -> str | None:
    """The one place the legacy preset name becomes the current one."""
    if mode is None:
        return None
    return MODE_ALIASES.get(mode, mode)


LANGUAGE_NAMES = {"en": "English", "uk": "Ukrainian"}


def _prompt_lang(lang: str | None) -> str:
    """Resolve a prompt language; omitted means the fresh-install default `en`."""
    return resolve_language(lang if lang is not None else DEFAULT_LANGUAGE)


def _localized_group_name(
    group_id: str | None, fallback: str | None, lang: str
) -> str:
    """Localized muscle-group display name, keyed by the stable slug."""
    mapping = MUSCLE_GROUP_NAMES_BY_LANG[lang]
    if group_id and group_id in mapping:
        return mapping[group_id]
    if fallback:
        # A payload may carry only the localized label; map it back by identity.
        for other_lang, other in MUSCLE_GROUP_NAMES_BY_LANG.items():
            for slug, label in other.items():
                if label == fallback:
                    return mapping.get(slug, fallback)
        return fallback
    return group_id or ""


def _localized_exercise_name(exercise: dict, lang: str) -> str:
    """Exercise title in the active language: `name_en || name` in English."""
    if lang == "en":
        return exercise.get("name_en") or exercise.get("name") or ""
    return exercise.get("name") or exercise.get("name_en") or ""


def _localized_level(level: str | None, lang: str) -> str:
    if not level:
        return ""
    return LEVEL_NAMES_BY_LANG[lang].get(level, level)


def _zone_list_with_labels(lang: str) -> str:
    """Zone slugs paired with their localized labels, in canonical order."""
    labels = RESTRICTION_ZONE_NAMES_BY_LANG[lang]
    return ", ".join(f"{zone} ({labels[zone]})" for zone in RESTRICTION_ZONES)


def _output_language_rule(lang: str) -> str:
    """The one sentence every prompt carries: output language + bilingual input."""
    if lang == "en":
        return (
            "Answer ONLY in English (the active app language). "
            "The user's input may be written in English or Ukrainian; "
            "understand it in either language."
        )
    return (
        "Відповідай ВИКЛЮЧНО українською мовою (активна мова застосунку). "
        "Запит користувача може бути написаний англійською або українською; "
        "зрозумій його обома мовами."
    )


def zone_labels(zones: Sequence[str], lang: str | None = None) -> str:
    """Localized labels of a zone set, always in the canonical order."""
    resolved = _prompt_lang(lang)
    labels = RESTRICTION_ZONE_NAMES_BY_LANG[resolved]
    chosen = set(zones)
    return ", ".join(
        labels[zone] for zone in RESTRICTION_ZONES if zone in chosen
    )


def injury_baseline(active_zones: Sequence[str], lang: str | None = None) -> str:
    """The injury precondition of one active set; empty when nothing is active.

    Built from the stored set, never from a hardcoded joint or language: a user
    who has no restriction gets no injury sentence at all.
    """
    resolved = _prompt_lang(lang)
    if not active_zones:
        return ""
    zones = zone_labels(active_zones, resolved)
    if resolved == "en":
        return (
            f"The user has active restrictions: {zones}. "
            "Any exercise with any of these zones in risk_zones poses increased "
            "risk for the user: do not recommend it."
        )
    return (
        f"У користувача активні обмеження: {zones}. "
        "Вправа з будь-якою з цих зон у risk_zones несе для нього підвищений ризик: "
        "не рекомендуй її."
    )


class AiError(RuntimeError):
    """Base class: the message is the user-facing failure detail."""


class AiUnconfigured(AiError):
    """The AI environment is absent or incomplete; no provider was contacted."""


class AiProviderError(AiError):
    """Unreachable provider, timeout, HTTP error, or unusable output."""


class AiOutputError(AiError):
    """Provider output that cannot be parsed; the caller retries once."""


@dataclass(frozen=True)
class AiConfig:
    provider: str
    base_url: str
    model: str
    api_key: str
    timeout_s: float = DEFAULT_TIMEOUT_S
    # None means "leave the provider's default alone" — see TEMPERATURE_VAR.
    temperature: float | None = None

    @property
    def endpoint(self) -> str:
        return f"{self.base_url.rstrip('/')}/chat/completions"


def _env(environ: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if environ is None else environ


def _resolve(environ: Mapping[str, str] | None) -> tuple[dict, AiConfig | None]:
    """Return the status payload and, when complete, the client configuration.

    The status payload never carries secrets: no API key and no base URL, only
    the provider label and a reason naming missing configuration variables.
    """
    env = _env(environ)
    values = {name: (env.get(name) or "").strip() for name in REQUIRED_VARS}
    missing = [name for name in REQUIRED_VARS if not values[name]]
    provider = values[PROVIDER_VAR] or None

    if missing:
        if len(missing) == len(REQUIRED_VARS):
            detail = None  # AI was never configured: nothing to report, nothing to guess.
        else:
            detail = "Не задано: " + ", ".join(missing)
        return {"enabled": False, "provider": provider, "detail": detail}, None

    base_url = values[BASE_URL_VAR]
    if not base_url.startswith(("http://", "https://")):
        return {
            "enabled": False,
            "provider": provider,
            "detail": f"{BASE_URL_VAR} має починатися з http:// або https://",
        }, None

    raw_timeout = (env.get(TIMEOUT_VAR) or "").strip()
    timeout_s = DEFAULT_TIMEOUT_S
    if raw_timeout:
        try:
            timeout_s = float(raw_timeout)
        except ValueError:
            timeout_s = 0.0
        if not timeout_s > 0:
            return {
                "enabled": False,
                "provider": provider,
                "detail": f"{TIMEOUT_VAR} має бути числом більше нуля",
            }, None

    raw_temperature = (env.get(TEMPERATURE_VAR) or "").strip()
    temperature = None
    if raw_temperature:
        try:
            temperature = float(raw_temperature)
        except ValueError:
            temperature = None
        if temperature is None or not math.isfinite(temperature):
            return {
                "enabled": False,
                "provider": provider,
                "detail": f"{TEMPERATURE_VAR} має бути числом",
            }, None

    config = AiConfig(
        provider=values[PROVIDER_VAR],
        base_url=base_url,
        model=values[MODEL_VAR],
        api_key=values[API_KEY_VAR],
        timeout_s=timeout_s,
        temperature=temperature,
    )
    return {"enabled": True, "provider": config.provider, "detail": None}, config


def current_status(environ: Mapping[str, str] | None = None) -> dict:
    """The public `/api/ai/status` payload: no keys, no URLs, no secrets."""
    status, _config = _resolve(environ)
    return status


def get_config(environ: Mapping[str, str] | None = None) -> AiConfig:
    """The client configuration, or `AiUnconfigured` naming what is missing."""
    status, config = _resolve(environ)
    if config is None:
        raise AiUnconfigured(status["detail"] or "AI не налаштовано: не задано жодної змінної GYM_AI_*")
    return config


def _timeout_error(config: AiConfig) -> AiProviderError:
    return AiProviderError(f"AI-провайдер не відповів за {config.timeout_s:g} с")


def _redact(text: str, config: AiConfig) -> str:
    """A transport exception must never echo the API key into a 503 detail."""
    if config.api_key:
        return text.replace(config.api_key, "***")
    return text


async def _pyfetch_post(
    config: AiConfig, payload: dict[str, Any], headers: dict[str, str]
) -> Any:
    """The Emscripten transport: browser fetch, bounded by the same timeout.

    The response is the Pyodide `FetchResponse` shape: `.status` and an async
    `.json()`. Network/CORS errors and a non-200 status map to the same explicit
    `AiProviderError` the native `httpx` path raises.
    """
    import asyncio

    from pyodide.http import pyfetch

    body = json.dumps(payload, ensure_ascii=False)
    try:
        response = await asyncio.wait_for(
            pyfetch(
                config.endpoint,
                method="POST",
                headers=headers,
                body=body,
            ),
            timeout=config.timeout_s,
        )
    except (asyncio.TimeoutError, TimeoutError) as exc:
        raise _timeout_error(config) from exc
    except Exception as exc:
        raise AiProviderError(
            _redact(f"Не вдалося з'єднатися з AI-провайдером: {exc}", config)
        ) from exc

    status = getattr(response, "status", None)
    if status is None:
        status = getattr(response, "status_code", None)
    if status != 200:
        raise AiProviderError(f"AI-провайдер повернув помилку {status}")

    try:
        decoded = response.json()
        if inspect.isawaitable(decoded):
            decoded = await decoded
    except Exception as exc:
        raise AiOutputError(
            "AI-провайдер повернув неочікувану структуру відповіді"
        ) from exc
    return decoded


def _post_json(
    config: AiConfig,
    payload: dict[str, Any],
    headers: dict[str, str],
    *,
    transport: httpx.BaseTransport | None = None,
) -> Any:
    """POST one JSON request and return the decoded body.

    Native/Docker Python keeps `httpx.Client` unchanged; inside Pyodide
    (`sys.platform == "emscripten"`) the same request goes through
    `pyodide.http.pyfetch`, imported lazily so native imports never need
    Pyodide. Both transports apply the same timeout and explicit error mapping.
    """
    if sys.platform == "emscripten":
        # Pyodide 0.27.7 provides stack-switching run_sync for sync callers in
        # the single-threaded WASM worker.
        from pyodide.ffi import run_sync

        return run_sync(_pyfetch_post(config, payload, headers))

    try:
        with httpx.Client(timeout=config.timeout_s, transport=transport) as client:
            response = client.post(config.endpoint, json=payload, headers=headers)
    except httpx.TimeoutException as exc:
        raise _timeout_error(config) from exc
    except httpx.HTTPError as exc:
        raise AiProviderError(
            _redact(f"Не вдалося з'єднатися з AI-провайдером: {exc}", config)
        ) from exc

    if response.status_code != 200:
        raise AiProviderError(f"AI-провайдер повернув помилку {response.status_code}")

    try:
        return response.json()
    except ValueError as exc:
        raise AiOutputError(
            "AI-провайдер повернув неочікувану структуру відповіді"
        ) from exc


def chat_completion(
    config: AiConfig,
    messages: Sequence[dict],
    *,
    transport: httpx.BaseTransport | None = None,
) -> str:
    """POST one self-contained chat request and return the assistant content."""
    # `temperature` is omitted unless pinned: gpt-5.5 answers 400 to any explicit
    # value other than the provider default, and the default suits this use.
    payload: dict[str, Any] = {"model": config.model, "messages": list(messages)}
    if config.temperature is not None:
        payload["temperature"] = config.temperature
    headers = {
        "Authorization": f"Bearer {config.api_key}",
        "Content-Type": "application/json",
    }
    data = _post_json(config, payload, headers, transport=transport)
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AiOutputError("AI-провайдер повернув неочікувану структуру відповіді") from exc
    if not isinstance(content, str) or not content.strip():
        raise AiOutputError("AI-провайдер повернув порожню відповідь")
    return content


def _strip_fence(text: str) -> str:
    """Accept a JSON object optionally wrapped in a markdown code fence."""
    body = text.strip()
    if not body.startswith("```"):
        return body
    lines = body.splitlines()[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def parse_coach_output(content: str) -> dict:
    """Parse `{answer, suggested_exercise_ids}` strictly; any deviation raises."""
    body = _strip_fence(content)
    try:
        data: Any = json.loads(body)
    except (TypeError, ValueError) as exc:
        raise AiOutputError("AI повернув не-JSON відповідь") from exc
    if not isinstance(data, dict):
        raise AiOutputError("AI повернув JSON не у формі об'єкта")
    answer = data.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        raise AiOutputError("AI не повернув текст поради")
    ids = data.get("suggested_exercise_ids")
    if not isinstance(ids, list) or any(type(item) is not int for item in ids):
        raise AiOutputError("AI повернув некоректний список вправ")
    return {"answer": answer.strip(), "suggested_exercise_ids": list(ids)}


def coach_answer(
    config: AiConfig,
    messages: Sequence[dict],
    *,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    """One attempt plus at most one retry on malformed output, then an error."""
    return _structured_answer(config, messages, parse_coach_output, transport=transport)


def _structured_answer(
    config: AiConfig,
    messages: Sequence[dict],
    parse,
    *,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    """One attempt plus at most one retry on malformed output, then an error.

    The same budget applies to every strict-JSON endpoint: a malformed reply is
    retried exactly once, and two malformed replies are an explicit failure —
    never a guessed answer.
    """
    last_error: AiOutputError | None = None
    for _attempt in range(2):
        try:
            return parse(chat_completion(config, messages, transport=transport))
        except AiOutputError as exc:
            last_error = exc
    raise AiProviderError(
        "AI повернув відповідь у неочікуваному форматі після повторної спроби"
    ) from last_error


def parse_steer_output(content: str) -> dict:
    """Parse `{overrides, unachievable}` strictly; any deviation raises.

    The override object is only shape-checked here: every field is clamped by
    `generator.validate_overrides`, which owns the bounds and the fixed slots.
    """
    body = _strip_fence(content)
    try:
        data: Any = json.loads(body)
    except (TypeError, ValueError) as exc:
        raise AiOutputError("AI повернув не-JSON відповідь") from exc
    if not isinstance(data, dict):
        raise AiOutputError("AI повернув JSON не у формі об'єкта")
    overrides = data.get("overrides")
    if not isinstance(overrides, dict):
        raise AiOutputError("AI не повернув об'єкт обмежень")
    unachievable = data.get("unachievable", [])
    if not isinstance(unachievable, list) or any(
        not isinstance(item, str) for item in unachievable
    ):
        raise AiOutputError("AI повернув некоректний список пояснень")
    return {
        "overrides": dict(overrides),
        "unachievable": [item.strip() for item in unachievable if item.strip()],
    }


def steer_answer(
    config: AiConfig,
    messages: Sequence[dict],
    *,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    """One steering parse plus at most one retry on malformed output."""
    return _structured_answer(config, messages, parse_steer_output, transport=transport)


def parse_explain_output(content: str) -> dict:
    """Parse `{rationale}` strictly; an empty rationale is malformed output."""
    body = _strip_fence(content)
    try:
        data: Any = json.loads(body)
    except (TypeError, ValueError) as exc:
        raise AiOutputError("AI повернув не-JSON відповідь") from exc
    if not isinstance(data, dict):
        raise AiOutputError("AI повернув JSON не у формі об'єкта")
    rationale = data.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip():
        raise AiOutputError("AI не повернув пояснення плану")
    return {"rationale": rationale.strip()}


def explain_answer(
    config: AiConfig,
    messages: Sequence[dict],
    *,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    """One rationale parse plus at most one retry on malformed output."""
    return _structured_answer(
        config, messages, parse_explain_output, transport=transport
    )


def parse_debrief_output(content: str) -> dict:
    """Parse `{debrief}` strictly; empty or non-text output is malformed."""
    body = _strip_fence(content)
    try:
        data: Any = json.loads(body)
    except (TypeError, ValueError) as exc:
        raise AiOutputError("AI повернув не-JSON відповідь") from exc
    if not isinstance(data, dict):
        raise AiOutputError("AI повернув JSON не у формі об'єкта")
    debrief = data.get("debrief")
    if not isinstance(debrief, str) or not debrief.strip():
        raise AiOutputError("AI не повернув підсумок тренування")
    return {"debrief": debrief.strip()}


def debrief_answer(
    config: AiConfig,
    messages: Sequence[dict],
    *,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    """One debrief parse plus at most one retry on malformed output."""
    return _structured_answer(
        config, messages, parse_debrief_output, transport=transport
    )


def parse_history_digest_output(content: str) -> dict:
    """Parse `{summary}` strictly; empty or non-text output is malformed."""
    body = _strip_fence(content)
    try:
        data: Any = json.loads(body)
    except (TypeError, ValueError) as exc:
        raise AiOutputError("AI повернув не-JSON відповідь") from exc
    if not isinstance(data, dict):
        raise AiOutputError("AI повернув JSON не у формі об'єкта")
    summary = data.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise AiOutputError("AI не повернув підсумок періоду")
    return {"summary": summary.strip()}


def history_digest_answer(
    config: AiConfig,
    messages: Sequence[dict],
    *,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    """One digest-summary parse plus at most one retry on malformed output."""
    return _structured_answer(
        config, messages, parse_history_digest_output, transport=transport
    )


def _exercise_lines(exercise: dict, lang: str) -> list[str]:
    """The grounded catalog fields, one line each; absent values stay absent."""
    group = _localized_group_name(
        exercise.get("muscle_group_id"),
        exercise.get("muscle_group_name"),
        lang,
    )
    zones = exercise["risk_zones"]
    zones_text = zone_labels(zones, lang)
    safe = exercise.get("shoulder_safe")
    if lang == "en":
        name = _localized_exercise_name(exercise, lang)
        lines = [
            f"Exercise: {name}",
            f"Muscle group: {group}",
            f"Type: {exercise.get('type')}",
            f"Equipment: {exercise.get('equipment')}",
            f"Reps: {exercise.get('rep_range')}",
            f"Rest: {exercise.get('rest_seconds')} s",
        ]
        if exercise.get("level"):
            lines.append(f"Level: {_localized_level(exercise['level'], lang)}")
        muscles = exercise.get("secondary_muscles")
        if muscles:
            lines.append("Secondary muscles: " + ", ".join(muscles))
        lines.append("Risk zones: " + (zones_text if zones else "none"))
        if safe is not None:
            # `shoulder_safe` stays in the block as the derived fact every payload
            # carries, never as the only safety line.
            lines.append(
                f"shoulder safety: shoulder_safe = {1 if safe else 0} (derived flag)"
            )
        notes = exercise.get("notes_en") or exercise.get("notes")
        if notes:
            lines.append(f"Notes: {notes}")
        steps = exercise.get("instructions_en") or exercise.get("instructions")
        if steps:
            joined = " ".join(
                f"{index + 1}. {step}" for index, step in enumerate(steps)
            )
            lines.append(f"Execution steps: {joined}")
        return lines

    lines = [
        f"Вправа: {exercise.get('name')}"
        + (f" ({exercise['name_en']})" if exercise.get("name_en") else ""),
        f"Група м'язів: {group}",
        f"Тип: {exercise.get('type')}",
        f"Обладнання: {exercise.get('equipment')}",
        f"Повторення: {exercise.get('rep_range')}",
        f"Відпочинок: {exercise.get('rest_seconds')} с",
    ]
    if exercise.get("level"):
        lines.append(
            f"Рівень: {_localized_level(exercise['level'], lang)}"
        )
    muscles = exercise.get("secondary_muscles")
    if muscles:
        lines.append("Додаткові м'язи: " + ", ".join(muscles))
    lines.append("Зони ризику: " + (zones_text if zones else "немає"))
    if safe is not None:
        lines.append(
            f"Безпека плеча: shoulder_safe = {1 if safe else 0} (похідна ознака)"
        )
    if exercise.get("notes"):
        lines.append(f"Нотатки: {exercise['notes']}")
    steps = exercise.get("instructions")
    if steps:
        joined = " ".join(f"{index + 1}. {step}" for index, step in enumerate(steps))
        lines.append(f"Кроки виконання: {joined}")
    return lines


_MODE_INTENTS = {
    "en": {
        "cues": "Give 3–5 specific technique cues for this exercise.",
        "alternatives": (
            "Suggest 1–3 alternatives for this muscle group EXCLUSIVELY from the "
            "allowed exercise list below. Do not name any exercise outside the list."
        ),
    },
    "uk": {
        "cues": "Дай 3–5 конкретних підказок з техніки для цієї вправи.",
        "alternatives": (
            "Запропонуй 1–3 альтернативи для цієї групи м'язів ВИКЛЮЧНО зі списку дозволених вправ "
            "нижче. Не називай жодної вправи поза списком."
        ),
    },
}

_SAFETY_INTENT = {
    "en": (
        "Explain how to perform this exercise safely: what to control, "
        "what range of motion to avoid, when to stop."
    ),
    "uk": (
        "Поясни, як безпечно виконувати цю вправу: що контролювати, "
        "якої амплітуди уникати, коли зупинитися."
    ),
}

_SAFETY_WITH_ZONES = {
    "en": (
        "Explain how to perform this exercise safely with active restrictions "
        "({zones}): what to control, what range of motion to avoid, when to stop."
    ),
    "uk": (
        "Поясни, як безпечно виконувати цю вправу з активними обмеженнями ("
        "{zones}): що контролювати, якої амплітуди уникати, коли зупинитися."
    ),
}


def _mode_request(mode: str | None, active_zones: Sequence[str], lang: str) -> str:
    """The user-side intent of one preset, naming the active zones for `safety`."""
    if mode == "safety":
        if not active_zones:
            return _SAFETY_INTENT[lang]
        return _SAFETY_WITH_ZONES[lang].format(
            zones=zone_labels(active_zones, lang)
        )
    return _MODE_INTENTS[lang].get(mode or "", "")


def _exercise_coach_system(lang: str, baseline: str) -> str:
    if lang == "en":
        return (
            "You are a strength-training technique coach in the GART app. "
            + _output_language_rule(lang)
            + " Be concise and practical. "
            + (f"{baseline} " if baseline else "")
            + "Rely only on the exercise data in the user's message; never invent anything. "
            "If you recommend other exercises, take them EXCLUSIVELY from the allowed "
            "alternatives list and return only their ids. "
            'Return ONLY a JSON object without explanations: {"answer": "<text in English>", '
            '"suggested_exercise_ids": [<id>, ...]}. If there are no alternatives — an empty list.'
        )
    return (
        "Ти — тренер з техніки силових вправ у застосунку GART. "
        + _output_language_rule(lang)
        + " Коротко й практично. "
        + (f"{baseline} " if baseline else "")
        + "Спирайся лише на дані вправи з повідомлення користувача; нічого не вигадуй. "
        "Якщо рекомендуєш інші вправи, бери їх ВИКЛЮЧНО зі списку дозволених альтернатив "
        "і повертай лише їхні id. "
        'Поверни ЛИШЕ JSON-об\'єкт без пояснень: {"answer": "<текст українською>", '
        '"suggested_exercise_ids": [<id>, ...]}. Якщо альтернатив немає — порожній список.'
    )


def build_messages(
    exercise: dict,
    alternatives: Sequence[dict],
    *,
    mode: str | None,
    question: str | None,
    active_zones: Sequence[str],
    lang: str | None = None,
) -> list[dict]:
    """Build the stateless prompt grounded in the catalog and the active set."""
    resolved = _prompt_lang(lang)
    baseline = injury_baseline(active_zones, resolved)
    system = _exercise_coach_system(resolved, baseline)
    allowed = "\n".join(
        f"- id={row['id']}: {_localized_exercise_name(row, resolved)} ({row['equipment']})"
        for row in alternatives
    ) or (
        "- (no allowed exercise is available)"
        if resolved == "en"
        else "- (жодної дозволеної вправи немає)"
    )
    if active_zones:
        scope = (
            "safe for zones: " + zone_labels(active_zones, resolved)
            if resolved == "en"
            else "безпечні для зон: " + zone_labels(active_zones, resolved)
        )
    else:
        scope = (
            "no risk-zone restrictions"
            if resolved == "en"
            else "без обмежень за зонами ризику"
        )
    if question is not None:
        request = (
            f"User question: {question}"
            if resolved == "en"
            else f"Питання користувача: {question}"
        )
    else:
        request = _mode_request(mode, active_zones, resolved)
    if resolved == "en":
        user = "\n".join(
            [
                "Exercise data from the catalogue:",
                *_exercise_lines(exercise, resolved),
                "",
                f"Allowed alternatives (same group, active, {scope}):",
                allowed,
                "",
                request,
            ]
        )
    else:
        user = "\n".join(
            [
                "Дані вправи з каталогу:",
                *_exercise_lines(exercise, resolved),
                "",
                f"Дозволені альтернативи (та сама група, активні, {scope}):",
                allowed,
                "",
                request,
            ]
        )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


STEER_SYSTEM = {
    "en": (
        "You are a coach assistant in the GART app. Your only task is to "
        "translate the user's short request into strict constraints for the "
        "deterministic workout generator. "
        + _output_language_rule("en")
        + " You do NOT choose exercises and do NOT invent exercises, numbers, history "
        "or results. "
        "Allowed override fields: per_group_count (integer 2–4), "
        "exclude_equipment (list only from: barbell, dumbbell, machine, cable, "
        "bodyweight), focus_groups (list of selection group ids), skip_groups "
        "(list of selection group ids), extra_shoulder_caution (true or false), "
        "max_level (only beginner, intermediate or expert). "
        "Any group of the selection may be skipped, but not all at once. "
        "If the request cannot be fulfilled within these rules, do not invent constraints: "
        "describe in English what could not be honoured in the unachievable list. "
        'Return ONLY a JSON object without explanations: {"overrides": {<field>: <value>}, '
        '"unachievable": ["<text in English>"]}. If there are no constraints — an empty overrides object.'
    ),
    "uk": (
        "Ти — помічник тренера в застосунку GART. Єдине твоє завдання — "
        "перекласти короткий запит користувача у строгі обмеження для "
        "детермінованого генератора тренувань. "
        + _output_language_rule("uk")
        + " Ти НЕ обираєш вправи і НЕ вигадуєш вправ, чисел, історії чи результатів. "
        "Дозволені поля обмежень: per_group_count (ціле число 2–4), "
        "exclude_equipment (список лише з: barbell, dumbbell, machine, cable, "
        "bodyweight), focus_groups (список id груп обраної вибірки), skip_groups "
        "(список id груп обраної вибірки), extra_shoulder_caution (true або false), "
        "max_level (лише beginner, intermediate або expert). "
        "Пропустити можна будь-яку групу вибірки, але не всі одразу. "
        "Якщо запит неможливо виконати в межах цих правил, не вигадуй обмежень: "
        "опиши українською, чого не вдалося врахувати, у списку unachievable. "
        "Поверни ЛИШЕ JSON-об'єкт без пояснень: "
        '{"overrides": {<поле>: <значення>}, "unachievable": ["<текст українською>"]}. '
        "Якщо обмежень немає — порожній об'єкт overrides."
    ),
}

EXPLAIN_SYSTEM = {
    "en": (
        "You are a coach in the GART app. Explain in English (the active app "
        "language) why today's workout plan looks the way it does. "
        + _output_language_rule("en")
        + " Rely EXCLUSIVELY on the data in the user's message: exercise names, "
        "muscle groups, applied constraints and the request. "
        "Do not invent exercises, numbers, history, results or advice beyond this plan. "
        "The answer must be 2–3 sentences in English. "
        'Return ONLY a JSON object without explanations: {"rationale": "<2–3 sentences in English>"}.'
    ),
    "uk": (
        "Ти — тренер у застосунку GART. Поясни українською, чому саме такий "
        "план тренування на сьогодні. "
        + _output_language_rule("uk")
        + " Спирайся ВИКЛЮЧНО на дані з повідомлення користувача: назви вправ, "
        "групи м'язів, застосовані обмеження і запит. "
        "Не вигадуй вправ, чисел, історії, результатів чи порад поза цим планом. "
        "Відповідь — 2–3 речення українською. "
        "Поверни ЛИШЕ JSON-об'єкт без пояснень: "
        '{"rationale": "<2–3 речення українською>"}.'
    ),
}


def _group_lines(groups: Sequence[dict], lang: str) -> str:
    return "\n".join(
        f"- {row['id']}: {_localized_group_name(row['id'], row.get('name'), lang)}"
        for row in groups
    )


def build_steer_messages(
    label: str,
    groups: Sequence[dict],
    request: str,
    lang: str | None = None,
) -> list[dict]:
    """The stateless steering prompt: intent only, bounded by the selection's groups."""
    resolved = _prompt_lang(lang)
    if resolved == "en":
        lines = [
            f"Workout: {label}",
            "Workout groups:",
            _group_lines(groups, resolved),
            "",
            f"User request: {request}",
        ]
    else:
        lines = [
            f"Тренування: {label}",
            "Групи тренування:",
            _group_lines(groups, resolved),
            "",
            f"Запит користувача: {request}",
        ]
    return [
        {"role": "system", "content": STEER_SYSTEM[resolved]},
        {"role": "user", "content": "\n".join(lines)},
    ]


def _lineup_lines(lineup: Sequence[dict], lang: str) -> list[str]:
    lines: list[str] = []
    for group in lineup:
        name = _localized_group_name(
            group.get("muscle_group_id"),
            group.get("muscle_group_name", ""),
            lang,
        )
        exercises = group.get("exercises") or []
        if not exercises:
            empty = "(empty)" if lang == "en" else "(порожньо)"
            lines.append(f"{name}: {empty}")
            continue
        parts = []
        for exercise in exercises:
            label = _localized_exercise_name(exercise, lang)
            details = [
                value
                for value in (exercise.get("type"), exercise.get("equipment"))
                if value
            ]
            parts.append(f"{label} ({', '.join(details)})" if details else label)
        lines.append(f"{name}: " + "; ".join(parts))
    return lines


def build_explain_messages(
    label: str,
    lineup: Sequence[dict],
    overrides: dict | None,
    request: str | None,
    lang: str | None = None,
) -> list[dict]:
    """The stateless rationale prompt: the lineup and nothing beyond it."""
    resolved = _prompt_lang(lang)
    if overrides:
        applied = ", ".join(
            f"{key}={value}" for key, value in sorted(overrides.items())
        )
    elif resolved == "en":
        applied = "none (default settings)"
    else:
        applied = "немає (стандартні налаштування)"
    if resolved == "en":
        lines = [
            f"Workout: {label}",
            "Generated plan:",
            *_lineup_lines(lineup, resolved),
            "",
            f"Applied constraints: {applied}",
        ]
        if request:
            lines.append(f"User request: {request}")
    else:
        lines = [
            f"Тренування: {label}",
            "Згенерований план:",
            *_lineup_lines(lineup, resolved),
            "",
            f"Застосовані обмеження: {applied}",
        ]
        if request:
            lines.append(f"Запит користувача: {request}")
    return [
        {"role": "system", "content": EXPLAIN_SYSTEM[resolved]},
        {"role": "user", "content": "\n".join(lines)},
    ]


DEBRIEF_SYSTEM = {
    "en": (
        "You are a coach in the GART app. Write a \"Workout debrief\" in English "
        "(the active app language): 2–5 sentences about how this workout went and what "
        "comparison with previous workouts shows. "
        + _output_language_rule("en")
        + " Rely EXCLUSIVELY on the data in the user's message. "
        "If a metric is not present in the data, it was not recorded: do not state "
        "any number for it, do not estimate it and do not invent it — say honestly "
        "that this data is missing. "
        "Do not invent exercises, numbers, history, wellbeing, injuries or diagnoses. "
        "If the data is sparse, say there is too little of it to conclude about fatigue. "
        "You may suggest what to pay attention to next time; you do not change anything yourself. "
        "Return ONLY a JSON object without explanations: "
        '{"debrief": "<text in English>"}.'
    ),
    "uk": (
        "Ти — тренер у застосунку GART. Напиши українською «Підсумок тренування»: "
        "2–5 речень про те, як минуло це тренування і що показує порівняння з попередніми. "
        + _output_language_rule("uk")
        + " Спирайся ВИКЛЮЧНО на дані з повідомлення користувача. "
        "Якщо якогось показника немає в даних, його не записано: не називай для нього "
        "жодного числа, не оцінюй його і не вигадуй — чесно скажи, що цих даних бракує. "
        "Не вигадуй вправ, чисел, історії, самопочуття, травм чи діагнозів. "
        "Якщо даних обмаль, скажи, що для висновку про втому їх замало. "
        "Можеш порадити, на що звернути увагу наступного разу; ти нічого не змінюєш сам. "
        "Поверни ЛИШЕ JSON-об'єкт без пояснень: "
        '{"debrief": "<текст українською>"}.'
    ),
}

FEEL_LABELS = {
    "en": {1: "Easy", 2: "Normal", 3: "Hard", 4: "Very hard"},
    "uk": {1: "Легко", 2: "Нормально", 3: "Важко", 4: "Дуже важко"},
}


def _debrief_session_lines(session: dict, heading: str, lang: str) -> list[str]:
    """One session as grounded lines; a NULL metric contributes no line at all."""
    raw_label = session.get("day_name") or session.get("template_name")
    label = localize_display_name(raw_label, lang) if raw_label else NEUTRAL_LABELS[lang]["workout"]
    if lang == "en":
        lines = [
            heading,
            f"Date: {session.get('date')}",
            f"Workout: {label}",
        ]
        if session.get("complete") is not None:
            lines.append(
                "Status: " + ("completed" if session["complete"] else "not completed")
            )
        if session.get("duration_minutes") is not None:
            lines.append(f"Duration: {session['duration_minutes']} min")
        if session.get("calories") is not None:
            lines.append(f"Calories: {session['calories']} kcal")
        if session.get("body_weight") is not None:
            lines.append(f"Body weight: {session['body_weight']} kg")
        rating = session.get("feel_rating")
        if rating is not None:
            feel = FEEL_LABELS["en"].get(rating, "")
            lines.append(
                f"Difficulty rating: {rating} of 4" + (f" ({feel})" if feel else "")
            )
        discomfort = session.get("discomfort")
        if discomfort is not None:
            lines.append("Discomfort: " + ("yes" if discomfort else "no"))
        if session.get("user_notes"):
            lines.append(f"User note: {session['user_notes']}")
        exercises = session.get("exercises") or []
        if exercises:
            completed = sum(1 for item in exercises if item.get("completed"))
            lines.append(f"Exercises: completed {completed} of {len(exercises)}")
            for item in exercises:
                group = _localized_group_name(
                    item.get("muscle_group_id"),
                    item.get("muscle_group_name"),
                    lang,
                )
                suffix = " — completed" if item.get("completed") else " — not completed"
                lines.append(
                    f"- {_localized_exercise_name(item, lang)}"
                    + (f" ({group})" if group else "")
                    + suffix
                )
        return lines

    lines = [
        heading,
        f"Дата: {session.get('date')}",
        f"Тренування: {label}",
    ]
    if session.get("complete") is not None:
        lines.append("Статус: " + ("завершено" if session["complete"] else "не завершено"))
    if session.get("duration_minutes") is not None:
        lines.append(f"Тривалість: {session['duration_minutes']} хв")
    if session.get("calories") is not None:
        lines.append(f"Калорії: {session['calories']} ккал")
    if session.get("body_weight") is not None:
        lines.append(f"Вага тіла: {session['body_weight']} кг")
    rating = session.get("feel_rating")
    if rating is not None:
        feel = FEEL_LABELS["uk"].get(rating, "")
        lines.append(
            f"Оцінка складності: {rating} з 4" + (f" ({feel})" if feel else "")
        )
    discomfort = session.get("discomfort")
    if discomfort is not None:
        lines.append("Дискомфорт: " + ("так" if discomfort else "ні"))
    if session.get("user_notes"):
        lines.append(f"Нотатка користувача: {session['user_notes']}")

    exercises = session.get("exercises") or []
    if exercises:
        completed = sum(1 for item in exercises if item.get("completed"))
        lines.append(f"Вправи: виконано {completed} з {len(exercises)}")
        for item in exercises:
            group = _localized_group_name(
                item.get("muscle_group_id"),
                item.get("muscle_group_name"),
                lang,
            )
            suffix = " — виконано" if item.get("completed") else " — не виконано"
            lines.append(
                f"- {_localized_exercise_name(item, lang)}"
                + (f" ({group})" if group else "")
                + suffix
            )
    return lines


def build_debrief_messages(
    session: dict,
    previous: Sequence[dict],
    lang: str | None = None,
) -> list[dict]:
    """The stateless debrief prompt: this session plus at most five earlier ones.

    Values the payload does not carry are omitted entirely: no placeholder, no
    zero, no average. That leaves the model nothing to estimate from.
    """
    resolved = _prompt_lang(lang)
    if resolved == "en":
        lines = [
            "This workout:",
            *_debrief_session_lines(session, "Current workout", resolved),
        ]
        if previous:
            lines += ["", "Previous workouts (newest first):"]
            for index, item in enumerate(previous, start=1):
                lines += [
                    "",
                    *_debrief_session_lines(
                        item, f"Previous workout {index}", resolved
                    ),
                ]
        else:
            lines += ["", "No previous workouts: history is empty."]
    else:
        lines = ["Це тренування:", *_debrief_session_lines(session, "Поточне тренування", resolved)]
        if previous:
            lines += ["", "Попередні тренування (від найновішого):"]
            for index, item in enumerate(previous, start=1):
                lines += [
                    "",
                    *_debrief_session_lines(
                        item, f"Попереднє тренування {index}", resolved
                    ),
                ]
        else:
            lines += ["", "Попередніх тренувань немає: історія порожня."]
    return [
        {"role": "system", "content": DEBRIEF_SYSTEM[resolved]},
        {"role": "user", "content": "\n".join(lines)},
    ]


HISTORY_DIGEST_SYSTEM = {
    "en": (
        "You are a coach in the GART app. Write a \"Periodic training overview\" in English "
        "(the active app language): 3–6 sentences about training cadence, muscle balance, "
        "progress and recovery across the reported period. "
        + _output_language_rule("en")
        + " Rely EXCLUSIVELY on the aggregated statistics in the user's message. "
        "If a metric is not present in the data, it was not recorded: do not state any "
        "number for it, do not estimate it, do not replace it with zero and do not invent "
        "it — say honestly that this data is missing. "
        "Do not invent metrics, exercises, sessions, history, wellbeing, injuries or diagnoses. "
        "If the data is sparse, say there is too little of it to conclude. "
        "The current settings snapshot is read-only context: you cannot change any setting, "
        "template, restriction or session, and you must never claim that anything was changed; "
        "recommendations about settings, restrictions or training balance are text only. "
        "Never recommend anything unsafe for the active restrictions in the settings snapshot. "
        "Return ONLY a JSON object without explanations: "
        '{"summary": "<text in English>"}.'
    ),
    "uk": (
        "Ти — тренер у застосунку GART. Напиши українською «Огляд періоду»: "
        "3–6 речень про регулярність тренувань, баланс м'язів, прогрес і відновлення "
        "за вказаний період. "
        + _output_language_rule("uk")
        + " Спирайся ВИКЛЮЧНО на агреговані показники з повідомлення користувача. "
        "Якщо якогось показника немає в даних, його не записано: не називай для нього "
        "жодного числа, не оцінюй його, не підставляй нуль і не вигадуй — чесно скажи, "
        "що цих даних бракує. "
        "Не вигадуй показників, вправ, тренувань, історії, самопочуття, травм чи діагнозів. "
        "Якщо даних обмаль, скажи, що для висновку їх замало. "
        "Поточні налаштування — лише контекст для читання: ти не можеш змінювати жодне "
        "налаштування, шаблон, обмеження чи заняття і ніколи не стверджуй, що щось змінено; "
        "поради щодо налаштувань, обмежень чи балансу тренувань — лише текст. "
        "Ніколи не рекомендуй нічого небезпечного для активних обмежень із налаштувань. "
        "Поверни ЛИШЕ JSON-об'єкт без пояснень: "
        '{"summary": "<текст українською>"}.'
    ),
}


def _digest_settings_line(digest: dict, lang: str) -> str | None:
    settings = digest.get("settings")
    if not isinstance(settings, dict) or not settings:
        return None
    parts: list[str] = []
    for key in (
        "per_group_count",
        "compound_min",
        "rotation_window",
        "allowed_repeats",
    ):
        value = settings.get(key)
        if value is not None:
            parts.append(f"{key}={value}")
    if settings.get("max_level") is not None:
        parts.append(f"max_level={settings['max_level']}")
    if settings.get("active_restrictions") is not None:
        zones = settings["active_restrictions"] or []
        if zones:
            parts.append("active_restrictions=" + ", ".join(str(zone) for zone in zones))
        else:
            parts.append(
                "active_restrictions=" + ("none" if lang == "en" else "немає")
            )
    if not parts:
        return None
    heading = (
        "Current settings (read-only context):"
        if lang == "en"
        else "Поточні налаштування (лише для читання):"
    )
    return f"{heading} " + "; ".join(parts)


def _history_digest_lines(digest: dict, lang: str) -> list[str]:
    """Render only non-null metrics and non-empty sections as grounded lines."""
    en = lang == "en"
    lines: list[str] = []

    date_from = digest.get("date_from")
    date_to = digest.get("date_to")
    period_days = digest.get("period_days")
    if date_from and date_to and period_days is not None:
        lines.append(
            f"Period: {date_from} — {date_to} ({period_days} days)"
            if en
            else f"Період: {date_from} — {date_to} ({period_days} днів)"
        )

    if digest.get("session_count") is not None:
        count = digest["session_count"]
        completed = digest.get("completed_sessions_count")
        if completed is not None:
            lines.append(
                f"Sessions: {count} ({completed} completed)"
                if en
                else f"Тренування: {count} (завершено {completed})"
            )
        else:
            lines.append(f"Sessions: {count}" if en else f"Тренування: {count}")

    if digest.get("sessions_per_week") is not None:
        lines.append(
            f"Sessions per week: {digest['sessions_per_week']}"
            if en
            else f"Тренувань на тиждень: {digest['sessions_per_week']}"
        )
    if digest.get("avg_gap_days") is not None:
        lines.append(
            f"Average gap between sessions: {digest['avg_gap_days']} days"
            if en
            else f"Середній інтервал між тренуваннями: {digest['avg_gap_days']} днів"
        )

    cadence = digest.get("weekly_cadence") or []
    if cadence:
        lines.append("Weekly cadence:" if en else "Тижнева регулярність:")
        for week in cadence:
            if en:
                lines.append(
                    f"- week of {week['week_start']}: {week['sessions_count']} sessions,"
                    f" {week['completed_sessions_count']} completed"
                )
            else:
                lines.append(
                    f"- тиждень з {week['week_start']}: {week['sessions_count']} тренувань,"
                    f" завершено {week['completed_sessions_count']}"
                )

    breakdown = digest.get("workout_breakdown") or []
    if breakdown:
        lines.append("Workout split:" if en else "Розподіл тренувань:")
        for item in breakdown:
            lines.append(f"- {item['label']}: {item['count']}")

    total_exercises = digest.get("total_exercises")
    if total_exercises:
        completed_exercises = digest.get("completed_exercises")
        rate = digest.get("completion_rate")
        text = (
            f"Exercises: completed {completed_exercises} of {total_exercises}"
            if en
            else f"Вправи: виконано {completed_exercises} з {total_exercises}"
        )
        if rate is not None:
            text += f" ({rate}%)"
        lines.append(text)

    balance = digest.get("muscle_balance")
    if isinstance(balance, dict):
        if en:
            lines.append(
                "Muscle balance: "
                f"upper {balance['upper_pct']}% · lower {balance['lower_pct']}%"
                f" · core {balance['core_pct']}%"
            )
        else:
            lines.append(
                "Баланс м'язів: "
                f"верх {balance['upper_pct']}% · низ {balance['lower_pct']}%"
                f" · кор {balance['core_pct']}%"
            )

    coverage = digest.get("muscle_group_coverage") or []
    if coverage:
        lines.append("Muscle groups:" if en else "Групи м'язів:")
        for item in coverage:
            name = item.get("muscle_group_name") or item.get("muscle_group_id")
            if en:
                text = (
                    f"- {name}: {item['sessions_count']} sessions,"
                    f" {item['exercises_completed']}/{item['exercises_total']} completed"
                )
                if item.get("sets_completed") is not None:
                    text += f", {item['sets_completed']} sets"
            else:
                text = (
                    f"- {name}: {item['sessions_count']} тренувань,"
                    f" виконано {item['exercises_completed']}/{item['exercises_total']}"
                )
                if item.get("sets_completed") is not None:
                    text += f", {item['sets_completed']} підходів"
            lines.append(text)

    skipped_groups = digest.get("most_skipped_groups") or []
    if skipped_groups:
        lines.append("Most skipped groups:" if en else "Найчастіше пропущені групи:")
        for item in skipped_groups:
            name = item.get("muscle_group_name") or item.get("muscle_group_id")
            lines.append(
                f"- {name}: skipped {item['skipped']}"
                if en
                else f"- {name}: пропущено {item['skipped']}"
            )

    skipped_exercises = digest.get("most_skipped_exercises") or []
    if skipped_exercises:
        lines.append("Most skipped exercises:" if en else "Найчастіше пропущені вправи:")
        for item in skipped_exercises:
            lines.append(
                f"- {item['name']}: skipped {item['skipped']}"
                if en
                else f"- {item['name']}: пропущено {item['skipped']}"
            )

    sets = digest.get("sets")
    if isinstance(sets, dict) and (
        sets.get("logged_sessions_count") or sets.get("total_sets")
    ):
        parts: list[str] = []
        if sets.get("logged_sessions_count") is not None:
            parts.append(
                f"{sets['logged_sessions_count']} sessions with sets"
                if en
                else f"{sets['logged_sessions_count']} тренувань із підходами"
            )
        if sets.get("total_sets") is not None:
            parts.append(
                f"{sets['total_sets']} logged" if en else f"{sets['total_sets']} записано"
            )
        if sets.get("completed_sets") is not None:
            parts.append(
                f"{sets['completed_sets']} completed"
                if en
                else f"{sets['completed_sets']} виконано"
            )
        if sets.get("total_reps") is not None:
            parts.append(
                f"{sets['total_reps']} reps"
                if en
                else f"{sets['total_reps']} повторень"
            )
        if sets.get("total_volume_kg") is not None:
            parts.append(
                f"volume {sets['total_volume_kg']} kg"
                if en
                else f"обсяг {sets['total_volume_kg']} кг"
            )
        if sets.get("total_hold_seconds") is not None:
            parts.append(
                f"holds {sets['total_hold_seconds']} s"
                if en
                else f"утримання {sets['total_hold_seconds']} с"
            )
        if parts:
            lines.append(
                ("Sets: " if en else "Підходи: ") + "; ".join(parts)
            )
    volume_points = (sets or {}).get("volume_points") if isinstance(sets, dict) else None
    if volume_points:
        lines.append("Volume by session:" if en else "Обсяг за тренуваннями:")
        for point in volume_points:
            lines.append(
                f"- {point['date']}: {point['volume_kg']} kg"
                if en
                else f"- {point['date']}: {point['volume_kg']} кг"
            )

    progress = digest.get("top_weight_progress") or []
    if progress:
        lines.append("Strength progress:" if en else "Прогрес сили:")
        for item in progress:
            unit = "kg" if item["measure"] == "reps" else "s"
            if not en:
                unit = "кг" if item["measure"] == "reps" else "с"
            lines.append(
                f"- {item['name']}: {item['first_max']} -> {item['latest_max']} {unit}"
                f" (+{item['delta']})"
            )

    if digest.get("avg_duration_minutes") is not None:
        count = digest.get("duration_sessions_count")
        suffix = (
            f" across {count} sessions" if en else f" за {count} тренуваннями"
        )
        lines.append(
            f"Average duration: {digest['avg_duration_minutes']} min{suffix}"
            if en
            else f"Середня тривалість: {digest['avg_duration_minutes']} хв{suffix}"
        )
    if digest.get("avg_calories") is not None:
        count = digest.get("calories_sessions_count")
        suffix = (
            f" across {count} sessions" if en else f" за {count} тренуваннями"
        )
        lines.append(
            f"Average calories: {digest['avg_calories']} kcal{suffix}"
            if en
            else f"Середні калорії: {digest['avg_calories']} ккал{suffix}"
        )

    body_weight = digest.get("body_weight")
    if isinstance(body_weight, dict) and body_weight.get("entries_count"):
        parts = []
        if body_weight.get("first") is not None:
            parts.append(
                f"first {body_weight['first']} kg"
                if en
                else f"перше {body_weight['first']} кг"
            )
        if body_weight.get("last") is not None:
            parts.append(
                f"last {body_weight['last']} kg"
                if en
                else f"останнє {body_weight['last']} кг"
            )
        if body_weight.get("delta") is not None:
            parts.append(
                f"delta {body_weight['delta']} kg"
                if en
                else f"зміна {body_weight['delta']} кг"
            )
        parts.append(
            f"{body_weight['entries_count']} entries"
            if en
            else f"{body_weight['entries_count']} записів"
        )
        lines.append(
            ("Body weight: " if en else "Вага тіла: ") + "; ".join(parts)
        )
        for point in body_weight.get("points") or []:
            lines.append(
                f"- {point['date']}: {point['body_weight']} kg"
                if en
                else f"- {point['date']}: {point['body_weight']} кг"
            )

    feedback = digest.get("feedback")
    if isinstance(feedback, dict) and (
        feedback.get("rated_count") or feedback.get("discomfort_count")
    ):
        parts = []
        if feedback.get("rated_count") is not None:
            parts.append(
                f"{feedback['rated_count']} rated"
                if en
                else f"оцінено {feedback['rated_count']}"
            )
        if feedback.get("avg_feel_rating") is not None:
            parts.append(
                f"average {feedback['avg_feel_rating']} of 4"
                if en
                else f"середня {feedback['avg_feel_rating']} з 4"
            )
        if feedback.get("discomfort_count") is not None:
            parts.append(
                f"discomfort in {feedback['discomfort_count']} sessions"
                if en
                else f"дискомфорт у {feedback['discomfort_count']} тренуваннях"
            )
        lines.append(
            ("Feedback: " if en else "Самопочуття: ") + "; ".join(parts)
        )
        distribution = feedback.get("distribution")
        if isinstance(distribution, dict) and feedback.get("rated_count"):
            lines.append(
                "Ratings 1..4: "
                + "/".join(str(distribution.get(str(level), 0)) for level in (1, 2, 3, 4))
                if en
                else "Оцінки 1..4: "
                + "/".join(str(distribution.get(str(level), 0)) for level in (1, 2, 3, 4))
            )

    restrictions = digest.get("restrictions_sessions") or []
    if restrictions:
        lines.append("Restriction snapshots:" if en else "Знімки обмежень:")
        for item in restrictions:
            label = item.get("label") or item.get("zone")
            lines.append(
                f"- {label}: {item['sessions_count']} sessions"
                if en
                else f"- {label}: {item['sessions_count']} тренувань"
            )

    if digest.get("unique_exercises_count"):
        lines.append(
            f"Unique exercises: {digest['unique_exercises_count']}"
            if en
            else f"Унікальних вправ: {digest['unique_exercises_count']}"
        )
    if digest.get("compound_share_pct") is not None:
        lines.append(
            f"Compound share of completed exercises: {digest['compound_share_pct']}%"
            if en
            else f"Частка базових серед виконаних вправ: {digest['compound_share_pct']}%"
        )
    if digest.get("avg_same_template_repeats") is not None:
        lines.append(
            "Average repeated exercises between same-template sessions: "
            f"{digest['avg_same_template_repeats']}"
            if en
            else "Середня кількість повторених вправ між тренуваннями одного шаблону: "
            f"{digest['avg_same_template_repeats']}"
        )

    settings_line = _digest_settings_line(digest, lang)
    if settings_line:
        lines.append(settings_line)
    return lines


def build_history_digest_messages(
    digest: dict, lang: str | None = None
) -> list[dict]:
    """The stateless periodic-overview prompt: deterministic stats only.

    Only non-null metrics and non-empty sections reach the model, so it has
    nothing to quote as if a missing value had been measured. The settings
    snapshot is appended as read-only context.
    """
    resolved = _prompt_lang(lang)
    lines = _history_digest_lines(digest, resolved)
    if resolved == "en":
        heading = "Aggregated training statistics for the period:"
    else:
        heading = "Агреговані показники тренувань за період:"
    return [
        {"role": "system", "content": HISTORY_DIGEST_SYSTEM[resolved]},
        {"role": "user", "content": "\n".join([heading, *lines])},
    ]


CATALOG_SEARCH_SYSTEM = {
    "en": (
        "You are an assistant in the GART app. Your only task is to translate "
        "the user's short request into filters for the exercise catalogue. "
        + _output_language_rule("en")
        + " You do NOT choose exercises, do NOT name any exercise and do NOT return "
        "catalogue rows — only criteria. "
        "Criteria fields (all optional, simply omit absent ones): "
        "muscle_group_ids — list of muscle group ids only from the list below; "
        "include_equipment and exclude_equipment — lists only from: barbell, dumbbell, "
        "machine, cable, bodyweight; levels — list only from: beginner, intermediate, "
        "expert; exercise_type — one of: compound, isolation; "
        "safe_zones — list of restriction zones only from: shoulder, knee, lower_back, "
        "elbow_wrist — add a zone ONLY if the user explicitly asks for exercises safe "
        "for it, otherwise an empty list; "
        "secondary_muscles — list only from the provided list of secondary muscles; "
        "keywords — 1–8 short words for what the lists do not cover (muscle sub-regions, "
        "technique, e.g. \"rear delt\"): they are searched in names, notes and steps. "
        "If the request is not about the exercise catalogue, return empty criteria and "
        "say so in explanation. The explanation is one short sentence in English. "
        "Return ONLY a JSON object without explanations: "
        '{"criteria": {<field>: <value>}, "explanation": "<sentence in English>"}.'
    ),
    "uk": (
        "Ти — помічник у застосунку GART. Єдине твоє завдання — перекласти "
        "короткий запит користувача у фільтри каталогу вправ. "
        + _output_language_rule("uk")
        + " Ти НЕ обираєш "
        "вправи, НЕ називаєш жодної вправи і НЕ повертаєш позиції каталогу — лише критерії. "
        "Поля критеріїв (усі необов'язкові, відсутні просто пропускай): "
        "muscle_group_ids — список груп м'язів лише з наведеного нижче переліку; "
        "include_equipment та exclude_equipment — списки лише з: barbell, dumbbell, machine, "
        "cable, bodyweight; levels — список лише з: beginner, intermediate, expert; "
        "exercise_type — одне з: compound, isolation; "
        "safe_zones — список зон обмежень лише з: shoulder, knee, lower_back, elbow_wrist — "
        "додавай зону ЛИШЕ якщо користувач прямо просить безпечні для неї вправи, інакше "
        "порожній список; "
        "secondary_muscles — список лише з наведеного переліку додаткових м'язів; "
        "keywords — 1–8 коротких слів для того, чого немає в переліках (підрозділи м'язів, "
        "техніка, наприклад «задня дельта»): вони шукаються в назвах, нотатках і кроках. "
        "Якщо запит не стосується каталогу вправ, поверни порожні критерії й скажи це "
        "в explanation. Пояснення — одне коротке речення українською. "
        "Поверни ЛИШЕ JSON-об'єкт без пояснень: "
        '{"criteria": {<поле>: <значення>}, "explanation": "<речення українською>"}.'
    ),
}


def build_catalog_search_messages(
    groups: Sequence[dict],
    request: str,
    lang: str | None = None,
) -> list[dict]:
    """The stateless intent-translation prompt: enums and slugs, never a catalog.

    The model is given the real controlled vocabularies and nothing else — no
    exercise rows, no ids — so there is nothing for it to invent a name from.
    """
    resolved = _prompt_lang(lang)
    if resolved == "en":
        lines = [
            "Muscle groups (id: name):",
            _group_lines(groups, resolved),
            "",
            "Equipment (equipment): " + ", ".join(EQUIPMENT_VALUES),
            "Level (level): beginner, intermediate, expert",
            "Type (type): compound, isolation",
            "Restriction zones (safe_zones): " + _zone_list_with_labels(resolved),
            "Secondary muscles (secondary_muscles): " + ", ".join(SECONDARY_MUSCLE_SLUGS),
            "",
            f"User request: {request}",
        ]
    else:
        lines = [
            "Групи м'язів (id: назва):",
            _group_lines(groups, resolved),
            "",
            "Обладнання (equipment): " + ", ".join(EQUIPMENT_VALUES),
            "Рівень (level): beginner, intermediate, expert",
            "Тип (type): compound, isolation",
            "Зони обмежень (safe_zones): " + _zone_list_with_labels(resolved),
            "Додаткові м'язи (secondary_muscles): " + ", ".join(SECONDARY_MUSCLE_SLUGS),
            "",
            f"Запит користувача: {request}",
        ]
    return [
        {"role": "system", "content": CATALOG_SEARCH_SYSTEM[resolved]},
        {"role": "user", "content": "\n".join(lines)},
    ]


def parse_catalog_search_output(content: str) -> dict:
    """Parse `{criteria, explanation}` strictly; any deviation raises.

    Only the shape is checked here: `catalog_search.validate_criteria` owns the
    clamping of every field, exactly as `validate_overrides` does for steering.
    """
    body = _strip_fence(content)
    try:
        data: Any = json.loads(body)
    except (TypeError, ValueError) as exc:
        raise AiOutputError("AI повернув не-JSON відповідь") from exc
    if not isinstance(data, dict):
        raise AiOutputError("AI повернув JSON не у формі об'єкта")
    criteria = data.get("criteria")
    if not isinstance(criteria, dict):
        raise AiOutputError("AI не повернув об'єкт критеріїв пошуку")
    explanation = data.get("explanation")
    if not isinstance(explanation, str) or not explanation.strip():
        raise AiOutputError("AI не повернув пояснення пошуку")
    return {"criteria": dict(criteria), "explanation": explanation.strip()}


def catalog_search_answer(
    config: AiConfig,
    messages: Sequence[dict],
    *,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    """One criteria parse plus at most one retry on malformed output."""
    return _structured_answer(
        config, messages, parse_catalog_search_output, transport=transport
    )
