"""AppConfig for the optional demo tooling app."""

from django.apps import AppConfig


class DemoConfig(AppConfig):
    """Django application configuration for HalfTruth demo mode."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.demo"
