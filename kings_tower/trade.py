"""The Call: the NQ overnight high / overnight low first-touch plan.

This is the same idea as King's Call. In the overnight window price builds a
high and a low. At 9:25 the plan leans toward the level price is closer to, and
takes a first-touch trade at the 9:30 open with a fixed stop and a target one
tick inside the level. At 16:30 the session is graded on which level traded
first and what the plan would have made.

Everything here is arithmetic on stored bars. It places nothing. The rules are
plain and can be read in one sitting, which is the point: no fitted model is
hidden in this file.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from kings_tower.prices import Bar

TICK = 0.25
POINT_VALUE = 2.0          # MNQ: $2 a point
ROUND_TURN = 1.50          # $ per contract
LADDER = 1000.0            # risk cap per plan
MIN_GAP = 10.0             # skip when the level is this close
STOP_SHARE = 0.30          # stop = 30% of the overnight range
MIN_STOP = 20.0
MIN_BARS = 30              # do not call a level set from a handful of bars


def tick_round(value: float) -> float:
    return round(round(float(value) / TICK) * TICK, 2)


def money(value: float | None) -> str:
    if value is None:
        return "—"
    sign = "+" if value > 0 else "-" if value < 0 else ""
    return f"{sign}${abs(value):,.2f}"


def points(value: float | None) -> str:
    return "—" if value is None else f"{value:,.2f}"


@dataclass(frozen=True)
class Levels:
    onh: float
    onl: float
    onh_time: str
    onl_time: str
    bars: int
    window: str

    @property
    def range(self) -> float:
        return round(self.onh - self.onl, 2)

    @property
    def mid(self) -> float:
        return tick_round((self.onh + self.onl) / 2)

    def to_dict(self) -> dict:
        return {"onh": round(self.onh, 2), "onl": round(self.onl, 2), "onh_time": self.onh_time,
                "onl_time": self.onl_time, "bars": self.bars, "window": self.window,
                "range": self.range, "mid": self.mid}


@dataclass(frozen=True)
class Call:
    side: str          # long | short
    target: str        # ONH | ONL
    anchor: float
    confidence: float  # closeness share, 0.5 to 1.0. Not a probability.
    dist_target: float
    dist_other: float
    position: float

    def to_dict(self) -> dict:
        return {"side": self.side, "target": self.target, "anchor": round(self.anchor, 2),
                "confidence": round(self.confidence, 3), "dist_target": round(self.dist_target, 2),
                "dist_other": round(self.dist_other, 2), "position": round(self.position, 3)}


@dataclass(frozen=True)
class Plan:
    version: str
    side: str
    target: str
    entry: float
    stop: float
    tp1: float
    tp2: float | None
    stop_pts: float
    risk_usd: float
    size: int
    skip: str
    trigger: str
    note: str

    @property
    def skipped(self) -> bool:
        return bool(self.skip)

    def to_dict(self) -> dict:
        return {"version": self.version, "side": self.side, "target": self.target,
                "entry": round(self.entry, 2), "stop": round(self.stop, 2),
                "tp1": round(self.tp1, 2), "tp2": None if self.tp2 is None else round(self.tp2, 2),
                "stop_pts": round(self.stop_pts, 2), "risk_usd": round(self.risk_usd, 2),
                "size": self.size, "skip": self.skip, "trigger": self.trigger, "note": self.note}


@dataclass(frozen=True)
class Grade:
    first_touch: str
    first_touch_time: str
    onh_time: str
    onl_time: str
    both: bool
    correct: bool | None
    result: str
    sim_usd: float | None
    size: int
    version: str
    bars: int

    def to_dict(self) -> dict:
        return {"first_touch": self.first_touch, "first_touch_time": self.first_touch_time,
                "onh_time": self.onh_time, "onl_time": self.onl_time, "both": self.both,
                "correct": self.correct, "result": self.result, "sim_usd": self.sim_usd,
                "size": self.size, "version": self.version, "bars": self.bars}


# --------------------------------------------------------------------------- levels
def overnight_window(day: dt.date, cutoff: str = "09:25") -> tuple[dt.datetime, dt.datetime]:
    """18:00 the evening before, to the cutoff on the session day."""
    from kings_tower.clock import NY, hm

    hour, minute = hm(cutoff)
    start = dt.datetime(day.year, day.month, day.day, 18, 0, tzinfo=NY) - dt.timedelta(days=1)
    end = dt.datetime(day.year, day.month, day.day, hour, minute, tzinfo=NY)
    return start, end


# A tape that starts at midnight still has dozens of bars, but it has lost
# the 18:00 open. Do not call that a full overnight.
OPEN_SLACK = dt.timedelta(minutes=15)


def overnight(bars: list[Bar], day: dt.date, cutoff: str = "09:25") -> Levels | None:
    start, end = overnight_window(day, cutoff)
    window = [bar for bar in bars if start <= bar.t < end]
    if len(window) < MIN_BARS:
        return None
    first = min(window, key=lambda bar: bar.t)
    if first.t - start > OPEN_SLACK:
        return None
    high = max(window, key=lambda bar: bar.h)
    low = min(window, key=lambda bar: bar.l)
    label = f"18:00 to {cutoff} ET"
    return Levels(
        onh=round(high.h, 2),
        onl=round(low.l, 2),
        onh_time=high.t.strftime("%H:%M"),
        onl_time=low.t.strftime("%H:%M"),
        bars=len(window),
        window=label,
    )


# --------------------------------------------------------------------------- the call
def call_for(levels: Levels, anchor: float) -> Call:
    """Lean toward the level price is closer to.

    ``confidence`` is the closeness share: 1.0 when the anchor sits on one
    level, 0.5 when the two levels are equally far away. It is a plain ratio,
    not a probability and not a model output.
    """
    span = max(levels.onh - levels.onl, TICK)
    up = max(0.0, levels.onh - anchor)
    down = max(0.0, anchor - levels.onl)
    if up == down == 0:
        up = down = span / 2
    target, other = ("ONH", "ONL") if up <= down else ("ONL", "ONH")
    near, far = (up, down) if up <= down else (down, up)
    share = 0.5 if near + far <= 0 else far / (near + far)
    position = min(1.0, max(0.0, (anchor - levels.onl) / span))
    return Call(
        side="long" if target == "ONH" else "short",
        target=target,
        anchor=round(anchor, 2),
        confidence=round(share, 3),
        dist_target=round(near, 2),
        dist_other=round(far, 2),
        position=round(position, 3),
    )


# --------------------------------------------------------------------------- the plan
def stop_points(levels: Levels) -> float:
    return tick_round(max(MIN_STOP, levels.range * STOP_SHARE))


def size_for(risk_per_contract: float) -> int:
    for size in (3, 2, 1):
        if size * risk_per_contract <= LADDER:
            return size
    return 0


def second_target(levels: Levels, call: Call) -> float | None:
    """A reference level only. It is not graded and it is not a target order."""
    sign = 1 if call.target == "ONH" else -1
    level = levels.onh if sign == 1 else levels.onl
    run = max(MIN_STOP, levels.range * 0.43)
    return tick_round(level + sign * run)


def make_plan(levels: Levels, call: Call, anchor: float, version: str = "premarket") -> Plan:
    sign = 1 if call.target == "ONH" else -1
    level = levels.onh if sign == 1 else levels.onl
    stop_pts = stop_points(levels)
    entry = tick_round(anchor)
    stop = tick_round(entry - sign * stop_pts)
    tp1 = tick_round(level - sign * TICK)
    per_contract = round(stop_pts * POINT_VALUE + 2 * TICK * POINT_VALUE + ROUND_TURN, 2)
    size = size_for(per_contract)
    skip = ""
    if abs(level - entry) < MIN_GAP:
        skip = f"Level is under {MIN_GAP:.0f} points away."
    elif size == 0:
        skip = "Risk does not fit the $1,000 ladder."
    when = "9:30 open" if version == "premarket" else "9:31 open"
    trigger = (
        f"Market {'buy' if sign == 1 else 'sell'} at the {when} "
        f"when {call.target} has not traded through yet."
    )
    note = "One tick inside the level for the target. Stop fixed. Flat at the close."
    return Plan(version=version, side=call.side, target=call.target, entry=entry, stop=stop,
                tp1=tp1, tp2=second_target(levels, call), stop_pts=stop_pts,
                risk_usd=round(size * per_contract, 2), size=size, skip=skip,
                trigger=trigger, note=note)


# --------------------------------------------------------------------------- grading
def rth_bars(bars: list[Bar], day: dt.date, close_min: int = 960) -> list[Bar]:
    from kings_tower.clock import NY

    start = dt.datetime(day.year, day.month, day.day, 9, 30, tzinfo=NY)
    end = dt.datetime(day.year, day.month, day.day, close_min // 60, close_min % 60, tzinfo=NY)
    return [bar for bar in bars if start <= bar.t <= end]


def _first_touch(rows: list[Bar], levels: Levels) -> tuple[str, str, str, bool]:
    high_at = next((bar for bar in rows if bar.h >= levels.onh), None)
    low_at = next((bar for bar in rows if bar.l <= levels.onl), None)
    onh_time = high_at.t.strftime("%H:%M") if high_at else ""
    onl_time = low_at.t.strftime("%H:%M") if low_at else ""
    if high_at is None and low_at is None:
        return "neither", "", "", False
    both = high_at is not None and low_at is not None
    if high_at is None:
        return "ONL", onl_time, onh_time, both
    if low_at is None:
        return "ONH", onh_time, onl_time, both
    if high_at.t < low_at.t:
        return "ONH", onh_time, onl_time, both
    if low_at.t < high_at.t:
        return "ONL", onl_time, onh_time, both
    return "same bar", onh_time, onl_time, both


def _simulate(rows: list[Bar], sign: int, entry: float, stop: float,
              target: float) -> tuple[str, float | None, str]:
    """Stop is checked first on each bar. The target needs a one tick trade-through."""
    if not rows:
        return "skipped: no session bars", None, ""
    for bar in rows:
        if (bar.l <= stop) if sign == 1 else (bar.h >= stop):
            fill = min(stop, bar.o) if sign == 1 else max(stop, bar.o)
            money = round(sign * (fill - sign * TICK - entry) * POINT_VALUE - ROUND_TURN, 2)
            return "stop", money, bar.t.strftime("%H:%M")
        if (bar.h >= target + TICK) if sign == 1 else (bar.l <= target - TICK):
            money = round(sign * (target - entry) * POINT_VALUE - ROUND_TURN, 2)
            return "target", money, bar.t.strftime("%H:%M")
    last = rows[-1].c
    money = round(sign * (last - sign * TICK - entry) * POINT_VALUE - ROUND_TURN, 2)
    return "time exit", money, rows[-1].t.strftime("%H:%M")


def levels_from_dict(raw: dict | None) -> Levels | None:
    """Rebuild a stored level set. Returns None when the row is incomplete."""
    if not isinstance(raw, dict):
        return None
    try:
        onh = float(raw["onh"])
        onl = float(raw["onl"])
    except (KeyError, TypeError, ValueError):
        return None
    if onh <= onl:
        return None
    return Levels(onh=onh, onl=onl, onh_time=str(raw.get("onh_time") or ""),
                  onl_time=str(raw.get("onl_time") or ""), bars=int(raw.get("bars") or 0),
                  window=str(raw.get("window") or "18:00-09:25 ET"))


def call_from_dict(raw: dict | None) -> Call | None:
    """Rebuild the call that was stored with a plan. None when it is incomplete."""
    if not isinstance(raw, dict):
        return None
    side = str(raw.get("side") or "")
    target = str(raw.get("target") or "")
    if side not in ("long", "short") or target not in ("ONH", "ONL"):
        return None
    try:
        anchor = float(raw["anchor"])
    except (KeyError, TypeError, ValueError):
        return None
    try:
        confidence = float(raw.get("confidence") if raw.get("confidence") is not None else 0.5)
        dist_target = float(raw.get("dist_target") or 0)
        dist_other = float(raw.get("dist_other") or 0)
        position = float(raw.get("position") or 0)
    except (TypeError, ValueError):
        return None
    return Call(side=side, target=target, anchor=anchor, confidence=confidence,
                dist_target=dist_target, dist_other=dist_other, position=position)


def plan_from_dict(raw: dict | None) -> Plan | None:
    """Rebuild a stored plan so it can be graded."""
    if not isinstance(raw, dict):
        return None
    try:
        entry = float(raw["entry"])
        stop = float(raw["stop"])
        tp1 = float(raw["tp1"])
    except (KeyError, TypeError, ValueError):
        return None
    side = str(raw.get("side") or "long")
    if side not in ("long", "short"):
        return None
    try:
        stop_pts = float(raw["stop_pts"])
    except (KeyError, TypeError, ValueError):
        stop_pts = round(abs(stop - entry), 2)
    return Plan(
        version=str(raw.get("version") or "premarket"), side=side,
        target=str(raw.get("target") or ("ONH" if side == "long" else "ONL")),
        entry=entry, stop=stop, tp1=tp1,
        tp2=float(raw["tp2"]) if isinstance(raw.get("tp2"), (int, float)) else None,
        stop_pts=stop_pts,
        risk_usd=float(raw.get("risk_usd") or 0.0),
        size=int(raw.get("size") or 0),
        skip=str(raw.get("skip") or ""),
        trigger=str(raw.get("trigger") or ""),
        note=str(raw.get("note") or ""),
    )


def first_touch(rows: list[Bar], levels: Levels) -> dict:
    """Which level traded first in these bars, and when."""
    first, first_time, other_time, both = _first_touch(rows, levels)
    return {"first": first, "time": first_time, "other_time": other_time, "both": both}


def grade(levels: Levels, call: Call, plan: Plan, bars: list[Bar], day: dt.date,
          close_min: int = 960) -> Grade | None:
    rows = rth_bars(bars, day, close_min)
    if len(rows) < MIN_BARS:
        return None
    first, first_time, other_time, both = _first_touch(rows, levels)
    correct = None if first not in ("ONH", "ONL") else first == call.target
    onh_time = first_time if first == "ONH" else other_time
    onl_time = first_time if first == "ONL" else other_time
    sim_usd: float | None = None
    result = "not graded"
    sign = 1 if plan.side == "long" else -1
    level = levels.onh if sign == 1 else levels.onl
    start = 0 if plan.version == "premarket" else 1
    if plan.skipped:
        result = f"skipped: {plan.skip}"
    elif start >= len(rows):
        result = "skipped: no entry bar"
    else:
        opened = rows[start].o
        if (opened >= level) if sign == 1 else (opened <= level):
            result = "skipped: open already past the level"
        elif abs(level - opened) < MIN_GAP:
            result = f"skipped: level under {MIN_GAP:.0f} points away"
        else:
            entry = tick_round(opened + sign * TICK)
            stop = tick_round(opened - sign * plan.stop_pts)
            outcome, per_contract, at = _simulate(rows[start:], sign, entry, stop, plan.tp1)
            result = f"{outcome} {at}".strip()
            if per_contract is not None:
                sim_usd = round(plan.size * per_contract, 2)
    return Grade(first_touch=first, first_touch_time=first_time, onh_time=onh_time,
                 onl_time=onl_time, both=both, correct=correct, result=result,
                 sim_usd=sim_usd, size=plan.size, version=plan.version, bars=len(rows))
