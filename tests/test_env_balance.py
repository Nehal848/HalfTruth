"""Phase 7 Step 9 balance simulation suite (300 seeds x 3 difficulties x 3 bots)."""

import pytest
from django.conf import settings

from apps.game.management.commands.balance_report import run_balance_suite


@pytest.mark.slow
def test_4p_environment_balance_targets() -> None:
    """Assert competent >=95% win / <=0.3 OH / <=70% time, idle >=95% loss, sloppy <=60% win."""
    rows = run_balance_suite(num_seeds=300, base_seed=1000)
    by_key = {(r["difficulty"], r["strategy"]): r for r in rows}

    for difficulty in ("easy", "normal", "hard"):
        comp = by_key[(difficulty, "competent")]
        idle = by_key[(difficulty, "idle")]
        sloppy = by_key[(difficulty, "sloppy")]

        assert comp["win_rate"] >= 0.95, f"{difficulty} competent win_rate={comp['win_rate']}"
        assert comp["avg_overheats"] <= 0.3, f"{difficulty} avg_overheats={comp['avg_overheats']}"
        assert (
            comp["avg_elapsed_ratio"] <= 0.70
        ), f"{difficulty} avg_elapsed_ratio={comp['avg_elapsed_ratio']}"
        assert idle["loss_rate"] >= 0.95, f"{difficulty} idle loss_rate={idle['loss_rate']}"
        assert sloppy["win_rate"] <= 0.60, f"{difficulty} sloppy win_rate={sloppy['win_rate']}"

    # Verify ENV_CONFIG stayed within +-25% of defaults
    for difficulty in ("easy", "normal", "hard"):
        cfg = settings.ENV_CONFIG[difficulty]
        defaults = settings.ENV_DEFAULTS[difficulty]
        for key, default_val in defaults.items():
            assert default_val * 0.75 <= cfg[key] <= default_val * 1.25
