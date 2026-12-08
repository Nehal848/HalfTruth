"""URL routes for the lobby app."""

from django.urls import path

from . import views

urlpatterns = [
    path("", views.landing, name="landing"),
    path("roles/", views.roles_overview, name="roles_overview"),
    path("practice/", views.solo_practice, name="solo_practice"),
    path("mission/", views.mission_select, name="mission_select"),
    path("session/", views.session_entry, name="session_entry"),
    path("how-to-play/", views.how_to_play, name="how_to_play"),
    path("room/create/", views.room_create, name="room_create"),
    path("room/join/", views.room_join, name="room_join"),
    path("room/<str:room_code>/", views.room_lobby, name="room_lobby"),
    path("room/<str:room_code>/snapshot/", views.room_snapshot, name="room_snapshot"),
    path("room/<str:room_code>/role/", views.room_role, name="room_role"),
    path("room/<str:room_code>/ready/", views.room_ready, name="room_ready"),
    path("room/<str:room_code>/start/", views.room_start, name="room_start"),
    path("room/<str:room_code>/kick/", views.room_kick, name="room_kick"),
    path("room/<str:room_code>/mode/", views.room_mode, name="room_mode"),
    path("room/<str:room_code>/end/", views.room_end, name="room_end"),
    path("room/<str:room_code>/leave/", views.room_leave, name="room_leave"),
    path("room/<str:room_code>/judge-link/", views.room_judge_link, name="room_judge_link"),
    path(
        "room/<str:room_code>/judge-link/rotate/",
        views.room_judge_link_rotate,
        name="room_judge_link_rotate",
    ),
    path(
        "room/<str:room_code>/quiz-preview/",
        views.room_quiz_preview,
        name="room_quiz_preview",
    ),
    path(
        "room/<str:room_code>/quiz/regenerate/",
        views.room_quiz_regenerate,
        name="room_quiz_regenerate",
    ),
    path(
        "room/<str:room_code>/quiz/remove/<str:question_id>/",
        views.room_quiz_remove,
        name="room_quiz_remove",
    ),
]
