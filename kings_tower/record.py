"""Read the King's Call record. Read only, always.

Three sources, in order:
  1. the live notebook (SQLite), opened with ``mode=ro`` so a write cannot land;
  2. a record JSON file in the King's Call folder;
  3. a sample record built in this package, used when neither is there.

This module never imports the King's Call package, never calls its jobs and
never writes into its folder. If the folder is missing or the tables are empty,
it says why and falls back. Demo mode always uses the sample.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

TABLES = ("levels", "calls", "plans")


@dataclass
class Record:
    source: str                     # notebook | record-file | sample
    reason: str = ""                # why the notebook was not used
    home: Path | None = None
    plans: list[dict] = field(default_factory=list)
    levels: list[dict] = field(default_factory=list)
    calls: list[dict] = field(default_factory=list)
    journal: list[dict] = field(default_factory=list)

    @property
    def available(self) -> bool:
        return bool(self.plans or self.levels or self.journal)

    def label(self) -> str:
        return {"notebook": "King's Call notebook", "record-file": "King's Call record file",
                "sample": "Sample record"}.get(self.source, self.source)


# --------------------------------------------------------------------------- discovery
def looks_like_kings_call(path: Path) -> bool:
    path = Path(path)
    if not path.is_dir():
        return False
    return any((
        (path / "kings_call" / "engine.py").is_file(),
        (path / "data" / "kings_call.db").is_file(),
        (path / "seed" / "kings_call_record.json").is_file(),
        (path / "kc.py").is_file(),
    ))


def find_home(settings) -> Path | None:
    """A folder, never a guess at somebody's user name."""
    explicit = str(getattr(settings, "kings_call_home", "") or "").strip()
    if explicit:
        candidate = Path(explicit).expanduser()
        return candidate if looks_like_kings_call(candidate) else None
    for candidate in (Path.home() / "kings-call-python", Path.home() / "kings-call"):
        if looks_like_kings_call(candidate):
            return candidate
    return None


def database_path(home: Path) -> Path:
    override = os.environ.get("KC_DB", "").strip()
    return Path(override).expanduser() if override else Path(home) / "data" / "kings_call.db"


def readonly_uri(path: Path) -> str:
    """A SQLite read-only URI. Spaces and other odd characters stay in the path."""
    return "file:" + quote(str(path), safe="/") + "?mode=ro"


# --------------------------------------------------------------------------- notebook
def read_notebook(home: Path) -> Record:
    path = database_path(home)
    record = Record("notebook", home=Path(home))
    if not path.is_file():
        record.reason = "No notebook database yet."
        return record
    try:
        connection = sqlite3.connect(readonly_uri(path), uri=True, timeout=3)
    except sqlite3.Error as exc:
        record.reason = f"The notebook could not be opened ({type(exc).__name__})."
        return record
    try:
        for table in TABLES:
            try:
                rows = connection.execute(f"SELECT date, version, data FROM {table}").fetchall()
            except sqlite3.Error:
                continue
            record.__dict__[table] = [_row(payload, day, version)
                                      for day, version, payload in rows if payload]
        try:
            rows = connection.execute("SELECT date, data FROM journal").fetchall()
        except sqlite3.Error:
            rows = []
        record.journal = [_row(payload, day) for day, payload in rows if payload]
    finally:
        connection.close()
    if not record.available:
        record.reason = "The notebook has no rows yet."
    return record


def _row(payload: str, day: str, version: str | None = None) -> dict:
    try:
        value = json.loads(payload)
    except (TypeError, json.JSONDecodeError):
        value = {}
    if not isinstance(value, dict):
        value = {}
    value.setdefault("date", str(day)[:10])
    if version:
        value.setdefault("version", version)
    return value


# --------------------------------------------------------------------------- record file
def read_record_file(path: Path) -> Record | None:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(raw, dict):
        return None
    record = Record("record-file", home=Path(path).parent)
    record.levels = [row for row in raw.get("daily_levels") or [] if isinstance(row, dict)]
    record.calls = [row for row in raw.get("onl_calls") or [] if isinstance(row, dict)]
    record.plans = [row for row in raw.get("trade_plans") or [] if isinstance(row, dict)]
    record.journal = [row for row in raw.get("journal") or [] if isinstance(row, dict)]
    return record if record.available else None


