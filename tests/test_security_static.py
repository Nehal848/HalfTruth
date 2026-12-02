"""Offline security static audits, CSP middleware checks, Origin gate, and WS frame bounds."""

import asyncio
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest
from django.http import HttpResponse
from django.test import RequestFactory

from apps.core.middleware import RequestCorrelationMiddleware, SecurityHeadersAndCSPMiddleware
from apps.core.ws import WSFrameError, parse_ws_json_frame
from apps.lobby.services import InvalidInput, _validate_nickname
from config.asgi import ServerHeaderStripperMiddleware, StrictOriginValidatorMiddleware
from loadtest.report import (
    detect_hardware_info,
    evaluate_slos,
    percentile_summary,
    render_html_report,
)

ROOT = Path(__file__).resolve().parent.parent


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_vendor_manifest_hashes_and_cdn_free_templates() -> None:
    """T11: Every vendored asset matches MANIFEST.json SHA-256 and zero CDNs exist in templates."""
    manifest_path = ROOT / "static" / "vendor" / "MANIFEST.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assets = data["assets"]

    for name in ("alpine", "axe_core"):
        info = assets[name]
        fpath = ROOT / info["file"]
        assert fpath.exists(), f"Missing vendored file: {fpath}"
        assert _sha256_file(fpath) == info["sha256"]

    css_info = assets["tailwind_css"]
    css_file = ROOT / css_info["output"]
    assert css_file.exists()
    assert _sha256_file(css_file) == css_info["sha256"]

    cdn_re = re.compile(r"https?://(?:cdn\.|unpkg\.com|cdnjs\.|fonts\.googleapis)", re.IGNORECASE)
    for tpl in (ROOT / "templates").rglob("*.html"):
        text = tpl.read_text(encoding="utf-8")
        assert not cdn_re.search(text), f"External CDN URL in {tpl}"
        assert "<style" not in text.lower(), f"Inline <style> tag remaining in {tpl}"


def test_xss_sinks_allowlist_clean() -> None:
    """T7: Enforce zero dangerous XSS/HTML-injection sinks across templates and JS."""
    allowlist_path = ROOT / "tests" / "xss_allowlist.json"
    allowlist = json.loads(allowlist_path.read_text(encoding="utf-8"))["patterns"]

    targets = list((ROOT / "templates").rglob("*.html")) + list(
        (ROOT / "static" / "js").rglob("*.js")
    )
    for pattern, allowed_files in allowlist.items():
        allowed_set = set(allowed_files)
        found: set[str] = set()
        for path in targets:
            rel = path.relative_to(ROOT).as_posix()
            if pattern in path.read_text(encoding="utf-8"):
                found.add(rel)
        assert found == allowed_set, f"Unexpected occurrences of '{pattern}': {found - allowed_set}"


def test_csp_middleware_headers_and_nonces(settings) -> None:
    """T7/T11: Verify per-request CSP nonces, Permissions-Policy, CORP/COOP, and ws: rules."""
    settings.DEBUG = False
    settings.CSP_REPORT_ONLY = False

    rf = RequestFactory()
    nonces: list[str] = []

    def _view(req):
        nonces.append(req.csp_nonce)
        resp = HttpResponse("ok")
        resp["Server"] = "gunicorn-test"
        return resp

    chain = RequestCorrelationMiddleware(SecurityHeadersAndCSPMiddleware(_view))

    r1 = chain(rf.get("/"))
    r2 = chain(rf.get("/", HTTP_X_REQUEST_ID="req-trace-123"))

    assert nonces[0] != nonces[1]
    assert len(r1["X-Request-ID"]) == 32
    assert r2["X-Request-ID"] == "req-trace-123"

    csp = r1["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert f"'nonce-{nonces[0]}'" in csp
    assert "object-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "report-uri /csp-report/" in csp
    assert "ws:" not in csp
    assert "wss:" in csp
    assert "Server" not in r1
    assert r1["Cross-Origin-Resource-Policy"] == "same-origin"
    assert r1["Cross-Origin-Opener-Policy"] == "same-origin"
    assert "camera=()" in r1["Permissions-Policy"]

    settings.CSP_REPORT_ONLY = True
    settings.DEBUG = True
    r3 = chain(rf.get("/"))
    assert "Content-Security-Policy-Report-Only" in r3
    assert "ws: wss:" in r3["Content-Security-Policy-Report-Only"]


def test_nickname_normalization_and_control_char_rejection() -> None:
    """T7: NFKC normalization and strict rejection of Cc/Cf, bidi, newlines, and zero-width chars."""
    assert _validate_nickname("  Alice_01  ") == "Alice_01"
    assert _validate_nickname("Ａｌｉｃｅ") == "Alice"

    bad_inputs = [
        "",
        "   ",
        "A" * 25,
        "Ｆ" * 25,
        "Alice\x00Bob",
        "Alice\nBob",
        "Alice\r\nBob",
        "Alice\tBob",
        "Alice\u202eBob",
        "Alice\u2066Bob",
        "Alice\u200bBob",
        "Alice\ufeff",
    ]
    for bad in bad_inputs:
        with pytest.raises(InvalidInput):
            _validate_nickname(bad)


def test_asgi_origin_validator_and_server_stripper(settings) -> None:
    """T2/T3: StrictOriginValidator rejects missing/null/foreign Origin; Server header stripped."""

    async def _run() -> None:
        settings.ALLOWED_HOSTS = ["app.halftruth.dev"]

        async def _ws_app(scope, receive, send):
            await send({"type": "websocket.accept"})

        origin_gate = StrictOriginValidatorMiddleware(_ws_app)

        async def _check_origin(headers: list[tuple[bytes, bytes]]) -> str:
            sent: list[dict[str, Any]] = []

            async def _recv():
                return {"type": "websocket.connect"}

            async def _send(msg):
                sent.append(msg)

            await origin_gate({"type": "websocket", "headers": headers}, _recv, _send)
            return sent[0]["type"]

        assert await _check_origin([]) == "websocket.close"
        assert await _check_origin([(b"origin", b"null")]) == "websocket.close"
        assert await _check_origin([(b"origin", b"file://")]) == "websocket.close"
        assert await _check_origin([(b"origin", b"https://evil.example")]) == "websocket.close"
        assert (
            await _check_origin([(b"origin", b"https://app.halftruth.dev")]) == "websocket.accept"
        )

        # Even with ALLOWED_HOSTS=['*'] (dev), mismatched Host vs Origin is rejected
        settings.ALLOWED_HOSTS = ["*"]
        assert (
            await _check_origin(
                [(b"host", b"localhost:8000"), (b"origin", b"https://evil.example")]
            )
            == "websocket.close"
        )
        assert (
            await _check_origin(
                [(b"host", b"localhost:8000"), (b"origin", b"http://localhost:8000")]
            )
            == "websocket.accept"
        )

        # HTTP Server header stripped at ASGI boundary
        async def _http_app(scope, receive, send):
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [(b"server", b"Daphne"), (b"content-type", b"text/plain")],
                }
            )
            await send({"type": "http.response.body", "body": b"ok"})

        stripper = ServerHeaderStripperMiddleware(_http_app)
        out_msgs: list[dict[str, Any]] = []

        async def _http_send(msg):
            out_msgs.append(msg)

        async def _http_recv():
            return {"type": "http.request"}

        await stripper({"type": "http"}, _http_recv, _http_send)
        start_headers = {k.lower(): v for k, v in out_msgs[0]["headers"]}
        assert b"server" not in start_headers
        assert start_headers[b"content-type"] == b"text/plain"

    asyncio.run(_run())


