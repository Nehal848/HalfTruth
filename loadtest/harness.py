"""Async load test harness driving real HTTP + WebSocket HalfTruth 4P sessions."""

import argparse
import asyncio
import json
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import websockets

from loadtest.report import (
    detect_hardware_info,
    evaluate_slos,
    load_baseline,
    percentile_summary,
    render_html_report,
)


@dataclass
class LoadStats:
    ack_ms: list[float] = field(default_factory=list)
    broadcast_ms: list[float] = field(default_factory=list)
    http_landing_ms: list[float] = field(default_factory=list)
    http_lobby_ms: list[float] = field(default_factory=list)
    http_replay_ms: list[float] = field(default_factory=list)
    http_errors: int = 0
    ws_errors: int = 0
    rooms_created: int = 0


def _ws_url(base_url: str, path: str) -> str:
    ws_base = base_url.rstrip("/").replace("https://", "wss://").replace("http://", "ws://")
    return f"{ws_base}{path}"


async def _setup_room(
    client_factory: Any,
    base_url: str,
    mode: str,
    stats: LoadStats,
) -> tuple[str, dict[str, str], str]:
    roles = ["hacker", "analyst", "agent"] + (["coordinator"] if mode == "4P" else [])
    cookies: dict[str, str] = {}

    async def _timed_get(cli: httpx.AsyncClient, path: str, bucket: list[float]) -> httpx.Response:
        t0 = time.perf_counter()
        resp = await cli.get(path)
        bucket.append((time.perf_counter() - t0) * 1000.0)
        return resp

    clients = {r: client_factory() for r in roles}
    try:
        for cli in clients.values():
            r = await _timed_get(cli, "/", stats.http_landing_ms)
            if r.status_code >= 500:
                stats.http_errors += 1

        host_cli = clients["hacker"]
        host_csrf = host_cli.cookies.get("csrftoken", "")
        cr = await host_cli.post(
            "/room/create/",
            data={
                "nickname": f"LoadH_{secrets.token_hex(2)}",
                "mode": mode,
                "difficulty": "normal",
                "csrfmiddlewaretoken": host_csrf,
            },
            headers={"Referer": base_url},
        )
        if cr.status_code != 302:
            stats.http_errors += 1
            raise RuntimeError(f"room_create failed: {cr.status_code}")

        room_code = cr.headers["Location"].strip("/").split("/")[-1]
        for r in roles[1:]:
            cli = clients[r]
            csrf_r = cli.cookies.get("csrftoken", "")
            jr = await cli.post(
                "/room/join/",
                data={
                    "room_code": room_code,
                    "nickname": f"Load_{r}",
                    "csrfmiddlewaretoken": csrf_r,
                },
                headers={"Referer": base_url},
            )
            if jr.status_code != 302:
                stats.http_errors += 1

        for r, cli in clients.items():
            csrf_r = cli.cookies.get("csrftoken", "")
            await cli.post(
                f"/room/{room_code}/role/",
                json={"action": "claim", "role": r},
                headers={"X-CSRFToken": csrf_r, "Referer": base_url},
            )
            await cli.post(
                f"/room/{room_code}/ready/",
                json={"ready": True},
                headers={"X-CSRFToken": csrf_r, "Referer": base_url},
            )
            lr = await _timed_get(cli, f"/room/{room_code}/snapshot/", stats.http_lobby_ms)
            if lr.status_code >= 500:
                stats.http_errors += 1

        judge_resp = await host_cli.get(f"/room/{room_code}/judge-link/")
        judge_url = judge_resp.json().get("judge_url", "") if judge_resp.status_code == 200 else ""

        start_csrf = host_cli.cookies.get("csrftoken", "")
        sr = await host_cli.post(
            f"/room/{room_code}/start/",
            json={},
            headers={"X-CSRFToken": start_csrf, "Referer": base_url},
        )
        if sr.status_code != 200:
            stats.http_errors += 1
            raise RuntimeError(f"start failed: {sr.status_code}")

        for r, cli in clients.items():
            cookies[r] = cli.cookies.get("sessionid", "")
        stats.rooms_created += 1
        return room_code, cookies, judge_url
    finally:
        await asyncio.gather(*(cli.aclose() for cli in clients.values()), return_exceptions=True)


