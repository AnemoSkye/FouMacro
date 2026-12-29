"""Everything the macro can do in the game."""
from __future__ import annotations

from .crafting import Crafting
from .fishing import Fishing
from .items import AutoPop, BiomeSelector, StrangeAndRandomizer
from .memory import MemoryMatch
from .merchant import Merchant
from .places import Chalice, Eden, Fischl, QuestBoard
from .upkeep import AntiAfk, AutoRoll, KeepAura


def all_routines() -> list:
    return [AutoPop(), Merchant(), Chalice(), BiomeSelector(), StrangeAndRandomizer(), KeepAura(), Crafting(),
            MemoryMatch(), Eden(), Fischl(), QuestBoard(), AutoRoll(), AntiAfk(), Fishing()]
