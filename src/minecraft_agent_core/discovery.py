"""Work backwards from a thing nobody has planned for: what it takes, what of that is missing, and where that comes from."""
from collections import Counter

from .caesar import decide
from .production import Lacking


def missing(goal, quantity, carried, stored, knowledge, table=("crafting_table", "furnace")):
    """What no work the agents know would bring, or None when this cannot be made at all. Empty when they can start."""
    lacks = Counter()
    for _ in range(20):
        try:
            decide(goal, quantity, carried, Counter(stored)+lacks, {}, knowledge, set(table))
            return dict(lacks)
        except Lacking as exc:
            lacks.update(exc.items)
        except (KeyError, ValueError):
            return None
    return None


def origin(item, knowledge):
    """Where this comes from, as (place, words). The place is None for what the agents gather themselves, and both are when nobody knows."""
    rules = knowledge.policy["discovery"]
    if rule := knowledge.gather.get(item):
        return None, rules["ways"][rule["rule"]]
    place = knowledge.mechanics["origins"].get(item)
    return place, rules["places"][place]["words"] if place else None


def way(lacks, stock, knowledge):
    """What has to be had first to get at these things, such as a portal for the Nether, without what is there already."""
    places = {place for item in lacks if (place := origin(item, knowledge)[0])}
    needs = Counter()
    for place in sorted(places):
        for item, n in knowledge.policy["discovery"]["places"][place].get("needs", {}).items():
            needs[item] = max(needs[item], n)
    return {item: n-stock.get(item, 0) for item, n in needs.items() if n > stock.get(item, 0)}


def steps(wish, carried, stored, knowledge):
    """What can be done for a wish now: the thing itself, or something on the way to it. As (item, quantity) pairs."""
    lacks = missing(wish["goal"], wish["quantity"], carried, stored, knowledge)
    if lacks is None:
        return []
    if not lacks:
        return [(wish["goal"], wish["quantity"])]
    first = way(lacks, Counter(carried)+Counter(stored), knowledge)
    return [(item, n) for item, n in first.items() if item in knowledge.recipes and missing(item, n, carried, stored, knowledge) == {}]
