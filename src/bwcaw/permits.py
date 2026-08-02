"""Recreation.gov permit metadata + availability for BWCAW (permit area 233396)."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime

from bwcaw.http import WebClient
from bwcaw.models import DateAvailability, EntryPoint

logger = logging.getLogger(__name__)

BWCAW_PERMIT_ID = "233396"
BASE_URL = "https://www.recreation.gov/api"

# Entry-point "type" codes. Overnight paddle (canoe) trips are the target.
ENTRY_TYPE_OVERNIGHT_PADDLE = "OP"

# ISO-8601 midnight-UTC format required by the availability endpoint.
_DATE_FMT = "%Y-%m-%dT00:00:00.000Z"
_RESPONSE_DATE_FMT = "%Y-%m-%dT00:00:00Z"


def fetch_entry_points(
    client: WebClient, *, overnight_paddle_only: bool = True
) -> list[EntryPoint]:
    """Fetch BWCAW entry points (divisions).

    With ``overnight_paddle_only`` (default), only active Overnight Paddle
    (canoe) entry points are returned — other types (day motor, overnight
    motor, overnight hiking) are excluded.
    """
    data = client.get_json(f"{BASE_URL}/permits/{BWCAW_PERMIT_ID}/divisions")
    payload = data.get("payload", {})
    if not isinstance(payload, dict):
        raise ValueError(f"unexpected divisions payload shape: {type(payload)!r}")

    entry_points: list[EntryPoint] = []
    for div_id, div in payload.items():
        if not isinstance(div, dict):
            continue
        ep = EntryPoint(
            division_id=str(div.get("id", div_id)),
            code=str(div.get("code", "")),
            name=str(div.get("name", "")),
            district=str(div.get("district", "")),
            entry_type=str(div.get("type", "")),
            is_active=bool(div.get("is_active", False)),
        )
        if overnight_paddle_only and (
            ep.entry_type != ENTRY_TYPE_OVERNIGHT_PADDLE or not ep.is_active
        ):
            continue
        entry_points.append(ep)
    return entry_points


def fetch_availability(
    client: WebClient, start: date, end: date
) -> dict[str, dict[date, DateAvailability]]:
    """Fetch overnight permit availability for ``[start, end]`` (inclusive).

    Returns a mapping ``{division_id: {date: DateAvailability}}``. Only the
    daily overnight quota (``date_availability``) is read; day-use motor
    weekly quotas are ignored.
    """
    if end < start:
        raise ValueError(f"end date {end} precedes start date {start}")
    params = {
        "start_date": start.strftime(_DATE_FMT),
        "end_date": end.strftime(_DATE_FMT),
        "commercial_acct": "false",
    }
    data = client.get_json(f"{BASE_URL}/permits/{BWCAW_PERMIT_ID}/availability", params=params)
    payload = data.get("payload", {})
    availability = payload.get("availability", {})
    if not isinstance(availability, dict):
        raise ValueError(f"unexpected availability payload shape: {type(availability)!r}")

    result: dict[str, dict[date, DateAvailability]] = {}
    for div_id, div_data in availability.items():
        if not isinstance(div_data, dict):
            continue
        date_cells = div_data.get("date_availability", {})
        if not isinstance(date_cells, dict):
            continue
        per_date: dict[date, DateAvailability] = {}
        for date_str, cell in date_cells.items():
            if not isinstance(cell, dict):
                continue
            try:
                cell_date = datetime.strptime(date_str, _RESPONSE_DATE_FMT)
            except ValueError:
                logger.debug("skipping unparseable date key %r", date_str)
                continue
            trip_date = cell_date.astimezone(UTC).date()
            per_date[trip_date] = DateAvailability(
                date=trip_date,
                total=int(cell.get("total", 0)),
                remaining=int(cell.get("remaining", 0)),
                show_walkup=bool(cell.get("show_walkup", False)),
            )
        result[str(div_id)] = per_date
    return result


def find_entry_points(entry_points: list[EntryPoint], division_ids: set[str]) -> list[EntryPoint]:
    """Return entry points whose division_id is in ``division_ids``."""
    return [ep for ep in entry_points if ep.division_id in division_ids]
