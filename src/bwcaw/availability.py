"""Orchestrate permit availability and wildfire closures into search results."""

from __future__ import annotations

import logging
from datetime import date, timedelta

from bwcaw.closures import fetch_closure_order
from bwcaw.http import WebClient
from bwcaw.models import (
    ClosureOrder,
    ClosureStatus,
    DateAvailability,
    EntryPoint,
    EntryPointResult,
)
from bwcaw.permits import fetch_availability, fetch_entry_points

logger = logging.getLogger(__name__)


def search(
    client: WebClient,
    start: date,
    end: date,
    *,
    entry_points: list[EntryPoint] | None = None,
    closure_order: ClosureOrder | None = None,
) -> list[EntryPointResult]:
    """Find overnight-paddle entry points with availability in ``[start, end]``.

    An entry point qualifies if it has at least one date in the range where
    permits remain (``remaining > 0``) AND the entry point is not wildfire-
    closed on that date. For dates beyond the cancellation horizon, closure
    data does not block the entry point and availability alone decides.

    ``entry_points`` and ``closure_order`` may be pre-supplied (e.g. for
    testing); otherwise they are fetched live via ``client``.
    """
    if end < start:
        raise ValueError(f"end date {end} precedes start date {start}")

    if entry_points is None:
        entry_points = fetch_entry_points(client)
    if closure_order is None:
        closure_order = fetch_closure_order(client)

    availability = fetch_availability(client, start, end)

    results: list[EntryPointResult] = []
    for ep in entry_points:
        cells = availability.get(ep.division_id, {})
        # Only consider dates within the requested range that have data.
        open_dates: list[DateAvailability] = []
        closure = (
            closure_order.status_for(ep.code)
            if closure_order.is_active
            else ClosureStatus(cancelled_until=None, reason="no active closure")
        )
        for trip_date in _date_range(start, end):
            cell = cells.get(trip_date)
            if cell is None or not cell.has_availability:
                continue
            if _is_closed_on(closure_order, closure, trip_date):
                continue
            open_dates.append(cell)
        if open_dates:
            results.append(
                EntryPointResult(entry_point=ep, open_dates=open_dates, closure=closure)
            )

    results.sort(key=lambda r: (r.entry_point.code, r.open_dates[0].date))
    return results


def _is_closed_on(order: ClosureOrder, status: ClosureStatus, trip_date: date) -> bool:
    """True if the entry point is wildfire-closed for ``trip_date``.

    Dates beyond the closure order's end date are not blocked by the order
    even if a cancellation date somehow extends past it.
    """
    if order.end_date is not None and trip_date > order.end_date:
        return False
    return status.is_closed_on(trip_date)


def _date_range(start: date, end: date):
    """Yield each date in ``[start, end]`` inclusive."""
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)
