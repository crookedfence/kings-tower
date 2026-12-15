"""The daily clock: plan, update and grade, on trading days only.

These jobs write to the tower's own state directory and nowhere else. They read
the tape and the record. There is no order route in this file, or anywhere in
this package.
"""

from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

from kings_tower import clock, prices, record as records, state, trade
from kings_tower.server import App


def _anchor_for(slot: str, rows, day: dt.date) -> float | None:
    if not rows:
        return None
    if slot == "update":
        open_bar = dt.datetime(day.year, day.month, day.day, *clock.hm("09:30"), tzinfo=clock.NY)
        for bar in rows:
            if bar.t >= open_bar:
                return bar.o
    cutoff = dt.datetime(day.year, day.month, day.day,
                         *clock.hm("09:25" if slot == "plan" else "09:30"), tzinfo=clock.NY)
    before = [bar for bar in rows if bar.t < cutoff]
    return before[-1].c if before else None


def run_slot(slot: str, settings, now: dt.datetime | None = None, fetcher=None,
             base: Path | None = None) -> dict:
    """Make one plan, update or grade. Returns a short result, never raises."""
    when = clock.as_et(now)
    day = when.date()
    session = clock.session(day)
    if not session.trade:
        return {"ok": False, "slot": slot, "note": f"{day} is not a trading day ({session.reason})."}
    tape = prices.tape(settings, force=True, fetcher=fetcher, now=when, span=prices.JOB_RANGE)
    if not tape.ok:
        return {"ok": False, "slot": slot, "note": tape.reason or "No price tape."}

    stored = state.read_day(day, base)
    previous = (stored.get("plan") or {}).get("plan")
    cutoff = "09:25" if slot == "plan" else "09:30"
    levels = None
    if slot == "grade" and stored.get("plan") and stored["plan"].get("levels"):
        levels = trade.levels_from_dict(stored["plan"]["levels"])
    if levels is None:
        levels = trade.overnight(tape.rows, day, cutoff)
    if levels is None:
        return {"ok": False, "slot": slot,
                "note": "Not enough overnight bars to set a level. Nothing written."}

    if slot == "grade":
        source = previous
        plan = trade.plan_from_dict(source) if source else None
        stored_call = trade.call_from_dict((stored.get("plan") or {}).get("call"))
        if plan is None:
            anchor = _anchor_for("plan", tape.rows, day) or levels.mid
            call = stored_call or trade.call_for(levels, anchor)
            plan = trade.make_plan(levels, call, anchor, "premarket")
        else:
            # Keep the call that was saved with the plan. Rebuilding it from the
            # rounded entry can flip the side when price sat on the midpoint.
            call = stored_call or trade.call_for(levels, plan.entry)
        result = trade.grade(levels, call, plan, tape.rows, day, session.close_min)
        if result is None:
            return {"ok": False, "slot": slot,
                    "note": "The session is not complete enough to grade. Nothing written."}
        note = f"Graded: {result.result}" + (" · call right" if result.correct else
                                              " · call wrong" if result.correct is False else "")
        payload = {"levels": levels.to_dict(), "call": call.to_dict(),
                   "plan": plan.to_dict(), "grade": result.to_dict(), "note": note}
    else:
        anchor = _anchor_for(slot, tape.rows, day)
        if anchor is None:
            return {"ok": False, "slot": slot,
                    "note": "No price at the slot time. Nothing written."}
        call = trade.call_for(levels, anchor)
        plan = trade.make_plan(levels, call, anchor, "premarket" if slot == "plan" else "open")
        note = plan.skip or f"{call.side.capitalize()} {call.target} · size {plan.size} MNQ"
        payload = {"levels": levels.to_dict(), "call": call.to_dict(),
                   "plan": plan.to_dict(), "note": note}

    written = state.write_slot(day.isoformat(), slot, payload, base=base, now=when)
    return {"ok": True, "slot": slot, "note": payload["note"],
            "day": day.isoformat(), "written": written}


# How long to wait before trying a job again after it could not be written.
RETRY_SECONDS = 15 * 60


def pending_jobs(moment: dt.datetime | None = None, base: Path | None = None) -> list[tuple[dt.date, str]]:
    """Jobs whose clock time has passed and that have not been saved yet.

    Today is included when it is a trading day. Yesterday is included when
    yesterday traded, so a wake-up the next morning or on Saturday still
    finishes the missed day. Older days are left alone: the price feed no
    longer has their bars.
    """
    when = clock.as_et(moment)
    days = []
    if clock.session(when.date()).trade:
        days.append(when.date())
    yesterday = when.date() - dt.timedelta(days=1)
    if clock.session(yesterday).trade:
        days.append(yesterday)
    jobs = []
    for day in sorted(set(days)):
        stored = state.read_day(day, base)
        for slot, _hm, _label in clock.SLOTS:
            if clock.slot_moment(day, slot) <= when and not stored.get(slot):
                jobs.append((day, slot))
    return jobs


def serve(settings, *, phone=None, poll: float = 20.0, now_fn=clock.now_et,
          max_loops: int | None = None, fetcher=None, base: Path | None = None) -> int:
    """Run each job once. A missed job runs when the computer wakes."""
    loops = 0
    tried: dict[tuple[str, str], float] = {}
    try:
        while True:
            now = now_fn()
            for day, slot in pending_jobs(now, base):
                key = (day.isoformat(), slot)
                last = tried.get(key)
                if last is not None and time.monotonic() - last < RETRY_SECONDS:
                    continue
                tried[key] = time.monotonic()
                moment = clock.slot_moment(day, slot) + dt.timedelta(minutes=1)
                try:
                    result = run_slot(slot, settings, now=moment, fetcher=fetcher, base=base)
                except Exception as exc:
                    print(f"[{now.isoformat(timespec='seconds')}] {day.isoformat()} {slot}: "
                          f"failed ({type(exc).__name__}). Will try again later.", flush=True)
                    continue
                print(f"[{now.isoformat(timespec='seconds')}] {day.isoformat()} {slot}: "
                      f"{result.get('note')}", flush=True)
            loops += 1
            if max_loops is not None and loops >= max_loops:
                return 0
            time.sleep(max(1.0, poll))
    except KeyboardInterrupt:
        return 0
    finally:
        if phone is not None:
            phone.stop()


def start_phone(settings):
    """Serve the phone page when sharing is on. Returns the App or None."""
    share = getattr(settings, "share", None)
    if share is None or not share.enabled:
        return None
    app = App(settings, host=share.bind, port=share.port, allow_query_pin=False)
    try:
        return app.start()
    except OSError as exc:
        print(f"Phone page not started: {type(exc).__name__} on {share.bind}:{share.port}",
              flush=True)
        return None
