"""Pytest configuration and shared fixtures."""

import os

import pytest


@pytest.fixture(autouse=True)
def _optional_in_memory_channel_layer(settings):
    """Allow an explicit in-memory channel layer fallback when Redis is unavailable locally."""
    if os.environ.get("USE_IN_MEMORY_CHANNEL_LAYER") == "1":
        settings.CHANNEL_LAYERS = {
            "default": {
                "BACKEND": "channels.layers.InMemoryChannelLayer",
            }
        }
