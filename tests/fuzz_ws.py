"""WebSocket adversarial fuzzer (runnable standalone against live server or via pytest)."""

import argparse
import asyncio
import json
import random
import time
from typing import Any

import websockets


def _build_adversarial_frames(rng: random.Random) -> list[str | bytes]:
    deep_obj: dict[str, Any] = {"x": "leaf"}
    for _ in range(18):
        deep_obj = {"n": deep_obj}

    wide_obj = {f"k{i}": i for i in range(60)}
    long_str = {
        "type": "action",
        "action": "terminal_cmd",
        "payload": {"cmd": "A" * 1500},
        "client_seq": 1,
    }

    cases: list[str | bytes] = [
        b"\x00\xff\xfe\xfd",
        "{not json",
        "[]",
        "null",
        "12345",
        json.dumps(deep_obj),
        json.dumps(wide_obj),
        json.dumps(long_str),
        json.dumps(
            {"type": "action", "action": "cut_wire", "payload": {"wire_id": None}, "client_seq": -5}
        ),
        json.dumps(
            {
                "type": "action",
                "action": "__proto__",
                "payload": {"__class__": "x"},
                "client_seq": 999999999999,
            }
        ),
        json.dumps({"type": "unknown", "nested": {"z": rng.randint(0, 99999)}}),
        "{" * 20000,
    ]
    return cases


async def fuzz_endpoint(
    ws_url: str, *, origin: str, cookie: str = "", duration_s: float = 5.0
) -> int:
    rng = random.Random(2026)  # noqa: S311
    headers = {"Origin": origin}
    if cookie:
        headers["Cookie"] = cookie

    frames_sent = 0
    stop_at = time.monotonic() + duration_s
    while time.monotonic() < stop_at:
        try:
            async with websockets.connect(ws_url, additional_headers=headers) as ws:
                for frame in _build_adversarial_frames(rng):
                    if time.monotonic() >= stop_at:
                        break
                    await ws.send(frame)
                    frames_sent += 1
                    try:
                        await asyncio.wait_for(ws.recv(), timeout=0.25)
                    except (TimeoutError, websockets.exceptions.ConnectionClosed):
                        break
        except websockets.exceptions.WebSocketException:
            await asyncio.sleep(0.05)
    return frames_sent


def main() -> int:
    parser = argparse.ArgumentParser(description="HalfTruth adversarial WebSocket fuzzer")
    parser.add_argument("--url", required=True, help="Target ws://... endpoint")
    parser.add_argument("--origin", default="http://127.0.0.1:8000")
    parser.add_argument("--cookie", default="")
    parser.add_argument("--duration", type=float, default=60.0)
    args = parser.parse_args()
    sent = asyncio.run(
        fuzz_endpoint(args.url, origin=args.origin, cookie=args.cookie, duration_s=args.duration)
    )
    print(json.dumps({"frames_sent": sent, "status": "ok"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
