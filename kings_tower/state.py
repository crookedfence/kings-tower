"""The tower's own day record.

The plan, update and grade that this app makes are written here, under the
XDG state directory. Nothing is written into the King's Call folder.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from kings_tower.config import state_dir

SLOT_ORDER = ("plan", "update", "grade")


def runs_dir(base: Path | None = None) -> Path:
    return Path(base) if base else state_dir() / "runs"


def day_path(day: str | dt.date, base: Path | None = None) -> Path:
    text = day.isoformat() if isinstance(day, dt.date) else str(day)[:10]
    return runs_dir(base) / f"{text}.json"


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.chmod(temp, 0o600)
    temp.replace(path)


def read_day(day: str | dt.date, base: Path | None = None) -> dict:
    path = day_path(day, base)
    if not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


@dataclass
class DayRun:
    date: str
    plan: dict | None = None
    update: dict | None = None
    grade: dict | None = None
    notes: list[str] = field(default_factory=list)
    updated_at: str = ""

    def to_dict(self) -> dict:
        return {"date": self.date, "plan": self.plan, "update": self.update,
                "grade": self.grade, "notes": self.notes, "updated_at": self.updated_at}


def write_slot(date: str, slot: str, payload: dict, base: Path | None = None,
               now: dt.datetime | None = None) -> dict:
    """Store one slot's result for a day. Replaces only that slot."""
    if slot not in SLOT_ORDER:
        raise ValueError(f"Unknown slot {slot!r}")
    day = str(date)[:10]
    stored = read_day(day, base)
    run = DayRun(date=day, plan=stored.get("plan"), update=stored.get("update"),
                 grade=stored.get("grade"), notes=list(stored.get("notes") or []))
    stamp = (now or dt.datetime.now(dt.timezone.utc)).isoformat(timespec="seconds")
    setattr(run, slot, {**payload, "at": stamp})
    run.updated_at = stamp
    note = str(payload.get("note") or "")
    if note and note not in run.notes:
        run.notes = (run.notes + [note])[-8:]
    written = run.to_dict()
    _write(day_path(day, base), written)
    return written


def recent(days: int = 14, base: Path | None = None) -> list[dict]:
    folder = runs_dir(base)
    if not folder.is_dir():
        return []
    files = sorted(folder.glob("*.json"), reverse=True)[: max(1, days)]
    rows = []
    for path in files:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows
