"""The NQ session clock: trading days, phases, contracts and the daily slots.

All times are America/New_York. The futures day opens at 18:00 and settles at
17:00 the next day, with a one hour halt each evening. Regular trading hours
are 09:30 to 16:00. Holidays and early closes come from a small computed
table, so there is no data file to keep up to date.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
RTH_OPEN = 9 * 60 + 30
RTH_CLOSE = 16 * 60
HALT_START = 17 * 60
REOPEN = 18 * 60
EARLY_CLOSE = 13 * 60

# (slot, Eastern clock, label). These are the three daily jobs.
SLOTS = (
    ("plan", "09:25", "9:25 plan"),
    ("update", "10:00", "10:00 update"),
    ("grade", "16:30", "4:30 grade"),
)
SLOT_LABEL = {key: label for key, _hm, label in SLOTS}
SLOT_CLOCK = {key: hm for key, hm, _label in SLOTS}


def now_et() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).astimezone(NY)


def as_et(moment: dt.datetime | None) -> dt.datetime:
    if moment is None:
        return now_et()
    if moment.tzinfo is None:
        return moment.replace(tzinfo=NY)
    return moment.astimezone(NY)


def minutes_of(moment: dt.datetime) -> int:
    return moment.hour * 60 + moment.minute


def hm(value: str) -> tuple[int, int]:
    hour, minute = value.split(":")
    return int(hour), int(minute)


# --------------------------------------------------------------------------- calendar
def easter(year: int) -> dt.date:
    """Anonymous Gregorian algorithm."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return dt.date(year, month, day + 1)


def nth_weekday(year: int, month: int, weekday: int, n: int) -> dt.date:
    first = dt.date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + dt.timedelta(days=offset + 7 * (n - 1))


def last_weekday(year: int, month: int, weekday: int) -> dt.date:
    if month == 12:
        last = dt.date(year, 12, 31)
    else:
        last = dt.date(year, month + 1, 1) - dt.timedelta(days=1)
    return last - dt.timedelta(days=(last.weekday() - weekday) % 7)


def observed(day: dt.date) -> dt.date:
    """A fixed-date holiday on a weekend moves to the near weekday."""
    if day.weekday() == 5:
        return day - dt.timedelta(days=1)
    if day.weekday() == 6:
        return day + dt.timedelta(days=1)
    return day


def holidays(year: int) -> dict[dt.date, str]:
    return {
        observed(dt.date(year, 1, 1)): "New Year's Day",
        nth_weekday(year, 1, 0, 3): "Martin Luther King Jr. Day",
        nth_weekday(year, 2, 0, 3): "Presidents' Day",
        easter(year) - dt.timedelta(days=2): "Good Friday",
        last_weekday(year, 5, 0): "Memorial Day",
        observed(dt.date(year, 6, 19)): "Juneteenth",
        observed(dt.date(year, 7, 4)): "Independence Day",
        nth_weekday(year, 9, 0, 1): "Labor Day",
        nth_weekday(year, 11, 3, 4): "Thanksgiving",
        observed(dt.date(year, 12, 25)): "Christmas Day",
    }


def _observe_early(day: dt.date) -> dt.date:
    """A half-day that lands on a weekend moves to the Friday before."""
    if day.weekday() == 5:
        return day - dt.timedelta(days=1)
    if day.weekday() == 6:
        return day - dt.timedelta(days=2)
    return day


def early_closes(year: int) -> dict[dt.date, str]:
    """Half sessions that close at 13:00 ET.

    July 3 and December 24 move to the previous Friday when they fall on a
    weekend. A date that is already a full holiday stays closed instead.
    """
    closed = set(holidays(year))
    candidates = (
        (_observe_early(dt.date(year, 7, 3)), "Independence Day eve"),
        (nth_weekday(year, 11, 3, 4) + dt.timedelta(days=1), "Day after Thanksgiving"),
        (_observe_early(dt.date(year, 12, 24)), "Christmas Eve"),
    )
    found = {}
    for day, name in candidates:
        if day.weekday() < 5 and day not in closed:
            found[day] = name
    return found


@dataclass(frozen=True)
class Session:
    day: dt.date
    trade: bool
    reason: str
    close_min: int = RTH_CLOSE

    def to_dict(self) -> dict:
        return {"day": self.day.isoformat(), "trade": self.trade, "reason": self.reason,
                "close_min": self.close_min}


def session(day: dt.date | str) -> Session:
    when = day if isinstance(day, dt.date) else dt.date.fromisoformat(str(day)[:10])
    if when.weekday() >= 5:
        return Session(when, False, "weekend")
    closed = holidays(when.year)
    if when in closed:
        return Session(when, False, closed[when])
    early = early_closes(when.year)
    if when in early:
        return Session(when, True, early[when], EARLY_CLOSE)
    return Session(when, True, "open")


# --------------------------------------------------------------------------- contract
MONTH_CODE = {3: "H", 6: "M", 9: "U", 12: "Z"}
CODE_MONTH = {code: month for month, code in MONTH_CODE.items()}
MONTH_NAME = {3: "Mar", 6: "Jun", 9: "Sep", 12: "Dec"}