# --------------------------------------------------------------------------- sample
def sample_record(day: dt.date | None = None) -> Record:
    """A small made-up history. Dates follow the real clock, so demo always works."""
    today = day or dt.date.today()
    base = 26_180.0
    record = Record("sample", reason="Sample record: the King's Call folder was not used.")
    rows = 13
    for index in range(rows):
        when = today - dt.timedelta(days=rows - index)
        if when.weekday() >= 5:
            continue
        swing = 60 + (index % 5) * 22
        onl = round((base + index * 34 - swing) / 0.25) * 0.25
        onh = round((base + index * 34 + swing) / 0.25) * 0.25
        record.levels.append({
            "date": when.isoformat(), "onh": onh, "onl": onl,
            "onh_time": "Wed 08:10" if index % 2 else "Tue 22:40",
            "onl_time": "Tue 18:20" if index % 2 else "Wed 04:15",
            "on_window": "18:00-09:25 ET", "avg14": 214.5,
        })
        target = "ONH" if index % 2 else "ONL"
        side = "long" if target == "ONH" else "short"
        anchor = round((onh - 40) / 0.25) * 0.25 if side == "long" else round((onl + 40) / 0.25) * 0.25
        stop_pts = round((onh - onl) * 0.30 / 0.25) * 0.25
        record.plans.append({
            "date": when.isoformat(), "version": "premarket", "side": side,
            "target_level": target, "entry": anchor,
            "stop": round(anchor - stop_pts, 2) if side == "long" else round(anchor + stop_pts, 2),
            "tp1": round(onh - 0.25, 2) if side == "long" else round(onl + 0.25, 2),
            "stop_pts": stop_pts, "size_mnq": 2 if index % 3 else 3,
        })
        if index < rows - 1:
            hit = index % 3 != 1
            record.journal.append({
                "date": when.isoformat(), "call": target, "first_touch": target if hit else ("ONL" if target == "ONH" else "ONH"),
                "first_touch_time": "10:12" if hit else "11:48",
                "call_correct": 1 if hit else 0,
                "sim_e1b_result": "TP1 10:12" if hit else "stop 11:48",
                "sim_e1b_usd": 96.0 if hit else -152.0,
                "sim_usd": (96.0 if hit else -152.0) * (3 if index % 3 == 0 else 2),
                "graded_at": f"{when.isoformat()}T16:30:00-05:00",
            })
    today_row = today.isoformat()
    if today.weekday() < 5 and not any(row["date"] == today_row for row in record.levels):
        onh, onl = 26_588.0, 26_252.0
        record.levels.append({"date": today_row, "onh": onh, "onl": onl, "onh_time": "",
                              "onl_time": "", "on_window": "18:00-09:25 ET"})
        record.plans.append({"date": today_row, "version": "premarket", "side": "long",
                             "target_level": "ONH", "entry": 26_512.0, "stop": 26_411.0,
                             "tp1": 26_587.75, "stop_pts": 101.0, "size_mnq": 2})
    return record


# --------------------------------------------------------------------------- loading
def load(settings=None, day: dt.date | None = None) -> Record:
    demo = bool(getattr(settings, "demo", False))
    if demo:
        return sample_record(day)
    home = find_home(settings) if settings is not None else None
    if home is not None:
        notebook = read_notebook(home)
        if notebook.available:
            return notebook
        seed = home / "seed" / "kings_call_record.json"
        if seed.is_file():
            from_file = read_record_file(seed)
            if from_file is not None:
                from_file.home = home
                return from_file
        notebook.reason = notebook.reason or "The notebook is empty."
        sample = sample_record(day)
        sample.reason = f"King's Call folder found, but no rows were readable. Showing the sample record."
        return sample
    sample = sample_record(day)
    sample.reason = ("No King's Call folder found. Showing the sample record. "
                     "Set kings_call_home in the config to point at yours.")
    return sample


# --------------------------------------------------------------------------- helpers
def rows_for(record: Record, table: str, day: str) -> list[dict]:
    return [row for row in getattr(record, table, []) or [] if str(row.get("date") or "")[:10] == day]


def plan_for(record: Record, day: str) -> dict | None:
    rows = rows_for(record, "plans", day)
    for version in ("open", "premarket"):
        found = next((row for row in rows if row.get("version") == version), None)
        if found:
            return found
    return rows[-1] if rows else None


def levels_for(record: Record, day: str) -> dict | None:
    rows = rows_for(record, "levels", day)
    return max(rows, key=lambda row: 1 if row.get("version") == "open" else 0) if rows else None


def journal_for(record: Record, day: str) -> dict | None:
    rows = rows_for(record, "journal", day)
    return rows[0] if rows else None


def pnl_of(row: dict) -> float | None:
    for key in ("sim_usd", "sim_e1b_usd"):
        value = row.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    return None


def is_graded(row: dict) -> bool:
    """A day counts only after it has been marked right or wrong."""
    return row.get("call_correct") in (0, 1, True, False)


def summary(journal: list[dict]) -> dict:
    graded = [row for row in journal if is_graded(row)]
    wins = sum(1 for row in graded if row.get("call_correct") in (1, True))
    money = [value for value in (pnl_of(row) for row in graded) if value is not None]
    total = round(sum(money), 2) if money else None
    graded_days = len(graded)
    return {
        "days": graded_days,
        "wins": wins,
        "losses": graded_days - wins,
        "label": f"{wins}-{graded_days - wins}" if graded_days else "—",
        "win_rate": round(wins / graded_days, 4) if graded_days else None,
        "sim_pnl": total,
        "graded_days": graded_days,
        "best": round(max(money), 2) if money else None,
        "worst": round(min(money), 2) if money else None,
    }


def recent_journal(record: Record, limit: int = 20) -> list[dict]:
    rows = [row for row in record.journal if row.get("date")]
    rows.sort(key=lambda row: str(row.get("date")), reverse=True)
    return rows[:limit]


def heatmap(record: Record, limit: int = 40) -> list[dict]:
    cells = []
    for row in record.journal:
        if not is_graded(row):
            continue
        value = pnl_of(row)
        if value is None or not row.get("date"):
            continue
        cells.append({"date": str(row["date"])[:10], "pnl": round(value, 2),
                      "correct": row.get("call_correct")})
    cells.sort(key=lambda cell: cell["date"])
    return cells[-limit:]
