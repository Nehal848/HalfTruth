"""Export a self-sufficient forensic replay JSON file for a finished game."""

import json
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from apps.game.models import GameSession
from apps.replay.services import ReplayNotAvailable, ReplayTooLarge, build_export_payload


class Command(BaseCommand):
    """Write a complete self-verifying replay export JSON archive to disk."""

    help = "Export a finished game's replay archive (bundle, raw events, hashes) to JSON."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("room_code", type=str, help="6-character room code to export.")
        parser.add_argument("--out", required=True, type=str, help="Output file path.")

    def handle(self, *args: Any, **options: Any) -> None:
        normalized = str(options["room_code"]).strip().upper()
        out_path = Path(str(options["out"]))

        try:
            session = GameSession.objects.get(room_code=normalized)
        except GameSession.DoesNotExist as exc:
            raise CommandError(f"Room '{normalized}' not found.") from exc

        try:
            payload = build_export_payload(session)
        except (ReplayNotAvailable, ReplayTooLarge) as exc:
            raise CommandError(str(exc)) from exc

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        self.stdout.write(
            f"Exported {normalized} ({len(payload['raw_events'])} events) to {out_path}"
        )
