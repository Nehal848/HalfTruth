"""HTTP security, Content-Security-Policy, and correlation ID middleware."""

import logging
import re
import secrets
import time
import uuid
from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse

from apps.core.logging import clear_log_context, set_log_context

http_logger = logging.getLogger("apps.core.http")
_VALID_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def build_csp_header(nonce: str, *, allow_insecure_ws: bool) -> str:
    """Build strict CSP header string with per-request nonce and no external script CDNs."""
    connect_src = "'self' ws: wss:" if allow_insecure_ws else "'self' wss:"
    directives = [
        "default-src 'self'",
        f"script-src 'self' 'unsafe-eval' 'nonce-{nonce}'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "font-src 'self'",
        "media-src 'self' mediastream: blob:",
        f"connect-src {connect_src}",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
        "report-uri /csp-report/",
    ]
    return "; ".join(directives)


class RequestCorrelationMiddleware:
    """Attach a per-request correlation ID to request, logging ContextVar, and response."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        incoming = str(request.META.get("HTTP_X_REQUEST_ID") or "").strip()
        request_id = incoming if _VALID_REQUEST_ID_RE.match(incoming) else uuid.uuid4().hex
        request.request_id = request_id
        set_log_context(request_id=request_id)
        t0 = time.perf_counter()
        try:
            response = self.get_response(request)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            http_logger.info(
                "http_request method=%s path=%s status=%s",
                request.method,
                request.path,
                response.status_code,
                extra={"event": "http_request", "duration_ms": elapsed_ms},
            )
        finally:
            clear_log_context()
        response["X-Request-ID"] = request_id
        return response


class SecurityHeadersAndCSPMiddleware:
    """Inject per-request CSP nonce, Content-Security-Policy, Permissions-Policy, and CORP."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        nonce = secrets.token_urlsafe(16)
        request.csp_nonce = nonce

        response = self.get_response(request)

        allow_insecure_ws = bool(settings.DEBUG)
        policy = build_csp_header(nonce, allow_insecure_ws=allow_insecure_ws)
        if getattr(settings, "CSP_REPORT_ONLY", False):
            response.setdefault("Content-Security-Policy-Report-Only", policy)
        else:
            response.setdefault("Content-Security-Policy", policy)

        response.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(self), geolocation=(), payment=(), usb=()",
        )
        response.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        response.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if "Server" in response:
            del response["Server"]
        return response
