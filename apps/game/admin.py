"""Admin registrations for game models."""

from django.contrib import admin
from django.http import HttpRequest

from .models import GameEventLog, GameSession, PlayerParticipant


@admin.register(GameSession)
class GameSessionAdmin(admin.ModelAdmin):
    list_display = (
        "room_code",
        "mode",
        "status",
        "difficulty",
        "version",
        "engine_version",
        "created_at",
    )
    list_filter = ("mode", "status", "difficulty", "engine_version")
    search_fields = ("room_code", "host_session_key")
    readonly_fields = ("id", "initial_state", "created_at")


@admin.register(PlayerParticipant)
class PlayerParticipantAdmin(admin.ModelAdmin):
    list_display = ("nickname", "session", "role", "ready", "connected", "last_seen")
    list_filter = ("role", "ready", "connected")
    search_fields = ("nickname", "session_key", "session__room_code")
    readonly_fields = ("joined_at", "last_seen")


@admin.register(GameEventLog)
class GameEventLogAdmin(admin.ModelAdmin):
    list_display = ("session", "seq", "at_ms", "role", "action_type", "created_at")
    list_filter = ("action_type", "role")
    search_fields = ("session__room_code", "action_type")
    readonly_fields = (
        "session",
        "seq",
        "at_ms",
        "role",
        "action_type",
        "payload",
        "result",
        "prev_hash",
        "hash",
        "created_at",
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: object = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: object = None) -> bool:
        return False
