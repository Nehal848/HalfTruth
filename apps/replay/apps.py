"""AppConfig for apps.replay."""

from django.apps import AppConfig


class ReplayConfig(AppConfig):
    """Django configuration for the forensic replay app."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.replay"
