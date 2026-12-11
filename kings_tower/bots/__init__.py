"""The bot registry. This is the one place a strategy is added.

    from kings_tower.bots import Bot, register

    @register
    class MyBot(Bot):
        id = "my_bot"
        name = "My Bot"
        strategy = "What it watches"
        def snapshot(self, ctx): ...

Then add one line to ``BUILTIN`` below. Empty pads read as Coming Soon.
"""

from __future__ import annotations

import importlib

from kings_tower.bots.base import Bot, Context, Pad
from kings_tower.bots.coming_soon import pad_for

PAD_TOTAL = 4

_REGISTRY: list[Bot] = []


def register(cls: type[Bot]) -> type[Bot]:
    """Register a bot class. Returns the class, so it works as a decorator."""
    if not cls.id or not cls.name:
        raise ValueError("A bot needs an id and a name.")
    if any(bot.id == cls.id for bot in _REGISTRY):
        raise ValueError(f"A bot with id {cls.id!r} is already registered.")
    _REGISTRY.append(cls())
    return cls


def unregister(bot_id: str) -> None:
    _REGISTRY[:] = [bot for bot in _REGISTRY if bot.id != bot_id]


def registry() -> list[Bot]:
    return sorted(_REGISTRY, key=lambda bot: (bot.priority, bot.name))


def pads(ctx: Context, total: int = PAD_TOTAL) -> list[Pad]:
    built = [bot.snapshot(ctx) for bot in registry()]
    built.sort(key=lambda pad: pad.coming_soon)
    while len(built) < total:
        built.append(pad_for(len(built) + 1))
    return built[:total]


# Register the built-in strategies. One line per bot.
BUILTIN = ("kings_tower.bots.the_call",)

for _module in BUILTIN:
    importlib.import_module(_module)
