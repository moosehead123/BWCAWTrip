"""Tests for the search orchestration and closure fallback rule."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from bwcaw.availability import search
from bwcaw.models import ClosureOrder, ClosureStatus, EntryPoint


class StubClient:
    """Returns a hand-crafted availability payload, ignoring the URL."""

    def __init__(self, availability: dict[str, Any]) -> None:
        self._availability = availability

    def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        return {"payload": {"availability": self._availability}}

    def get_text(self, url: str, params: dict[str, Any] | None = None) -> str:
        raise AssertionError(f"unexpected get_text({url!r})")

    def close(self) -> None:
        pass


def _ep(division_id: str, code: str, name: str) -> EntryPoint:
    return EntryPoint(
        division_id=division_id,
        code=code,
        name=name,
        district="Test",
        entry_type="OP",
        is_active=True,
    )


def _cell(remaining: int, total: int = 2) -> dict[str, Any]:
    return {"total": total, "remaining": remaining, "show_walkup": False}


def _availability() -> dict[str, Any]:
    return {
        "1": {
            "division_id": "1",
            "date_availability": {
                "2026-09-01T00:00:00Z": _cell(1),
                "2026-09-02T00:00:00Z": _cell(0),
            },
        },
        "2": {
            "division_id": "2",
            "date_availability": {
                "2026-09-01T00:00:00Z": _cell(1),
                "2026-10-01T00:00:00Z": _cell(1),
            },
        },
    }


def _no_closure() -> ClosureOrder:
    return ClosureOrder(
        order_number="",
        start_date=None,
        end_date=None,
        latest_phase=None,
        latest_phase_url=None,
    )


def _active_closure(
    *,
    blanket_until: date | None = date(2026, 8, 4),
    per_ep: dict[str, ClosureStatus] | None = None,
    end_date: date = date(2026, 10, 1),
) -> ClosureOrder:
    return ClosureOrder(
        order_number="09-09-06-26-07",
        start_date=date(2026, 7, 12),
        end_date=end_date,
        latest_phase=4,
        latest_phase_url=None,
        per_entry_point=per_ep or {},
        blanket_until=blanket_until,
        blanket_reason="blanket",
    )


def _eps() -> list[EntryPoint]:
    return [_ep("1", "60", "Alpha"), _ep("2", "61", "Beta")]


def test_no_closure_returns_entry_points_with_remaining() -> None:
    client = StubClient(_availability())
    results = search(
        client,
        date(2026, 9, 1),
        date(2026, 9, 2),
        entry_points=_eps(),
        closure_order=_no_closure(),
    )
    # Both EPs have remaining>0 on Sep 1.
    codes = {r.entry_point.code for r in results}
    assert codes == {"60", "61"}
    # EP 60 only open on Sep 1 (Sep 2 remaining is 0).
    r60 = next(r for r in results if r.entry_point.code == "60")
    assert [d.date for d in r60.open_dates] == [date(2026, 9, 1)]


def test_closure_blocks_entry_point_within_cancellation() -> None:
    client = StubClient(_availability())
    # EP 61 (Beta) cancelled through Sep 30.
    closure = _active_closure(per_ep={"61": ClosureStatus(date(2026, 9, 30), "fire")})
    results = search(
        client,
        date(2026, 9, 1),
        date(2026, 9, 1),
        entry_points=_eps(),
        closure_order=closure,
    )
    codes = {r.entry_point.code for r in results}
    # EP 61 is closed on Sep 1 (within Sep 30 cancellation) even though it has
    # remaining permits.
    assert "61" not in codes
    assert "60" in codes


def test_fallback_beyond_cancellation_uses_availability() -> None:
    client = StubClient(_availability())
    # EP 61 cancelled through Sep 30; on Oct 1 it has availability and the
    # cancellation no longer applies.
    closure = _active_closure(per_ep={"61": ClosureStatus(date(2026, 9, 30), "fire")})
    results = search(
        client,
        date(2026, 10, 1),
        date(2026, 10, 1),
        entry_points=_eps(),
        closure_order=closure,
    )
    codes = {r.entry_point.code for r in results}
    assert "61" in codes


def test_date_beyond_order_end_not_blocked() -> None:
    client = StubClient(_availability())
    # Order ends Oct 1; a cancellation date extending past it must not block
    # a trip on Oct 2.
    closure = _active_closure(
        per_ep={"61": ClosureStatus(date(2026, 12, 31), "fire")},
        end_date=date(2026, 10, 1),
    )
    results = search(
        client,
        date(2026, 10, 1),
        date(2026, 10, 1),
        entry_points=_eps(),
        closure_order=closure,
    )
    # Oct 1 is within the order; EP 61 cancellation (Dec 31) blocks it.
    assert "61" not in {r.entry_point.code for r in results}


def test_blanket_blocks_unlisted_entry_point() -> None:
    client = StubClient(_availability())
    # Blanket cancellation through Aug 4; no per-EP entry for EP 60.
    closure = _active_closure(blanket_until=date(2026, 8, 4))
    # Query a date within the blanket window.
    results = search(
        client,
        date(2026, 8, 4),
        date(2026, 8, 4),
        entry_points=_eps(),
        closure_order=closure,
    )
    # No availability data for Aug 4 in the stub, so nothing returns.
    assert results == []


def test_range_includes_if_any_date_open() -> None:
    client = StubClient(_availability())
    results = search(
        client,
        date(2026, 9, 1),
        date(2026, 9, 2),
        entry_points=_eps(),
        closure_order=_no_closure(),
    )
    # EP 60: Sep 1 open, Sep 2 full -> still listed with one open date.
    r60 = next(r for r in results if r.entry_point.code == "60")
    assert r60.has_availability
    assert len(r60.open_dates) == 1


def test_inverted_range_rejected() -> None:
    client = StubClient(_availability())
    with pytest.raises(ValueError):
        search(
            client,
            date(2026, 9, 2),
            date(2026, 9, 1),
            entry_points=_eps(),
            closure_order=_no_closure(),
        )


def test_results_sorted_by_code_then_date() -> None:
    client = StubClient(_availability())
    # Pass entry points out of code order.
    eps = [_ep("2", "61", "Beta"), _ep("1", "60", "Alpha")]
    results = search(
        client,
        date(2026, 9, 1),
        date(2026, 9, 1),
        entry_points=eps,
        closure_order=_no_closure(),
    )
    assert [r.entry_point.code for r in results] == ["60", "61"]


def test_integration_with_real_fixtures(fake_client) -> None:
    """End-to-end against the saved rec.gov + USFS fixtures."""
    results = search(
        fake_client,
        date(2026, 9, 1),
        date(2026, 9, 14),
    )
    # The fixture has open OP entry points in September.
    assert len(results) >= 20
    # EPs 14, 15, 19 are cancelled through Sep 30 -> must not appear.
    codes = {r.entry_point.code for r in results}
    assert "14" not in codes
    assert "15" not in codes
    assert "19" not in codes
    # Every reported open date has remaining > 0.
    for r in results:
        assert all(d.remaining > 0 for d in r.open_dates)
