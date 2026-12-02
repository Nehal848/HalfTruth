"""Verify hash-chain and deterministic replay integrity for finished games."""

import json
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from apps.game.models import GameSession
from apps.replay.engine import verify_replay
from apps.replay.services import FINISHED_STATUSES, load_replay_inputs


class Command(BaseCommand):
    """Run deterministic replay & hash-chain verification for a room code or --all."""

    help = "Verify hash-chain and replay integrity for one room or --all finished rooms."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "room_code",
            nargs="?",
            type=str,
            help="6-character room code to verify.",
        )
        parser.add_argument(
            "--all",
            action="store_true",
            dest="verify_all",
            help="Verify all finished (WON/LOST) sessions.",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            dest="as_json",
            help="Emit JSON output.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        room_code: str | None = options.get("room_code")
        verify_all: bool = options.get("verify_all", False)
        as_json: bool = options.get("as_json", False)

        if not room_code and not verify_all:
            raise CommandError("Specify a room_code or pass --all.")
        if room_code and verify_all:
            raise CommandError("Pass either room_code or --all, not both.")

        if verify_all:
            sessions = list(
                GameSession.objects.filter(status__in=FINISHED_STATUSES).order_by("-ended_at")
            )
        else:
            normalized = room_code.strip().upper()  # type: ignore[union-attr]
            try:
                sessions = [GameSession.objects.get(room_code=normalized)]
            except GameSession.DoesNotExist as exc:
                raise CommandError(f"Room '{normalized}' not found.") from exc

        results: list[dict[str, Any]] = []
        any_failed = False
        for session in sessions:
            initial_state, events, _ = load_replay_inputs(session)
            report = verify_replay(session, events, initial_state)
            entry = {
                "room_code": session.room_code,
                "status": session.status,
                "mode": session.mode,
                "difficulty": session.difficulty,
                **report.to_dict(),
            }
            results.append(entry)
            if not report.is_clean:
                any_failed = True

        if as_json:
            output_obj: Any = results if verify_all else (results[0] if results else {})
            self.stdout.write(json.dumps(output_obj, indent=2))
        else:
            for item in results:
                verdict = (
                    "VERIFIED"
                    if (
                        item["chain"] == "verified"
                        and item["replay"] == "verified"
                        and item["final_state"] == "match"
                    )
                    else "FAILED"
                )
                self.stdout.write(
                    f"{item['room_code']} [{item['mode']}/{item['difficulty']}] -> "
                    f"{verdict} | chain={item['chain']} replay={item['replay']} "
                    f"final_state={item['final_state']} regen={item['regeneration']} "
                    f"events={item['events']} head={item['head_hash'][:12]}..."
                )
                for prob in item["problems"]:
                    self.stdout.write(f"  - [{prob['code']}] {prob['message']}")

        if any_failed:
            raise CommandError("Verification failed for one or more sessions.")
