"""URL routes for DEMO_MODE endpoints."""

from django.urls import path

from . import views

urlpatterns = [
    path("", views.demo_index, name="demo_index"),
    path("create/", views.demo_create_room, name="demo_create_room"),
]
