from __future__ import annotations

from typing import NamedTuple


class State(NamedTuple):
    """What is read from the player's ship at one moment."""
    pos: tuple
    dir: tuple          # where the nose points, length 1; 0, 0, 0 if a character in a city has lost it
    up: tuple           # where the ship's top points, length 1
    hp: float
    hp_max: int
    map: int
    phase: int          # 0 flying, 3 fallen, 5 landed, which is also how it walks in a city
    shield: float = 0.0
