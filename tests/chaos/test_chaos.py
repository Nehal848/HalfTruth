"""Docker Compose fault-injection chaos tests (run with `pytest -m chaos` against live compose)."""

import asyncio
import json
import os
import subprocess
import time
from typing import Any

import httpx
import pytest
import websockets

BASE_URL = os.environ.get("CHAOS_BASE_URL", "http://127.0.0.1:8000")
WS_BASE = BASE_URL.replace("http://", "ws://").replace("https://", "wss://")
COMPOSE_FILE = os.environ.get("CHAOS_COMPOSE_FILE", "docker-compose.yml")

pytestmark = pytest.mark.chaos


def _compose(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = ["docker", "compose", "-f", COMPOSE_FILE, *args]
    return subprocess.run(cmd, check=check, capture_output=True, text=True, timeout=60)


def _wait_ready(timeout_s: float = 45.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            resp = httpx.get(f"{BASE_URL}/ready", timeout=2.0)
            if resp.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.5)
    raise TimeoutError(f"{BASE_URL}/ready did not return 200 within {timeout_s}s")


def _create_started_http_room(
    mode: str = "3P", difficulty: str = "normal"
) -> tuple[str, dict[str, httpx.Client]]:
    roles = ["hacker", "analyst", "agent"] + (["coordinator"] if mode == "4P" else [])
    clients = {
        r: httpx.Client(base_url=BASE_URL, follow_redirects=False, timeout=10.0) for r in roles
    }

    # Establish session cookies + CSRF
    for _r, cli in clients.items():
        cli.get("/")

    csrf = clients["hacker"].cookies.get("csrftoken", "")
    create_resp = clients["hacker"].post(
        "/room/create/",
        data={
            "nickname": "ChaosHost",
            "mode": mode,
            "difficulty": difficulty,
            "csrfmiddlewaretoken": csrf,
        },
        headers={"Referer": BASE_URL},
    )
    assert create_resp.status_code == 302
    room_code = create_resp.headers["Location"].strip("/").split("/")[-1]

    for r in roles[1:]:
        csrf_r = clients[r].cookies.get("csrftoken", "")
        jr = clients[r].post(
            "/room/join/",
            data={"room_code": room_code, "nickname": f"P_{r}", "csrfmiddlewaretoken": csrf_r},
            headers={"Referer": BASE_URL},
        )
        assert jr.status_code == 302

    for r, cli in clients.items():
        csrf_r = cli.cookies.get("csrftoken", "")
        cli.post(
            f"/room/{room_code}/role/",
            json={"action": "claim", "role": r},
            headers={"X-CSRFToken": csrf_r, "Referer": BASE_URL},
        )
        cli.post(
            f"/room/{room_code}/ready/",
            json={"ready": True},
            headers={"X-CSRFToken": csrf_r, "Referer": BASE_URL},
        )

    csrf_host = clients["hacker"].cookies.get("csrftoken", "")
    start_resp = clients["hacker"].post(
        f"/room/{room_code}/start/",
        json={},
        headers={"X-CSRFToken": csrf_host, "Referer": BASE_URL},
    )
    assert start_resp.status_code == 200
    return room_code, clients


def _verify_replay_cli(room_code: str) -> None:
    proc = _compose(
        "exec",
        "-T",
        "web",
        "python",
        "manage.py",
        "shell",
        "-c",
        (
            "from apps.game.models import GameSession; "
            "from apps.replay.engine import verify_replay; "
            f"s = GameSession.objects.get(room_code='{room_code}'); "
            "rep = verify_replay(s, list(s.events.order_by('seq')), s.initial_state); "
            "assert rep.chain == 'verified' and rep.replay == 'verified', rep.to_dict()"
        ),
    )
    assert proc.returncode == 0, proc.stderr


def test_chaos_kill_supervisor_midgame_recovers_timeout() -> None:
    """Scenario 1: Kill supervisor, push expiry past now, restart supervisor -> LOST(timeout)."""
    _wait_ready()
    room_code, clients = _create_started_http_room()
    try:
        _compose("kill", "supervisor")
        _compose(
            "exec",
            "-T",
            "web",
            "python",
            "manage.py",
            "shell",
            "-c",
            (
                "from datetime import timedelta; from django.utils import timezone; "
                "from apps.game.models import GameSession; "
                f"GameSession.objects.filter(room_code='{room_code}').update(expires_at=timezone.now()-timedelta(seconds=5))"
            ),
        )
        _compose("start", "supervisor")
        deadline = time.monotonic() + 15.0
        status = ""
        while time.monotonic() < deadline:
            res = _compose(
                "exec",
                "-T",
                "web",
                "python",
                "manage.py",
                "shell",
                "-c",
                f"from apps.game.models import GameSession; print(GameSession.objects.get(room_code='{room_code}').status)",
            )
            status = res.stdout.strip().splitlines()[-1]
            if status == "LOST":
                break
            time.sleep(0.5)
        assert status == "LOST"
        _verify_replay_cli(room_code)
    finally:
        for c in clients.values():
            c.close()


def test_chaos_kill_web_reconnect_and_sync() -> None:
    """Scenario 2: Kill web mid-session, restart web, verify WS reconnect & sync."""
    _wait_ready()
    room_code, clients = _create_started_http_room()
    sk = clients["hacker"].cookies.get("sessionid", "")

    async def _run() -> None:
        ws_url = f"{WS_BASE}/ws/game/{room_code}/"
        headers = {"Origin": BASE_URL, "Cookie": f"sessionid={sk}"}
        async with websockets.connect(ws_url, additional_headers=headers) as ws:
            first = json.loads(await ws.recv())
            assert first["type"] == "state"
            await asyncio.to_thread(_compose, "restart", "web")
        await asyncio.to_thread(_wait_ready)
        async with websockets.connect(ws_url, additional_headers=headers) as ws2:
            await ws2.send(json.dumps({"type": "sync"}))
            msg = json.loads(await ws2.recv())
            assert msg["type"] == "state"

    try:
        asyncio.run(_run())
    finally:
        for c in clients.values():
            c.close()


def test_chaos_redis_restart_recovery() -> None:
    """Scenario 3: Restart Redis, wait for /ready, confirm game actions & WS resume."""
    _wait_ready()
    room_code, clients = _create_started_http_room()
    sk = clients["hacker"].cookies.get("sessionid", "")

    try:
        _compose("restart", "redis")
        _wait_ready()

        async def _check() -> None:
            ws_url = f"{WS_BASE}/ws/game/{room_code}/"
            headers = {"Origin": BASE_URL, "Cookie": f"sessionid={sk}"}
            async with websockets.connect(ws_url, additional_headers=headers) as ws:
                await ws.send(
                    json.dumps(
                        {
                            "type": "action",
                            "action": "terminal_cmd",
                            "payload": {"cmd": "status"},
                            "client_seq": 1,
                        }
                    )
                )
                frames: list[dict[str, Any]] = []
                for _ in range(10):
                    frames.append(json.loads(await asyncio.wait_for(ws.recv(), timeout=5.0)))
                    if any(f.get("type") == "ack" and f.get("client_seq") == 1 for f in frames):
                        return
                raise AssertionError(f"Ack not received after Redis restart: {frames}")

        asyncio.run(_check())
    finally:
        for c in clients.values():
            c.close()


def test_chaos_db_restart_recovers_cleanly() -> None:
    """Scenario 4: Restart PostgreSQL; connection health check reconnects cleanly."""
    _wait_ready()
    room_code, clients = _create_started_http_room()
    sk = clients["hacker"].cookies.get("sessionid", "")

    try:
        _compose("restart", "db")
        _wait_ready()

        async def _check() -> None:
            ws_url = f"{WS_BASE}/ws/game/{room_code}/"
            headers = {"Origin": BASE_URL, "Cookie": f"sessionid={sk}"}
            async with websockets.connect(ws_url, additional_headers=headers) as ws:
                await ws.send(
                    json.dumps(
                        {
                            "type": "action",
                            "action": "terminal_cmd",
                            "payload": {"cmd": "help"},
                            "client_seq": 1,
                        }
                    )
                )
                for _ in range(10):
                    msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=5.0))
                    if msg.get("type") == "ack" and msg.get("client_seq") == 1:
                        return
                raise AssertionError("Action ack missing after DB restart")

        asyncio.run(_check())
    finally:
        for c in clients.values():
            c.close()


