"""Demo presenter and curated demo room creation views (inert when DEMO_MODE=False)."""

from __future__ import annotations

from django.conf import settings
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from apps.game.models import GameSession, PlayerParticipant
from apps.lobby.services import claim_role, create_room, join_room, set_ready, start_game

VETTED_DEMO_SCENARIOS: dict[str, dict[str, object]] = {
    "3p_clean": {
        "label": "3P Classic (First-Time)",
        "mode": "3P",
        "difficulty": "easy",
        "mission_type": "classic",
        "seed": 101,
    },
    "3p_strike": {
        "label": "3P Classic (Normal)",
        "mode": "3P",
        "difficulty": "normal",
        "mission_type": "classic",
        "seed": 202,
    },
    "4p_overheat": {
        "label": "4P Coordinator (Overheat & Recovery)",
        "mode": "4P",
        "difficulty": "normal",
        "mission_type": "classic",
        "seed": 303,
    },
    "education": {
        "label": "Education (Networking · 5 Rounds)",
        "mode": "3P",
        "difficulty": "normal",
        "mission_type": "education",
        "topic": "Networking",
        "rounds": 5,
        "seed": 404,
    },
}


def _require_demo_mode() -> None:
    if not bool(getattr(settings, "DEMO_MODE", False)):
        raise Http404("Demo mode is disabled.")


@require_GET
def demo_index(request: HttpRequest) -> HttpResponse:
    """Presenter hub listing curated demo scenarios (404 when DEMO_MODE=False)."""
    _require_demo_mode()
    return JsonResponse(
        {
            "demo_mode": True,
            "scenarios": [
                {"key": key, **meta} for key, meta in VETTED_DEMO_SCENARIOS.items()
            ],
        }
    )


@require_POST
def demo_create_room(request: HttpRequest) -> JsonResponse:
    """Create a demo room with labelled BOT players and return room/judge URLs."""
    _require_demo_mode()
    scenario_key = request.POST.get("scenario", "3p_clean").strip()
    scenario = VETTED_DEMO_SCENARIOS.get(scenario_key)
    if scenario is None:
        return JsonResponse({"error": "Unknown demo scenario."}, status=400)

    if not request.session.session_key:
        request.session.create()
    host_key = str(request.session.session_key)

    mode = str(scenario["mode"])
    difficulty = str(scenario["difficulty"])
    mission_type = str(scenario["mission_type"])
    mission: dict[str, object] = {"type": mission_type}
    if mission_type == "education":
        mission["topic"] = scenario.get("topic", "Networking")
        mission["rounds"] = scenario.get("rounds", 5)

    roles = ["hacker", "analyst", "agent"] + (["coordinator"] if mode == "4P" else [])

    with transaction.atomic():
        game_session, host_p = create_room(
            host_session_key=host_key,
            nickname="DemoHost",
            mode=mode,
            difficulty=difficulty,
            mission=mission,
        )
        claim_role(game_session, host_key, roles[0])
        set_ready(game_session, host_key, True)

        for idx, role in enumerate(roles[1:], start=1):
            bot_key = f"demo-bot-{game_session.room_code}-{idx}"
            _, _bot_p = join_room(
                room_code=game_session.room_code,
                session_key=bot_key,
                nickname=f"BOT {role.title()}",
            )
            claim_role(game_session, bot_key, role)
            set_ready(game_session, bot_key, True)

        started = start_game(game_session, host_key)
        PlayerParticipant.objects.filter(session=started).update(connected=True)

    return JsonResponse(
        {
            "room_code": started.room_code,
            "scenario": scenario_key,
            "play_url": reverse("play_placeholder", kwargs={"room_code": started.room_code}),
            "judge_url": f"{reverse('spectate_placeholder', kwargs={'room_code': started.room_code})}?token={started.judge_token}",
        },
        status=201,
    )
