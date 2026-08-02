"""Tests for USFS wildfire closure HTML parsing."""

from __future__ import annotations

from datetime import date

from fakes import FakeClient

from bwcaw.closures import fetch_closure_order


def test_parses_order_metadata(fake_client: FakeClient) -> None:
    order = fetch_closure_order(fake_client)
    assert order.order_number == "09-09-06-26-07"
    assert order.start_date == date(2026, 7, 12)
    assert order.end_date == date(2026, 10, 1)
    assert order.latest_phase == 4
    assert order.latest_phase_url is not None
    assert "continued-reopening" in order.latest_phase_url


def test_parses_blanket_cancellation(fake_client: FakeClient) -> None:
    order = fetch_closure_order(fake_client)
    # "permit reservations are cancelled through August 4, 2026"
    assert order.blanket_until == date(2026, 8, 4)
    assert order.blanket_reason


def test_parses_entry_point_specific_cancellations(
    fake_client: FakeClient,
) -> None:
    order = fetch_closure_order(fake_client)
    # EPs 14, 15, 19 cancelled through end of quota season (Sep 30).
    for code in ("14", "15", "19"):
        status = order.per_entry_point[code]
        assert status.cancelled_until == date(2026, 9, 30)
        assert "2026-09-30" in status.reason


def test_status_for_unlisted_code_falls_back_to_blanket(
    fake_client: FakeClient,
) -> None:
    order = fetch_closure_order(fake_client)
    # A code not specifically mentioned gets the blanket date.
    status = order.status_for("60")
    assert status.cancelled_until == date(2026, 8, 4)


def test_status_for_listed_code_uses_specific_date(
    fake_client: FakeClient,
) -> None:
    order = fetch_closure_order(fake_client)
    status = order.status_for("19")
    assert status.cancelled_until == date(2026, 9, 30)


def test_is_closed_on_within_cancellation(fake_client: FakeClient) -> None:
    order = fetch_closure_order(fake_client)
    # EP 19 closed on Sep 15 (within its Sep 30 cancellation).
    assert order.status_for("19").is_closed_on(date(2026, 9, 15))
    # EP 19 closed exactly on the boundary date.
    assert order.status_for("19").is_closed_on(date(2026, 9, 30))


def test_is_closed_on_beyond_cancellation(fake_client: FakeClient) -> None:
    order = fetch_closure_order(fake_client)
    # EP 19 not closed on Oct 1 (beyond its Sep 30 cancellation).
    assert not order.status_for("19").is_closed_on(date(2026, 10, 1))


def test_no_active_closure_returns_inactive_order() -> None:
    # A fake client serving HTML with no closure metadata.
    class NoClosureClient(FakeClient):
        def get_text(self, url, params=None):
            return "<html><body>nothing here</body></html>"

    order = fetch_closure_order(NoClosureClient(routes={}))
    assert order.order_number == ""
    assert not order.is_active
    assert order.status_for("60").is_closed_on(date(2026, 9, 15)) is False
