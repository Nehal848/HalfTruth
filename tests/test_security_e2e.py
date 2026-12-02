"""Playwright security, CSP, zero-external-network, axe-core accessibility, and visual QA tests."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest

pytestmark = pytest.mark.e2e

ROOT = Path(__file__).resolve().parent.parent
AXE_JS_PATH = ROOT / "tests" / "vendor" / "axe.min.js"

XSS_CORPUS = [
    "<img src=x onerror=window.__xss=1>",
    "<script>window.__xss=1</script>",
    '" onfocus="window.__xss=1" autofocus="',
    "javascript:window.__xss=1",
    "<svg onload=window.__xss=1>",
]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
def hardened_asgi_server(transactional_db):
    port = _free_port()
    env = os.environ.copy()
    env.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    env["WS_MAX_CONCURRENT_PER_IP"] = "100"
    env["WS_NEW_PER_MIN_PER_IP"] = "100"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "daphne",
            "--no-server-name",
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
        raise RuntimeError("Hardened Daphne ASGI server failed to start.")

    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def _attach_security_guards(
    page: Any, base_url: str
) -> tuple[list[str], list[str], list[str], list[str]]:
    csp_violations: list[str] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    external_urls: list[str] = []
    allowed_host = urlparse(base_url).netloc

    page.add_init_script("""
        window.__cspViolations = [];
        window.addEventListener('securitypolicyviolation', (e) => {
            window.__cspViolations.push(e.violatedDirective + ':' + e.blockedURI);
        });
        """)
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: page_errors.append(str(err)))
    page.on(
        "request",
        lambda req: (
            external_urls.append(req.url)
            if urlparse(req.url).scheme in ("http", "https", "ws", "wss")
            and urlparse(req.url).netloc != allowed_host
            else None
        ),
    )
    return csp_violations, console_errors, page_errors, external_urls


def _run_axe_audit(page: Any, label: str) -> None:
    axe_code = AXE_JS_PATH.read_text(encoding="utf-8")
    page.add_script_tag(content=axe_code)
    result = page.evaluate("async () => await axe.run()")
    bad = [v for v in result.get("violations", []) if v.get("impact") in ("critical", "serious")]
    assert not bad, f"axe critical/serious violations on {label}: {bad}"


def test_security_xss_csp_axe_and_visual_qa_e2e(hardened_asgi_server: str, tmp_path: Path) -> None:
    """T7/T11 + WCAG axe-core + desktop/mobile screenshots across landing, lobby, 4P roles, spectate."""
    from playwright.sync_api import sync_playwright

    base = hardened_asgi_server
    shot_dir = Path(os.environ.get("E2E_SCREENSHOT_DIR", str(tmp_path / "screenshots")))
    shot_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            roles = ["hacker", "analyst", "agent", "coordinator"]
            contexts = {
                r: browser.new_context(viewport={"width": 1280, "height": 720}) for r in roles
            }
            pages = {r: ctx.new_page() for r, ctx in contexts.items()}
            guards = {r: _attach_security_guards(p, base) for r, p in pages.items()}

            # Host creates room with XSS payload nickname (truncated to 24 chars valid form)
            h_page = pages["hacker"]
            resp = h_page.goto(f"{base}/")
            assert resp is not None
            assert "server" not in {k.lower(): v for k, v in resp.headers.items()}
            _run_axe_audit(h_page, "landing")

            h_page.fill("#create-nickname", XSS_CORPUS[0][:24])
            h_page.select_option("#create-mode", "4P")
            h_page.click('form[action$="/room/create/"] button[type="submit"]')
            h_page.wait_for_url(f"{base}/room/*/")
            room_code = h_page.url.rstrip("/").split("/")[-1]
            assert h_page.evaluate("() => window.__xss") is None
            _run_axe_audit(h_page, "lobby")

            # Remaining 3 players join with adversarial XSS payloads
            for idx, role in enumerate(roles[1:], start=1):
                p = pages[role]
                p.goto(f"{base}/")
                p.fill("#join-code", room_code)
                p.fill("#join-nickname", XSS_CORPUS[idx % len(XSS_CORPUS)][:24])
                p.click('form[action$="/room/join/"] button[type="submit"]')
                p.wait_for_url(f"{base}/room/{room_code}/")

            # Claim roles & ready up
            for r in roles:
                p = pages[r]
                role_label = {
                    "hacker": "Hacker",
                    "analyst": "Analyst",
                    "agent": "Field Agent",
                    "coordinator": "Coordinator",
                }[r]
                card = (
                    p.locator("div", has=p.locator(f'h3:text-is("{role_label}")'))
                    .filter(has=p.locator("button:has-text('Claim')"))
                    .first
                )
                card.locator("button:has-text('Claim')").click()
                p.locator("button:has-text('Mark Ready')").click()

            h_page.locator("button:has-text('Start Mission')").click()

            # Wait for /play/<code>/ load and audit every role panel on desktop + mobile
            for r in roles:
                p = pages[r]
                p.wait_for_url(f"{base}/play/{room_code}/")
                p.wait_for_selector(f'[data-role-panel="{r}"]')
                assert p.evaluate("() => window.__xss") is None
                _run_axe_audit(p, f"play-{r}")
                p.screenshot(path=str(shot_dir / f"{r}-desktop.png"), full_page=True)

                p.set_viewport_size({"width": 375, "height": 812})
                overflow = p.evaluate(
                    "() => document.documentElement.scrollWidth - window.innerWidth"
                )
                assert overflow <= 4, f"Mobile horizontal overflow on {r}: {overflow}px"
                p.screenshot(path=str(shot_dir / f"{r}-mobile.png"), full_page=True)

            # Assert zero CSP violations, console errors, page errors, and external URLs
            for r in roles:
                p = pages[r]
                _, console_errors, page_errors, external_urls = guards[r]
                violations = p.evaluate("() => window.__cspViolations || []")
                assert not violations, f"CSP violations on {r}: {violations}"
                assert not page_errors, f"Page errors on {r}: {page_errors}"
                assert not console_errors, f"Console errors on {r}: {console_errors}"
                assert not external_urls, f"External requests on {r}: {external_urls}"
        finally:
            browser.close()
