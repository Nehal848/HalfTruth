"""Playwright end-to-end tests for Phase 4 role interfaces."""

import os
import socket
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest
from django.utils import timezone

from apps.game import projector
from apps.game.models import GameSession

pytestmark = pytest.mark.e2e


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
def asgi_server(transactional_db):
    """Start a real Daphne ASGI server against the transactional test DB."""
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
        raise RuntimeError("Daphne server did not become ready in time.")

    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def _create_and_start_via_lobby(browser, base_url: str, mode: str = "3P"):
    """Open isolated browser contexts, create/join room, claim roles, ready, and start."""
    contexts = {}
    pages = {}
    ws_frames = {"hacker": [], "analyst": [], "agent": []}
    if mode == "4P":
        ws_frames["coordinator"] = []

    for role in ws_frames:
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        page = ctx.new_page()
        page.on(
            "websocket",
            lambda ws, r=role: ws.on("framereceived", lambda f: ws_frames[r].append(str(f))),
        )
        contexts[role] = ctx
        pages[role] = page

    # Host creates room
    h = pages["hacker"]
    h.goto(f"{base_url}/")
    h.fill("#create-nickname", "Alice")
    h.select_option("#create-mode", mode)
    h.click("button:has-text('Create Room')")
    h.wait_for_url("**/room/**/")
    room_code = h.url.strip("/").split("/")[-1]

    # Teammates join
    for role, name in (("analyst", "Bob"), ("agent", "Carol")):
        p = pages[role]
        p.goto(f"{base_url}/")
        p.fill("#join-code", room_code)
        p.fill("#join-nickname", name)
        p.click("button:has-text('Join Room')")
        p.wait_for_url(f"**/room/{room_code}/")

    if mode == "4P":
        p4 = pages["coordinator"]
        p4.goto(f"{base_url}/")
        p4.fill("#join-code", room_code)
        p4.fill("#join-nickname", "Dave")
        p4.click("button:has-text('Join Room')")
        p4.wait_for_url(f"**/room/{room_code}/")

    # Claim roles and mark ready
    role_titles = {
        "hacker": "Hacker",
        "analyst": "Analyst",
        "agent": "Field Agent",
        "coordinator": "Coordinator",
    }
    for role, page in pages.items():
        card = (
            page.locator("div", has_text=role_titles[role])
            .filter(has=page.locator("button:has-text('Claim')"))
            .first
        )
        card.locator("button:has-text('Claim')").click()
        page.wait_for_timeout(150)
        page.click("button:has-text('Mark Ready')")
        page.wait_for_timeout(150)

    # Host starts mission
    h.click("button:has-text('Start Mission')")
    for page in pages.values():
        page.wait_for_url(f"**/play/{room_code}/")
        page.wait_for_selector("text=Connected")

    return room_code, contexts, pages, ws_frames


def test_e2e_full_3p_win_screenshots_and_no_leaks(asgi_server: str) -> None:
    """Play a full 3P win through real browser UIs, verify no leaks, and capture screenshots."""
    from playwright.sync_api import sync_playwright

    img_dir = Path("docs/img")
    img_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        room_code, contexts, pages, ws_frames = _create_and_start_via_lobby(
            browser, asgi_server, "3P"
        )

        session = GameSession.objects.get(room_code=room_code)
        wire_solution = session.world_state["puzzles"]["wires"]["secrets"]["solution"]
        otp_answer = session.world_state["puzzles"]["otp"]["secrets"]["answer"]
        secrets_map = projector.collect_secret_values(session.world_state)

        # Hacker runs diag and scan via terminal
        h = pages["hacker"]
        h.fill("#hacker-cli-input", "diag")
        h.press("#hacker-cli-input", "Enter")
        h.wait_for_selector("text=[DIAG] Hardware serial acquired")
        h.fill("#hacker-cli-input", "scan")
        h.press("#hacker-cli-input", "Enter")
        h.wait_for_selector("text=[SCAN] Encrypted feed unlocked")
        h.screenshot(path=str(img_dir / "hacker.png"))

        # Analyst views Wires and OTP tabs
        anl = pages["analyst"]
        anl.screenshot(path=str(img_dir / "analyst.png"))

        # Agent cuts correct wire and enters OTP
        agt = pages["agent"]
        agt.screenshot(path=str(img_dir / "agent.png"))
        agt.click(f"#ht-wire-btn-{wire_solution}")
        agt.click("button:has-text('Confirm Cut')")
        agt.wait_for_selector("text=MODULE DISARMED")

        for ch in otp_answer:
            agt.click(f"section button:text-is('{ch}')")
        agt.click("button:has-text('Enter')")

        # End screen appears on all 3 contexts
        for _role, page in pages.items():
            page.wait_for_selector("#ht-end-title:has-text('DEFUSED')")
        h.screenshot(path=str(img_dir / "hud_end.png"))

        # Verify DOM + WS frames never contain other roles' secrets or OTP answer
        for role, page in pages.items():
            dom_html = page.content()
            frames_blob = "\n".join(ws_frames[role])
            for owner, vals in secrets_map.items():
                if owner in (role, "solution"):
                    continue
                if owner == "hacker_header" and role in ("analyst", "hacker"):
                    continue
                for v in vals:
                    assert v not in dom_html
                    assert v not in frames_blob
            assert otp_answer not in dom_html
            assert otp_answer not in frames_blob

        for ctx in contexts.values():
            ctx.close()
        browser.close()


