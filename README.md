# BWCAWTrip

A CLI tool for researching [Boundary Waters Canoe Area Wilderness (BWCAW)](https://www.recreation.gov/permits/233396)
overnight canoe permit availability, accounting for wildfire closures.

Given a date or date range, `bwcaw` finds overnight paddle entry points that
have permits available **and** are not closed due to wildfires.

## How it works

The tool combines two live data sources on each run:

1. **Permit availability** — [recreation.gov](https://www.recreation.gov)'s
   permit API (permit area `233396`). Fetches per-entry-point quota remaining
   for each date in the requested range. No API key required; the internal
   JSON API is queried with a browser-like User-Agent.

2. **Wildfire closures** — the [Superior National Forest alerts page](https://www.fs.usda.gov/r09/superior/alerts/bwcaw-wildfire-area-closures)
   and linked phase press releases. Extracts the closure order number, the
   blanket permit-cancellation date, and entry-point-specific cancellations
   that extend beyond the blanket date.

### Closure fallback rule

For a trip start date `D` and an entry point with cancellation date `C`:

- If `D <= C` → the entry point is closed (permits cancelled).
- If `D > C` → closure data does not block the entry point; live availability
  (`remaining > 0`) decides.
- Dates beyond the closure order's end date are never blocked.

## Installation

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://codeberg.org/moosehead/BWCAWTrip.git
cd BWCAWTrip
uv sync
```

## Usage

```bash
# Single date
uv run bwcaw --start 2026-09-01

# Date range
uv run bwcaw --start 2026-09-01 --end 2026-09-07

# Using --days as a convenience for --end
uv run bwcaw --start 2026-09-15 --days 3

# Markdown table output
uv run bwcaw --start 2026-09-01 --end 2026-09-07 --markdown

# Debug logging
uv run bwcaw --start 2026-09-01 -v
```

### Output

By default, results print as a plain-text table:

```
Open overnight paddle entry points (2026-09-01..2026-09-07): 23 found

EP    Name                             Open dates                                       Min remaining
-----------------------------------------------------------------------------------------------------
1     Trout Lake (OP)                  2026-09-01, 2026-09-02, 2026-09-03, 2026-09-04, 2026-09-05, 2026-09-06, 2026-09-07 1
12    Little Vermilion Lake (OP)       2026-09-01, 2026-09-02, 2026-09-04, 2026-09-05, 2026-09-06, 2026-09-07 1
25    Moose Lake (OP)                  2026-09-01                                       9
...
```

With `--markdown`:

```markdown
**Open overnight paddle entry points (2026-09-01..2026-09-07):** 23 found

| EP | Name | Open dates | Min remaining |
| --- | --- | --- | --- |
| 1 | Trout Lake (OP) | 2026-09-01, 2026-09-02, 2026-09-03, 2026-09-04, 2026-09-05, 2026-09-06, 2026-09-07 | 1 |
| 12 | Little Vermilion Lake (OP) | 2026-09-01, 2026-09-02, 2026-09-04, 2026-09-05, 2026-09-06, 2026-09-07 | 1 |
| 25 | Moose Lake (OP) | 2026-09-01 | 9 |
```

An entry point is listed if it has at least one date in the range with
`remaining > 0` and no active wildfire closure. Entry points are filtered to
active Overnight Paddle (`OP`) type only — day-use motor, overnight motor,
and hiking entry points are excluded.

## Testing

```bash
uv run pytest
```

Tests run offline against saved fixtures of real API responses
(`tests/fixtures/`), so they don't hit the network.

```bash
uv run ruff check src tests
uv run ruff format --check src tests
```

## Limitations

- **Closure dates are inclusive.** An entry point reopening on date `X` is
  treated as closed through `X` — conservative by one day on the exact
  boundary.
- **HTML-only closure parsing.** The authoritative per-entry-point open/closed
  lists live in Exhibit A PDFs on the USFS site; this tool parses the HTML
  alerts and press releases instead. PDF parsing is out of scope.
- **Current wildfire event only.** The parser targets the current closure
  order. A future event with a different structure may require updating the
  selectors in `src/bwcaw/closures.py`.
- **Read-only.** This tool researches availability; it does not book permits.
- **Day-use motor and lottery permits** are not supported.
