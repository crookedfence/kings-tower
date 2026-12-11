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


def _anchor_for(slot: str, rows, day: dt.date) -> float | None:
    from kings_tower.clock import NY, hm

    if not rows:
        return None
    if slot == "update":
        open_bar = dt.datetime(day.year, day.month, day.day, *hm("09:30"), tzinfo=NY)
        for bar in rows:
            if bar.t >= open_bar:
                return bar.o
    cutoff = dt.datetime(day.year, day.month, day.day,
                         *hm("09:25" if slot == "plan" else "09:30"), tzinfo=NY)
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
    tape = prices.tape(settings, force=True, fetcher=fetcher, now=when)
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
        if plan is None:
            anchor = _anchor_for("plan", tape.rows, day) or levels.mid
            call = trade.call_for(levels, anchor)
            plan = trade.make_plan(levels, call, anchor, "premarket")
        else:
            anchor = plan.entry
            call = trade.call_for(levels, anchor)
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


def serve(settings, *, phone=None, poll: float = 20.0, now_fn=clock.now_et,
          max_loops: int | None = None, fetcher=None, base: Path | None = None) -> int:
    """Wait for each slot on a trading day and run it once."""
    loops = 0
    try:
        while True:
            now = now_fn()
            for slot in clock.due_slots(now):
                if state.read_day(now.date(), base).get(slot):
                    continue
                result = run_slot(slot, settings, now=now, fetcher=fetcher, base=base)
                print(f"[{now.isoformat(timespec='seconds')}] {slot}: {result.get('note')}",
                      flush=True)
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
    from kings_tower.server import App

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
