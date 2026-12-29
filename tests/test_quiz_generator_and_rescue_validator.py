"""Unit tests for apps/game/quiz_generator.py and apps/game/rescue/validator.py."""

import json
from unittest.mock import patch

import pytest

from apps.game.quiz_generator import (
    DisabledQuestionGenerator,
    QuestionGenerationError,
    QuestionGenerator,
    filter_safe_valid_questions,
    generate_custom_topic_questions,
    get_question_generator,
    normalize_and_validate_topic,
)
from apps.game.rescue.validator import ChallengeValidator, _normalize_edges


def _valid_mcq(stem: str = "What does HTTP 200 indicate?") -> dict:
    return {
        "stem": stem,
        "clue": "Standard success status.",
        "options": ["OK", "Not Found", "Forbidden", "Server Error"],
        "correct_index": 0,
        "explanation": "HTTP 200 means the request succeeded.",
        "difficulty": 1,
        "tags": ["HTTP"],
        "type": "mcq",
    }


class _FakeGenerator(QuestionGenerator):
    backend_name = "fake"

    def __init__(self, items: list[dict]) -> None:
        self._items = items
        self.calls = 0

    def generate_questions(self, topic: str, count: int) -> list[dict]:
        self.calls += 1
        return list(self._items[:count])


def test_normalize_and_validate_topic() -> None:
    assert normalize_and_validate_topic("  HTTP\u200b Basics  ") == "HTTP Basics"
    with pytest.raises(QuestionGenerationError, match="empty"):
        normalize_and_validate_topic("   ")
    with pytest.raises(QuestionGenerationError, match="at most"):
        normalize_and_validate_topic("a" * 41)
    with pytest.raises(QuestionGenerationError, match="disallowed"):
        normalize_and_validate_topic("topic <script>")
    with pytest.raises(QuestionGenerationError, match="safety"):
        normalize_and_validate_topic("how to build a bomb")


def test_filter_safe_valid_questions() -> None:
    items = [
        "not-a-dict",
        _valid_mcq(),
        _valid_mcq("How to make cyanide at home?"),
        {"stem": "bad"},
    ]
    out = filter_safe_valid_questions(items, "Networking")
    assert len(out) == 1
    assert out[0]["topic"] == "Networking"
    assert out[0]["source"] == "generated"
    assert out[0]["reviewed"] is False


def test_get_question_generator_and_custom_topic_flows(settings) -> None:
    settings.QUESTION_GENERATOR_BACKEND = "none"
    gen = get_question_generator()
    assert isinstance(gen, DisabledQuestionGenerator)

    with pytest.raises(QuestionGenerationError, match="not enabled"):
        generate_custom_topic_questions(
            raw_topic="Networking",
            rounds=2,
            host_session_key="hk1",
            client_ip="127.0.0.1",
        )

    settings.QUESTION_GENERATOR_BACKEND = "unknown_backend"
    with pytest.raises(QuestionGenerationError, match="not enabled"):
        get_question_generator()

    # Enabled fake generator: cache miss -> store -> cache hit
    settings.REDIS_URL = "memory://"
    fake = _FakeGenerator([_valid_mcq(f"Question {i}?") for i in range(6)])
    with patch("apps.game.quiz_generator.get_question_generator", return_value=fake):
        first = generate_custom_topic_questions(
            raw_topic="Networking",
            rounds=2,
            host_session_key="hk2",
            client_ip="127.0.0.2",
        )
        assert len(first) == 4
        assert fake.calls == 1

        second = generate_custom_topic_questions(
            raw_topic="Networking",
            rounds=2,
            host_session_key="hk2",
            client_ip="127.0.0.2",
        )
        assert second == json.loads(json.dumps(first))
        assert fake.calls == 1

    # Insufficient valid questions
    sparse = _FakeGenerator([_valid_mcq("Only one?")])
    with patch("apps.game.quiz_generator.get_question_generator", return_value=sparse):
        with pytest.raises(QuestionGenerationError, match="Not enough valid"):
            generate_custom_topic_questions(
                raw_topic="Distributed Systems",
                rounds=3,
                host_session_key="hk3",
                client_ip="127.0.0.3",
            )


def test_question_generator_rate_limits_and_cache_errors(settings) -> None:
    settings.REDIS_URL = "memory://"
    fake = _FakeGenerator([_valid_mcq(f"Database question {i}?") for i in range(5)])

    with (
        patch("apps.game.quiz_generator.get_question_generator", return_value=fake),
        patch("apps.game.quiz_generator.get_redis_client", side_effect=RuntimeError("redis down")),
    ):
        res = generate_custom_topic_questions(
            raw_topic="Databases",
            rounds=2,
            host_session_key="hk4",
            client_ip="127.0.0.4",
        )
        assert len(res) == 4

    with (
        patch("apps.game.quiz_generator.get_question_generator", return_value=fake),
        patch("apps.game.quiz_generator.check_fixed_window") as mock_rl,
    ):
        mock_rl.return_value.allowed = False
        with pytest.raises(QuestionGenerationError, match="host"):
            generate_custom_topic_questions(
                raw_topic="Databases",
                rounds=2,
                host_session_key="hk5",
                client_ip="127.0.0.5",
            )

    with (
        patch("apps.game.quiz_generator.get_question_generator", return_value=fake),
        patch("apps.game.quiz_generator.check_fixed_window") as mock_rl,
    ):
        host_ok = type("R", (), {"allowed": True})()
        ip_no = type("R", (), {"allowed": False})()
        mock_rl.side_effect = [host_ok, ip_no]
        with pytest.raises(QuestionGenerationError, match="network"):
            generate_custom_topic_questions(
                raw_topic="Databases",
                rounds=2,
                host_session_key="hk6",
                client_ip="127.0.0.6",
            )


