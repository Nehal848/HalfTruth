"""Unit tests for topic JSON skins and Classic puzzle solvability invariance."""

from apps.game import generator, validator
from apps.game.skins_loader import (
    GENERIC_CLASSIC_SKIN,
    PRESET_SKIN_TOPICS,
    get_skin_for_topic,
    load_all_skins,
    validate_skin,
)


def test_all_preset_skins_load_and_validate() -> None:
    """All 5 preset JSON skins exist, load cleanly, and pass schema validation."""
    skins = load_all_skins()
    assert set(skins.keys()) == set(PRESET_SKIN_TOPICS)
    for slug in PRESET_SKIN_TOPICS:
        skin = get_skin_for_topic(slug)
        ok, reason = validate_skin(skin)
        assert ok, f"Skin {slug} failed validation: {reason}"
        assert len(skin["wire_names"]) >= 6
        assert len(skin["header_names"]) >= 8
        assert len(skin["glossary"]) >= 3


def test_custom_topic_uses_generic_classic_skin() -> None:
    """Custom topics fall back cleanly to generic Classic presentation skin."""
    skin = get_skin_for_topic("Quantum Computing")
    assert skin == GENERIC_CLASSIC_SKIN
    ok, reason = validate_skin(skin)
    assert ok, reason


def test_skins_preserve_classic_puzzle_solvability() -> None:
    """Presentation skins never alter Classic Wires or OTP rules, solutions, or validator pass."""
    for slug in PRESET_SKIN_TOPICS:
        skin = get_skin_for_topic(slug)
        world = generator.generate_valid_state(seed=12345, mode="3P", difficulty="normal")
        wires_before = world["puzzles"]["wires"]["secrets"]["solution"]
        otp_before = world["puzzles"]["otp"]["secrets"]["answer"]

        # Applying skin metadata purely to presentation does not touch puzzle secrets or solutions
        world["theme_presentation"] = skin
        assert world["puzzles"]["wires"]["secrets"]["solution"] == wires_before
        assert world["puzzles"]["otp"]["secrets"]["answer"] == otp_before
        report = validator.validate_state(world)
        assert report.passed, f"Validator failed with skin {slug}: {report.reasons}"
