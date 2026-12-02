"""ASGI config for HalfTruth project with strict WebSocket origin validation."""

import os
from typing import Any
from urllib.parse import urlparse

from channels.auth import AuthMiddlewareStack
from channels.routing import ProtocolTypeRouter, URLRouter
from django.conf import settings
from django.core.asgi import get_asgi_application
from django.http.request import is_same_domain

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

django_asgi_app = get_asgi_application()

from apps.core.ws import close_all_active_sockets  # noqa: E402
from config.routing import websocket_urlpatterns  # noqa: E402


class ServerHeaderStripperMiddleware:
    """Strip any `Server` response header emitted by ASGI HTTP layers."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> Any:
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)

        async def send_wrapper(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"server"]
                message = {**message, "headers": headers}
            await send(message)

        return await self.app(scope, receive, send_wrapper)


def _is_origin_allowed(scope: dict[str, Any]) -> bool:
    """Validate that WebSocket requests supply a non-null same-site HTTP(S) Origin."""
    headers = {k.lower(): v for k, v in (scope.get("headers") or [])}
    raw_origin = headers.get(b"origin")
    if not raw_origin:
        # Never allow missing Origin header (CSWSH mitigation, even with ALLOWED_HOSTS=["*"]).
        return False

    try:
        origin_str = raw_origin.decode("latin1").strip()
    except UnicodeDecodeError:
        return False

    if not origin_str or origin_str.lower() == "null":
        return False

    parsed = urlparse(origin_str)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False

    origin_host = parsed.hostname.lower()
    raw_host = headers.get(b"host", b"").decode("latin1", errors="ignore").strip()
    request_hostname: str | None = None
    if raw_host:
        parsed_host = urlparse(f"//{raw_host}")
        if parsed_host.hostname:
            request_hostname = parsed_host.hostname.lower()

    allowed_hosts = list(getattr(settings, "ALLOWED_HOSTS", []))
    if "*" not in allowed_hosts:
        if not any(is_same_domain(origin_host, h) for h in allowed_hosts if h):
            return False

    if request_hostname is not None and not is_same_domain(origin_host, request_hostname):
        return False

    return True


class StrictOriginValidatorMiddleware:
    """ASGI WebSocket origin gate enforcing non-missing valid Origin dynamically."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> Any:
        if scope.get("type") != "websocket":
            return await self.app(scope, receive, send)
        if _is_origin_allowed(scope):
            return await self.app(scope, receive, send)
        await send({"type": "websocket.close", "code": 4403})


class GracefulLifespanMiddleware:
    """Handle ASGI lifespan shutdown by closing active WebSockets cleanly with 1012."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> Any:
        if scope.get("type") != "lifespan":
            return await self.app(scope, receive, send)
        while True:
            message = await receive()
            msg_type = message.get("type")
            if msg_type == "lifespan.startup":
                await send({"type": "lifespan.startup.complete"})
            elif msg_type == "lifespan.shutdown":
                await close_all_active_sockets(code=1012)
                await send({"type": "lifespan.shutdown.complete"})
                return


application = GracefulLifespanMiddleware(
    ProtocolTypeRouter(
        {
            "http": ServerHeaderStripperMiddleware(django_asgi_app),
            "websocket": StrictOriginValidatorMiddleware(
                AuthMiddlewareStack(URLRouter(websocket_urlpatterns))
            ),
        }
    )
)
