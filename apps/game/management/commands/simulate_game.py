"""Management command to generate, validate, project, and simulate a 3P/4P game."""

import json
from typing import Any

from django.core.management.base import BaseCommand

from apps.game import projector
from apps.game.bot import play_state_with_bot, simulate_4p_with_bot
from apps.game.generator import generate_valid_state
from apps.game.rules import check_outcome
from apps.game.validator import validate_state


class Command(BaseCommand):
    help = "Simulate puzzle generation, role projections, validation, and bot playthrough."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--seed", type=int, default=42, help="Initial RNG seed.")
        parser.add_argument(
            "--mode",
            choices=("3P", "4P"),
            default="3P",
            help="Game mode (3P or 4P).",
        )
        parser.add_argument(
            "--difficulty",
            choices=("easy", "normal", "hard"),
            default="normal",
            help="Puzzle difficulty.",
        )
        parser.add_argument(
            "--show-solution",
            action="store_true",
            help="Run the projection-only team bot and print actions and final outcome.",
        )
        parser.add_argument(
            "--idle-coordinator",
            action="store_true",
            help="Simulate 4P with an idle Coordinator (demonstrates required loss).",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        seed: int = options["seed"]
        mode: str = options["mode"]
        difficulty: str = options["difficulty"]
        show_solution: bool = options["show_solution"]
        idle_coord: bool = options["idle_coordinator"]

        state = generate_valid_state(seed, mode, difficulty)
        report = validate_state(state)

        self.stdout.write(
            f"Generated state: seed={state['meta']['seed']} "
            f"final_seed={state['meta']['final_seed']} "
            f"attempts={state['meta']['attempts']} "
            f"mode={mode} difficulty={difficulty}"
        )
        self.stdout.write(f"Validator passed={report.passed} checks={report.checks}")

        roles = ["hacker", "analyst", "agent"]
        if mode == "4P":
            roles.append("coordinator")

        for role in roles:
            proj = projector.project(state, role)
            self.stdout.write(f"\n--- Projection: {role} ---")
            self.stdout.write(json.dumps(proj, indent=2))

        if mode == "4P" and (show_solution or idle_coord):
            strategy = "idle" if idle_coord else "competent"
            final_state, timeline, summary = simulate_4p_with_bot(
                state,
                coordinator_strategy=strategy,
            )
            self.stdout.write(f"\n--- 4P Bot Timeline (strategy={strategy}) ---")
            for idx, ev in enumerate(timeline, start=1):
                t_s = round(ev["t_ms"] / 1000.0, 2)
                self.stdout.write(
                    f"{idx}. t={t_s}s [{ev['role']}] {ev.get('type')} "
                    f"details={ev.get('payload', '')} heat={ev.get('heat', '-')}"
                )
            elapsed_s = round(summary["elapsed_ms"] / 1000.0, 1)
            self.stdout.write(
                f"Final outcome: {summary['outcome']} ({summary['reason']}) "
                f"strikes={summary['strikes']}/{final_state['max_strikes']} "
                f"overheats={summary['overheats']} elapsed={elapsed_s}s"
            )
        elif show_solution:
            final_state, history = play_state_with_bot(state)
            self.stdout.write("\n--- Team Bot Solution Sequence ---")
            for idx, step in enumerate(history, start=1):
                self.stdout.write(
                    f"{idx}. [{step['role']}] {step['action']} "
                    f"payload={step['payload']} -> feedback={step['feedback']}"
                )
            self.stdout.write(
                f"Final outcome: {check_outcome(final_state)} "
                f"(strikes={final_state['strikes']}/{final_state['max_strikes']}, "
                f"progress={final_state['progress']})"
            )
