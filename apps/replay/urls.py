"""URL routes for forensic replay endpoints."""

from django.urls import path

from apps.replay import views

urlpatterns = [
    path("replay/<str:room_code>/", views.replay_view, name="replay_view"),
    path("replay/<str:room_code>/data.json", views.replay_data_json, name="replay_data_json"),
    path(
        "replay/<str:room_code>/frame/<int:frame_index>.json",
        views.replay_frame_json,
        name="replay_frame_json",
    ),
    path("replay/<str:room_code>/export.json", views.replay_export_json, name="replay_export_json"),
]
