"""HTTP URL configuration."""

from django.contrib import admin
from django.urls import include, path

from apps.game.views import play_debug, play_view
from apps.spectate.views import judge_hub, spectate_dashboard, spectate_metrics_json

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.core.urls")),
    path("", include("apps.lobby.urls")),
    path("", include("apps.replay.urls")),
    path("demo/", include("apps.demo.urls")),
    path("play/<str:room_code>/", play_view, name="play_placeholder"),
    path("play/<str:room_code>/debug/", play_debug, name="play_debug"),
    path("spectate/<str:room_code>/", spectate_dashboard, name="spectate_placeholder"),
    path(
        "spectate/<str:room_code>/metrics.json",
        spectate_metrics_json,
        name="spectate_metrics_json",
    ),
    path("judge/", judge_hub, name="judge_hub"),
]
