"""What goes into the furnaces at home, and when somebody has to see to them again. Knows no world and acts on nothing."""
from collections import Counter
from datetime import datetime, timedelta, timezone

from .mine import burns, lumps, smelted


def loads(stock, knowledge, most, only=None, least=1):
    """What to put in next: (raw item, how many, fuel) for each of at most so many furnaces. The most useful metal comes first, or `only` one.
    Some coal always stays for torches. Less than `least` of a metal waits for more."""
    rules, size, found = knowledge.policy["smelting"], knowledge.policy["outpost"]["stack"], []
    have = {fuel: stock.get(fuel, 0) for fuel in ("coal", "charcoal")}
    spare = sum(have.values())-rules["reserve"]
    for raw in rules["metals"]:
        left = stock.get(raw, 0) if only in (None, raw) else 0
        if left < least:
            continue
        while left > 0 and len(found) < most:
            # One kind of fuel for each furnace: what there is more of.
            fuel = max(have, key=have.get)
            n = min(left, size, int(min(spare, have[fuel])*burns(fuel, knowledge)))
            if n < 1:
                return found
            found.append((raw, n, fuel))
            left -= n
            have[fuel] -= lumps(n, fuel, knowledge)
            spare -= lumps(n, fuel, knowledge)
    return found


def done(entry, seconds, now=None):
    """Whether everything in this furnace should be smelted by now. It stands still while nobody is near, so this may be too early."""
    return datetime.fromisoformat(entry["at"])+timedelta(seconds=entry["count"]*seconds) <= (now or datetime.now(timezone.utc))


def inside(entries):
    """The metal that lies in the furnaces. It is neither in a chest nor in a bag, and still ours."""
    return sum((Counter({entry["item"]: entry["count"]}) for entry in entries if entry["item"]), Counter())


def products(knowledge):
    """Raw metals that are smelted at home, and what they become."""
    return {raw: product for raw, product in smelted(knowledge).items() if raw in knowledge.policy["smelting"]["metals"]}