async def _drive_room(
    base_url: str,
    mode: str,
    duration_s: float,
    actions_per_sec: float,
    spectators_per_room: int,
    stats: LoadStats,
) -> None:
    def _cli() -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=base_url, follow_redirects=False, timeout=15.0)

    room_code, cookies, judge_url = await _setup_room(_cli, base_url, mode, stats)
    stop_at = time.monotonic() + duration_s
    pending_actions: dict[int, float] = {}
    bcast_targets: dict[int, float] = {}
    seq = 1

    async def _player_loop(role: str, sk: str) -> None:
        nonlocal seq
        headers = {"Origin": base_url.rstrip("/"), "Cookie": f"sessionid={sk}"}
        url = _ws_url(base_url, f"/ws/game/{room_code}/")
        try:
            async with websockets.connect(url, additional_headers=headers) as ws:
                last_action_at = 0.0
                interval = (
                    (1.0 / actions_per_sec) if role == "hacker" and actions_per_sec > 0 else 5.0
                )
                while time.monotonic() < stop_at:
                    now = time.monotonic()
                    if role == "hacker" and (now - last_action_at) >= interval:
                        s_id = seq
                        seq += 1
                        pending_actions[s_id] = time.perf_counter()
                        last_action_at = now
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "action",
                                    "action": "terminal_cmd",
                                    "payload": {"cmd": "status"},
                                    "client_seq": s_id,
                                }
                            )
                        )
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=0.5)
                    except TimeoutError:
                        continue
                    msg = json.loads(raw)
                    mtype = msg.get("type")
                    if mtype == "ack" and msg.get("client_seq") in pending_actions:
                        t_sent = pending_actions.pop(msg["client_seq"])
                        stats.ack_ms.append((time.perf_counter() - t_sent) * 1000.0)
                        bcast_targets[int(msg.get("version", 0))] = t_sent
                    elif mtype == "state":
                        ver = int(msg.get("version", 0))
                        if ver in bcast_targets and role != "hacker":
                            t_origin = bcast_targets.get(ver)
                            if t_origin is not None:
                                stats.broadcast_ms.append((time.perf_counter() - t_origin) * 1000.0)
                    elif mtype == "error" and msg.get("code") == "internal":
                        stats.ws_errors += 1
        except Exception:
            stats.ws_errors += 1

    async def _spectator_loop(idx: int) -> None:
        _ = idx
        if not judge_url or "?token=" not in judge_url:
            return
        tok = judge_url.split("?token=", 1)[1]
        headers = {"Origin": base_url.rstrip("/")}
        url = _ws_url(base_url, f"/ws/spectate/{room_code}/?token={tok}")
        try:
            async with websockets.connect(url, additional_headers=headers) as ws:
                while time.monotonic() < stop_at:
                    try:
                        await asyncio.wait_for(ws.recv(), timeout=1.0)
                    except TimeoutError:
                        continue
        except Exception:
            stats.ws_errors += 1

    tasks = [_player_loop(r, sk) for r, sk in cookies.items()]
    for s_idx in range(spectators_per_room):
        tasks.append(_spectator_loop(s_idx))
    await asyncio.gather(*tasks, return_exceptions=True)


async def run_load_test(args: argparse.Namespace) -> dict[str, Any]:
    stats = LoadStats()
    await asyncio.gather(
        *(
            _drive_room(
                args.base_url,
                args.mode,
                args.duration,
                args.actions_per_sec,
                args.spectators_per_room,
                stats,
            )
            for _ in range(args.rooms)
        )
    )
    summary = {
        "base_url": args.base_url,
        "rooms": args.rooms,
        "mode": args.mode,
        "duration_s": args.duration,
        "rooms_created": stats.rooms_created,
        "hardware": detect_hardware_info(),
        "errors": {
            "http": stats.http_errors,
            "ws": stats.ws_errors,
        },
        "latencies_ms": {
            "ack": percentile_summary(stats.ack_ms),
            "broadcast": percentile_summary(stats.broadcast_ms),
            "http_landing": percentile_summary(stats.http_landing_ms),
            "http_lobby": percentile_summary(stats.http_lobby_ms),
            "http_replay": percentile_summary(stats.http_replay_ms),
        },
    }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="HalfTruth load test runner")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--rooms", type=int, default=40)
    parser.add_argument("--mode", choices=["3P", "4P"], default="4P")
    parser.add_argument("--duration", type=float, default=180.0)
    parser.add_argument("--actions-per-sec", type=float, default=1.0)
    parser.add_argument("--spectators-per-room", type=int, default=1)
    parser.add_argument("--baseline", default="loadtest/baseline.json")
    parser.add_argument("--json-out", default="")
    parser.add_argument("--html-out", default="")
    parser.add_argument("--enforce-slo", action="store_true")
    args = parser.parse_args()

    summary = asyncio.run(run_load_test(args))
    baseline = load_baseline(Path(args.baseline))
    failures = evaluate_slos(summary, baseline)
    summary["slo_failures"] = failures

    rendered_json = json.dumps(summary, indent=2)
    print(rendered_json)

    if args.json_out:
        Path(args.json_out).write_text(rendered_json, encoding="utf-8")
    if args.html_out:
        Path(args.html_out).write_text(render_html_report(summary, baseline), encoding="utf-8")

    if args.enforce_slo and failures:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