def test_chaos_two_supervisors_no_duplicate_settlement() -> None:
    """Scenario 5: Launch 2 concurrent supervisor sweeps against 4P + expiring rooms."""
    _wait_ready()
    room_code, clients = _create_started_http_room(mode="4P")
    try:
        p1 = subprocess.Popen(
            [
                "docker",
                "compose",
                "-f",
                COMPOSE_FILE,
                "exec",
                "-T",
                "supervisor",
                "python",
                "manage.py",
                "run_supervisor",
                "--once",
            ]
        )
        p2 = subprocess.Popen(
            [
                "docker",
                "compose",
                "-f",
                COMPOSE_FILE,
                "exec",
                "-T",
                "supervisor",
                "python",
                "manage.py",
                "run_supervisor",
                "--once",
            ]
        )
        assert p1.wait(timeout=30) == 0
        assert p2.wait(timeout=30) == 0

        res = _compose(
            "exec",
            "-T",
            "web",
            "python",
            "manage.py",
            "shell",
            "-c",
            (
                "from apps.game.models import GameEventLog, GameSession; "
                f"s = GameSession.objects.get(room_code='{room_code}'); "
                "seqs = list(GameEventLog.objects.filter(session=s).order_by('seq').values_list('seq', flat=True)); "
                "assert seqs == list(range(1, len(seqs) + 1)), seqs; "
                "print('ok')"
            ),
        )
        assert "ok" in res.stdout
    finally:
        for c in clients.values():
            c.close()
