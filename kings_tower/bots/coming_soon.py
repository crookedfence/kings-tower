"""An empty pad. It reads as Coming Soon until a strategy fills it."""

from __future__ import annotations

from kings_tower.bots.base import Pad


def pad_for(index: int) -> Pad:
    return Pad(
        id=f"empty_{index}",
        name=f"Pad {index}",
        strategy="No strategy yet",
        live=False,
        coming_soon=True,
        status="Coming soon",
        signal="—",
        tone="empty",
        notes=["Add a strategy in kings_tower/bots to fill this pad."],
    )
