"""Custom topic QuestionGenerator interface, topic safety filter, and caching."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import unicodedata
from abc import ABC, abstractmethod
from typing import Any

from django.conf import settings

from apps.core.ratelimit import check_fixed_window
from apps.game.education_bank import validate_question
from apps.game.presence import get_redis_client

MAX_TOPIC_LEN = 40
MAX_QUESTIONS_PER_REQUEST = 20
GENERATION_CACHE_TTL_SECONDS = 86400
logger = logging.getLogger(__name__)

_ALLOWED_TOPIC_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\s\-_/+&.,:()]{0,39}$")
_HARMFUL_TOPIC_RE = re.compile(
    r"\b(bomb|explosive|weapon|firearm|methamphetamine|fentanyl|suicide|self[\s\-]?harm|"
    r"csam|child\s+sexual|terrorist|ricin|sarin|cyanide)\b",
    re.IGNORECASE,
)


class QuestionGenerationError(Exception):
    """Raised when topic validation, backend configuration, or rate limiting fails."""


def normalize_and_validate_topic(raw_topic: str) -> str:
    """NFKC-normalize and validate a custom topic string against length/character/safety rules."""
    cleaned = unicodedata.normalize("NFKC", str(raw_topic or ""))
    cleaned = "".join(ch for ch in cleaned if unicodedata.category(ch) not in ("Cc", "Cf")).strip()
    if not cleaned:
        raise QuestionGenerationError("Topic cannot be empty.")
    if len(cleaned) > MAX_TOPIC_LEN:
        raise QuestionGenerationError(f"Topic must be at most {MAX_TOPIC_LEN} characters.")
    if not _ALLOWED_TOPIC_RE.match(cleaned):
        raise QuestionGenerationError("Topic contains disallowed characters.")
    if _HARMFUL_TOPIC_RE.search(cleaned):
        raise QuestionGenerationError("Topic violates safety guidelines.")
    return cleaned


def filter_safe_valid_questions(items: list[dict[str, Any]], topic: str) -> list[dict[str, Any]]:
    """Keep only schema-valid, safe questions and mark them as unreviewed generated content."""
    accepted: list[dict[str, Any]] = []
    for raw in items[:MAX_QUESTIONS_PER_REQUEST]:
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        item.setdefault("topic", topic)
        item["source"] = "generated"
        item["reviewed"] = False
        stem = str(item.get("stem") or item.get("q") or "")
        clue = str(item.get("clue") or item.get("c") or "")
        explanation = str(item.get("explanation") or item.get("exp") or "")
        if any(_HARMFUL_TOPIC_RE.search(text) for text in (stem, clue, explanation)):
            continue
        ok, _reason = validate_question(item)
        if ok:
            accepted.append(item)
    return accepted


class QuestionGenerator(ABC):
    """Abstract interface for server-side custom-topic question generation."""

    backend_name: str = "base"

    @abstractmethod
    def generate_questions(self, topic: str, count: int) -> list[dict[str, Any]]:
        """Generate up to `count` validated questions for `topic`."""


class DisabledQuestionGenerator(QuestionGenerator):
    """Default generator when QUESTION_GENERATOR_BACKEND=none."""

    backend_name = "none"

    def generate_questions(self, topic: str, count: int) -> list[dict[str, Any]]:
        raise QuestionGenerationError(
            "Custom topics are not enabled on this server; pick a preset."
        )


def get_question_generator() -> QuestionGenerator:
    """Return the configured QuestionGenerator backend."""
    backend = str(getattr(settings, "QUESTION_GENERATOR_BACKEND", "none") or "none").strip().lower()
    if backend in ("", "none", "disabled"):
        return DisabledQuestionGenerator()
    raise QuestionGenerationError(
        "Custom topics are not enabled on this server; pick a preset."
    )


def generate_custom_topic_questions(
    *,
    raw_topic: str,
    rounds: int,
    host_session_key: str,
    client_ip: str,
) -> list[dict[str, Any]]:
    """Validate topic, enforce host/IP limits, check 24h cache, and invoke generator."""
    topic = normalize_and_validate_topic(raw_topic)
    generator = get_question_generator()
    if isinstance(generator, DisabledQuestionGenerator):
        generator.generate_questions(topic, rounds + 2)

    host_rl = check_fixed_window(
        f"qgen:host:{host_session_key}",
        limit=3,
        window_seconds=3600,
        fail_closed=False,
    )
    if not host_rl.allowed:
        raise QuestionGenerationError("Custom topic generation limit reached for this host.")

    ip_rl = check_fixed_window(
        f"qgen:ip:{client_ip}",
        limit=10,
        window_seconds=3600,
        fail_closed=False,
    )
    if not ip_rl.allowed:
        raise QuestionGenerationError("Custom topic generation limit reached for this network.")

    cache_key = f"ht:qgen:{hashlib.sha256(topic.lower().encode('utf-8')).hexdigest()[:24]}"
    client = None
    try:
        client = get_redis_client()
        cached = client.get(cache_key)
        if cached:
            parsed = json.loads(cached)
            if isinstance(parsed, list) and len(parsed) >= rounds + 2:
                return parsed
    except Exception:
        logger.debug("Question generator cache read failed", exc_info=True)
    finally:
        if client is not None:
            client.close()

    requested = min(MAX_QUESTIONS_PER_REQUEST, rounds + 2)
    raw_items = generator.generate_questions(topic, requested)
    valid = filter_safe_valid_questions(raw_items, topic)
    if len(valid) < rounds + 2:
        raise QuestionGenerationError(
            "Not enough valid questions could be generated for this topic; please pick a preset."
        )

    client = None
    try:
        client = get_redis_client()
        client.set(cache_key, json.dumps(valid), ex=GENERATION_CACHE_TTL_SECONDS)
    except Exception:
        logger.debug("Question generator cache read failed", exc_info=True)
    finally:
        if client is not None:
            client.close()

    return valid
