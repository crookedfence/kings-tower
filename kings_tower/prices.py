"""Read-only price tape.

One HTTP request to a public chart endpoint. No SDK, no credentials, no order
routes: the only URL this module can build is a chart read. When the request
fails the tape says so, and the rest of the app keeps working.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
SYMBOL = "NQ=F"
INTERVAL = "1m"
# One calendar day of 1-minute bars starts at midnight Eastern, so it drops
# the 18:00–midnight part of the overnight session. Two days includes that
# evening for today's screen. A job that runs the next morning needs five
# days, or yesterday's 18:00 open has already fallen off the tape.
CHART_RANGE = "2d"
JOB_RANGE = "5d"
CACHE_SECONDS = 30.0


@dataclass(frozen=True)
class Bar:
    t: dt.datetime
    o: float
    h: float
    l: float
    c: float

    def to_dict(self) -> dict:
        return {"t": self.t.isoformat(), "o": round(self.o, 2), "h": round(self.h, 2),
                "l": round(self.l, 2), "c": round(self.c, 2)}


@dataclass(frozen=True)
class Tape:
    ok: bool
    rows: list[Bar]
    source: str
    reason: str
    fetched_at: str
    symbol: str = SYMBOL

    def to_dict(self, limit: int = 80) -> dict:
        rows = self.rows[-limit:] if limit else self.rows
        return {
            "ok": self.ok,
            "source": self.source,
            "reason": self.reason,
            "symbol": self.symbol,
            "fetched_at": self.fetched_at,
            "last": round(self.rows[-1].c, 2) if self.rows else None,
            "bars": [bar.to_dict() for bar in rows],
        }


def chart_url(symbol: str = SYMBOL, interval: str = INTERVAL, span: str = CHART_RANGE) -> str:
    query = urllib.parse.urlencode(
        {"interval": interval, "range": span, "includePrePost": "true", "events": "div,splits"}
    )
    return CHART.format(symbol=urllib.parse.quote(symbol, safe="")) + "?" + query


def parse_chart(payload: dict) -> list[Bar]:
    """Turn a Yahoo chart response into bars. Unknown or empty rows are dropped."""
    rows: list[Bar] = []
    try:
        result = (payload or {}).get("chart", {}).get("result") or []
        block = result[0]
        stamps = block.get("timestamp") or []
        quote = (block.get("indicators", {}).get("quote") or [{}])[0]
    except (IndexError, AttributeError, TypeError):
        return rows
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    for index, stamp in enumerate(stamps):
        try:
            values = [float(opens[index]), float(highs[index]), float(lows[index]), float(closes[index])]
        except (IndexError, TypeError, ValueError):
            continue
        if any(math.isnan(value) for value in values) or min(values[1:3]) <= 0:
            continue
        moment = dt.datetime.fromtimestamp(float(stamp), dt.timezone.utc).astimezone(NY)
        rows.append(Bar(moment, values[0], values[1], values[2], values[3]))
    rows.sort(key=lambda bar: bar.t)
    return rows


def _stamp() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def fetch(symbol: str = SYMBOL, timeout: float = 6.0,
          opener: Callable | None = None, now: dt.datetime | None = None,
          span: str = CHART_RANGE) -> Tape:
    """Read the tape once. Any failure is reported, never raised."""
    when = _stamp()
    url = chart_url(symbol, span=span)
    call = opener or urllib.request.urlopen
    request = urllib.request.Request(url, headers={"User-Agent": "kings-tower/1.0 (read-only)"})
    try:
        with call(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError) as exc:
        return Tape(False, [], "offline", f"No price tape ({type(exc).__name__}).", when, symbol)
    rows = parse_chart(payload)
    if not rows:
        return Tape(False, [], "offline", "The price tape came back empty.", when, symbol)
    return Tape(True, rows, "yahoo", "", when, symbol)


_CACHE: dict[str, tuple[float, Tape]] = {}


def tape(settings=None, force: bool = False, fetcher: Callable | None = None,
         now: dt.datetime | None = None, span: str = CHART_RANGE) -> Tape:
    """Cached tape. Demo mode never touches the network."""
    demo = bool(getattr(settings, "demo", False))
    key = "demo" if demo else f"{SYMBOL}:{span}"
    current = time.time()
    hit = _CACHE.get(key)
    if hit and not force and current - hit[0] < CACHE_SECONDS:
        return hit[1]
    if demo:
        value = demoTape(now)
    elif fetcher is not None:
        value = fetcher()
    else:
        value = fetch(span=span)
    _CACHE[key] = (current, value)
    return value


def demoTape(now: dt.datetime | None = None, low: float = 26_180.0, high: float = 26_640.0,
             last: float = 26_560.0) -> Tape:
    """A made-up session for demo mode: overnight range plus regular hours.

    Clearly marked as a sample. It runs the same code paths as a real tape, so
    the plan, the ladder and the grade all work with no network.
    """
    when = (now or dt.datetime.now(dt.timezone.utc)).astimezone(NY)
    day = when.date()
    start = dt.datetime(day.year, day.month, day.day, 18, 0, tzinfo=NY) - dt.timedelta(days=1)
    rows: list[Bar] = []
    margin = 9.0

    # Overnight: 5-minute bars, 18:00 to 09:25. Two bars set the exact range.
    for index in range(186):
        fraction = index / 185.0
        centre = low + (high - low) * (0.12 + 0.38 * fraction + 0.10 * math.sin(fraction * 6.0))
        centre = min(high - margin, max(low + margin, centre))
        top, bottom = centre + margin, centre - margin
        if index == 4:
            top = high
        if index == 150:
            bottom = low
        rows.append(Bar(start + dt.timedelta(minutes=5 * index), centre, top, bottom, centre))

    # Regular hours: 5-minute bars, 09:30 to 15:55, drifting to the sample last.
    open_start = dt.datetime(day.year, day.month, day.day, 9, 30, tzinfo=NY)
    previous = rows[-1].c
    count = 78
    dip = low - 10.0
    for index in range(count):
        fraction = index / (count - 1)
        if fraction < 0.35:
            close = previous + (dip - previous) * (fraction / 0.35)
        else:
            close = dip + (last - dip) * ((fraction - 0.35) / 0.65) + math.sin(index * 0.6) * 6.0
        close = min(high - 4, max(low - 12, close))
        rows.append(Bar(open_start + dt.timedelta(minutes=5 * index), previous, close + 9, close - 9, close))
        previous = close
    return Tape(True, rows, "sample", "", _stamp(), "SAMPLE")


def reset_cache() -> None:
    _CACHE.clear()
