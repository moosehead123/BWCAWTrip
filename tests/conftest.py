"""Shared pytest fixtures."""

from __future__ import annotations

import pytest
from fakes import FakeClient

from bwcaw.http import WebClient


@pytest.fixture
def fake_client() -> FakeClient:
    return FakeClient(
        routes={
            "/permits/233396/divisions": "divisions.json",
            "/permits/233396/availability": "availability.json",
            "bwcaw-wildfire-area-closures": "closures.html",
            "continued-reopening": "press_release.html",
        }
    )


@pytest.fixture
def real_client() -> WebClient:
    """A real WebClient for live (networked) integration tests."""
    return WebClient()
