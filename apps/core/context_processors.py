"""Template context processors for the core app."""

from django.http import HttpRequest


def csp_nonce(request: HttpRequest) -> dict[str, str]:
    """Expose per-request CSP nonce to templates cleanly."""
    return {"csp_nonce": str(getattr(request, "csp_nonce", ""))}
