"""Data models for BWCAW permit availability and closure status."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class EntryPoint:
    """A BWCAW permit entry point (a recreation.gov "division")."""

    division_id: str
    code: str
    name: str
    district: str
    entry_type: str
    is_active: bool

    @property
    def label(self) -> str:
        """Human-readable label, e.g. '60 Duncan Lake'."""
        return f"{self.code} {self.name}"


@dataclass(frozen=True)
class DateAvailability:
    """Quota availability for one entry point on one date."""

    date: date
    total: int
    remaining: int
    show_walkup: bool

    @property
    def has_availability(self) -> bool:
        return self.remaining > 0


@dataclass(frozen=True)
class ClosureStatus:
    """Wildfire closure status for a single entry point.

    `cancelled_until` is the last date permits are cancelled for (inclusive):
    a trip starting on or before this date is treated as closed. A value of
    None means no closure is in effect for this entry point.
    """

    cancelled_until: date | None
    reason: str

    def is_closed_on(self, trip_date: date) -> bool:
        """True if this entry point is closed for the given trip start date."""
        return self.cancelled_until is not None and trip_date <= self.cancelled_until


@dataclass
class ClosureOrder:
    """A wildfire closure order covering (parts of) the BWCAW."""

    order_number: str
    start_date: date | None
    end_date: date | None
    latest_phase: int | None
    latest_phase_url: str | None
    per_entry_point: dict[str, ClosureStatus] = field(default_factory=dict)
    blanket_until: date | None = None
    blanket_reason: str = ""

    @property
    def is_active(self) -> bool:
        """Whether this closure order is currently in effect.

        An empty order number means no closure was detected. Otherwise the
        order is active when its end date is today or later (an absent end
        date is treated as still in effect).
        """
        if not self.order_number:
            return False
        return self.end_date is None or self.end_date >= date.today()

    def status_for(self, code: str) -> ClosureStatus:
        """Closure status for a given entry-point code.

        Entry points with a specific cancellation use it; otherwise the
        blanket cancellation applies (if any); otherwise no closure.
        """
        if code in self.per_entry_point:
            return self.per_entry_point[code]
        if self.blanket_until is not None:
            return ClosureStatus(cancelled_until=self.blanket_until, reason=self.blanket_reason)
        return ClosureStatus(cancelled_until=None, reason="no active closure")


@dataclass(frozen=True)
class EntryPointResult:
    """Result row: an entry point with its open dates and closure status."""

    entry_point: EntryPoint
    open_dates: list[DateAvailability]
    closure: ClosureStatus

    @property
    def has_availability(self) -> bool:
        return any(d.has_availability for d in self.open_dates)
