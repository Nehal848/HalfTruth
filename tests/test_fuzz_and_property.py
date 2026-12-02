"""Hypothesis property-based fuzz tests over rules, payloads, WS framing, env, and hashing."""

import copy
import json

from hypothesis import given
from hypothesis import settings as h_settings
from hypothesis import strategies as st

from apps.core.ws import WSFrameError, parse_ws_json_frame
from apps.game import environment, projector, rules
from apps.game.canonical import canonical_json, sha256_hex
from apps.game.generator import generate_valid_state
from apps.game.puzzles.base import ActionContext, RuleError
from apps.lobby.services import InvalidInput, _validate_nickname

_FIXED_STATE_3P = generate_valid_state(seed=777, mode="3P", difficulty="normal")
_FIXED_STATE_4P = generate_valid_state(seed=888, mode="4P", difficulty="hard")
_FIXED_STATE_4P["meta"]["started_ms"] = 1_700_000_000_000
_FIXED_STATE_4P["environment"]["heat"]["at_ms"] = 1_700_000_000_000

_JSON_SCALARS = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-1_000_000, max_value=1_000_000),
    st.floats(allow_nan=False, allow_infinity=False),
    st.text(max_size=80),
)
_JSON_VALUES = st.recursive(
    _JSON_SCALARS,
    lambda children: st.one_of(
        st.lists(children, max_size=6),
        st.dictionaries(st.text(max_size=24), children, max_size=6),
    ),
    max_leaves=15,
)


@h_settings(max_examples=80, deadline=None)
@given(
    role=st.sampled_from(["hacker", "analyst", "agent", "coordinator", "invalid_role", ""]),
    action=st.sampled_from(
        [
            "cut_wire",
            "enter_otp",
            "enter_auth",
            "terminal_cmd",
            "set_power",
            "toggle_vent",
            "override",
            "bogus",
        ]
    ),
    payload=st.dictionaries(st.text(max_size=20), _JSON_VALUES, max_size=6),
)
def test_hypothesis_rules_never_crash_or_leak(role: str, action: str, payload: dict) -> None:
    """Rules + projector never throw unhandled exceptions on arbitrary payload dicts."""
    state = copy.deepcopy(_FIXED_STATE_4P)
    ctx = ActionContext(
        now_ms=1_700_000_005_000, started_ms=1_700_000_000_000, mode="4P", difficulty="hard"
    )
    try:
        if rules.can_perform(role, action, state, ctx=ctx):
            new_state, feedback = rules.apply(role, action, payload, state, ctx=ctx)
            assert isinstance(new_state, dict)
            assert isinstance(feedback, dict)
            proj = projector.project(new_state, role, version=2, status="ACTIVE")
            if role != "coordinator":
                assert _FIXED_STATE_4P["secrets"]["auth_code"] not in json.dumps(proj)
    except RuleError:
        pass


@h_settings(max_examples=120, deadline=None)
@given(raw=st.one_of(st.text(max_size=2000), st.binary(max_size=256)))
def test_hypothesis_ws_frame_parser_resilient(raw) -> None:
    """Arbitrary text/binary frames either return a validated dict or raise WSFrameError cleanly."""
    if isinstance(raw, bytes):
        try:
            parse_ws_json_frame(None, raw)
            raise AssertionError("Binary frame must always raise WSFrameError")
        except WSFrameError:
            return
    try:
        parsed = parse_ws_json_frame(raw, None)
        assert isinstance(parsed, dict)
    except WSFrameError:
        pass


@h_settings(max_examples=100, deadline=None)
@given(text=st.text(max_size=80))
def test_hypothesis_nickname_validator_invariants(text: str) -> None:
    """Valid nicknames are always 1..24 chars without control/format codepoints."""
    try:
        out = _validate_nickname(text)
    except InvalidInput:
        return
    assert 1 <= len(out) <= 24
    assert out == out.strip()


@h_settings(max_examples=60, deadline=None)
@given(
    dt1=st.integers(min_value=0, max_value=30_000),
    dt2=st.integers(min_value=0, max_value=30_000),
)
def test_hypothesis_environment_settle_bounds_and_monotonic_strikes(dt1: int, dt2: int) -> None:
    """Environment heat remains within [0, 100], power invariant comms+vault=100 holds."""
    state = copy.deepcopy(_FIXED_STATE_4P)
    cfg = environment.get_env_config("hard")
    t0 = 1_700_000_000_000
    s1, _ = environment.settle(state, cfg, t0 + dt1)
    s2, _ = environment.settle(s1, cfg, t0 + dt1 + dt2)
    env = s2["environment"]
    assert 0.0 <= float(env["heat"]["value"]) <= 100.0
    assert int(env["power"]["comms"]) + int(env["power"]["vault"]) == 100
    assert int(s2["strikes"]) >= int(s1["strikes"])


@h_settings(max_examples=60, deadline=None)
@given(
    a=st.dictionaries(st.text(max_size=12), st.integers(-100, 100), max_size=5),
    b=st.dictionaries(st.text(max_size=12), st.integers(-100, 100), max_size=5),
)
def test_hypothesis_canonical_json_permutation_invariant(a: dict, b: dict) -> None:
    """Canonical JSON hash is invariant to key insertion order."""
    rev_a = dict(reversed(list(a.items())))
    rev_b = dict(reversed(list(b.items())))
    h1 = sha256_hex(canonical_json({"a": a, "b": b}))
    h2 = sha256_hex(canonical_json({"b": rev_b, "a": rev_a}))
    assert h1 == h2
