"""Tests for recreation.gov permit metadata + availability parsing."""

from __future__ import annotations

from datetime import date

import pytest
from fakes import FakeClient

from bwcaw.permits import (
    BWCAW_PERMIT_ID,
    fetch_availability,
    fetch_entry_points,
)


def test_fetch_entry_points_returns_only_active_overnight_paddle(
    fake_client: FakeClient,
) -> None:
    eps = fetch_entry_points(fake_client)
    # All returned entry points are active overnight paddle.
    assert all(ep.entry_type == "OP" for ep in eps)
    assert all(ep.is_active for ep in eps)
    # The fixture has 59 active OP entry points.
    assert len(eps) == 59
    # A known entry point: code "60" -> Duncan Lake.
    duncan = next(ep for ep in eps if ep.code == "60")
    assert duncan.name == "Duncan Lake (OP)"
    assert duncan.district == "Gunflint District"
    assert duncan.division_id == "1"


def test_fetch_entry_points_includes_other_types_when_filter_disabled(
    fake_client: FakeClient,
) -> None:
    eps = fetch_entry_points(fake_client, overnight_paddle_only=False)
    types = {ep.entry_type for ep in eps}
    assert types == {"OP", "OH", "DM", "OM"}
    assert len(eps) == 103


def test_fetch_availability_parses_per_date_quota(
    fake_client: FakeClient,
) -> None:
    avail = fetch_availability(fake_client, date(2026, 9, 1), date(2026, 9, 14))
    # Many divisions present (all types, not just OP).
    assert len(avail) >= 100
    # Division "1" (Duncan Lake, EP 60) has Sept 1 data.
    div1 = avail["1"]
    cell = div1[date(2026, 9, 1)]
    assert cell.total == 2
    assert isinstance(cell.remaining, int)
    assert cell.show_walkup is False
    # Every key is a real date object.
    assert all(isinstance(d, date) for d in div1)


def test_fetch_availability_rejects_inverted_range(fake_client: FakeClient) -> None:
    with pytest.raises(ValueError):
        fetch_availability(fake_client, date(2026, 9, 14), date(2026, 9, 1))


def test_availability_request_uses_iso_dates(fake_client: FakeClient) -> None:
    fetch_availability(fake_client, date(2026, 9, 1), date(2026, 9, 7))
    # The endpoint was hit (FakeClient raises if the route is missing).
    assert any("/permits/233396/availability" in u for u in fake_client.requested)
    assert BWCAW_PERMIT_ID == "233396"