def test_e2e_strikes_refresh_and_offline_recovery(asgi_server: str) -> None:
    """Verify wrong cut strike, mid-game refresh, offline reconnect, and 3-strike LOSS."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        room_code, contexts, pages, _ = _create_and_start_via_lobby(browser, asgi_server, "3P")
        session = GameSession.objects.get(room_code=room_code)
        wire_sol = session.world_state["puzzles"]["wires"]["secrets"]["solution"]
        wrong_wires = [
            w["id"]
            for w in session.world_state["puzzles"]["wires"]["hidden"]["agent"]["wires"]
            if w["id"] != wire_sol
        ]

        # Wrong cut causes strike on all 3 HUDs
        agt = pages["agent"]
        agt.click(f"#ht-wire-btn-{wrong_wires[0]}")
        agt.click("button:has-text('Confirm Cut')")
        for page in pages.values():
            page.wait_for_selector("[aria-label='Strikes: 1 of 3']")

        # Refresh hacker mid-game -> state & clock restore
        h = pages["hacker"]
        h.reload()
        h.wait_for_selector("text=Connected")
        h.wait_for_selector("[aria-label='Strikes: 1 of 3']")

        # Offline -> reconnect banner -> back online
        contexts["analyst"].set_offline(True)
        pages["analyst"].wait_for_selector("text=Reconnecting")
        contexts["analyst"].set_offline(False)
        pages["analyst"].wait_for_selector("text=Connected")

        # Two more wrong cuts -> LOST on all 3
        agt.click(f"#ht-wire-btn-{wrong_wires[1]}")
        agt.click("button:has-text('Confirm Cut')")
        agt.wait_for_selector("[aria-label='Strikes: 2 of 3']")
        agt.click(f"#ht-wire-btn-{wrong_wires[2]}")
        agt.click("button:has-text('Confirm Cut')")

        for page in pages.values():
            page.wait_for_selector("#ht-end-title:has-text('BOOM')")

        for ctx in contexts.values():
            ctx.close()
        browser.close()


def test_e2e_4p_full_flow_override_refresh_and_judge(asgi_server: str) -> None:
    """5-context E2E: Coordinator controls, auth chain, override, refresh, judge, no leaks."""
    from playwright.sync_api import sync_playwright

    img_dir = Path("docs/img")
    img_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        room_code, contexts, pages, ws_frames = _create_and_start_via_lobby(
            browser, asgi_server, "4P"
        )
        session = GameSession.objects.get(room_code=room_code)
        t = session.world_state["secrets"]["env_thresholds"]
        auth_code = session.world_state["secrets"]["auth_code"]
        wire_sol = session.world_state["puzzles"]["wires"]["secrets"]["solution"]
        otp_answer = session.world_state["puzzles"]["otp"]["secrets"]["answer"]
        secrets_map = projector.collect_secret_values(session.world_state)

        # Open anonymous judge dashboard
        spec_ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        spec_page = spec_ctx.new_page()
        spec_page.goto(f"{asgi_server}/spectate/{room_code}/?token={session.judge_token}")
        spec_page.wait_for_selector("text=HALFTRUTH // JUDGE")
        spec_page.wait_for_selector(f"text=Auth Code: {auth_code}")

        # Analyst views Ops Manual tab
        anl = pages["analyst"]
        anl.click("button[role='tab']:has-text('Ops Manual')")
        anl.wait_for_selector(f"text=>= {t['auth_reveal_vault']}%")

        coord = pages["coordinator"]
        coord.wait_for_selector("text=Coordinator Console")
        coord.wait_for_selector("text=Locked — needs more Vault power")

        # Open Vent 1 and Vent 2 -> verify cooldown label
        coord.click("#ht-vent-btn-1")
        coord.wait_for_selector("#ht-vent-btn-1:has-text('OPEN')")
        coord.click("#ht-vent-btn-2")
        coord.wait_for_selector("text=Open: 2/2")

        # Hold Dead-Man Override button for > 2s -> time extended & disabled afterward
        ovr = coord.locator("#ht-override-btn")
        box = ovr.bounding_box()
        assert box is not None
        coord.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        coord.mouse.down()
        coord.wait_for_timeout(2250)
        coord.mouse.up()
        coord.wait_for_selector("#ht-override-btn:has-text('Override Used')")

        # Boost Vault via Coordinator power preset so auth code unlocks
        target_comms_for_auth = 100 - int(t["auth_reveal_vault"])
        coord.click(f"button:text-is('{target_comms_for_auth}/{t['auth_reveal_vault']}')")
        coord.wait_for_selector(f"#ht-coord-auth-code:has-text('{auth_code}')")
        coord.screenshot(path=str(img_dir / "coordinator.png"))
        spec_page.wait_for_selector(f"text=AUTH {auth_code}")
        spec_page.screenshot(path=str(img_dir / "judge_coordinator.png"))

        # Hacker tries diag when comms is low -> rejected; Coordinator restores comms -> works
        h = pages["hacker"]
        h.fill("#hacker-cli-input", "diag")
        h.press("#hacker-cli-input", "Enter")
        h.wait_for_selector("text=Comms offline")

        restored_comms = int(t["hacker_terminal_comms"])
        coord.click(f"button:text-is('{restored_comms}/{100 - restored_comms}')")
        h.wait_for_selector("#ht-hacker-signal:has-text('SIGNAL: ONLINE')")

        # Refresh Coordinator mid-game -> power split & vent states restore cleanly
        coord.reload()
        coord.wait_for_selector("text=Coordinator Console")
        coord.wait_for_selector("text=Open: 2/2")
        coord.wait_for_selector("#ht-override-btn:has-text('Override Used')")

        h.fill("#hacker-cli-input", "diag")
        h.press("#hacker-cli-input", "Enter")
        h.wait_for_selector("text=[DIAG] Hardware serial acquired")
        h.fill("#hacker-cli-input", "scan")
        h.press("#hacker-cli-input", "Enter")
        h.wait_for_selector("text=[SCAN] Encrypted feed unlocked")

        # Agent disarms wires, submits 3-digit Auth Code, then OTP -> all WON
        agt = pages["agent"]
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

        for page in pages.values():
            page.wait_for_selector("#ht-end-title:has-text('DEFUSED')")
        spec_page.wait_for_selector("text=WON")

        # Verify zero leaks on Hacker / Analyst / Agent WS frames
        for role in ("hacker", "analyst", "agent"):
            joined = "\n".join(ws_frames[role])
            assert auth_code not in joined
            assert '"rate_per_s"' not in joined
            for val in secrets_map["solution"]:
                if len(val) >= 4:
                    assert val not in joined

        spec_ctx.close()
        for ctx in contexts.values():
            ctx.close()
        browser.close()


def test_e2e_4p_idle_coordinator_overheat_lockout_and_loss(asgi_server: str) -> None:
    """Idle Coordinator in 4P triggers overheat banner, Hacker/Agent lockout overlays, and LOST."""
    from playwright.sync_api import sync_playwright

    env = os.environ.copy()
    env.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    sup_proc = subprocess.Popen(
        [sys.executable, "manage.py", "run_supervisor", "--interval-ms", "100"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            room_code, contexts, pages, _ = _create_and_start_via_lobby(browser, asgi_server, "4P")

            # Fast-forward reactor heat to 99 (strike 1 -> lockout) via DB just like timeout E2E
            now_dt = timezone.now()
            now_ms = int(now_dt.timestamp() * 1000)
            sess = GameSession.objects.get(room_code=room_code)
            ws = dict(sess.world_state)
            ws["environment"]["heat"] = {"value": 99.0, "at_ms": now_ms}
            GameSession.objects.filter(room_code=room_code).update(
                world_state=ws,
                env_next_at=now_dt + timedelta(seconds=1),
            )
            pages["hacker"].wait_for_selector("text=SYSTEM LOCKED", timeout=15000)
            pages["agent"].wait_for_selector("text=SYSTEM LOCKED", timeout=15000)

            # Fast-forward to terminal 3rd strike overheat -> LOST on all 4 screens
            now_dt2 = timezone.now()
            now_ms2 = int(now_dt2.timestamp() * 1000)
            sess.refresh_from_db()
            ws2 = dict(sess.world_state)
            ws2["strikes"] = 2
            ws2["environment"]["heat"] = {"value": 99.0, "at_ms": now_ms2}
            ws2["environment"]["lockout_until_ms"] = None
            GameSession.objects.filter(room_code=room_code).update(
                world_state=ws2,
                env_next_at=now_dt2 + timedelta(seconds=1),
            )
            for page in pages.values():
                page.wait_for_selector("#ht-end-title:has-text('BOOM')", timeout=20000)
            for ctx in contexts.values():
                ctx.close()
            browser.close()
    finally:
        sup_proc.terminate()
        try:
            sup_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            sup_proc.kill()


def test_e2e_supervisor_timeout_and_tab_disconnect_recovery(asgi_server: str) -> None:
    """With supervisor running and no actions, overdue game ends LOST ('Time ran out')."""
    from playwright.sync_api import sync_playwright

    env = os.environ.copy()
    env.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    sup_proc = subprocess.Popen(
        [sys.executable, "manage.py", "run_supervisor", "--interval-ms", "100"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            room_code, contexts, pages, _ = _create_and_start_via_lobby(browser, asgi_server, "3P")

            # Close Analyst tab -> teammates see Disconnected; reopen restores role view
            anl_url = pages["analyst"].url
            pages["analyst"].close()
            pages["hacker"].wait_for_selector("text=Disconnected")
            reopened = contexts["analyst"].new_page()
            reopened.goto(anl_url)
            reopened.wait_for_selector("text=Connected")
            pages["analyst"] = reopened

            # Shorten deadline to 4 seconds from now and wait for supervisor expiry
            target_expiry = timezone.now() + timedelta(seconds=4)
            GameSession.objects.filter(room_code=room_code).update(expires_at=target_expiry)
            for page in pages.values():
                page.evaluate("() => window.Alpine?.store('ht')?._socket?.requestSync()")

            for page in pages.values():
                page.wait_for_selector("#ht-end-title:has-text('BOOM')", timeout=15000)
                page.wait_for_selector("text=Time ran out")

            # Refreshing immediately after end still shows the end screen
            pages["hacker"].reload()
            pages["hacker"].wait_for_selector("#ht-end-title:has-text('BOOM')")

            for ctx in contexts.values():
                ctx.close()
            browser.close()
    finally:
        sup_proc.terminate()
        try:
            sup_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            sup_proc.kill()


def test_e2e_judge_dashboard_live_panes_freeze_and_no_leaks(asgi_server: str) -> None:
    """Anonymous judge views live 4-pane dashboard, freezes updates, sees WIN, zero player leaks."""
    from playwright.sync_api import sync_playwright

    img_dir = Path("docs/img")
    img_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        room_code, contexts, pages, ws_frames = _create_and_start_via_lobby(
            browser, asgi_server, "3P"
        )
        session = GameSession.objects.get(room_code=room_code)
        wire_sol = session.world_state["puzzles"]["wires"]["secrets"]["solution"]
        otp_ans = session.world_state["puzzles"]["otp"]["secrets"]["answer"]
        secrets_map = projector.collect_secret_values(session.world_state)

        # Bad judge token yields 404
        bad_ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        bad_page = bad_ctx.new_page()
        bad_resp = bad_page.goto(f"{asgi_server}/spectate/{room_code}/?token=wrong-token")
        assert bad_resp is not None and bad_resp.status == 404
        bad_ctx.close()

        # Valid anonymous judge dashboard strips ?token= via replaceState
        spec_ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        spec_page = spec_ctx.new_page()
        spec_page.goto(f"{asgi_server}/spectate/{room_code}/?token={session.judge_token}")
        spec_page.wait_for_selector("text=HALFTRUTH // JUDGE")
        spec_page.wait_for_selector(f"text={otp_ans}")
        spec_page.wait_for_selector("text=open")
        assert "token=" not in spec_page.url
        spec_page.screenshot(path=str(img_dir / "spectate_god_view.png"))

        # Freeze judge UI, trigger Hacker diag, verify feed holds until Resume
        spec_page.click("button:has-text('Freeze')")
        h = pages["hacker"]
        h.fill("#hacker-cli-input", "diag")
        h.press("#hacker-cli-input", "Enter")
        h.wait_for_selector("text=[DIAG] Hardware serial acquired")
        spec_page.wait_for_selector("button:has-text('Resume (')")
        spec_page.click("button:has-text('Resume')")
        spec_page.wait_for_selector("text=cmd 'diag'")
        spec_page.screenshot(path=str(img_dir / "spectate_live.png"))

        # Agent disarms Wires and enters OTP -> both players and judge see WON
        agt = pages["agent"]
        agt.click(f"#ht-wire-btn-{wire_sol}")
        agt.click("button:has-text('Confirm Cut')")
        agt.wait_for_selector("text=MODULE DISARMED")

        for ch in otp_ans:
            agt.click(f"section button:text-is('{ch}')")
        agt.click("button:has-text('Enter')")

        spec_page.wait_for_selector("text=Match WON")
        spec_page.screenshot(path=str(img_dir / "spectate_finished.png"))

        for _role, frames in ws_frames.items():
            joined = "\n".join(frames)
            assert "judge_" not in joined
            assert "answer_key" not in joined
            for secret_val in secrets_map.values():
                assert str(secret_val) not in joined

        spec_ctx.close()
        for ctx in contexts.values():
            ctx.close()
        browser.close()
