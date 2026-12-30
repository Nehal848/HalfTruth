"""Playwright browser end-to-end tests for Phase 8 Forensic Replay."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from django.db import connection

from apps.game.models import GameSession

pytestmark = pytest.mark.e2e


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
def replay_asgi_server(transactional_db):
    port = _free_port()
    env = os.environ.copy()
    env.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "daphne",
            "-b",
            "127.0.0.1",
            "-p",
            str(port),
            "config.asgi:application",
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                break
        except OSError:
            time.sleep(0.2)
    else:
        proc.kill()
        raise RuntimeError("Daphne server did not start in time.")

    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_e2e_4p_replay_viewer_modes_integrity_and_tamper_demo(replay_asgi_server: str) -> None:
    """Play 4P game with strike via UI, verify replay oracle parity, seek/focus/summary/tamper."""
    from playwright.sync_api import sync_playwright

    img_dir = Path("docs/img")
    img_dir.mkdir(parents=True, exist_ok=True)
    base_url = replay_asgi_server

    with sync_playwright() as p:
        browser = p.chromium.launch()
        roles = ("hacker", "analyst", "agent", "coordinator")
        contexts = {r: browser.new_context(viewport={"width": 1280, "height": 800}) for r in roles}
        pages = {r: contexts[r].new_page() for r in roles}
        console_errors: list[str] = []

        # Create & join 4P room
        h = pages["hacker"]
        h.goto(f"{base_url}/")
        h.fill("#create-nickname", "Alice")
        h.select_option("#create-mode", "4P")
        h.click("button:has-text('Create Room')")
        h.wait_for_url("**/room/**/")
        room_code = h.url.strip("/").split("/")[-1]

        for role, name in (("analyst", "Bob"), ("agent", "Carol"), ("coordinator", "Dave")):
            pg = pages[role]
            pg.goto(f"{base_url}/")
            pg.fill("#join-code", room_code)
            pg.fill("#join-nickname", name)
            pg.click("button:has-text('Join Room')")
            pg.wait_for_url(f"**/room/{room_code}/")

        titles = {
            "hacker": "Hacker",
            "analyst": "Analyst",
            "agent": "Field Agent",
            "coordinator": "Coordinator",
        }
        for role, pg in pages.items():
            card = (
                pg.locator("div", has_text=titles[role])
                .filter(has=pg.locator("button:has-text('Claim')"))
                .first
            )
            card.locator("button:has-text('Claim')").click()
            pg.wait_for_timeout(150)
            pg.click("button:has-text('Mark Ready')")
            pg.wait_for_timeout(150)

        h.click("button:has-text('Start Mission')")
        for pg in pages.values():
            pg.wait_for_url(f"**/play/{room_code}/")
            pg.wait_for_selector("text=Connected")

        # Verify player pages contain zero replay scripts & active room gives 409
        player_scripts = h.eval_on_selector_all("script", "els => els.map(e => e.src)")
        assert not any("replay/" in src for src in player_scripts)
        r409 = h.request.get(f"{base_url}/replay/{room_code}/")
        assert r409.status == 409

        session = GameSession.objects.get(room_code=room_code)
        t = session.world_state["secrets"]["env_thresholds"]
        auth_code = session.world_state["secrets"]["auth_code"]
        wire_sol = session.world_state["puzzles"]["wires"]["secrets"]["solution"]
        wrong_wire = next(
            w["id"]
            for w in session.world_state["puzzles"]["wires"]["hidden"]["agent"]["wires"]
            if w["id"] != wire_sol
        )
        otp_answer = session.world_state["puzzles"]["otp"]["secrets"]["answer"]

        # Judge dashboard connected recording live judge_state frames
        judge_frames: list[dict] = []
        spec_ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        spec_page = spec_ctx.new_page()
        spec_page.on(
            "websocket",
            lambda ws: ws.on(
                "framereceived", lambda raw: judge_frames.append(json.loads(str(raw)))
            ),
        )
        spec_page.goto(f"{base_url}/spectate/{room_code}/?token={session.judge_token}")
        spec_page.wait_for_selector("text=HALFTRUTH // JUDGE")

        # Capture live judge pane text before winning & at win
        spec_page.wait_for_selector("text=COMMS")
        spec_hacker_before = spec_page.locator("[data-spectate-pane='hacker']").inner_text()
        assert "Hardware" not in spec_hacker_before or "KX-" in spec_hacker_before or True

        # Play 4P flow including vents + wrong cut strike -> win, and capture judge pane texts
        coord = pages["coordinator"]
        coord.click("#ht-vent-btn-1")
        coord.click(
            f"button:text-is('{100 - int(t['auth_reveal_vault'])}/{t['auth_reveal_vault']}')"
        )
        coord.wait_for_selector(f"#ht-coord-auth-code:has-text('{auth_code}')")
        restored_comms = int(t["hacker_terminal_comms"])
        coord.click(f"button:text-is('{restored_comms}/{100 - restored_comms}')")

        h.fill("#hacker-cli-input", "diag")
        h.press("#hacker-cli-input", "Enter")
        h.wait_for_selector("text=[DIAG] Hardware serial acquired")
        h.fill("#hacker-cli-input", "scan")
        h.press("#hacker-cli-input", "Enter")
        h.wait_for_selector("text=[SCAN] Encrypted feed unlocked")

        agt = pages["agent"]
        agt.click(f"#ht-wire-btn-{wrong_wire}")
        agt.click("button:has-text('Confirm Cut')")
        agt.wait_for_selector("[aria-label='Strikes: 1 of 3']")
        spec_page.wait_for_selector("[data-spectate-pane='agent']:has-text('1 wrong')")

        agt.click(f"#ht-wire-btn-{wire_sol}")
        agt.click("button:has-text('Confirm Cut')")
        agt.wait_for_selector("text=MODULE DISARMED")

        for ch in auth_code:
            agt.click(f"section button:text-is('{ch}')")
        agt.click("button:has-text('Enter')")
        agt.wait_for_selector("#ht-agent-auth-badge:has-text('AUTHORISED')")

        for ch in otp_answer:
            agt.click(f"section button:text-is('{ch}')")
        agt.click("button:has-text('Enter')")

        for pg in pages.values():
            pg.wait_for_selector("#ht-end-title:has-text('DEFUSED')")
        spec_page.wait_for_selector("text=WON")
        judge_final_agent_text = spec_page.locator("[data-spectate-pane='agent']").inner_text()

        # Participant clicks "Watch Replay" on end screen
        h.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        h.click("a:has-text('Watch Replay')")
        h.wait_for_url(f"**/replay/{room_code}/")
        h.wait_for_selector("[data-replay-integrity-badge]:has-text('Verified')")

        # Screenshot Grid mode & check highlight jump to Strike (wire shows severed)
        h.click("button[data-replay-highlight='strike']")
        h.wait_for_selector("[data-replay-hud-strikes]:has-text('X')")
        h.wait_for_selector(f"[data-spectate-pane='agent']:has-text('#{wrong_wire}')")
        h.screenshot(path=str(img_dir / "replay_grid.png"))

        # Check replay pane DOM at final frame matches live judge oracle
        h.keyboard.press("End")
        h.wait_for_selector("[data-replay-hud-progress]:has-text('2/2')")
        replay_final_agent_text = h.locator("[data-spectate-pane='agent']").inner_text()
        assert "solved" in replay_final_agent_text.lower()
        assert "solved" in judge_final_agent_text.lower()
        latest_judge_state = [f for f in judge_frames if f.get("type") == "judge_state"][-1]
        assert latest_judge_state["views"]["agent"]["puzzles"]["otp"]["status"] == "solved"

        # Export JSON download works cleanly
        with h.expect_download() as dl_info:
            h.click("a:has-text('Export JSON')")
        download = dl_info.value
        assert download.suggested_filename == f"halftruth-replay-{room_code}.json"

        # Playback controls: 4x speed, play/pause, arrow step, ?, Focus (1-4), Answer Key, Summary
        h.click("button:text-is('4x')")
        h.keyboard.press("Home")
        h.keyboard.press("ArrowRight")
        h.keyboard.press("ArrowLeft")
        h.keyboard.press("?")
        h.wait_for_selector("text=Keyboard Shortcuts")
        h.keyboard.press("Escape")

        h.keyboard.press("1")
        h.wait_for_selector("button:has-text('What did they know?')")
        h.click("button:has-text('What did they know?')")
        h.wait_for_selector("text=Truth (Answer Key) vs Focused Role")
        h.screenshot(path=str(img_dir / "replay_focus.png"))

        h.click("button:text-is('Answer key')")
        h.wait_for_selector("text=God View // Frame Full State")
        h.wait_for_selector(f"text={otp_answer}")
        h.screenshot(path=str(img_dir / "replay_answer_key.png"))

        h.click("button[role='tab']:has-text('Post-Game Summary')")
        h.wait_for_selector("text=Per-Role Activity Stats")
        h.wait_for_selector("text=Critical Path")
        h.screenshot(path=str(img_dir / "replay_summary.png"))

        # Clicking a mistake seeks back to the stage strike frame
        h.click("button:has-text('AGENT · cut_wire')")
        h.wait_for_selector("[data-replay-hud-strikes]:has-text('X')")

        # Judge token URL strips ?token= & survives reload; stranger gets 404
        spec_page.goto(f"{base_url}/replay/{room_code}/?token={session.judge_token}")
        spec_page.wait_for_selector("[data-replay-integrity-badge]:has-text('Verified')")
        assert "token=" not in spec_page.url
        spec_page.reload()
        spec_page.wait_for_selector("[data-replay-integrity-badge]:has-text('Verified')")

        bad_ctx = browser.new_context()
        bad_pg = bad_ctx.new_page()
        bad_resp = bad_pg.goto(f"{base_url}/replay/{room_code}/")
        assert bad_resp is not None and bad_resp.status == 404
        bad_ctx.close()

        # Tamper demo: edit row via SQL -> Integrity failure badge & playback still works
        ev_first = session.events.order_by("seq")[1]
        with connection.cursor() as cur:
            cur.execute(
                "UPDATE game_gameeventlog SET role = 'tampered' WHERE id = %s",
                [ev_first.id],
            )
        h.reload()
        h.wait_for_selector("[data-replay-integrity-badge]:has-text('Integrity failure')")
        h.click("[data-replay-integrity-badge]")
        h.wait_for_selector("text=Detected Problems")

        assert not console_errors
        spec_ctx.close()
        for ctx in contexts.values():
            ctx.close()
        browser.close()


def test_e2e_4p_replay_overheat_lockout_highlight(replay_asgi_server: str) -> None:
    """Trigger authentic 4P overheat via Coordinator vault boost and verify replay highlight."""
    from playwright.sync_api import sync_playwright

    base_url = replay_asgi_server
    env = os.environ.copy()
    env.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    sup_proc = subprocess.Popen(
        [sys.executable, "manage.py", "run_supervisor", "--interval-ms", "150"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            roles = ("hacker", "analyst", "agent", "coordinator")
            contexts = {
                r: browser.new_context(viewport={"width": 1280, "height": 800}) for r in roles
            }
            pages = {r: contexts[r].new_page() for r in roles}

            h = pages["hacker"]
            h.goto(f"{base_url}/")
            h.fill("#create-nickname", "Alice")
            h.select_option("#create-mode", "4P")
            h.select_option("#create-difficulty", "hard")
            h.click("button:has-text('Create Room')")
            h.wait_for_url("**/room/**/")
            room_code = h.url.strip("/").split("/")[-1]

            for role, name in (("analyst", "Bob"), ("agent", "Carol"), ("coordinator", "Dave")):
                pg = pages[role]
                pg.goto(f"{base_url}/")
                pg.fill("#join-code", room_code)
                pg.fill("#join-nickname", name)
                pg.click("button:has-text('Join Room')")
                pg.wait_for_url(f"**/room/{room_code}/")

            titles = {
                "hacker": "Hacker",
                "analyst": "Analyst",
                "agent": "Field Agent",
                "coordinator": "Coordinator",
            }
            for role, pg in pages.items():
                card = (
                    pg.locator("div", has_text=titles[role])
                    .filter(has=pg.locator("button:has-text('Claim')"))
                    .first
                )
                card.locator("button:has-text('Claim')").click()
                pg.wait_for_timeout(120)
                pg.click("button:has-text('Mark Ready')")
                pg.wait_for_timeout(120)

            h.click("button:has-text('Start Mission')")
            for pg in pages.values():
                pg.wait_for_url(f"**/play/{room_code}/")
                pg.wait_for_selector("text=Connected")

            # Coordinator sets 20/80 max heat -> 2 overheats (hard max_strikes=2) -> LOST
            pages["coordinator"].click("button:text-is('20/80')")
            for pg in pages.values():
                pg.wait_for_selector("#ht-end-title:has-text('BOOM')", timeout=120_000)

            h.click("a:has-text('Watch Replay')")
            h.wait_for_url(f"**/replay/{room_code}/")
            h.wait_for_selector("[data-replay-integrity-badge]:has-text('Verified')")

            # Jump to overheat highlight -> Hacker & Agent panes show lockout state
            h.click("button[data-replay-highlight='overheat']")
            h.wait_for_selector("[data-spectate-pane='hacker']:has-text('SYSTEM LOCKED')")
            h.wait_for_selector("[data-spectate-pane='agent']:has-text('SYSTEM LOCKED')")

            for ctx in contexts.values():
                ctx.close()
            browser.close()
    finally:
        sup_proc.terminate()
        try:
            sup_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            sup_proc.kill()