def test_ws_frame_validator_bounds() -> None:
    """T6: Strict WS frame checks on binary, size, UTF-8, JSON shape, depth, keys, strings."""
    assert parse_ws_json_frame('{"type":"ping"}', None) == {"type": "ping"}

    with pytest.raises(WSFrameError) as e_bin:
        parse_ws_json_frame(None, b"\x00\x01")
    assert e_bin.value.code == "bad_message"

    with pytest.raises(WSFrameError) as e_json:
        parse_ws_json_frame("{bad", None)
    assert e_json.value.code == "bad_json"

    with pytest.raises(WSFrameError):
        parse_ws_json_frame('["list"]', None)

    with pytest.raises(WSFrameError):
        parse_ws_json_frame('{"x":"' + ("a" * 9000) + '"}', None, max_bytes=8192)

    with pytest.raises(WSFrameError):
        parse_ws_json_frame('{"x":"' + ("a" * 513) + '"}', None, max_str_len=512)

    many_keys = json.dumps({f"k{i}": i for i in range(33)})
    with pytest.raises(WSFrameError):
        parse_ws_json_frame(many_keys, None, max_keys=32)

    deep_ok: dict[str, Any] = {"v": 1}
    for _ in range(5):
        deep_ok = {"n": deep_ok}
    assert isinstance(parse_ws_json_frame(json.dumps(deep_ok), None, max_depth=6), dict)

    too_deep = {"n": deep_ok}
    with pytest.raises(WSFrameError):
        parse_ws_json_frame(json.dumps(too_deep), None, max_depth=6)


def test_loadtest_report_and_slo_gates() -> None:
    """T6: Verify percentile math, SLO failure triggers, regression gate, and SVG HTML output."""
    hw = detect_hardware_info()
    assert hw["cpu_logical"] >= 1

    pcts = percentile_summary([10.0, 20.0, 30.0, 40.0, 100.0])
    assert pcts["p50"] == 30.0
    assert pcts["max"] == 100.0

    baseline = json.loads((ROOT / "loadtest" / "baseline.json").read_text(encoding="utf-8"))
    passing_summary = {
        "base_url": "http://127.0.0.1:8000",
        "rooms": 40,
        "duration_s": 180,
        "hardware": hw,
        "errors": {"http": 0, "ws": 0},
        "latencies_ms": {
            "ack": {"n": 100, "p50": 15.0, "p95": 40.0, "p99": 70.0, "max": 85.0},
            "broadcast": {"n": 100, "p50": 20.0, "p95": 55.0, "p99": 90.0, "max": 105.0},
            "http_landing": {"n": 20, "p50": 10.0, "p95": 25.0, "p99": 30.0, "max": 35.0},
        },
    }
    assert evaluate_slos(passing_summary, baseline) == []
    html = render_html_report(passing_summary, baseline)
    assert "<svg" in html and "PASS" in html

    failing_summary = {
        **passing_summary,
        "errors": {"http": 1, "ws": 0},
        "latencies_ms": {
            "ack": {"n": 100, "p50": 50.0, "p95": 110.0, "p99": 200.0, "max": 250.0},
        },
    }
    failures = evaluate_slos(failing_summary, baseline)
    assert len(failures) >= 3


def test_dockerfile_non_root_and_lockfile_hashes() -> None:
    """T12: Verify non-root runtime user, SHA-256 CLI check, and hashed requirements.lock."""
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "USER app" in dockerfile
    assert "--no-server-name" in dockerfile
    assert "sha256sum -c -" in dockerfile
    assert "--require-hashes -r requirements.lock" in dockerfile

    lock_txt = (ROOT / "requirements.lock").read_text(encoding="utf-8")
    assert "--hash=sha256:" in lock_txt
