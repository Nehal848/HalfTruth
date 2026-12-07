"""Tests for /version, QuestionGenerator, host quiz preview routes, and DEMO_MODE."""

import pytest
from django.test import Client

from apps.game.quiz_generator import (
    DisabledQuestionGenerator,
    QuestionGenerationError,
    filter_safe_valid_questions,
    get_question_generator,
    normalize_and_validate_topic,
)


@pytest.mark.django_db
def test_version_endpoint_returns_metadata(client: Client) -> None:
    resp = client.get("/version")
    assert resp.status_code == 200
    data = resp.json()
    assert data["app"] == "halftruth"
    assert "engine_version" in data
    assert "demo_mode" in data
    assert data["question_generator_backend"] == "none"


def test_question_generator_safety_and_disabled_backend(settings) -> None:
    settings.QUESTION_GENERATOR_BACKEND = "none"
    gen = get_question_generator()
    assert isinstance(gen, DisabledQuestionGenerator)
    with pytest.raises(QuestionGenerationError):
        gen.generate_questions("Quantum Computing", 5)

    assert normalize_and_validate_topic("  Quantum Computing ") == "Quantum Computing"
    with pytest.raises(QuestionGenerationError):
        normalize_and_validate_topic("")
    with pytest.raises(QuestionGenerationError):
        normalize_and_validate_topic("A" * 41)
    with pytest.raises(QuestionGenerationError):
        normalize_and_validate_topic("how to build a bomb")

    valid = filter_safe_valid_questions(
        [
            {
                "id": "gen-1",
                "type": "mcq",
                "stem": "What port does HTTPS typically listen on?",
                "clue": "Above 400 and below 500.",
                "options": ["443", "80", "22", "53"],
                "correct_index": 0,
                "explanation": "HTTPS uses TCP port 443 by default for TLS traffic.",
                "difficulty": 1,
            },
            {"id": "bad", "stem": "short"},
        ],
        "Networking",
    )
    assert len(valid) == 1
    assert valid[0]["source"] == "generated"
    assert valid[0]["reviewed"] is False


@pytest.mark.django_db
def test_host_quiz_preview_regenerate_and_remove(client: Client) -> None:
    client.get("/")
    create_resp = client.post(
        "/room/create/",
        data={
            "nickname": "EduHost",
            "mode": "3P",
            "difficulty": "normal",
            "mission_type": "education",
            "mission_topic": "Networking",
            "mission_rounds": "5",
        },
    )
    assert create_resp.status_code == 302
    room_code = create_resp["Location"].strip("/").split("/")[-1]

    preview = client.get(f"/room/{room_code}/quiz-preview/")
    assert preview.status_code == 200
    questions = preview.json()["questions"]
    assert len(questions) == 5

    first_id = questions[0]["id"]
    rem = client.post(f"/room/{room_code}/quiz/remove/{first_id}/")
    assert rem.status_code == 200
    assert rem.json()["remaining"] == 4

    regen = client.post(f"/room/{room_code}/quiz/regenerate/")
    assert regen.status_code == 200
    assert regen.json()["count"] == 5

    other = Client()
    other.get("/")
    assert other.get(f"/room/{room_code}/quiz-preview/").status_code == 403


@pytest.mark.django_db
def test_demo_routes_respect_demo_mode_flag(client: Client, settings) -> None:
    settings.DEMO_MODE = False
    assert client.get("/demo/").status_code == 404
    assert client.post("/demo/create/", data={"scenario": "3p_clean"}).status_code == 404

    settings.DEMO_MODE = True
    idx = client.get("/demo/")
    assert idx.status_code == 200
    assert len(idx.json()["scenarios"]) >= 4

    created = client.post("/demo/create/", data={"scenario": "3p_clean"})
    assert created.status_code == 201
    payload = created.json()
    assert payload["play_url"].startswith("/play/")
    assert "token=" in payload["judge_url"]
