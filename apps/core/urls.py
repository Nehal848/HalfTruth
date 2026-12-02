"""URL routes for the core app."""

from django.urls import path

from . import views

urlpatterns = [
    path("dev/echo/", views.home, name="dev_echo"),
    path("health", views.health, name="health"),
    path("ready", views.ready, name="ready"),
    path("metrics", views.metrics_view, name="metrics"),
    path("csp-report/", views.csp_report, name="csp_report"),
]