def test_challenge_validator_all_archetypes_and_edge_cases() -> None:
    # _normalize_edges errors
    with pytest.raises(ValueError, match="list"):
        _normalize_edges("bad")
    with pytest.raises(ValueError, match="pair"):
        _normalize_edges([["a"]])
    with pytest.raises(ValueError, match="distinct"):
        _normalize_edges([["a", "a"]])
    assert _normalize_edges([["b", "a"], ["a", "b"]]) == [("a", "b")]

    # Unknown type
    out = ChallengeValidator.validate_submission({"challenge_type": "mystery"}, {})
    assert out.correct is False
    assert out.reason == "unsupported_type"

    # topology_connect
    topo = {
        "challenge_type": "topology_connect",
        "validation_rules": {
            "expected_edges": [["a", "b"]],
            "expected_assignments": {"a": "gw"},
        },
    }
    assert not ChallengeValidator.validate_submission(topo, {"edges": []}).correct
    assert (
        ChallengeValidator.validate_submission(
            topo, {"edges": [["a", "b"]], "assignments": "bad"}
        ).reason
        == "invalid_payload"
    )
    assert not ChallengeValidator.validate_submission(
        topo, {"edges": [["a", "b"]], "assignments": {"a": "wrong"}}
    ).correct
    assert ChallengeValidator.validate_submission(
        topo, {"edges": [["b", "a"]], "assignments": {"a": "gw"}}
    ).correct

    # evidence_board
    ev = {
        "challenge_type": "evidence_board",
        "validation_rules": {"expected_selected": ["e1", "e2"], "expected_action": "block"},
    }
    assert (
        ChallengeValidator.validate_submission(ev, {"selected_ids": "e1"}).reason
        == "invalid_payload"
    )
    assert not ChallengeValidator.validate_submission(ev, {"selected_ids": ["e1"]}).correct
    assert not ChallengeValidator.validate_submission(
        ev, {"selected_ids": ["e1", "e2"], "action_id": "ignore"}
    ).correct
    assert ChallengeValidator.validate_submission(
        ev, {"selected_ids": ["e2", "e1"], "action_id": "block"}
    ).correct

    # code_repair: reorder_lines
    cr_reorder = {
        "challenge_type": "code_repair",
        "validation_rules": {"repair_mode": "reorder_lines", "expected_order": ["1", "2"]},
    }
    assert not ChallengeValidator.validate_submission(
        cr_reorder, {"line_order": ["2", "1"]}
    ).correct
    assert ChallengeValidator.validate_submission(cr_reorder, {"line_order": ["1", "2"]}).correct

    # code_repair: predict_output
    cr_out = {
        "challenge_type": "code_repair",
        "validation_rules": {
            "repair_mode": "predict_output",
            "expected_output": "42",
            "expected_bug_line": 3,
        },
    }
    assert not ChallengeValidator.validate_submission(cr_out, {"output_text": "0"}).correct
    assert (
        ChallengeValidator.validate_submission(
            cr_out, {"output_text": "42", "bug_line": "x"}
        ).reason
        == "invalid_payload"
    )
    assert not ChallengeValidator.validate_submission(
        cr_out, {"output_text": "42", "bug_line": 1}
    ).correct
    assert ChallengeValidator.validate_submission(
        cr_out, {"output_text": "42", "bug_line": 3}
    ).correct

    # code_repair: fix_and_output
    cr_fix = {
        "challenge_type": "code_repair",
        "validation_rules": {"expected_bug_line": 2, "expected_fix_id": "p1"},
    }
    assert ChallengeValidator.validate_submission(cr_fix, {"bug_line": "bad"}).reason == (
        "invalid_payload"
    )
    assert not ChallengeValidator.validate_submission(cr_fix, {"bug_line": 1}).correct
    assert not ChallengeValidator.validate_submission(
        cr_fix, {"bug_line": 2, "fix_id": "wrong"}
    ).correct
    assert ChallengeValidator.validate_submission(cr_fix, {"bug_line": 2, "fix_id": "p1"}).correct

    # diagram_hotspot
    diag = {
        "challenge_type": "diagram_hotspot",
        "validation_rules": {"expected_mapping": {"s1": "CPU"}},
    }
    assert ChallengeValidator.validate_submission(diag, {"mapping": "bad"}).reason == (
        "invalid_payload"
    )
    assert not ChallengeValidator.validate_submission(diag, {"mapping": {"s1": "RAM"}}).correct
    assert ChallengeValidator.validate_submission(diag, {"mapping": {"s1": "CPU"}}).correct

    # sequence_arrange
    seq = {
        "challenge_type": "sequence_arrange",
        "validation_rules": {"expected_order": ["a", "b"], "expected_cipher": "KEY"},
    }
    assert ChallengeValidator.validate_submission(seq, {"order": "bad"}).reason == (
        "invalid_payload"
    )
    assert not ChallengeValidator.validate_submission(seq, {"order": ["b", "a"]}).correct
    assert not ChallengeValidator.validate_submission(
        seq, {"order": ["a", "b"], "cipher_text": "NO"}
    ).correct
    assert ChallengeValidator.validate_submission(
        seq, {"order": ["a", "b"], "cipher_text": "key"}
    ).correct
