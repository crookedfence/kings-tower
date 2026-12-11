"""What a bot is, and what the tower draws for it.

A bot reads a read-only context and returns one pad view. It never writes.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Context:
    """Read-only inputs for one snapshot build."""

    day: dt.date
    now: dt.datetime
    phase: Any
    session: Any
    record: Any
    tape: Any
    day_run: dict = field(default_factory=dict)
    settings: Any = None

    @property
    def day_key(self) -> str:
        return self.day.isoformat()

    @property
    def is_today(self) -> bool:
        return self.now.date() == self.day


@dataclass
class Pad:
    """One pad in the tower: a bot, or an empty slot."""

    id: str
    name: str
    strategy: str
    live: bool = True
    coming_soon: bool = False
    status: str = ""
    signal: str = "—"
    source: str = ""
    plan: dict | None = None
    levels: dict | None = None
    grade: dict | None = None
    record: dict = field(default_factory=dict)
    timeline: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    tone: str = "idle"

    def to_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name, "strategy": self.strategy, "live": self.live,
            "coming_soon": self.coming_soon, "status": self.status, "signal": self.signal,
            "source": self.source, "plan": self.plan, "levels": self.levels,
            "grade": self.grade, "record": self.record, "timeline": self.timeline,
            "notes": self.notes, "tone": self.tone,
        }


class Bot:
    """Base class. Subclass it, set the fields, and return a Pad."""

    id: str = ""
    name: str = ""
    strategy: str = ""
    live: bool = True
    priority: int = 100

    def snapshot(self, ctx: Context) -> Pad:  # pragma: no cover - interface
        raise NotImplementedError
