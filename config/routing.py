"""WebSocket URL routing."""

from django.urls import path

from apps.core.consumers import EchoConsumer
from apps.game.consumers import GameConsumer
from apps.lobby.consumers import LobbyConsumer
from apps.spectate.consumers import SpectatorConsumer

websocket_urlpatterns = [
    path("ws/echo/", EchoConsumer.as_asgi()),
    path("ws/lobby/<str:room_code>/", LobbyConsumer.as_asgi()),
    path("ws/game/<str:room_code>/", GameConsumer.as_asgi()),
    path("ws/spectate/<str:room_code>/", SpectatorConsumer.as_asgi()),
]
