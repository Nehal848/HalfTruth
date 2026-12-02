"""Balance simulation helper and management command across 300 seeds x 3 difficulties."""

from collections import Counter
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.game.bot import simulate_4p_with_bot
from apps.game.generator import generate_valid_state

DIFFICULTIES = ("easy", "normal", "hard")
STRATEGIES = ("competent", "idle", "sloppy")


def evaluate_difficulty_strategy(
    difficulty: str,
    strategy: str,
    *,
    num_seeds: int = 300,
    base_seed: int = 1000,
) -> dict[str, Any]:
    """Simulate `num_seeds` 4P games for one difficulty & coordinator strategy."""
    states = [
        generate_valid_state(base_seed + i, mode="4P", difficulty=difficulty)
        for i in range(num_seeds)
    ]
    return evaluate_states_for_strategy(states, difficulty=difficulty, strategy=strategy)


def evaluate_states_for_strategy(
    states: list[dict[str, Any]],
    *,
    difficulty: str,
    strategy: str,
) -> dict[str, Any]:
    """Run one strategy across an already-generated list of valid 4P states."""
    n = len(states)
    wins = 0
    total_overheats = 0
    total_strikes = 0
    total_elapsed_ratio = 0.0
    total_elapsed_ms = 0
    reason_counts: Counter[str] = Counter()

    for idx, state in enumerate(states):
        _, _, summary = simulate_4p_with_bot(
            state,
            coordinator_strategy=strategy,
            seed=idx,
        )
        if summary["outcome"] == "WON":
            wins += 1
        total_overheats += int(summary["overheats"])
        total_strikes += int(summary["strikes"])
        total_elapsed_ratio += float(summary["elapsed_ratio"])
        total_elapsed_ms += int(summary["elapsed_ms"])
        reason_counts[summary["reason"]] += 1

    duration_s = int(settings.GAME_DURATION_SECONDS["4P"][difficulty])
    return {
        "difficulty": difficulty,
        "strategy": strategy,
        "n": n,
        "wins": wins,
        "win_rate": wins / n if n else 0.0,
        "loss_rate": (n - wins) / n if n else 0.0,
        "avg_overheats": total_overheats / n if n else 0.0,
        "avg_strikes": total_strikes / n if n else 0.0,
        "avg_elapsed_ratio": total_elapsed_ratio / n if n else 0.0,
        "avg_elapsed_s": (total_elapsed_ms / 1000.0) / n if n else 0.0,
        "duration_s": duration_s,
        "reasons": dict(reason_counts),
    }


def run_balance_suite(
    *,
    num_seeds: int = 300,
    base_seed: int = 1000,
) -> list[dict[str, Any]]:
    """Run all three Coordinator strategies across all three difficulties."""
    rows: list[dict[str, Any]] = []
    for difficulty in DIFFICULTIES:
        states = [
            generate_valid_state(base_seed + i, mode="4P", difficulty=difficulty)
            for i in range(num_seeds)
        ]
        for strategy in STRATEGIES:
            rows.append(
                evaluate_states_for_strategy(
                    states,
                    difficulty=difficulty,
                    strategy=strategy,
                )
            )
    return rows


class Command(BaseCommand):
    help = "Run 4P balance simulations (competent, idle, sloppy) across 300 seeds per difficulty."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--seeds", type=int, default=300, help="Seeds per difficulty.")
        parser.add_argument("--base-seed", type=int, default=1000, help="Starting seed.")

    def handle(self, *args: Any, **options: Any) -> None:
        num_seeds: int = options["seeds"]
        base_seed: int = options["base_seed"]
        rows = run_balance_suite(num_seeds=num_seeds, base_seed=base_seed)

        self.stdout.write(f"4P Environment Balance Report (seeds={num_seeds}, base={base_seed})")
        self.stdout.write(
            f"{'Diff':<7} {'Strategy':<10} {'Win%':>7} {'Loss%':>7} {'AvgOH':>7} "
            f"{'AvgTime%':>9} {'Reasons'}"
        )
        for r in rows:
            self.stdout.write(
                f"{r['difficulty']:<7} {r['strategy']:<10} "
                f"{r['win_rate'] * 100:>6.1f}% {r['loss_rate'] * 100:>6.1f}% "
                f"{r['avg_overheats']:>7.3f} {r['avg_elapsed_ratio'] * 100:>8.1f}% "
                f"{r['reasons']}"
            )