@dataclass(frozen=True)
class Contract:
    code: str
    label: str
    yahoo: str
    year: int
    month: int

    def to_dict(self) -> dict:
        return {"code": self.code, "label": self.label, "yahoo": self.yahoo,
                "year": self.year, "month": self.month}


def third_friday(year: int, month: int) -> dt.date:
    return nth_weekday(year, month, 4, 3)


def front_month(day: dt.date) -> tuple[int, int]:
    """The expiring quarter. The roll happens on the third Friday."""
    for month in (3, 6, 9, 12):
        if day < third_friday(day.year, month):
            return day.year, month
    return day.year + 1, 3


def _override(text: str, day: dt.date) -> tuple[int, int] | None:
    raw = (text or "").strip().upper().replace(" ", "")
    if raw in ("", "AUTO"):
        return None
    if raw.startswith("NQ"):
        raw = raw[2:]
    letter = raw[:1]
    digits = raw[1:]
    if letter not in CODE_MONTH or not digits.isdigit():
        raise ValueError(f"Contract must look like NQZ6 or auto, got {text!r}")
    decade = day.year - day.year % 10
    year = decade + int(digits) % 10
    if year < day.year - 5:
        year += 10
    return year, CODE_MONTH[letter]


def contract_for(day: dt.date | str, override: str = "auto") -> Contract:
    when = day if isinstance(day, dt.date) else dt.date.fromisoformat(str(day)[:10])
    parsed = _override(override, when)
    year, month = parsed if parsed else front_month(when)
    letter = MONTH_CODE[month]
    return Contract(
        code=f"NQ{letter}{year % 10}",
        label=f"NQ {MONTH_NAME[month]} {year}",
        yahoo="NQ=F",
        year=year,
        month=month,
    )


# --------------------------------------------------------------------------- phases
@dataclass(frozen=True)
class Phase:
    phase: str
    label: str
    clock: str
    trade_day: dt.date
    banner: bool = False

    def to_dict(self) -> dict:
        return {"phase": self.phase, "label": self.label, "clock": self.clock,
                "trade_day": self.trade_day.isoformat(), "banner": self.banner}


def trade_day(moment: dt.datetime | None = None) -> dt.date:
    when = as_et(moment)
    if minutes_of(when) >= REOPEN:
        return when.date() + dt.timedelta(days=1)
    return when.date()


def phase(moment: dt.datetime | None = None) -> Phase:
    when = as_et(moment)
    minutes = minutes_of(when)
    today = when.date()
    weekday = when.weekday()
    current = session(today)
    clock = when.strftime("%-I:%M %p ET")

    evening = minutes >= REOPEN
    day = trade_day(when)

    if weekday == 5:
        return Phase("weekend", "WEEKEND CLOSED", clock, day)
    if weekday == 6 and minutes < REOPEN:
        return Phase("weekend", "WEEKEND CLOSED", clock, day)
    if weekday == 4 and minutes >= HALT_START:
        return Phase("weekend", "WEEKEND CLOSED", clock, day)
    if not evening and not current.trade:
        return Phase("holiday", f"CLOSED: {current.reason.upper()}", clock, day)
    if weekday <= 3 and HALT_START <= minutes < REOPEN:
        return Phase("halt", "DAILY HALT", clock, day)
    if not evening and current.close_min < RTH_CLOSE and current.close_min <= minutes < REOPEN:
        return Phase("early", "EARLY CLOSE", clock, day)
    close_min = EARLY_CLOSE if (evening or current.close_min < RTH_CLOSE) else current.close_min
    if weekday < 5 and RTH_OPEN <= minutes < close_min and not evening:
        banner = minutes < RTH_OPEN + 20
        return Phase("rth", "RTH OPEN", clock, day, banner)
    return Phase("globex", "GLOBEX OPEN", clock, day)


# --------------------------------------------------------------------------- slots
def slot_moment(day: dt.date, slot: str) -> dt.datetime:
    hour, minute = hm(SLOT_CLOCK[slot])
    return dt.datetime(day.year, day.month, day.day, hour, minute, tzinfo=NY)


def due_slots(moment: dt.datetime | None = None, window_minutes: int = 20) -> list[str]:
    """Slots whose window contains this moment, on a trading day."""
    when = as_et(moment)
    day = when.date()
    if not session(day).trade:
        return []
    due = []
    for slot, _hm, _label in SLOTS:
        start = slot_moment(day, slot)
        if start <= when < start + dt.timedelta(minutes=window_minutes):
            due.append(slot)
    return due


def next_slot(moment: dt.datetime | None = None, horizon_days: int = 14) -> dict | None:
    when = as_et(moment)
    for offset in range(horizon_days + 1):
        day = when.date() + dt.timedelta(days=offset)
        if not session(day).trade:
            continue
        for slot, _hm, label in SLOTS:
            at = slot_moment(day, slot)
            if at > when:
                return {"slot": slot, "label": label, "at": at.isoformat(timespec="minutes")}
    return None
