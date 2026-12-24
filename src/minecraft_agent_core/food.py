"""Decide when to eat, what to eat and which known chest to try. Preferences come from knowledge."""
from math import dist

FULL = 20
HEALS = 18  # Minecraft heals slowly from this much hunger upward.


def hungry(state, rules):
    """True when low on food, or hurt while too hungry to heal."""
    return state["hunger"] <= rules["eat_below"] or state["health"] <= rules["heal_below"] and state["hunger"] < HEALS


def carried(stock, rules):
    return sum(stock.get(name, 0) for name in rules["eat"])


def choice(stock, rules):
    """The most preferred acceptable food in the inventory."""
    return next((name for name in rules["eat"] if stock.get(name)), None)


def nearest(chests, here, reach, tried=()):
    near = [tuple(c) for c in chests if tuple(c) not in tried and dist(c, here) <= reach]
    return min(near, key=lambda c: (dist(c, here), c), default=None)
