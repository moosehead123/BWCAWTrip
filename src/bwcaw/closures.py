"""USFS Superior National Forest wildfire closure parsing for the BWCAW.

Closure information is published as HTML on the Superior National Forest
alerts page and linked phase press releases. There is no JSON feed: the
authoritative per-entry-point open/closed lists live in Exhibit A PDFs
(out of scope). This module extracts what is reliably present in the HTML:

* the closure order number and its overall end date (the "horizon"),
* a blanket permit-cancellation date ("reservations are cancelled through
  <date>"), and
* entry-point-specific cancellations that extend beyond the blanket date
  (e.g. "Entry points 14-..., 15-..., 19-... cancelled through ... September 30").

Interpretation: for an entry point with ``cancelled_until = D``, a trip
starting on or before ``D`` is treated as closed. For dates after ``D`` but
within the order window, closure data does not block the entry point and the
result falls back to live permit availability (remaining > 0 means open).
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from bwcaw.http import FetchError, WebClient
from bwcaw.models import ClosureOrder, ClosureStatus

logger = logging.getLogger(__name__)

CLOSURES_HUB_URL = "https://www.fs.usda.gov/r09/superior/alerts/bwcaw-wildfire-area-closures"
HUB_BASE = "https://www.fs.usda.gov"

# Metadata patterns on the alerts hub page.
_ORDER_RE = re.compile(r"Order Number:\s*([0-9-]+)")
_ALERT_START_RE = re.compile(r"Alert Start Date:\s*([A-Z][a-z]+ \d{1,2}, \d{4})")
_ALERT_END_RE = re.compile(r"Alert End Date:\s*([A-Z][a-z]+ \d{1,2}, \d{4})")

# Press-release cancellation patterns.
_BLANKET_RE = re.compile(r"reservations are cancelled through ([A-Z][a-z]+ \d{1,2},\s*\d{4})")
# "Entry points 14-Name, 15-Name, and 19-Name, will be cancelled through <desc>."
_EP_CANCELLATION_RE = re.compile(
    r"Entry points (.+?) cancelled through (.+?)(?:\.|$)", re.IGNORECASE
)
# An entry-point code inside the captured list: digits optionally followed by
# a capital letter, followed by a hyphen and the entry-point name.
_EP_CODE_RE = re.compile(r"(\d{1,2}[A-Z]?)\s*-")
# A full "Month Day, Year" date inside a cancellation description.
_FULL_DATE_RE = re.compile(r"([A-Z][a-z]+ \d{1,2},\s*\d{4})")
# A "Month Day" date (no year) inside a cancellation description.
_MONTH_DAY_RE = re.compile(r"([A-Z][a-z]+ \d{1,2})(?!,\s*\d)")


def fetch_closure_order(client: WebClient) -> ClosureOrder:
    """Fetch and parse the current BWCAW wildfire closure order.

    Returns a ``ClosureOrder``. If no active closure is detected (e.g. the
    alerts page does not describe a current wildfire closure), an inactive
    order with an empty ``order_number`` is returned.
    """
    try:
        hub_html = client.get_text(CLOSURES_HUB_URL)
    except FetchError as exc:
        logger.warning("could not fetch closures hub: %s", exc)
        return _empty_order()

    hub_text = _to_text(hub_html)
    order_number = _first(_ORDER_RE.findall(hub_text), "")
    if not order_number:
        logger.info("no active BWCAW closure order detected on the hub page")
        return _empty_order()

    start_date = _parse_optional_date(_first(_ALERT_START_RE.findall(hub_text)))
    end_date = _parse_optional_date(_first(_ALERT_END_RE.findall(hub_text)))
    latest_phase, latest_phase_url = _latest_press_release(hub_html)

    blanket_until: date | None = None
    per_ep: dict[str, ClosureStatus] = {}

    if latest_phase_url:
        try:
            pr_html = client.get_text(latest_phase_url)
        except FetchError as exc:
            logger.warning("could not fetch press release %s: %s", latest_phase_url, exc)
            pr_html = ""
    else:
        pr_html = ""

    if pr_html:
        order_year = (start_date or end_date or date.today()).year
        pr_text = _to_text(pr_html)
        blanket_until = _parse_optional_date(
            _first(_BLANKET_RE.findall(pr_text)), default_year=order_year
        )
        per_ep = _parse_ep_cancellations(pr_text, order_year)

    blanket_reason = (
        f"wildfire closure (order {order_number}, blanket cancellation)"
        if blanket_until is not None
        else ""
    )

    return ClosureOrder(
        order_number=order_number,
        start_date=start_date,
        end_date=end_date,
        latest_phase=latest_phase,
        latest_phase_url=latest_phase_url,
        per_entry_point=per_ep,
        blanket_until=blanket_until,
        blanket_reason=blanket_reason,
    )


def _empty_order() -> ClosureOrder:
    return ClosureOrder(
        order_number="",
        start_date=None,
        end_date=None,
        latest_phase=None,
        latest_phase_url=None,
        per_entry_point={},
    )


def _to_text(html: str) -> str:
    """Extract clean, whitespace-collapsed text from HTML for regex matching."""
    soup = BeautifulSoup(html, "html.parser")
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True))


def _latest_press_release(hub_html: str) -> tuple[int | None, str | None]:
    """Find the highest-numbered phase press-release link on the hub page."""
    soup = BeautifulSoup(hub_html, "html.parser")
    best_phase: int | None = None
    best_url: str | None = None
    fallback_url: str | None = None
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"]
        text = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True))
        if "/newsroom/releases/" not in href:
            continue
        url = urljoin(HUB_BASE, href)
        if fallback_url is None:
            fallback_url = url
        match = re.search(r"hase\s*(\d+)", text, re.IGNORECASE)
        if match:
            phase = int(match.group(1))
            if best_phase is None or phase > best_phase:
                best_phase = phase
                best_url = url
    if best_url is not None:
        return best_phase, best_url
    return None, fallback_url


def _parse_ep_cancellations(pr_html: str, default_year: int) -> dict[str, ClosureStatus]:
    """Parse entry-point-specific cancellations from a press release."""
    result: dict[str, ClosureStatus] = {}
    for ep_list, description in _EP_CANCELLATION_RE.findall(pr_html):
        codes = _EP_CODE_RE.findall(ep_list)
        if not codes:
            continue
        until = _parse_cancellation_date(description, default_year)
        if until is None:
            logger.debug(
                "could not parse cancellation date in %r for codes %s",
                description,
                codes,
            )
            continue
        reason = f"wildfire closure (cancelled through {until.isoformat()})"
        for code in codes:
            result[code] = ClosureStatus(cancelled_until=until, reason=reason)
    return result


def _parse_cancellation_date(description: str, default_year: int) -> date | None:
    """Extract a date from a cancellation description like '... September 30'."""
    full = _first(_FULL_DATE_RE.findall(description))
    if full:
        parsed = _parse_optional_date(full)
        if parsed:
            return parsed
    month_day = _first(_MONTH_DAY_RE.findall(description))
    if month_day:
        return _parse_optional_date(month_day, default_year=default_year)
    return None


def _parse_optional_date(text: str | None, *, default_year: int | None = None) -> date | None:
    """Parse 'Month Day, Year' or 'Month Day' (with a default year) into a date."""
    if not text:
        return None
    text = re.sub(r"\s+", " ", text.strip())
    for fmt in ("%B %d, %Y", "%B %d"):
        try:
            dt = datetime.strptime(text, fmt)
        except ValueError:
            continue
        if fmt == "%B %d" and default_year is not None:
            return dt.date().replace(year=default_year)
        return dt.date()
    logger.debug("could not parse date %r", text)
    return None


def _first(items: list[str], default: str = "") -> str:
    return items[0] if items else default
