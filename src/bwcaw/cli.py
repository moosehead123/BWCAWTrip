"""Command-line interface for BWCAW permit availability research."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, datetime, timedelta

from bwcaw.availability import search
from bwcaw.http import WebClient

logger = logging.getLogger(__name__)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="bwcaw",
        description=(
            "Find Boundary Waters (BWCAW) overnight canoe entry points with "
            "available permits, accounting for wildfire closures."
        ),
    )
    parser.add_argument(
        "--start",
        required=True,
        help="Trip start date (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--end",
        default=None,
        help=(
            "Trip end date (YYYY-MM-DD). Defaults to --start (single date). "
            "Any entry point with availability on at least one date in the "
            "range is listed."
        ),
    )
    parser.add_argument(
        "--days",
        type=int,
        default=None,
        help=("Convenience: set --end to --start plus this many days. Ignored if --end is given."),
    )
    parser.add_argument(
        "--markdown",
        action="store_true",
        help="Output results as a Markdown table (default: plain text).",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Emit debug logging.",
    )
    return parser.parse_args(argv)


def _coerce_date(text: str, *, name: str) -> date:
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise SystemExit(f"invalid {name} {text!r}; expected YYYY-MM-DD") from None


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    # httpx is chatty at INFO; silence unless --verbose.
    if not args.verbose:
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)

    start = _coerce_date(args.start, name="--start")
    if args.end is not None:
        end = _coerce_date(args.end, name="--end")
    elif args.days is not None:
        end = start + timedelta(days=args.days)
    else:
        end = start

    if end < start:
        raise SystemExit(f"--end ({end}) must not precede --start ({start}).")

    with WebClient() as client:
        results = search(client, start, end)

    if not results:
        print(f"No overnight paddle entry points with availability {start}..{end}.")
        return 0

    if args.markdown:
        _print_markdown(results, start, end)
    else:
        _print_table(results, start, end)
    return 0


def _print_table(results, start: date, end: date) -> None:
    print(f"Open overnight paddle entry points ({start}..{end}): {len(results)} found\n")
    header = f"{'EP':<5} {'Name':<32} {'Open dates':<48} {'Min remaining'}"
    print(header)
    print("-" * len(header))
    for r in results:
        dates_str = ", ".join(d.date.isoformat() for d in r.open_dates)
        min_remaining = min(d.remaining for d in r.open_dates)
        name = r.entry_point.name
        if len(name) > 31:
            name = name[:28] + "..."
        print(f"{r.entry_point.code:<5} {name:<32} {dates_str:<48} {min_remaining}")


def _print_markdown(results, start: date, end: date) -> None:
    print(f"**Open overnight paddle entry points ({start}..{end}):** {len(results)} found\n")
    print("| EP | Name | Open dates | Min remaining |")
    print("| --- | --- | --- | --- |")
    for r in results:
        dates_str = ", ".join(d.date.isoformat() for d in r.open_dates)
        min_remaining = min(d.remaining for d in r.open_dates)
        # Escape pipes in names so they don't break the table.
        name = r.entry_point.name.replace("|", "\\|")
        print(f"| {r.entry_point.code} | {name} | {dates_str} | {min_remaining} |")


if __name__ == "__main__":
    sys.exit(main())
