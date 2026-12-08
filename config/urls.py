"""HTTP URL configuration."""

from django.contrib import admin
from django.urls import include, path

from apps.game.views import play_debug, play_end_session, play_leave_session, play_view
from apps.spectate.views import judge_hub, spectate_dashboard, spectate_metrics_json

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.core.urls")),
    path("", include("apps.lobby.urls")),
    path("", include("apps.replay.urls")),
    path("demo/", include("apps.demo.urls")),
    path("play/<str:room_code>/", play_view, name="play_placeholder"),
    path("play/<str:room_code>/end/", play_end_session, name="play_end"),
    path("play/<str:room_code>/leave/", play_leave_session, name="play_leave"),
    path("play/<str:room_code>/debug/", play_debug, name="play_debug"),
    path("spectate/<str:room_code>/", spectate_dashboard, name="spectate_placeholder"),
    path(
        "spectate/<str:room_code>/metrics.json",
        spectate_metrics_json,
        name="spectate_metrics_json",
    ),
    path("judge/", judge_hub, name="judge_hub"),
]
