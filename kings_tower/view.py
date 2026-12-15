"""Build the one view model the window and the phone page both draw.

Nothing here writes. It reads the record, the tape and the tower's own day run,
asks every registered bot for a pad, and returns plain data for the page.
"""

from __future__ import annotations

import datetime as dt

from kings_tower import clock, config, prices, record as records, state
from kings_tower.bots import Context, pads

VERSION = "1.0.0"
SAFETY = "Read-only. It never places, changes or cancels a trade."


def focus_day(record, today: dt.date) -> dt.date:
    """Today when the record has it, otherwise the newest day it does have."""
    days = sorted({str(row.get("date"))[:10] for row in record.plans if row.get("date")})
    if today.isoformat() in days or not days:
        return today
    try:
        newest = dt.date.fromisoformat(days[-1])
    except ValueError:
        return today
    return newest if (today - newest).days <= 10 else today


def build(settings, now: dt.datetime | None = None, public: bool = False,
          fetcher=None) -> dict:
    when = clock.as_et(now)
    today = when.date()
    current_phase = clock.phase(when)
    record = records.load(settings, today)
    day = focus_day(record, today)
    session = clock.session(day)
    tape = prices.tape(settings, fetcher=fetcher, now=when)
    day_run = state.read_day(day)
    ctx = Context(day=day, now=when, phase=current_phase, session=session, record=record,
                  tape=tape, day_run=day_run, settings=settings)
    pad_views = [pad.to_dict() for pad in pads(ctx)]
    summary = records.summary(record.journal)
    journal_today = records.journal_for(record, day.isoformat())
    today_pnl = records.pnl_of(journal_today) if journal_today else None

    warnings = []
    if not tape.ok:
        warnings.append(tape.reason or "The price tape is offline.")
    if record.source == "sample":
        warnings.append(record.reason)

    demo = bool(getattr(settings, "demo", False))
    view = {
        "ok": True if demo else bool(tape.ok),
        "app": "Kings Tower",
        "version": VERSION,
        "generated_at": when.isoformat(timespec="seconds"),
        "demo": demo,
        "mode": "demo" if demo else "live",
        "focus_day": day.isoformat(),
        "session": {
            **current_phase.to_dict(),
            "day_trade": session.trade,
            "day_reason": session.reason,
            "day_close_min": session.close_min,
            "next": clock.next_slot(when),
            "slots": [{"key": key, "label": label, "at": hm}
                      for key, hm, label in clock.SLOTS],
        },
        "contract": clock.contract_for(day, getattr(settings, "contract", "auto")).to_dict(),
        "hq": {
            "bots_live": sum(1 for pad in pad_views if pad["live"]),
            "pads_open": sum(1 for pad in pad_views if pad["coming_soon"]),
            "signals": [{"id": pad["id"], "name": pad["name"], "signal": pad["signal"],
                         "status": pad["status"]} for pad in pad_views if pad["live"]],
            "today_pnl": today_pnl,
            "sim_pnl": summary["sim_pnl"],
            "record": summary["label"],
            "win_rate": summary["win_rate"],
        },
        "pads": pad_views,
        "record_source": {
            "kind": record.source,
            "label": record.label(),
            "reason": record.reason,
            "available": record.available,
            "days": len({str(row.get("date"))[:10] for row in record.plans if row.get("date")}),
        },
        "performance": {
            "summary": summary,
            "cells": records.heatmap(record),
            "journal": [
                {"date": row.get("date"), "call": row.get("call") or "—",
                 "first_touch": row.get("first_touch") or "—",
                 "time": row.get("first_touch_time") or "",
                 "correct": row.get("call_correct"),
                 "result": row.get("sim_e1b_result") or "",
                 "pnl": records.pnl_of(row)}
                for row in records.recent_journal(record, 24)
            ],
        },
        "tape": {
            "ok": tape.ok, "source": tape.source, "reason": tape.reason,
            "symbol": tape.symbol,
            "last": round(tape.rows[-1].c, 2) if tape.rows else None,
            "bars": [bar.to_dict() for bar in tape.rows[-40:]],
            "fetched_at": tape.fetched_at,
        },
        "warnings": warnings,
        "safety": SAFETY,
    }
    if not public:
        share = getattr(settings, "share", None)
        view["share"] = {
            "enabled": bool(getattr(share, "enabled", False)),
            "bind": getattr(share, "bind", config.DEFAULT_BIND),
            "port": getattr(share, "port", config.DEFAULT_PORT),
            "pin": getattr(share, "pin", ""),
        }
    return view


def public(view: dict) -> dict:
    """Drop anything a phone should not see (PIN, host names, absolute paths)."""
    clean = dict(view)
    clean.pop("share", None)
    return clean


def status_text(view: dict) -> str:
    lines = [
        "Kings Tower",
        f"Session: {view['session']['label']} · {view['session']['clock']}",
        f"Focus day: {view['focus_day']}",
        f"Record: {view['record_source']['label']}",
        f"Tape: {view['tape']['source'] if view['tape']['ok'] else 'offline'}",
    ]
    for pad in view["pads"]:
        if pad["coming_soon"]:
            continue
        lines.append(f"{pad['name']}: {pad['status']} · {pad['signal']}")
    for warning in view["warnings"]:
        lines.append(f"Note: {warning}")
    lines.append(view["safety"])
    return "\n".join(lines)
